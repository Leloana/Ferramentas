"""Controle direto pelo PC, passando pelo servidor rodando (run.py).

    venv\\Scripts\\python.exe scripts\\pilotar.py falar "Oi, sou eu"
    venv\\Scripts\\python.exe scripts\\pilotar.py frente 30
    venv\\Scripts\\python.exe scripts\\pilotar.py girar -90
    venv\\Scripts\\python.exe scripts\\pilotar.py foto [arquivo.jpg]
    venv\\Scripts\\python.exe scripts\\pilotar.py parar | base
"""
import sys

import httpx

URL = "http://127.0.0.1:8040"


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    cmd = sys.argv[1]
    if cmd == "falar":
        r = httpx.post(f"{URL}/falar", json={"texto": " ".join(sys.argv[2:])}, timeout=10)
    elif cmd == "camera":
        if len(sys.argv) > 2:
            httpx.post(f"{URL}/camera", json={"indice": int(sys.argv[2])}, timeout=10)
            import time
            time.sleep(2)
        r = httpx.get(f"{URL}/cameras", timeout=10)
    elif cmd == "recarregar":
        r = httpx.post(f"{URL}/recarregar", timeout=10)
    elif cmd == "ouvir":
        r = httpx.post(f"{URL}/ouvir", json={"ligado": sys.argv[2:] == ["1"]}, timeout=10)
    elif cmd == "foto":
        arq = sys.argv[2] if len(sys.argv) > 2 else "foto.jpg"
        r = httpx.get(f"{URL}/foto", timeout=10)
        r.raise_for_status()
        open(arq, "wb").write(r.content)
        print(arq)
        return
    else:
        valor = int(sys.argv[2]) if len(sys.argv) > 2 else 0
        r = httpx.post(f"{URL}/mover", json={"acao": cmd, "valor": valor}, timeout=30)
    print(r.status_code, r.text)


if __name__ == "__main__":
    main()
