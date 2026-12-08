"""Raciocínio com o Qwen3.5 (visão + tool calling) via Ollama."""
from __future__ import annotations

import base64
import json
import logging
import re
import time
from typing import Awaitable, Callable

import httpx

log = logging.getLogger(__name__)

SISTEMA = """Você é o cérebro de um robô aspirador Xiaomi com um celular preso em cima, que é sua cabeça:
a câmera do celular é seu olho, o alto-falante é sua boca. Você mora numa casa e recebe ordens faladas em português.

Regras:
- Use as ferramentas para agir. Nunca diga que fez algo que não fez.
- Para ir a um lugar use ir_para. Use listar_locais se não souber os nomes.
- Se o lugar não estiver gravado, NÃO tente chegar lá com mover no chute: diga que ainda não sabe ir
  e que é preciso gravar a rota.
- mover só quando a pessoa pedir um movimento manual (ex.: "anda um pouco", "vira pra esquerda").
- Para olhar algo use capturar_foto com uma pergunta objetiva sobre a imagem.
- Movimentos manuais (mover) são curtos: até 50 cm ou 120 graus por vez.
- Termine sempre com uma resposta curta em português, de uma ou duas frases, que será falada em voz alta.
  Sem markdown, sem listas, sem emoji.
- Se a ordem não fizer sentido ou não for possível, diga isso em uma frase.
"""


class Cerebro:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.cliente = httpx.AsyncClient(base_url=cfg["url"], timeout=120)

    async def _chat(self, mensagens: list, ferramentas: list | None = None, formato=None) -> dict:
        corpo = {
            "model": self.cfg["modelo"],
            "messages": mensagens,
            "stream": False,
            "think": self.cfg.get("pensar", False),
            "keep_alive": self.cfg.get("keep_alive", "30m"),
            "options": {"temperature": 0.3, "num_ctx": 8192},
        }
        if ferramentas:
            corpo["tools"] = ferramentas
        if formato:
            corpo["format"] = formato
        r = await self.cliente.post("/api/chat", json=corpo)
        r.raise_for_status()
        return r.json()["message"]

    async def aquecer(self) -> None:
        """Carrega o modelo na VRAM antes da primeira ordem."""
        t0 = time.perf_counter()
        await self._chat([{"role": "user", "content": "oi"}])
        log.info("LLM aquecido em %.1fs", time.perf_counter() - t0)

    async def perguntar_imagem(self, jpeg: bytes, pergunta: str) -> str:
        msg = await self._chat([
            {"role": "system", "content": "Você descreve imagens da câmera de um robô doméstico. Responda em português, curto e objetivo."},
            {"role": "user", "content": pergunta, "images": [base64.b64encode(jpeg).decode()]},
        ])
        return msg.get("content", "").strip()

    async def checar_obstaculo(self, jpeg: bytes) -> tuple[bool, str]:
        """Pergunta rápida do ciclo X -> X+1: dá pra andar mais um passo pra frente?"""
        esquema = {
            "type": "object",
            "properties": {"obstaculo": {"type": "boolean"}, "o_que": {"type": "string"}},
            "required": ["obstaculo", "o_que"],
        }
        msg = await self._chat([
            {"role": "user", "images": [base64.b64encode(jpeg).decode()], "content":
             "Esta foto é da câmera de um robô aspirador olhando pra frente, a uns 30 cm do chão. "
             "Há algum obstáculo (parede, móvel, degrau, pessoa, animal, fio) a menos de meio metro, "
             "bem na frente, que impeça andar mais 30 cm? Responda em JSON."},
        ], formato=esquema)
        try:
            j = json.loads(msg.get("content", "{}"))
            return bool(j.get("obstaculo")), str(j.get("o_que", ""))
        except json.JSONDecodeError:
            return False, ""

    async def executar(self, ordem: str, ferramentas: list,
                       executar_ferramenta: Callable[[str, dict], Awaitable[str]],
                       ao_progresso: Callable[[str], Awaitable[None]] | None = None,
                       erros_fatais: tuple = ()) -> str:
        """erros_fatais: exceções que encerram a ordem na hora (ex.: robô desconectado),
        em vez de devolver o erro pro modelo tentar outra coisa."""
        mensagens = [{"role": "system", "content": SISTEMA}, {"role": "user", "content": ordem}]
        for _ in range(self.cfg.get("max_rodadas_ferramentas", 12)):
            msg = await self._chat(mensagens, ferramentas)
            chamadas = msg.get("tool_calls") or []
            mensagens.append({k: v for k, v in msg.items() if k in ("role", "content", "tool_calls")})
            if not chamadas:
                return limpar_fala(msg.get("content", ""))
            for c in chamadas:
                nome = c["function"]["name"]
                args = c["function"].get("arguments") or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = {}
                log.info("ferramenta %s %s", nome, args)
                if ao_progresso:
                    await ao_progresso(f"{nome} {json.dumps(args, ensure_ascii=False)}")
                try:
                    resultado = await executar_ferramenta(nome, args)
                except erros_fatais:
                    raise
                except Exception as e:
                    log.exception("Ferramenta %s falhou", nome)
                    resultado = f"ERRO: {e}"
                mensagens.append({"role": "tool", "tool_name": nome, "content": str(resultado)})
        return "Me perdi no meio do caminho e parei."


def limpar_fala(texto: str) -> str:
    texto = re.sub(r"<think>.*?</think>", "", texto, flags=re.S)
    texto = re.sub(r"[*_#`>]", "", texto)
    return texto.strip() or "Pronto."
