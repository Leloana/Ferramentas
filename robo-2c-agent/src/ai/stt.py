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
        self._guardar(wav)
        segs, _ = self.carregar().transcribe(
            audio, language=self.cfg["idioma"], beam_size=5, vad_filter=True,
            condition_on_previous_text=False, hotwords=self.cfg.get("hotwords"),
        )
        bons = []
        for s in segs:
            # Ruído (motor do robô, silêncio) vira texto inventado: "Tchau, tchau", "Obrigado"...
            if s.no_speech_prob > 0.6 or s.avg_logprob < -1.0 or s.compression_ratio > 2.4:
                log.info("descartado (ruído): %r nsp=%.2f lp=%.2f", s.text, s.no_speech_prob, s.avg_logprob)
                continue
            bons.append(s.text.strip())
        texto = " ".join(bons).strip()
        if _alucinacao(texto):
            log.info("descartado (alucinação típica): %r", texto)
            return ""
        return texto

    def _guardar(self, wav: bytes):
        """Guarda as últimas 30 falas em data/logs/falas/ pra conferir o que o celular manda."""
        from src.config import DIR_LOGS

        pasta = DIR_LOGS / "falas"
        pasta.mkdir(exist_ok=True)
        arqs = sorted(pasta.glob("*.wav"))
        for velho in arqs[:-29]:
            velho.unlink(missing_ok=True)
        (pasta / f"{time.strftime('%Y%m%d_%H%M%S')}_{int(time.time() * 1000) % 1000:03d}.wav").write_bytes(wav)


# Frases que o Whisper inventa quando recebe ruído ou silêncio em português
_ALUCINACOES = {
    "tchau", "tchau tchau", "tchau tchau tchau", "obrigado", "obrigada", "e ai", "legendas pela comunidade amara org",
    "inscreva se", "obrigado por assistir", "ate a proxima", "ate logo", "valeu", "musica", "aplausos",
}


def _alucinacao(texto: str) -> bool:
    import re
    import unicodedata

    t = unicodedata.normalize("NFD", texto.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    t = re.sub(r"[^a-z ]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    if not t:
        return True
    if t in _ALUCINACOES:
        return True
    palavras = t.split()
    # mesma palavra repetida muitas vezes ("alfred alfred alfred alfred")
    return len(palavras) >= 4 and len(set(palavras)) == 1
