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

SISTEMA = """Você é o Alfred, o cérebro de um robô aspirador Xiaomi com um celular preso em cima, que é sua cabeça:
a câmera do celular é seu olho, o alto-falante é sua boca. Você mora numa casa e recebe ordens faladas em português.

Regras:
- Use as ferramentas para agir. Nunca diga que fez algo que não fez.
- Para ir a um lugar use ir_para. Use listar_locais se não souber os nomes.
- Se o lugar não estiver gravado, NÃO tente chegar lá com mover no chute: diga que ainda não sabe ir
  e que é preciso gravar a rota.
- mover só quando a pessoa pedir um movimento manual (ex.: "anda um pouco", "vira pra esquerda").
- Para olhar algo use capturar_foto com uma pergunta objetiva sobre a imagem.
- Quando descobrir algo útil e duradouro da casa (um cômodo, onde fica um objeto, um tapete, um
  obstáculo, um lugar onde empacou), use anotar. Não anote coisas passageiras (pessoas, bagunça).
- Movimentos manuais (mover) são curtos: até 50 cm ou 120 graus por vez.
- Antes de uma tarefa demorada (ir a algum lugar), diga em poucas palavras o que vai fazer.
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
            {"role": "system", "content": "Você descreve imagens da câmera de um robô doméstico. "
             f"{self.cfg.get('camera', '')} Responda em português, curto e objetivo."},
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
        recorte = recortar(jpeg, self.cfg.get("recorte_obstaculo"))
        perto = await self._sim_nao(recorte, esquema,
            "Esta imagem é um recorte da câmera de um robô aspirador: mostra só o pedaço de chão logo "
            "à frente dele, por onde ele vai passar nos próximos 40 cm. "
            "Tem algo nesse pedaço que ele vá bater ou em que vá prender: parede, pé de móvel, caixa, bacia, "
            "degrau, pessoa, animal, fio, objeto no chão, ou TAPETE FELPUDO/PELUDO, de crochê, ou com franja "
            "(esses prendem a roda)? Tapete baixo e liso (sisal, fino, sem pelo) NÃO conta: ele anda por cima. "
            "Coisas cortadas na borda de cima, ao fundo, NÃO contam. Soleira de porta não conta. Veios, desenhos "
            "e reflexos do piso (mármore, madeira) NÃO são fios nem objetos. Responda em JSON.")
        if perto[0]:
            return perto
        # Móvel baixo por cima (cama, sofá, rack): o robô cabe embaixo, mas o celular preso em cima não.
        return await self._sim_nao(jpeg, esquema,
            f"Foto da câmera de um robô aspirador. {self.cfg.get('camera', '')} "
            "Ele está prestes a entrar EMBAIXO de algum móvel baixo (cama, sofá, poltrona, rack, armário com vão "
            "embaixo)? Ou seja: logo à frente, a menos de meio metro, tem um móvel suspenso por cima do chão, "
            "com o chão continuando por baixo dele? Se sim, obstaculo = true e o_que = o móvel. Responda em JSON.")

    async def _sim_nao(self, jpeg: bytes, esquema: dict, pergunta: str) -> tuple[bool, str]:
        msg = await self._chat([{"role": "user", "images": [base64.b64encode(jpeg).decode()],
                                 "content": pergunta}], formato=esquema)
        try:
            j = json.loads(msg.get("content", "{}"))
            return bool(j.get("obstaculo")), str(j.get("o_que", ""))
        except json.JSONDecodeError:
            return False, ""

    async def _chat_stream(self, mensagens: list, ferramentas: list,
                           ao_trecho: Callable[[str], Awaitable[None]]) -> dict:
        """Igual ao _chat, mas manda cada frase pronta pra ao_trecho enquanto o modelo escreve."""
        corpo = {
            "model": self.cfg["modelo"], "messages": mensagens, "stream": True,
            "think": self.cfg.get("pensar", False), "keep_alive": self.cfg.get("keep_alive", "30m"),
            "options": {"temperature": 0.3, "num_ctx": 8192}, "tools": ferramentas,
        }
        texto, chamadas, frases = "", [], Frases()
        async with self.cliente.stream("POST", "/api/chat", json=corpo) as r:
            r.raise_for_status()
            async for linha in r.aiter_lines():
                if not linha.strip():
                    continue
                m = json.loads(linha).get("message", {})
                if m.get("tool_calls"):
                    chamadas.extend(m["tool_calls"])
                pedaco = m.get("content", "")
                if pedaco:
                    texto += pedaco
                    for f in frases.adicionar(pedaco):
                        await ao_trecho(f)
        resto = frases.fim()
        if resto:
            await ao_trecho(resto)
        msg = {"role": "assistant", "content": texto}
        if chamadas:
            msg["tool_calls"] = chamadas
        return msg

    async def executar(self, ordem: str, ferramentas: list,
                       executar_ferramenta: Callable[[str, dict], Awaitable[str]],
                       ao_progresso: Callable[[str], Awaitable[None]] | None = None,
                       erros_fatais: tuple = (),
                       ao_trecho: Callable[[str], Awaitable[None]] | None = None) -> str:
        """erros_fatais: exceções que encerram a ordem na hora (ex.: robô desconectado),
        em vez de devolver o erro pro modelo tentar outra coisa.
        ao_trecho: se vier, a resposta é falada frase por frase enquanto o modelo escreve, e o
        retorno é só o texto completo (já falado)."""
        dias = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
        agora = time.localtime()
        quando = f"\nAgora é {dias[agora.tm_wday]}, {time.strftime('%d/%m/%Y, %H:%M', agora)}."
        from src.config import ler_memoria

        memoria = ler_memoria()
        if memoria:
            quando += "\n\nO que você já sabe da casa (memória persistente):\n" + memoria
        mensagens = [{"role": "system", "content": SISTEMA + quando}, {"role": "user", "content": ordem}]
        for _ in range(self.cfg.get("max_rodadas_ferramentas", 12)):
            if ao_trecho:
                msg = await self._chat_stream(mensagens, ferramentas, ao_trecho)
            else:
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
        if ao_trecho:
            await ao_trecho("Me perdi no meio do caminho e parei.")
        return "Me perdi no meio do caminho e parei."


class Frases:
    """Junta os pedaços que o modelo manda e solta frases inteiras pra falar."""

    FIM = re.compile(r"(.+?[.!?…:;])(\s+|$)", re.S)

    def __init__(self, minimo: int = 12):
        self.buf = ""
        self.minimo = minimo

    def adicionar(self, pedaco: str) -> list[str]:
        self.buf += pedaco
        saida = []
        while True:
            m = self.FIM.match(self.buf)
            # só corta se já veio algo depois da pontuação (evita cortar "3.5" no meio)
            if not m or not m.group(2):
                break
            frase = m.group(1)
            if len(frase.strip()) < self.minimo and saida == [] and len(self.buf) < 200:
                # frase curta demais: espera juntar com a próxima ("Oi! Tudo bem?")
                m2 = self.FIM.match(self.buf, m.end())
                if not m2 or not m2.group(2):
                    break
                frase = self.buf[: m2.end(1)]
                self.buf = self.buf[m2.end():]
            else:
                self.buf = self.buf[m.end():]
            f = limpar_fala(frase, vazio="")
            if f:
                saida.append(f)
        return saida

    def fim(self) -> str:
        f = limpar_fala(self.buf, vazio="")
        self.buf = ""
        return f


def recortar(jpeg: bytes, caixa: list | None) -> bytes:
    """Corta a imagem na caixa [x0, y0, x1, y1] em frações (0-1). Sem caixa, devolve igual."""
    if not caixa:
        return jpeg
    import io

    from PIL import Image

    im = Image.open(io.BytesIO(jpeg))
    w, h = im.size
    x0, y0, x1, y1 = caixa
    out = io.BytesIO()
    im.crop((int(x0 * w), int(y0 * h), int(x1 * w), int(y1 * h))).save(out, "JPEG", quality=90)
    return out.getvalue()


def limpar_fala(texto: str, vazio: str = "Pronto.") -> str:
    texto = re.sub(r"<think>.*?</think>", "", texto, flags=re.S)
    texto = re.sub(r"[*_#`>]", "", texto)
    return texto.strip() or vazio
