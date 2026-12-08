"""Etapa 3: grava uma rota da base até um local, dirigindo pelo teclado.

    venv\\Scripts\\python.exe scripts\\record_landmark.py cozinha_pote "pote de ração na cozinha"

Comece com o robô na base. Comandos (Enter depois de cada um):
    w [cm]   frente (padrão 30)       s [cm]   ré (padrão 20)
    a [graus] gira à esquerda (45)    d [graus] gira à direita (45)
    f        tira foto de referência (precisa do servidor rodando com o celular conectado)
    x        desfaz o último passo (só no arquivo; o robô não volta)
    ok       salva e sai              q        sai sem salvar
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config  # noqa: E402
from src.robot.miio_client import RoboCliente  # noqa: E402

PADRAO = {"w": 30, "s": 20, "a": 45, "d": 45}


def foto_do_servidor(cfg, nome: str) -> str | None:
    """Pede uma foto ao servidor principal (src/main.py) se ele estiver rodando."""
    url = f"http://127.0.0.1:{cfg['servidor']['porta']}/foto"
    try:
        r = httpx.get(url, timeout=6, verify=False)
        r.raise_for_status()
    except Exception as e:
        print("  sem foto (servidor/celular fora?):", e)
        return None
    arq = config.DIR_REFERENCIAS / f"{nome}.jpg"
    arq.write_bytes(r.content)
    print("  foto salva:", arq)
    return arq.name


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    nome = sys.argv[1].strip().lower().replace(" ", "_")
    descricao = sys.argv[2] if len(sys.argv) > 2 else nome
    cfg = config.carregar()
    r = RoboCliente(cfg["robo"])
    print(r.conectar())
    passos, referencia = [], None
    print(__doc__)
    try:
        while True:
            entrada = input(f"[{len(passos)} passos] > ").strip().lower().split()
            if not entrada:
                continue
            cmd, val = entrada[0], int(entrada[1]) if len(entrada) > 1 else None
            if cmd in ("w", "s"):
                cm = (val or PADRAO[cmd]) * (1 if cmd == "w" else -1)
                r.frente(cm)
                passos.append({"tipo": "frente", "valor": cm})
            elif cmd in ("a", "d"):
                g = (val or PADRAO[cmd]) * (1 if cmd == "a" else -1)
                r.girar(g)
                passos.append({"tipo": "girar", "valor": g})
            elif cmd == "x" and passos:
                print("  desfeito:", passos.pop())
            elif cmd == "f":
                referencia = foto_do_servidor(cfg, nome) or referencia
            elif cmd == "q":
                return
            elif cmd == "ok":
                break
    except KeyboardInterrupt:
        r.parar()
        return
    finally:
        r.parar()
    dados = config.carregar_landmarks()
    dados.setdefault("locais", {})[nome] = {
        "descricao": descricao, "passos": juntar(passos), "referencia": referencia,
        "gravado_em": time.strftime("%Y-%m-%d %H:%M"),
    }
    config.salvar_landmarks(dados)
    print(f"Salvo '{nome}' com {len(dados['locais'][nome]['passos'])} passos.")


def juntar(passos: list[dict]) -> list[dict]:
    """Junta passos seguidos do mesmo tipo (w w w -> frente 90)."""
    out = []
    for p in passos:
        if out and out[-1]["tipo"] == p["tipo"]:
            out[-1]["valor"] += p["valor"]
            if out[-1]["valor"] == 0:
                out.pop()
        else:
            out.append(dict(p))
    return out


if __name__ == "__main__":
    main()
