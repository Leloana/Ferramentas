"""Pega o token do robô na conta Xiaomi (Mi Home) e grava no .env.

    venv\\Scripts\\python.exe scripts\\pegar_token.py

Pede e-mail/senha da conta Mi Home no terminal (não salva a senha). Procura em todos os
servidores da Xiaomi o aparelho com o IP do settings.yaml. Se a Xiaomi pedir verificação em
duas etapas e isto falhar, use o Xiaomi Cloud Tokens Extractor (ver README).
"""
from __future__ import annotations

import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config  # noqa: E402

SERVIDORES = ["us", "sg", "de", "cn", "i2", "ru", "tw"]


def gravar_env(token: str) -> None:
    env = config.RAIZ / ".env"
    linhas = env.read_text(encoding="utf-8").splitlines() if env.exists() else []
    linhas = [l for l in linhas if not l.startswith("ROBO_TOKEN=")] + [f"ROBO_TOKEN={token}"]
    env.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    print(f"Token gravado em {env}")


def main():
    from micloud import MiCloud

    cfg = config.carregar()
    ip = cfg["robo"]["ip"]
    usuario = input("E-mail ou ID da conta Mi Home: ").strip()
    senha = getpass.getpass("Senha: ")
    mc = MiCloud(usuario, senha)
    if not mc.login():
        sys.exit("Login recusado. Se a Xiaomi pediu verificação extra, use o Tokens Extractor (README).")
    achados = []
    for s in SERVIDORES:
        try:
            devs = mc.get_devices(country=s) or []
        except Exception as e:
            print(f"  {s}: erro {e}")
            continue
        for d in devs:
            if "vacuum" in d.get("model", "") or d.get("localip") == ip:
                achados.append((s, d))
                print(f"  [{s}] {d.get('name')} | {d.get('model')} | ip {d.get('localip')} | did {d.get('did')}")
    if not achados:
        sys.exit("Nenhum aspirador achado na conta.")
    alvo = next((d for _, d in achados if d.get("localip") == ip), achados[0][1])
    print(f"\nUsando {alvo.get('name')} ({alvo.get('model')}) em {alvo.get('localip')}")
    if alvo.get("localip") and alvo["localip"] != ip:
        print(f"ATENÇÃO: o IP na nuvem ({alvo['localip']}) é diferente do settings.yaml ({ip}). Ajuste lá.")
    gravar_env(alvo["token"])


if __name__ == "__main__":
    main()
