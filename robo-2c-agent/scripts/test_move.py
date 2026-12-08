"""Etapa 1: conexão, latência e movimento do robô na LAN.

    venv\\Scripts\\python.exe scripts\\test_move.py            # info + bateria + latência (não mexe)
    venv\\Scripts\\python.exe scripts\\test_move.py --mexer    # gira 30° pra cada lado e anda 10 pra frente e volta
    venv\\Scripts\\python.exe scripts\\test_move.py --calibrar # anda e gira 2 s: meça com trena
    venv\\Scripts\\python.exe scripts\\test_move.py --apitar   # robô fala "estou aqui"

Rode com o robô fora da base, em chão livre. Ctrl+C manda parar.
"""
from __future__ import annotations

import argparse
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config  # noqa: E402
from src.robot.miio_client import RoboCliente  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mexer", action="store_true")
    ap.add_argument("--calibrar", action="store_true")
    ap.add_argument("--apitar", action="store_true")
    ap.add_argument("--n", type=int, default=10, help="quantas leituras de latência")
    a = ap.parse_args()

    cfg = config.carregar()
    r = RoboCliente(cfg["robo"])
    print("Conectando em", r.ip, "...")
    print(r.conectar())
    print("Bateria:", r.bateria(), "%")

    tempos = []
    for _ in range(a.n):
        t0 = time.perf_counter()
        r.bateria()
        tempos.append((time.perf_counter() - t0) * 1000)
    print(f"Latência ida e volta ({a.n}x): mediana {statistics.median(tempos):.0f} ms, "
          f"máx {max(tempos):.0f} ms")

    try:
        if a.apitar:
            r.apitar()
        if a.mexer:
            for g in (30, -30):
                print(f"girar {g}:", r.girar(g))
            for d in (10, -10):
                print(f"frente {d}:", r.frente(d))
        if a.calibrar:
            seg = 2.0
            print(f"Andando {seg:.0f} s na velocidade_remota={r.cfg['velocidade_remota']}. Meça com trena.")
            r._remoto(giro=0, velocidade=r.cfg["velocidade_remota"], segundos=seg)
            cm = float(input("Quantos cm ele andou? "))
            print(f"Girando {seg:.0f} s com giro_remoto={r.cfg['giro_remoto']}.")
            r._remoto(giro=r.cfg["giro_remoto"], velocidade=0, segundos=seg)
            g = float(input("Quantos graus ele girou (aprox.)? "))
            print(f"Ponha em config/settings.yaml: velocidade_cm_s: {cm / seg:.1f}  giro_graus_s: {g / seg:.0f}")
    except KeyboardInterrupt:
        pass
    finally:
        r.parar()


if __name__ == "__main__":
    main()
