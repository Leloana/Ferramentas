"""Controle direto pelo PC, passando pelo servidor rodando (run.py). Serve pra você e pra
agentes no terminal (Claude Code, agy, codex): ver AGENTE.md.

    venv\\Scripts\\python.exe scripts\\pilotar.py estado
    venv\\Scripts\\python.exe scripts\\pilotar.py foto [arquivo.jpg]   (sem arquivo: data/capturas/agente_<hora>.jpg)
    venv\\Scripts\\python.exe scripts\\pilotar.py falar "Oi, sou eu"
    venv\\Scripts\\python.exe scripts\\pilotar.py ouvir-fila [segundos]  (o que falaram pro robô; espera até N s)
    venv\\Scripts\\python.exe scripts\\pilotar.py andar 3           (contínuo, até 3 s; para se ficar preso)
    venv\\Scripts\\python.exe scripts\\pilotar.py frente 30 | girar -90
    venv\\Scripts\\python.exe scripts\\pilotar.py parar | base | bateria | apitar
    venv\\Scripts\\python.exe scripts\\pilotar.py camera [n] | recarregar | ouvir 0|1
"""
import json
import sys
import time
from pathlib import Path

import httpx

URL = "http://127.0.0.1:8040"
CAPTURAS = Path(__file__).resolve().parent.parent / "data" / "capturas"


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd == "falar":
        r = httpx.post(f"{URL}/falar", json={"texto": " ".join(args)}, timeout=10)
    elif cmd == "estado":
        r = httpx.get(f"{URL}/status", timeout=10)
        print(json.dumps(r.json(), ensure_ascii=False, indent=1))
        return
    elif cmd in ("ouvir-fila", "falas"):
        espera = float(args[0]) if args else 0
        r = httpx.get(f"{URL}/falas", params={"espera": espera}, timeout=espera + 10)
        falas = r.json()
        print("\n".join(f"[{f['hora']}] {f['texto']}" for f in falas) if falas else "(ninguém falou)")
        return
    elif cmd == "camera":
        if args:
            httpx.post(f"{URL}/camera", json={"indice": int(args[0])}, timeout=10)
            time.sleep(2)
        r = httpx.get(f"{URL}/cameras", timeout=10)
    elif cmd == "recarregar":
        r = httpx.post(f"{URL}/recarregar", timeout=10)
    elif cmd == "ouvir":
        r = httpx.post(f"{URL}/ouvir", json={"ligado": args == ["1"]}, timeout=10)
    elif cmd == "foto":
        if args:
            arq = Path(args[0])
        else:
            CAPTURAS.mkdir(parents=True, exist_ok=True)
            arq = CAPTURAS / f"agente_{time.strftime('%Y%m%d_%H%M%S')}.jpg"
        r = httpx.get(f"{URL}/foto", timeout=15)
        r.raise_for_status()
        arq.write_bytes(r.content)
        print(arq.resolve())
        return
    else:
        valor = int(args[0]) if args else 0
        r = httpx.post(f"{URL}/mover", json={"acao": cmd, "valor": valor}, timeout=120)
        print(r.status_code, r.text)
        if cmd in ("andar", "frente", "girar") and r.status_code == 200 and "--sem-foto" not in args:
            # Já devolve a foto de depois do movimento: o agente olha e decide o próximo passo.
            time.sleep(0.4)
            CAPTURAS.mkdir(parents=True, exist_ok=True)
            arq = CAPTURAS / f"agente_{time.strftime('%Y%m%d_%H%M%S')}.jpg"
            f = httpx.get(f"{URL}/foto", timeout=15)
            if f.status_code == 200:
                arq.write_bytes(f.content)
                print("foto:", arq.resolve())
        return
    print(r.status_code, r.text)


if __name__ == "__main__":
    main()
