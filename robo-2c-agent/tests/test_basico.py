"""Testes sem hardware: robô e celular falsos."""
import asyncio

import pytest

from scripts.record_landmark import juntar
from src import config
from src.main import Robo
from src.robot.miio_client import Medida
from src.robot.navigator import MissaoCancelada, Navegador


class RoboFalso:
    def __init__(self):
        self.feito = []

    def frente(self, cm):
        self.feito.append(("frente", cm))
        return Medida(f"frente {cm}", 5, True)

    def girar(self, g):
        self.feito.append(("girar", g))
        return Medida(f"girar {g}", 5, True)

    def parar(self):
        self.feito.append(("parar", 0))


def nav(obstaculo_no=None, sem_sinal=0.0):
    cfg = config.carregar()
    robo = RoboFalso()
    fotos = {"n": 0}

    async def foto():
        fotos["n"] += 1
        return b"jpeg"

    async def checar(_):
        return (fotos["n"] == obstaculo_no, "parede")

    return Navegador(robo, cfg, foto, checar, lambda: sem_sinal), robo


def test_rota_quebra_passos_longos():
    n, robo = nav()
    r = asyncio.run(n.seguir([{"tipo": "frente", "valor": 120}, {"tipo": "girar", "valor": 90}]))
    assert r == "cheguei"
    assert robo.feito == [("frente", 50), ("frente", 50), ("frente", 20), ("girar", 90)]


def test_obstaculo_para_a_rota():
    n, robo = nav(obstaculo_no=2)
    r = asyncio.run(n.seguir([{"tipo": "frente", "valor": 150}]))
    assert "obstáculo" in r and "parede" in r
    assert robo.feito == [("frente", 50)]


def test_sem_celular_cancela():
    n, robo = nav(sem_sinal=99)
    with pytest.raises(MissaoCancelada):
        asyncio.run(n.seguir([{"tipo": "frente", "valor": 30}]))
    assert ("frente", 30) not in robo.feito


def test_palavra_parar():
    r = Robo(config.carregar())
    assert r.eh_parar("Para!")
    assert r.eh_parar("para robô")
    assert r.eh_parar("chega")
    assert not r.eh_parar("vai na cozinha e tira foto do pote para ver se tem ração")
    assert not r.eh_parar("anda pra frente")


def test_juntar_passos():
    passos = [{"tipo": "frente", "valor": 30}] * 3 + [{"tipo": "girar", "valor": 45},
                                                      {"tipo": "girar", "valor": -45},
                                                      {"tipo": "frente", "valor": 20}]
    assert juntar(passos) == [{"tipo": "frente", "valor": 110}]


def test_nome_do_robo():
    r = Robo(config.carregar())
    assert r.tirar_nome("Alfred, vai na cozinha") == (True, "vai na cozinha")
    assert r.tirar_nome("Ei Alfredo, tira uma foto") == (True, "tira uma foto")
    assert r.tirar_nome("Áufred?")[0]
    assert r.tirar_nome("Alfred.") == (True, "")
    assert r.tirar_nome("alô galera de cabo") == (False, "alô galera de cabo")
    assert not r.tirar_nome("a frente está livre")[0]
    assert r.eh_parar("Alfred, para!")


def test_frases_em_pedacos():
    from src.ai.vlm_agent import Frases

    f, out = Frases(), []
    for p in ["Oi", "! Tudo", " bem? Vou na cozinha ", "agora. Versão 3", ".5 ok"]:
        out += f.adicionar(p)
    out.append(f.fim())
    assert out == ["Oi! Tudo bem?", "Vou na cozinha agora.", "Versão 3.5 ok"]
