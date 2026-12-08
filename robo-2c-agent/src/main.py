"""Orquestrador: celular (olho/ouvido/boca) + Whisper + Qwen3.5 + Piper + robô.

Fluxo de uma ordem:
  fala no celular -> VAD corta -> WAV pro PC -> Whisper -> texto
  -> tela VERDE (entendi) -> Qwen3.5 chama ferramentas (ir_para, capturar_foto...) -> resposta
  -> Piper -> WAV pro celular falar -> tela AZUL (ouvindo de novo)
  Erro ou não entendeu -> tela VERMELHA e fala o motivo.
"""
from __future__ import annotations

import asyncio
import logging
import re
import socket
import time
import unicodedata
from pathlib import Path

from src import config
from src.ai.stt import Transcritor
from src.ai.tts import Sintetizador
from src.ai.vlm_agent import Cerebro
from src.edge_phone.server import Hub, criar_app
from src.robot.miio_client import RoboCliente, RoboErro
from src.robot.navigator import MissaoCancelada, Navegador
from src.tools.mission_tools import FERRAMENTAS, Ferramentas

log = logging.getLogger("robo")


def normalizar(t: str) -> str:
    t = unicodedata.normalize("NFD", t.lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


class Robo:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.hub = Hub()
        self.stt = Transcritor(cfg["stt"])
        self.tts = Sintetizador(cfg["tts"])
        self.cerebro = Cerebro(cfg["llm"])
        self.robo = RoboCliente(cfg["robo"])
        self.robo_erro = ""
        self.nav = Navegador(self.robo, cfg, self.hub.tirar_foto, self.cerebro.checar_obstaculo,
                             self.hub.segundos_sem_sinal)
        self.ferramentas = Ferramentas(self)
        self.ocupado = asyncio.Lock()
        self.palavras_parar = {normalizar(p) for p in cfg["navegacao"]["palavras_parar"]}
        self.pronto = False
        self._ultima_fala = ("", 0.0)

    # --------------------------------------------------------------- arranque
    async def iniciar(self):
        try:
            info = await asyncio.to_thread(self.robo.conectar)
            log.info("Robô: %s", info)
        except Exception as e:
            self.robo_erro = str(e)
            log.warning("Robô indisponível (voz e câmera funcionam mesmo assim): %s", e)
        await asyncio.to_thread(self.stt.carregar)
        await asyncio.to_thread(self.tts.carregar)
        try:
            await self.cerebro.aquecer()
        except Exception as e:
            log.error("Ollama não respondeu (%s). Está rodando? Modelo %s baixado?", e, self.cfg["llm"]["modelo"])
        self.pronto = True
        log.info("Pronto.")

    def exigir_robo(self):
        if self.robo.conectado:
            return
        # Tenta de novo: o token pode ter sido posto no .env com o servidor rodando.
        novo = config.carregar()["robo"]
        self.robo.token, self.robo.ip = novo["token"], novo["ip"]
        try:
            self.robo.conectar()
            self.robo_erro = ""
        except Exception as e:
            self.robo_erro = str(e)
            raise RoboErro(f"robô desconectado: {e}") from e

    def status(self) -> dict:
        return {
            "pronto": self.pronto,
            "celular": self.hub.conectado,
            "robo": {"conectado": self.robo.conectado, "modelo": self.robo.modelo,
                     "protocolo": self.robo.protocolo, "erro": self.robo_erro, "ip": self.robo.ip},
            "ocupado": self.ocupado.locked(),
            "ultimas_latencias_ms": [round(m.ms) for m in self.robo.medidas[-10:]],
        }

    # ------------------------------------------------------------------ ordens
    async def falar(self, texto: str):
        log.info("fala: %s", texto)
        wav = await asyncio.to_thread(self.tts.wav, texto)
        await self.hub.falar_wav(wav)

    async def ao_falar(self, wav: bytes):
        if not self.pronto:
            return
        try:
            texto = await asyncio.to_thread(self.stt.transcrever_wav, wav)
        except Exception as e:
            log.exception("Transcrição falhou")
            await self.hub.estado("vermelho", "Não entendi")
            await self.hub.log(f"STT: {e}"[:200])
            await asyncio.sleep(2)
            await self.hub.estado("azul", "Ouvindo")
            return
        await self.ao_texto(texto)

    def eh_parar(self, texto: str) -> bool:
        """"Para!", "para robô", "chega" param. "vai lá para ver" não: "para" é preposição,
        então só vale em frase curta (até 3 palavras)."""
        palavras = re.findall(r"\w+", normalizar(texto))
        return 0 < len(palavras) <= 3 and bool(set(palavras) & self.palavras_parar)

    async def ao_texto(self, texto: str):
        texto = texto.strip()
        if len(re.sub(r"\W", "", texto)) < 2:
            return  # ruído
        # O celular às vezes manda a mesma fala duas vezes; ignora repetição em menos de 2 s.
        agora = time.monotonic()
        if texto == self._ultima_fala[0] and agora - self._ultima_fala[1] < 2:
            return
        self._ultima_fala = (texto, agora)
        log.info("ouvi: %s", texto)
        if self.eh_parar(texto):
            self.nav.cancelar()
            await self.hub.estado("vermelho", "Parei")
            await self.falar("Parei.")
            await asyncio.sleep(1.5)
            if not self.ocupado.locked():
                await self.hub.estado("azul", "Ouvindo")
            return
        if self.ocupado.locked():
            await self.hub.log(f"(ocupado) {texto}")
            return
        async with self.ocupado:
            await self.hub.estado("verde", texto)
            try:
                resposta = await self.cerebro.executar(texto, FERRAMENTAS, self.ferramentas.executar,
                                                       self.hub.log, erros_fatais=(RoboErro, MissaoCancelada))
                await self.falar(resposta)
                await self.hub.estado("azul", "Ouvindo")
            except RoboErro as e:
                log.warning("Robô: %s", e)
                await self.hub.estado("vermelho", "Robô desconectado")
                await self.hub.log(str(e)[:200])
                await self.falar("Não consigo me mexer, o robô está desconectado.")
            except MissaoCancelada as e:
                await self.hub.estado("vermelho", f"Parei: {e}")
                await self.falar(f"Parei, {e}.")
            except Exception as e:
                log.exception("Falha na ordem")
                await self.hub.estado("vermelho", "Não consegui")
                await self.falar("Não consegui fazer isso.")
                await self.hub.log(str(e)[:200])
            finally:
                await asyncio.sleep(0)
                if self.hub.ultimo_estado["cor"] == "vermelho":
                    await asyncio.sleep(2.5)
                    await self.hub.estado("azul", "Ouvindo")


def ip_local() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.168.15.1", 80))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def gerar_certificado(ip: str) -> tuple[str, str]:
    """Certificado autoassinado pro IP local (pra câmera/mic no celular sem a flag do Chrome)."""
    import datetime
    import ipaddress

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    pasta = config.RAIZ / "certs"
    pasta.mkdir(exist_ok=True)
    cert, chave = pasta / f"{ip}.pem", pasta / f"{ip}-key.pem"
    if cert.exists() and chave.exists():
        return str(cert), str(chave)
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    nome = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, ip)])
    agora = datetime.datetime.now(datetime.timezone.utc)
    c = (x509.CertificateBuilder().subject_name(nome).issuer_name(nome).public_key(k.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(agora)
         .not_valid_after(agora + datetime.timedelta(days=3650))
         .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(ip))]), False)
         .sign(k, hashes.SHA256()))
    cert.write_bytes(c.public_bytes(serialization.Encoding.PEM))
    chave.write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                      serialization.NoEncryption()))
    return str(cert), str(chave)


def main():
    import argparse

    import uvicorn

    ap = argparse.ArgumentParser(description="robo-2c-agent")
    ap.add_argument("--https", action="store_true", help="serve com certificado autoassinado")
    ap.add_argument("--porta", type=int)
    a = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=[logging.StreamHandler(),
                                  logging.FileHandler(config.DIR_LOGS / "robo.log", encoding="utf-8")])
    cfg = config.carregar()
    robo = Robo(cfg)
    app = criar_app(robo.hub, robo.ao_falar, robo.ao_texto, robo.status)

    @app.on_event("startup")
    async def _startup():
        asyncio.create_task(robo.iniciar())

    porta = a.porta or cfg["servidor"]["porta"]
    https = a.https or cfg["servidor"]["https"]
    ip = ip_local()
    ssl = {}
    if https:
        cert, chave = gerar_certificado(ip)
        ssl = {"ssl_certfile": cert, "ssl_keyfile": chave}
    url = f"{'https' if https else 'http'}://{ip}:{porta}"
    print(f"\n  Abra no celular: {url}\n", flush=True)
    if not https:
        print(f"  (no Chrome do celular, ative chrome://flags/#unsafely-treat-insecure-origin-as-secure com {url})\n",
              flush=True)
    uvicorn.run(app, host=cfg["servidor"]["host"], port=porta, log_level="warning", **ssl)


if __name__ == "__main__":
    main()
