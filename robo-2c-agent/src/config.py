"""Carrega config/settings.yaml + .env. Caminhos relativos são resolvidos a partir da raiz do projeto."""
from __future__ import annotations

import json
import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent.parent
ARQ_SETTINGS = RAIZ / "config" / "settings.yaml"
ARQ_LANDMARKS = RAIZ / "config" / "landmarks.json"
DIR_REFERENCIAS = RAIZ / "data" / "reference_frames"
DIR_CAPTURAS = RAIZ / "data" / "capturas"
DIR_LOGS = RAIZ / "data" / "logs"


def carregar() -> dict:
    load_dotenv(RAIZ / ".env")
    cfg = yaml.safe_load(ARQ_SETTINGS.read_text(encoding="utf-8"))
    cfg["robo"]["ip"] = os.getenv("ROBO_IP") or cfg["robo"]["ip"]
    cfg["robo"]["token"] = (os.getenv("ROBO_TOKEN") or "").strip()
    cfg["tts"]["modelo"] = str(RAIZ / cfg["tts"]["modelo"])
    for d in (DIR_REFERENCIAS, DIR_CAPTURAS, DIR_LOGS):
        d.mkdir(parents=True, exist_ok=True)
    return cfg


def carregar_landmarks() -> dict:
    if not ARQ_LANDMARKS.exists():
        return {"locais": {}}
    return json.loads(ARQ_LANDMARKS.read_text(encoding="utf-8"))


def salvar_landmarks(dados: dict) -> None:
    ARQ_LANDMARKS.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
