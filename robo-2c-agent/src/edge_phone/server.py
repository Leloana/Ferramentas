"""Canal com o celular (a "cabeça"): página web + WebSocket.

Protocolo do WebSocket /ws
  celular -> PC
    texto  {"type":"hello"} | {"type":"ping"} | {"type":"texto","texto":...}
           {"type":"interromper"}  a pessoa falou por cima do robô (o celular já parou o áudio)
           {"type":"fala_fim"}     o celular terminou de tocar tudo o que tinha na fila
    binário byte 0 = 0x01 + JPEG (resposta a um pedido de foto)
            byte 0 = 0x02 + WAV PCM16 16 kHz mono (uma fala, cortada pelo VAD do celular)
  PC -> celular
    texto  {"type":"estado","cor":"azul|verde|vermelho|cinza","texto":...}
           {"type":"foto"}                 pede um quadro da câmera
           {"type":"calar"}                para de tocar e joga fora a fila de áudio
           {"type":"mostrar","jpeg_b64":...} mostra a foto capturada na tela
           {"type":"log","texto":...}
    binário byte 0 = 0x03 + WAV (fala do robô pra tocar)
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from pathlib import Path
from typing import Awaitable, Callable

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

log = logging.getLogger(__name__)
STATIC = Path(__file__).parent / "static"

FOTO = 0x01
AUDIO = 0x02
FALA = 0x03


class CelularIndisponivel(Exception):
    pass


class Hub:
    """Uma conexão de celular por vez (a última que entrar vale)."""

    def __init__(self):
        self.ws: WebSocket | None = None
        self.ultimo_sinal = 0.0
        self._foto_futura: asyncio.Future | None = None
        self._lock_envio = asyncio.Lock()
        self.ultimo_estado = {"type": "estado", "cor": "cinza", "texto": "Carregando…"}
        self.cameras: dict = {}

    @property
    def conectado(self) -> bool:
        return self.ws is not None

    def segundos_sem_sinal(self) -> float:
        return time.monotonic() - self.ultimo_sinal if self.ws else float("inf")

    async def _enviar_texto(self, msg: dict) -> None:
        if not self.ws:
            return
        async with self._lock_envio:
            try:
                await self.ws.send_text(json.dumps(msg, ensure_ascii=False))
            except Exception as e:
                log.warning("Envio ao celular falhou: %s", e)

    async def estado(self, cor: str, texto: str = "") -> None:
        self.ultimo_estado = {"type": "estado", "cor": cor, "texto": texto}
        await self._enviar_texto(self.ultimo_estado)

    async def calar(self) -> None:
        await self._enviar_texto({"type": "calar"})

    async def log(self, texto: str) -> None:
        await self._enviar_texto({"type": "log", "texto": texto})

    async def mostrar(self, jpeg: bytes) -> None:
        await self._enviar_texto({"type": "mostrar", "jpeg_b64": base64.b64encode(jpeg).decode()})

    async def falar_wav(self, wav: bytes) -> None:
        if not self.ws:
            return
        async with self._lock_envio:
            try:
                await self.ws.send_bytes(bytes([FALA]) + wav)
            except Exception as e:
                log.warning("Envio de áudio falhou: %s", e)

    async def tirar_foto(self, timeout: float = 4.0) -> bytes:
        if not self.ws:
            raise CelularIndisponivel("O celular não está conectado")
        loop = asyncio.get_running_loop()
        self._foto_futura = loop.create_future()
        await self._enviar_texto({"type": "foto"})
        try:
            return await asyncio.wait_for(self._foto_futura, timeout)
        except asyncio.TimeoutError:
            raise CelularIndisponivel("O celular não mandou a foto a tempo")
        finally:
            self._foto_futura = None


def criar_app(
    hub: Hub,
    ao_falar: Callable[[bytes], Awaitable[None]],
    ao_texto: Callable[[str], Awaitable[None]],
    status: Callable[[], dict],
    ao_controle: Callable[[str], Awaitable[None]] | None = None,
    ao_comando: Callable[[str, dict], Awaitable[object]] | None = None,
) -> FastAPI:
    app = FastAPI(title="robo-2c-agent")
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/")
    async def index():
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})

    @app.get("/status")
    async def get_status():
        return status()

    @app.get("/foto")
    async def get_foto(request: Request):
        """Quadro atual da câmera (só do próprio PC; usado pelo record_landmark.py)."""
        if request.client and request.client.host not in ("127.0.0.1", "::1"):
            raise HTTPException(403)
        try:
            return Response(await hub.tirar_foto(), media_type="image/jpeg")
        except CelularIndisponivel as e:
            raise HTTPException(503, str(e))

    def _so_local(request: Request):
        if request.client and request.client.host not in ("127.0.0.1", "::1"):
            raise HTTPException(403)

    @app.post("/falar")
    async def post_falar(request: Request):
        """Fala uma frase pelo celular (só do próprio PC). Corpo: {"texto": "..."}"""
        _so_local(request)
        j = await request.json()
        if ao_comando:
            await ao_comando("falar", j)
        return {"ok": True}

    @app.post("/ouvir")
    async def post_ouvir(request: Request):
        """Liga/desliga o microfone (só do próprio PC). Corpo: {"ligado": false}"""
        _so_local(request)
        await ao_comando("ouvir", await request.json())
        return {"ok": True}

    @app.post("/camera")
    async def post_camera(request: Request):
        """Troca a câmera do celular (só do próprio PC). Corpo: {"indice": n}"""
        _so_local(request)
        j = await request.json()
        await hub._enviar_texto({"type": "camera", "indice": int(j["indice"])})
        return {"ok": True}

    @app.post("/recarregar")
    async def post_recarregar(request: Request):
        """Recarrega a página do celular e reinicia sozinha (só do próprio PC)."""
        _so_local(request)
        await hub._enviar_texto({"type": "recarregar"})
        return {"ok": True}

    @app.get("/cameras")
    async def get_cameras():
        return hub.cameras

    @app.post("/mover")
    async def post_mover(request: Request):
        """Um macro-passo (só do próprio PC). Corpo: {"acao": "frente|girar|parar|base", "valor": n}"""
        _so_local(request)
        j = await request.json()
        if not ao_comando:
            raise HTTPException(503)
        try:
            return {"ok": True, "resultado": await ao_comando("mover", j)}
        except Exception as e:
            raise HTTPException(500, str(e))

    # ------------------------------------------------------------ rotulagem das fotos da volta 360°
    from src.config import RAIZ as _RAIZ
    dir_tour = _RAIZ / "data" / "tour"

    @app.get("/rotulos")
    async def pagina_rotulos():
        return FileResponse(STATIC / "rotulos.html", headers={"Cache-Control": "no-store"})

    @app.get("/tour")
    async def listar_tours():
        if not dir_tour.exists():
            return []
        return sorted((p.name for p in dir_tour.iterdir() if (p / "tour.json").exists()), reverse=True)

    def _sessao(nome: str):
        p = (dir_tour / nome).resolve()
        if p.parent != dir_tour.resolve() or not (p / "tour.json").exists():
            raise HTTPException(404)
        return p

    @app.get("/tour/{nome}")
    async def ver_tour(nome: str):
        p = _sessao(nome)
        dados = json.loads((p / "tour.json").read_text(encoding="utf-8"))
        rot = p / "rotulos.json"
        dados["rotulos"] = json.loads(rot.read_text(encoding="utf-8")) if rot.exists() else {}
        return dados

    @app.get("/tour/{nome}/{ponto}/{arq}")
    async def foto_tour(nome: str, ponto: str, arq: str):
        p = _sessao(nome)
        f = (p / ponto / arq).resolve()
        if p not in f.parents or f.suffix != ".jpg" or not f.exists():
            raise HTTPException(404)
        return FileResponse(f)

    @app.post("/tour/{nome}/rotulos")
    async def salvar_rotulos(nome: str, request: Request):
        p = _sessao(nome)
        (p / "rotulos.json").write_text(json.dumps(await request.json(), ensure_ascii=False, indent=2),
                                        encoding="utf-8")
        return {"ok": True}

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket):
        await ws.accept()
        if hub.ws is not None:
            try:
                await hub.ws.close(code=4000)
            except Exception:
                pass
        hub.ws = ws
        hub.ultimo_sinal = time.monotonic()
        log.info("Celular conectado: %s", ws.client)
        await hub._enviar_texto(hub.ultimo_estado)
        try:
            while True:
                msg = await ws.receive()
                hub.ultimo_sinal = time.monotonic()
                if msg.get("type") == "websocket.disconnect":
                    break
                if msg.get("bytes"):
                    dados: bytes = msg["bytes"]
                    tipo, corpo = dados[0], dados[1:]
                    if tipo == FOTO and hub._foto_futura and not hub._foto_futura.done():
                        hub._foto_futura.set_result(corpo)
                    elif tipo == AUDIO:
                        asyncio.create_task(ao_falar(corpo))
                elif msg.get("text"):
                    j = json.loads(msg["text"])
                    if j.get("type") == "texto" and j.get("texto", "").strip():
                        asyncio.create_task(ao_texto(j["texto"].strip()))
                    elif j.get("type") == "erro":
                        log.warning("Celular: %s", j.get("texto"))
                    elif j.get("type") == "cameras":
                        hub.cameras = j
                        log.info("Câmeras do celular: %s", j)
                    elif j.get("type") in ("interromper", "fala_fim") and ao_controle:
                        asyncio.create_task(ao_controle(j["type"]))
        except WebSocketDisconnect:
            pass
        finally:
            if hub.ws is ws:
                hub.ws = None
            log.info("Celular desconectado")

    return app
