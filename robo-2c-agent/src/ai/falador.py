"""Fila de fala: sintetiza frase por frase e manda pro celular assim que cada uma fica pronta.

calar() descarta tudo o que ainda não foi tocado (interrupção): cada frase leva o número da
"geração" em que entrou, e frases de gerações antigas são jogadas fora mesmo se já estavam
sendo sintetizadas.
"""
from __future__ import annotations

import asyncio
import logging

log = logging.getLogger(__name__)


class Falador:
    def __init__(self, tts, hub):
        self.tts = tts
        self.hub = hub
        self.fila: asyncio.Queue = asyncio.Queue()
        self.geracao = 0
        self._tarefa: asyncio.Task | None = None

    def iniciar(self):
        if self._tarefa is None:
            self._tarefa = asyncio.create_task(self._trabalhar())

    async def dizer(self, texto: str):
        texto = texto.strip()
        if texto:
            log.info("fala: %s", texto)
            await self.fila.put((self.geracao, texto))

    async def calar(self):
        self.geracao += 1
        while not self.fila.empty():
            self.fila.get_nowait()
        await self.hub.calar()

    async def _trabalhar(self):
        while True:
            g, texto = await self.fila.get()
            if g != self.geracao:
                continue
            try:
                wav = await asyncio.to_thread(self.tts.wav, texto)
            except Exception:
                log.exception("TTS falhou")
                continue
            if g == self.geracao:
                await self.hub.falar_wav(wav)
