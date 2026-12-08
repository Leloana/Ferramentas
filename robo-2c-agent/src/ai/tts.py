"""Texto -> fala com Piper (CPU, pt-BR). Devolve WAV pronto pra mandar ao celular."""
from __future__ import annotations

import io
import logging
import wave

log = logging.getLogger(__name__)


class Sintetizador:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self._voz = None

    def carregar(self):
        if self._voz is None:
            try:
                from piper_tts import PiperVoice
            except ImportError:
                from piper import PiperVoice
            self._voz = PiperVoice.load(self.cfg["modelo"])
        return self._voz

    def wav(self, texto: str) -> bytes:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            self.carregar().synthesize_wav(texto, w)
        return buf.getvalue()
