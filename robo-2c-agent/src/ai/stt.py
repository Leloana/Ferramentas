"""Fala -> texto em pt-BR com faster-whisper (large-v3-turbo, já no cache do HF)."""
from __future__ import annotations

import io
import logging
import time

import numpy as np

log = logging.getLogger(__name__)


def _expor_dlls_cuda():
    """O ctranslate2 precisa de cublas/cudnn; vêm dos pacotes nvidia-*-cu12 do venv."""
    import os
    import sys
    from pathlib import Path

    base = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
    for bin_dir in base.glob("*/bin"):
        os.add_dll_directory(str(bin_dir))
        os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")


_expor_dlls_cuda()


class Transcritor:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self._modelo = None

    def carregar(self):
        if self._modelo is None:
            from faster_whisper import WhisperModel

            t0 = time.perf_counter()
            try:
                self._modelo = WhisperModel(self.cfg["modelo"], device=self.cfg["device"],
                                            compute_type=self.cfg["compute_type"])
            except Exception as e:
                log.warning("Whisper na GPU falhou (%s); usando CPU int8", e)
                self._modelo = WhisperModel(self.cfg["modelo"], device="cpu", compute_type="int8")
            log.info("Whisper carregado em %.1fs", time.perf_counter() - t0)
        return self._modelo

    def transcrever_wav(self, wav: bytes) -> str:
        import wave

        with wave.open(io.BytesIO(wav)) as w:
            sr = w.getframerate()
            pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
        audio = pcm.astype(np.float32) / 32768.0
        if sr != 16000:  # o celular já manda 16 kHz; isto é só por garantia
            idx = np.linspace(0, len(audio) - 1, int(len(audio) * 16000 / sr))
            audio = np.interp(idx, np.arange(len(audio)), audio).astype(np.float32)
        segs, _ = self.carregar().transcribe(
            audio, language=self.cfg["idioma"], beam_size=1, vad_filter=True,
            condition_on_previous_text=False, hotwords=self.cfg.get("hotwords"),
        )
        return " ".join(s.text.strip() for s in segs).strip()
