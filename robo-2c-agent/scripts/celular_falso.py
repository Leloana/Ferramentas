"""Simula o celular pra testar o servidor sem o S23: manda fala (Piper) ou texto e responde fotos.

    venv\\Scripts\\python.exe scripts\\celular_falso.py --texto "tira uma foto e me diz o que vê" --imagem foto.jpg
    venv\\Scripts\\python.exe scripts\\celular_falso.py --falar "qual é a sua bateria"
"""
from __future__ import annotations

import argparse
import asyncio
import io
import json
import sys
import time
import wave
from pathlib import Path

import numpy as np
import websockets

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config  # noqa: E402

FOTO, AUDIO, FALA = 1, 2, 3


def wav_16k(texto: str) -> bytes:
    from src.ai.tts import Sintetizador

    cfg = config.carregar()
    bruto = Sintetizador(cfg["tts"]).wav(texto)
    with wave.open(io.BytesIO(bruto)) as w:
        sr, pcm = w.getframerate(), np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    idx = np.linspace(0, len(pcm) - 1, int(len(pcm) * 16000 / sr))
    pcm16 = np.interp(idx, np.arange(len(pcm)), pcm).astype(np.int16)
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(pcm16.tobytes())
    return out.getvalue()


async def rodar(a):
    imagem = Path(a.imagem).read_bytes() if a.imagem else None
    async with websockets.connect(f"ws://127.0.0.1:{a.porta}/ws", max_size=None) as ws:
        await ws.send(json.dumps({"type": "hello"}))
        t0 = time.perf_counter()
        if a.falar:
            await ws.send(bytes([AUDIO]) + wav_16k(a.falar))
        else:
            await ws.send(json.dumps({"type": "texto", "texto": a.texto}))

        async def ping():
            while True:
                await asyncio.sleep(1)
                await ws.send(json.dumps({"type": "ping"}))
        tp = asyncio.create_task(ping())
        voltou_azul = False
        while True:
            try:
                m = await asyncio.wait_for(ws.recv(), a.timeout)
            except asyncio.TimeoutError:
                print("timeout"); break
            dt = time.perf_counter() - t0
            if isinstance(m, bytes):
                if m[0] == FALA:
                    Path(config.DIR_LOGS / "resposta.wav").write_bytes(m[1:])
                    print(f"[{dt:5.1f}s] FALA recebida ({len(m)} bytes) -> data/logs/resposta.wav")
                continue
            j = json.loads(m)
            if j["type"] == "foto":
                print(f"[{dt:5.1f}s] pediu foto")
                if imagem:
                    await ws.send(bytes([FOTO]) + imagem)
            elif j["type"] == "mostrar":
                print(f"[{dt:5.1f}s] mostrou foto na tela")
            else:
                print(f"[{dt:5.1f}s] {j}")
                if j["type"] == "estado" and j["cor"] in ("verde", "vermelho"):
                    voltou_azul = True
                elif j["type"] == "estado" and j["cor"] == "azul" and voltou_azul:
                    break
        tp.cancel()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--texto", default="oi, quem é você?")
    ap.add_argument("--falar")
    ap.add_argument("--imagem")
    ap.add_argument("--porta", type=int, default=8040)
    ap.add_argument("--timeout", type=float, default=120)
    asyncio.run(rodar(ap.parse_args()))


if __name__ == "__main__":
    main()
