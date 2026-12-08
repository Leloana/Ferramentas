"""Acha aparelhos Xiaomi (protocolo miIO, UDP 54321) na rede local.

    venv\\Scripts\\python.exe scripts\\descobrir.py [192.168.15]

Faz ping na faixa toda e manda o "hello" do miIO. O robô responde com o ID do aparelho
(o token vem zerado/ffff nos modelos novos; pegue com scripts/pegar_token.py).
"""
from __future__ import annotations

import binascii
import concurrent.futures
import socket
import subprocess
import sys
import time

HELLO = binascii.unhexlify("21310020" + "ff" * 28)


def ping(ip: str) -> str | None:
    r = subprocess.run(["ping", "-n", "1", "-w", "400", ip], capture_output=True)
    return ip if r.returncode == 0 and b"TTL" in r.stdout.upper() else None


def sondar(alvos: list[str]) -> dict:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    s.settimeout(0.5)
    for t in alvos:
        try:
            s.sendto(HELLO, (t, 54321))
        except OSError:
            pass
    achados, fim = {}, time.time() + 4
    while time.time() < fim:
        try:
            dados, (ip, _) = s.recvfrom(1024)
        except (socket.timeout, ConnectionResetError):
            continue
        if len(dados) >= 32 and dados[:2] == b"\x21\x31":
            achados[ip] = {"did": int.from_bytes(dados[8:12], "big"), "token": dados[16:32].hex()}
    return achados


def main():
    faixa = sys.argv[1] if len(sys.argv) > 1 else "192.168.15"
    with concurrent.futures.ThreadPoolExecutor(128) as ex:
        vivos = [ip for ip in ex.map(ping, [f"{faixa}.{i}" for i in range(1, 255)]) if ip]
    print(f"{len(vivos)} aparelhos respondendo ping em {faixa}.x")
    achados = sondar([f"{faixa}.255", "255.255.255.255"] + vivos)
    if not achados:
        print("Nenhum aparelho Xiaomi respondeu. O robô está ligado e no Wi-Fi?")
    for ip, d in achados.items():
        tok = "escondido (normal)" if d["token"] in ("f" * 32, "0" * 32) else d["token"]
        print(f"Xiaomi em {ip}  did={d['did']}  token={tok}")


if __name__ == "__main__":
    main()
