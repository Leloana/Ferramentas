#!/usr/bin/env python3
"""Medidor de Energia do PC (versao Linux, PC do corredor).

A cada minuto grava em /var/lib/medidor-energia/AAAA-MM.csv a energia do
processador (RAPL, /sys/class/powercap) e a estimativa na tomada, no mesmo
formato do MedidorEnergia.exe do Windows. Roda como servico systemd (root,
porque energy_uj so e legivel pelo root).
"""
import glob
import json
import os
import time
from datetime import datetime

AQUI = os.path.dirname(os.path.abspath(__file__))
DADOS = "/var/lib/medidor-energia"
CABECALHO = "data_hora,segundos,cpu_w,gpu_w,gpu_uso,cpu_wh,gpu_wh,tomada_wh\n"


def zonas_rapl():
    """Pacotes do processador (intel-rapl:N), sem subzonas como dram."""
    zonas = []
    for d in sorted(glob.glob("/sys/class/powercap/intel-rapl:*")):
        if d.count(":") != 1:
            continue
        try:
            maximo = int(open(os.path.join(d, "max_energy_range_uj")).read())
        except OSError:
            maximo = 2**32
        zonas.append((os.path.join(d, "energy_uj"), maximo))
    return zonas


def ler_uj(zonas):
    try:
        return [int(open(f).read()) for f, _ in zonas]
    except OSError:
        return None


def main():
    cfg = json.load(open(os.path.join(AQUI, "config.json")))
    intervalo = int(cfg.get("intervalo_segundos", 60))
    resto = float(cfg.get("resto_do_pc_watts", 20))
    efic = float(cfg.get("eficiencia_fonte", 0.80))
    cpu_sem = float(cfg.get("cpu_watts_sem_sensor", 25))
    os.makedirs(DADOS, exist_ok=True)
    os.chmod(DADOS, 0o755)

    zonas = zonas_rapl()
    ant = ler_uj(zonas) if zonas else None
    t_ant = time.time()
    max_dt = intervalo * 2.5

    while True:
        time.sleep(intervalo)
        t = time.time()
        dt = t - t_ant
        atual = ler_uj(zonas) if zonas else None
        if 0 < dt <= max_dt:
            h = dt / 3600
            if atual is not None and ant is not None:
                uj = 0
                for (_, maximo), a, b in zip(zonas, ant, atual):
                    uj += b - a if b >= a else b + maximo - a  # contador deu a volta
                cpu_wh = uj / 3.6e9
            else:
                cpu_wh = cpu_sem * h
            tom_wh = (cpu_wh + resto * h) / efic
            agora = datetime.now()
            arq = os.path.join(DADOS, agora.strftime("%Y-%m") + ".csv")
            novo = not os.path.exists(arq)
            with open(arq, "a") as f:
                if novo:
                    f.write(CABECALHO)
                f.write(f"{agora:%Y-%m-%d %H:%M:%S},{dt:.0f},{cpu_wh / h:.1f},0.0,0,"
                        f"{cpu_wh:.4f},0.0000,{tom_wh:.4f}\n")
        ant, t_ant = atual, t


if __name__ == "__main__":
    main()
