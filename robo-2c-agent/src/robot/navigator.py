"""Navegação por macro-passos gravados, no ciclo X -> X+1.

Cada local em config/landmarks.json é uma lista de passos a partir da base de carga.
Em cada passo pra frente: confere se pode continuar (missão cancelada? celular vivo?
obstáculo na foto?), executa o passo, e só então vai pro próximo.
O robô Dreame para sozinho no fim de cada passo, então interromper entre passos é seguro.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Awaitable, Callable

from src.config import DIR_LOGS

log = logging.getLogger(__name__)


def diferenca(a: bytes, b: bytes) -> float:
    """Quanto duas fotos diferem (0 = iguais), em miniatura cinza 64x36, ignorando o corpo do robô."""
    import io

    from PIL import Image, ImageChops, ImageStat

    def mini(j):
        im = Image.open(io.BytesIO(j)).convert("L")
        w, h = im.size
        return im.crop((0, 0, w, int(h * 0.56))).resize((36, 56))

    return ImageStat.Stat(ImageChops.difference(mini(a), mini(b))).mean[0]


class MissaoCancelada(Exception):
    pass


class Navegador:
    def __init__(self, robo, cfg: dict, tirar_foto: Callable[[], Awaitable[bytes]],
                 checar_obstaculo: Callable[[bytes], Awaitable[tuple[bool, str]]],
                 segundos_sem_celular: Callable[[], float]):
        self.robo = robo
        self.cfg = cfg
        self.tirar_foto = tirar_foto
        self.checar_obstaculo = checar_obstaculo
        self.segundos_sem_celular = segundos_sem_celular
        self.cancelado = asyncio.Event()
        self.historico: list[dict] = []  # passos dados desde a base (pra voltar)

    def cancelar(self):
        self.cancelado.set()
        self.robo.parar()

    def _conferir(self):
        if self.cancelado.is_set():
            raise MissaoCancelada("cancelada por voz")
        if self.segundos_sem_celular() > self.cfg["servidor"]["heartbeat_s"]:
            self.robo.parar()
            raise MissaoCancelada("perdi o sinal do celular")

    async def passo(self, tipo: str, valor: int, checar: bool = True) -> str:
        """Executa um macro-passo (estado X -> X+1). Devolve o que aconteceu."""
        self._conferir()
        t0 = time.perf_counter()
        if tipo == "frente" and valor > 0 and checar and self.cfg["navegacao"]["checar_obstaculo"]:
            foto = await self.tirar_foto()
            obst, oque = await self.checar_obstaculo(foto)
            if obst:
                self._log(tipo, valor, "bloqueado", t0, oque)
                return f"obstáculo: {oque or 'algo na frente'}"
            self._conferir()
        if tipo == "frente":
            m = await asyncio.to_thread(self.robo.frente, valor)
        elif tipo == "girar":
            m = await asyncio.to_thread(self.robo.girar, valor)
        else:
            raise ValueError(f"passo desconhecido: {tipo}")
        self.historico.append({"tipo": tipo, "valor": valor})
        self._log(tipo, valor, "ok", t0, f"comando {m.ms:.0f} ms")
        return "ok"

    async def andar(self, segundos_max: float = 8.0, giro: int = 0, ao_progresso=None) -> str:
        """Anda pra frente sem parar, olhando pela câmera a cada ~2 s; para no obstáculo,
        no tempo máximo, com "para" ou se o celular sumir. Devolve o motivo da parada."""
        self._conferir()
        self.cancelado.clear()
        t0 = time.perf_counter()
        checar = self.cfg["navegacao"]["checar_obstaculo"]
        primeira = await self.tirar_foto()
        if checar:  # olha antes de sair
            obst, oque = await self.checar_obstaculo(primeira)
            if obst:
                self._log("andar", 0, "bloqueado", t0, oque)
                return f"não saí: obstáculo ({oque or 'algo na frente'})"
        v = self.cfg["robo"]["velocidade_remota"]
        await asyncio.to_thread(self.robo.dirigir, giro, v)
        motivo = "tempo"
        anterior, parado_desde = primeira, None
        try:
            while time.perf_counter() - t0 < segundos_max:
                self._conferir()
                await asyncio.sleep(0.5)
                foto = await self.tirar_foto()
                # Se a imagem não muda, as rodas estão patinando (soleira, tapete, encostado)
                d = diferenca(anterior, foto)
                log.info("andar: diferença entre fotos %.1f", d)
                if d < self.cfg["navegacao"].get("limiar_parado", 6.0):
                    parado_desde = parado_desde or time.perf_counter()
                    if time.perf_counter() - parado_desde > 3:
                        motivo = "preso: a imagem não muda, as rodas devem estar patinando"
                        break
                else:
                    parado_desde = None
                anterior = foto
                if checar:
                    obst, oque = await self.checar_obstaculo(foto)
                    if obst:
                        motivo = f"obstáculo: {oque or 'algo na frente'}"
                        break
        finally:
            self.robo.parar()
        if motivo.startswith("preso"):
            self._log("andar", 0, "preso", t0)
            return "não saí do lugar: estou preso, as rodas patinam (soleira, tapete ou encostado em algo)"
        seg = time.perf_counter() - t0
        cm = round(seg * self.cfg["robo"]["velocidade_cm_s"])
        self.historico.append({"tipo": "frente", "valor": cm})
        self._log("andar", cm, motivo, t0, f"{seg:.1f}s")
        if ao_progresso:
            await ao_progresso(f"andei ~{cm} cm ({motivo})")
        return f"andei uns {cm} cm em {seg:.0f} s e parei ({motivo})"

    async def seguir(self, passos: list[dict], ao_progresso=None) -> str:
        """Executa uma rota gravada, quebrando passos longos em pedaços de passo_max_cm."""
        lim = self.cfg["robo"]["passo_max_cm"]
        self.cancelado.clear()
        for i, p in enumerate(passos, 1):
            restante = int(p["valor"])
            while restante != 0:
                pedaco = max(-lim, min(lim, restante)) if p["tipo"] == "frente" else restante
                if ao_progresso:
                    await ao_progresso(f"passo {i}/{len(passos)}: {p['tipo']} {pedaco}")
                r = await self.passo(p["tipo"], pedaco)
                if r != "ok":
                    return f"parei no passo {i} de {len(passos)} ({r})"
                restante -= pedaco
        return "cheguei"

    def _log(self, tipo, valor, resultado, t0, detalhe=""):
        reg = {"t": time.strftime("%Y-%m-%d %H:%M:%S"), "tipo": tipo, "valor": valor,
               "resultado": resultado, "ms": round((time.perf_counter() - t0) * 1000), "detalhe": detalhe}
        log.info("passo %s", reg)
        with open(DIR_LOGS / "passos.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(reg, ensure_ascii=False) + "\n")
