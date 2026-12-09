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
from difflib import SequenceMatcher

from fastapi import HTTPException, Request

from src import config
from src.ai.falador import Falador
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
    def __init__(self, cfg: dict, modo: str = "local"):
        # modo "local": o qwen no Ollama decide e fala. modo "terminal": quem decide é um agente
        # de fora (Claude Code, agy, codex...) pelo scripts/pilotar.py; as falas vão pra uma fila.
        self.modo = modo
        self.cfg = cfg
        self.fila: asyncio.Queue[dict] = asyncio.Queue()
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
        self.falador = Falador(self.tts, self.hub)
        self.nomes = [normalizar(n) for n in [cfg["voz"]["nome"], *cfg["voz"].get("apelidos", [])]]
        self.conversa_ate = 0.0
        self._fechar_conversa: asyncio.Task | None = None
        self.tarefa: asyncio.Task | None = None
        self.em_movimento = False
        self.ouvindo = cfg["voz"].get("ouvir", True)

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
        if self.modo == "local" or self.cfg["navegacao"]["checar_obstaculo"]:
            try:
                await self.cerebro.aquecer()
            except Exception as e:
                log.error("Ollama não respondeu (%s). Está rodando? Modelo %s baixado?", e,
                          self.cfg["llm"]["modelo"])
        self.falador.iniciar()
        self.pronto = True
        await self.estado_ocioso()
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
            "modo": self.modo,
            "ouvindo": self.ouvindo,
            "checar_obstaculo": self.cfg["navegacao"]["checar_obstaculo"],
            "falas_na_fila": self.fila.qsize(),
            "celular": self.hub.conectado,
            "robo": {"conectado": self.robo.conectado, "modelo": self.robo.modelo,
                     "protocolo": self.robo.protocolo, "erro": self.robo_erro, "ip": self.robo.ip},
            "ocupado": self.ocupado.locked(),
            "ultimas_latencias_ms": [round(m.ms) for m in self.robo.medidas[-10:]],
        }

    # ------------------------------------------------------------------ ordens
    async def falar(self, texto: str):
        await self.falador.dizer(texto)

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
            await self.estado_ocioso()
            return
        if not self.ouvindo:
            # Microfone "desligado": ignora conversa, mas "para" continua valendo (é o freio).
            if texto and self.eh_parar(texto):
                await self.ao_texto(texto)
            return
        await self.ao_texto(texto)

    def eh_parar(self, texto: str) -> bool:
        """"Para!", "para robô", "chega" param. "vai lá para ver" não: "para" é preposição,
        então só vale em frase curta (até 3 palavras, sem contar o nome do robô)."""
        palavras = [w for w in re.findall(r"\w+", normalizar(texto)) if not self.eh_nome(w)]
        return 0 < len(palavras) <= 3 and bool(set(palavras) & self.palavras_parar)

    # --------------------------------------------------------- palavra de ativação
    def eh_nome(self, palavra: str) -> bool:
        """O Whisper escreve o nome de vários jeitos (Alfred, Alfredo, Áufred, Alfredi...)."""
        w = normalizar(palavra)
        return any(w == n or (len(w) >= 5 and SequenceMatcher(None, w, n).ratio() >= 0.8)
                   for n in self.nomes)

    def tirar_nome(self, texto: str) -> tuple[bool, str]:
        """Devolve (chamou o robô?, frase sem o nome e sem 'ei'/'oi' na frente)."""
        palavras = texto.split()
        idx = [i for i, w in enumerate(palavras) if self.eh_nome(re.sub(r"\W", "", w))]
        if not idx:
            return False, texto
        resto = [w for i, w in enumerate(palavras) if i not in idx]
        while resto and normalizar(re.sub(r"\W", "", resto[0])) in ("ei", "oi", "o", "hey", "e", "ola"):
            resto.pop(0)
        frase = re.sub(r"^[\s,.!?:;-]+", "", " ".join(resto)).strip()
        return True, frase

    def em_conversa(self) -> bool:
        return time.monotonic() < self.conversa_ate

    def abrir_conversa(self):
        self.conversa_ate = time.monotonic() + self.cfg["voz"]["janela_conversa_s"]
        if self._fechar_conversa:
            self._fechar_conversa.cancel()
        self._fechar_conversa = asyncio.create_task(self._quando_fechar())

    async def _quando_fechar(self):
        await asyncio.sleep(self.cfg["voz"]["janela_conversa_s"] + 0.2)
        if not self.ocupado.locked() and not self.em_conversa():
            await self.estado_ocioso()

    async def estado_ocioso(self):
        if self.ocupado.locked():
            return
        if not self.ouvindo:
            await self.hub.estado("cinza", "Microfone desligado")
        elif self.modo == "terminal":
            await self.hub.estado("azul", "Agente no terminal ouvindo")
        elif self.em_conversa():
            await self.hub.estado("azul", "Pode falar")
        else:
            await self.hub.estado("azul", f"Diga “{self.cfg['voz']['nome']}”")

    # --------------------------------------------------------------- controle
    async def ao_controle(self, tipo: str):
        if tipo == "interromper":
            log.info("interrompido")
            await self.falador.calar()
            # Conversa pode ser cortada; missão com o robô andando, não (só "para" para o robô).
            if self.tarefa and not self.tarefa.done() and not self.em_movimento:
                self.tarefa.cancel()
            self.abrir_conversa()
            await self.hub.estado("azul", "Pode falar")
        elif tipo == "fala_fim":
            if not self.ocupado.locked():
                self.abrir_conversa()
                await self.estado_ocioso()

    async def ao_comando(self, tipo: str, j: dict):
        """Controle direto pelo PC (POST /falar e /mover), sem passar pelo modelo."""
        if tipo == "ouvir":
            self.ouvindo = bool(j.get("ligado"))
            log.info("microfone %s", "ligado" if self.ouvindo else "desligado")
            await self.hub.estado("azul" if self.ouvindo else "cinza",
                                  "Ouvindo" if self.ouvindo else "Microfone desligado")
            return "ok"
        if tipo == "falar":
            await self.falar(j.get("texto", ""))
            return "ok"
        acao, valor = j.get("acao"), int(j.get("valor", 0))
        if acao == "parar":
            self.nav.cancelar()
            return "parado"
        self.exigir_robo()
        if acao == "base":
            await asyncio.to_thread(self.robo.voltar_base)
            return "voltando pra base"
        if acao == "bateria":
            return f"bateria {await asyncio.to_thread(self.robo.bateria)}%"
        if acao == "apitar":
            await asyncio.to_thread(self.robo.apitar)
            return "ok"
        self.nav.cancelado.clear()
        self.em_movimento = True
        try:
            if acao == "andar":  # contínuo, valor = segundos máximos
                return await self.nav.andar(segundos_max=valor or 8)
            return await self.nav.passo(acao, valor, checar=False)
        finally:
            self.em_movimento = False

    async def pegar_falas(self, espera: float) -> list[dict]:
        """Falas que chegaram pro agente do terminal; espera até `espera` s pela primeira."""
        itens = []
        try:
            itens.append(await asyncio.wait_for(self.fila.get(), timeout=espera) if espera > 0
                         else self.fila.get_nowait())
        except (asyncio.TimeoutError, asyncio.QueueEmpty):
            return []
        while not self.fila.empty():
            itens.append(self.fila.get_nowait())
        return itens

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

        # "Para" vale sempre, com ou sem o nome: é o freio.
        if self.eh_parar(texto):
            self.nav.cancelar()
            await self.falador.calar()
            if self.tarefa and not self.tarefa.done():
                self.tarefa.cancel()
            await self.hub.estado("vermelho", "Parei")
            await self.falar("Parei.")
            self.abrir_conversa()
            await asyncio.sleep(1.5)
            await self.estado_ocioso()
            return

        chamou, frase = self.tirar_nome(texto)
        if self.modo == "terminal":
            # Sem palavra de ativação: o agente no terminal decide o que é com ele.
            await self.fila.put({"hora": time.strftime("%H:%M:%S"), "texto": texto, "chamou": chamou})
            await self.hub.log(f"(pro terminal) {texto}")
            return
        if not chamou and not self.em_conversa():
            await self.hub.log(f"(sem “{self.cfg['voz']['nome']}”) {texto}")
            return
        if chamou and len(re.sub(r"\W", "", frase)) < 2:
            self.abrir_conversa()
            await self.hub.estado("azul", "Pode falar")
            await self.falar("Oi?")
            return
        ordem = frase if chamou else texto

        if self.ocupado.locked():
            if self.tarefa and not self.tarefa.done() and not self.em_movimento:
                # Falou outra coisa no meio de uma resposta: a nova ordem substitui a antiga.
                await self.falador.calar()
                self.tarefa.cancel()
                try:
                    await self.tarefa
                except BaseException:
                    pass
            else:
                await self.hub.log(f"(ocupado) {ordem}")
                return
        self.tarefa = asyncio.current_task()
        async with self.ocupado:
            await self.hub.estado("verde", ordem)
            try:
                await self.cerebro.executar(
                    ordem, FERRAMENTAS, self.ferramentas.executar, self.hub.log,
                    erros_fatais=(RoboErro, MissaoCancelada), ao_trecho=self.falar)
            except asyncio.CancelledError:
                log.info("ordem cancelada: %s", ordem)
                return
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
                self.tarefa = None
        # Depois da resposta a conversa fica aberta (sem precisar dizer o nome de novo);
        # o celular manda fala_fim quando terminar de tocar, e aí a janela começa a contar.
        self.abrir_conversa()
        if self.hub.ultimo_estado["cor"] == "vermelho":
            await asyncio.sleep(2.5)
        await self.estado_ocioso()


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
    ap.add_argument("--modo", choices=["local", "terminal"],
                    help="local: IA local decide (padrão). terminal: um agente de fora pilota via scripts/pilotar.py")
    ap.add_argument("--checar", choices=["sim", "nao"],
                    help="checagem de obstáculo com o modelo local ao andar (padrão: sim no local, não no terminal)")
    a = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=[logging.StreamHandler(),
                                  logging.FileHandler(config.DIR_LOGS / "robo.log", encoding="utf-8")])
    cfg = config.carregar()
    modo = a.modo or cfg.get("modo", "local")
    if a.checar:
        cfg["navegacao"]["checar_obstaculo"] = a.checar == "sim"
    elif modo == "terminal":
        cfg["navegacao"]["checar_obstaculo"] = False  # o agente de fora olha as fotos; GPU livre
    if modo == "terminal" and not cfg["navegacao"]["checar_obstaculo"]:
        # Sem o qwen na GPU dá pra usar um STT maior e melhor.
        cfg["stt"]["modelo"] = cfg["stt"].get("modelo_terminal", cfg["stt"]["modelo"])
    robo = Robo(cfg, modo)
    app = criar_app(robo.hub, robo.ao_falar, robo.ao_texto, robo.status, robo.ao_controle, robo.ao_comando)

    @app.get("/falas")
    async def falas(request: Request, espera: float = 0):
        """Falas pro agente do terminal (só do próprio PC: é o que se fala em casa)."""
        if request.client.host not in ("127.0.0.1", "::1", "localhost"):
            raise HTTPException(403)
        return await robo.pegar_falas(min(espera, 300))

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
    checa = "sim" if cfg["navegacao"]["checar_obstaculo"] else "não"
    print(f"\n  Modo: {modo} (checagem de obstáculo com IA local: {checa}; STT: {cfg['stt']['modelo']})",
          flush=True)
    print(f"\n  Abra no celular: {url}\n", flush=True)
    if not https:
        print(f"  (no Chrome do celular, ative chrome://flags/#unsafely-treat-insecure-origin-as-secure com {url})\n",
              flush=True)
    uvicorn.run(app, host=cfg["servidor"]["host"], port=porta, log_level="warning", **ssl)


if __name__ == "__main__":
    main()
