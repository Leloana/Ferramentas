"""Conexão local (LAN, sem nuvem) com o Xiaomi Vacuum-Mop 2C.

O 2C é um Dreame por dentro e fala MIoT: o movimento manual é a ação siid 21 / aiid 1
("move"), com piid 1 = giro em graus e piid 2 = distância. Cada chamada é um passo curto:
o robô anda/gira e para sozinho, então não existe "esquecer o robô andando".

Roborock (rc_start / rc_move / rc_end) fica como alternativa caso o modelo detectado seja um.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass

log = logging.getLogger(__name__)


class RoboErro(Exception):
    pass


@dataclass
class Medida:
    comando: str
    ms: float
    ok: bool
    detalhe: str = ""


class RoboCliente:
    def __init__(self, cfg_robo: dict):
        self.cfg = cfg_robo
        self.ip = cfg_robo["ip"]
        self.token = cfg_robo.get("token", "")
        self.protocolo = cfg_robo.get("protocolo", "auto")
        self.modelo = None
        self._dev = None
        self.medidas: list[Medida] = []
        self._abortar = threading.Event()
        self._alvo: tuple[int, int] | None = None
        self._thread_direcao: threading.Thread | None = None

    # ------------------------------------------------------------------ conexão
    def conectar(self) -> dict:
        if not self.token or len(self.token) != 32:
            raise RoboErro(
                "Sem token do robô. Rode scripts/pegar_token.py e coloque ROBO_TOKEN no .env."
            )
        from miio import Device

        base = Device(self.ip, self.token, timeout=3)
        t0 = time.perf_counter()
        info = base.info()
        self._registrar("info", t0, True)
        self.modelo = info.model
        if self.protocolo == "auto":
            self.protocolo = "roborock" if self.modelo.startswith(("roborock.", "rockrobo.")) else "dreame"
        if self.protocolo == "roborock":
            from miio import RoborockVacuum

            self._dev = RoborockVacuum(self.ip, self.token, timeout=3)
        else:
            from miio import MiotDevice

            self._dev = MiotDevice(self.ip, self.token, timeout=3, model=self.modelo)
        log.info("Robô %s conectado (%s, fw %s)", self.modelo, self.protocolo, info.firmware_version)
        return {"modelo": self.modelo, "firmware": info.firmware_version, "protocolo": self.protocolo}

    @property
    def conectado(self) -> bool:
        return self._dev is not None

    def _registrar(self, comando: str, t0: float, ok: bool, detalhe: str = "") -> Medida:
        m = Medida(comando, (time.perf_counter() - t0) * 1000, ok, detalhe)
        self.medidas.append(m)
        return m

    def _exigir(self):
        if self._dev is None:
            raise RoboErro("Robô não conectado")

    # ---------------------------------------------------------------- movimento
    def frente(self, cm: int) -> Medida:
        """Anda cm centímetros (negativo = ré). Bloqueia até o passo provavelmente terminar."""
        self._exigir()
        cm = max(-self.cfg["passo_max_cm"], min(self.cfg["passo_max_cm"], int(cm)))
        if cm == 0:
            return Medida("frente 0", 0, True)
        t0 = time.perf_counter()
        if self.protocolo == "roborock":
            self._rc_mover(velocidade=0.2 if cm > 0 else -0.2, rotacao=0, duracao_ms=int(abs(cm) / 20 * 1000))
        else:
            # md1808: remote piid 2 = velocidade. Mantém a velocidade pelo tempo que dá cm
            # (velocidade_cm_s, calibrada com test_move.py --calibrar) e para.
            v = self.cfg["velocidade_remota"] * (1 if cm > 0 else -1)
            self._remoto(giro=0, velocidade=v, segundos=abs(cm) / self.cfg["velocidade_cm_s"])
        return self._registrar(f"frente {cm}", t0, True)

    def girar(self, graus: int) -> Medida:
        """Gira no lugar (positivo = esquerda/anti-horário)."""
        self._exigir()
        lim = self.cfg["giro_max_graus"]
        graus = max(-lim, min(lim, int(graus)))
        if graus == 0:
            return Medida("girar 0", 0, True)
        t0 = time.perf_counter()
        if self.protocolo == "roborock":
            self._rc_mover(velocidade=0, rotacao=graus, duracao_ms=1500)
        else:
            g = self.cfg["giro_remoto"] * (1 if graus > 0 else -1)
            self._remoto(giro=g, velocidade=0, segundos=abs(graus) / self.cfg["giro_graus_s"])
        return self._registrar(f"girar {graus}", t0, True)

    # ------------------------------------------------------- direção contínua
    def dirigir(self, giro: int, velocidade: int) -> None:
        """Começa (ou muda) um movimento contínuo: uma thread reenvia o comando a cada 0,25 s
        até parar() ser chamado. Não bloqueia."""
        self._exigir()
        self._alvo = (int(giro), int(velocidade))
        if self._thread_direcao is None or not self._thread_direcao.is_alive():
            self._abortar.clear()
            self._thread_direcao = threading.Thread(target=self._laco_direcao, daemon=True)
            self._thread_direcao.start()

    def _laco_direcao(self):
        while self._alvo is not None and not self._abortar.is_set():
            try:
                self._miot_move(*self._alvo)
            except Exception as e:
                log.warning("Comando de direção falhou: %s", e)
            time.sleep(0.25)

    def parar(self) -> None:
        self._alvo = None
        self._abortar.set()  # corta o laço do _remoto mesmo rodando em outra thread
        if self._dev is None:
            return
        try:
            if self.protocolo == "roborock":
                self._dev.manual_stop()
            else:
                self._dev.call_action_by(self.cfg["move_siid"], 2)  # stop-remote
        except Exception as e:  # parar nunca pode derrubar o resto
            log.warning("Falha ao parar: %s", e)

    def voltar_base(self) -> None:
        self._exigir()
        if self.protocolo == "roborock":
            self._dev.home()
        else:
            # Spec do md1808: siid 2 = Battery, aiid 1 = Start Charge (volta pra base).
            # Cuidado: siid 3 / aiid 1 é "Start Sweep" (começa a aspirar).
            self._dev.call_action_by(2, 1)

    def apitar(self) -> None:
        self._exigir()
        if self.protocolo == "roborock":
            self._dev.find()
        else:
            self._dev.call_action_by(17, 1)  # identify / locate no spec do 1C/2C

    def bateria(self) -> int | None:
        self._exigir()
        try:
            if self.protocolo == "roborock":
                return self._dev.status().battery
            r = self._dev.get_property_by(2, 1)  # battery-level
            return r[0]["value"] if r and r[0].get("code") == 0 else None
        except Exception as e:
            log.warning("Bateria indisponível: %s", e)
            return None

    # ----------------------------------------------------------------- internos
    def _miot_move(self, giro: int, velocidade: int) -> None:
        params = [
            {"piid": 1, "value": str(int(giro))},
            {"piid": 2, "value": str(int(velocidade))},
        ]
        r = self._dev.call_action_by(self.cfg["move_siid"], self.cfg["move_aiid"], params)
        if isinstance(r, dict) and r.get("code", 0) != 0:
            raise RoboErro(f"Robô recusou o movimento: {r}")

    def _remoto(self, giro: int, velocidade: int, segundos: float) -> None:
        """Controle remoto (spec md1808: siid 21, aiid 1 start-remote, 2 stop-remote).
        Reenvia o comando a cada 0,3 s (o robô para sozinho se o comando não se repetir)
        e sempre manda stop-remote no fim, mesmo com erro."""
        fim = time.monotonic() + segundos
        self._abortar.clear()
        try:
            while time.monotonic() < fim and not self._abortar.is_set():
                self._miot_move(giro, velocidade)
                time.sleep(min(0.3, max(0, fim - time.monotonic())))
        finally:
            self.parar()

    def _rc_mover(self, velocidade: float, rotacao: int, duracao_ms: int) -> None:
        self._dev.manual_start()
        self._dev.manual_control(rotation=rotacao, velocity=velocidade, duration=duracao_ms)
