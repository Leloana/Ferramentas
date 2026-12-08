"""Ferramentas que o modelo pode chamar. Cada uma devolve um texto curto pro modelo ler."""
from __future__ import annotations

import time

from src.config import DIR_CAPTURAS, carregar_landmarks

FERRAMENTAS = [
    {"type": "function", "function": {
        "name": "listar_locais",
        "description": "Lista os locais da casa que o robô sabe ir (gravados antes).",
        "parameters": {"type": "object", "properties": {}},
    }},
    {"type": "function", "function": {
        "name": "ir_para",
        "description": "Leva o robô até um local gravado, saindo da base de carga. Ex.: cozinha_pote.",
        "parameters": {"type": "object", "properties": {
            "local": {"type": "string", "description": "nome do local, como em listar_locais"}},
            "required": ["local"]},
    }},
    {"type": "function", "function": {
        "name": "mover",
        "description": "Movimento manual curto. frente: centímetros (negativo = ré, máx 50). girar: graus (positivo = esquerda, máx 120).",
        "parameters": {"type": "object", "properties": {
            "acao": {"type": "string", "enum": ["frente", "girar"]},
            "valor": {"type": "integer"}},
            "required": ["acao", "valor"]},
    }},
    {"type": "function", "function": {
        "name": "andar",
        "description": "Anda pra frente sem parar, olhando a câmera, até achar um obstáculo ou passar o tempo máximo. Use pra 'segue em frente', 'vai até a parede'.",
        "parameters": {"type": "object", "properties": {
            "segundos": {"type": "integer", "description": "tempo máximo, de 2 a 20 (padrão 8)"}}},
    }},
    {"type": "function", "function": {
        "name": "capturar_foto",
        "description": "Tira uma foto com a câmera do robô, mostra na tela e responde uma pergunta sobre ela. Ex.: 'o pote de ração tem ração?'",
        "parameters": {"type": "object", "properties": {
            "pergunta": {"type": "string"}}, "required": ["pergunta"]},
    }},
    {"type": "function", "function": {
        "name": "voltar_base",
        "description": "Manda o robô voltar sozinho pra base de carga.",
        "parameters": {"type": "object", "properties": {}},
    }},
    {"type": "function", "function": {
        "name": "bateria",
        "description": "Diz a porcentagem de bateria do robô.",
        "parameters": {"type": "object", "properties": {}},
    }},
    {"type": "function", "function": {
        "name": "anotar",
        "description": "Guarda uma nota duradoura na memória da casa (ex.: 'tapete de crochê em frente ao lava-louça'). Fica salva pras próximas ordens.",
        "parameters": {"type": "object", "properties": {
            "comodo": {"type": "string", "description": "sala, cozinha, quarto..."},
            "nota": {"type": "string"}},
            "required": ["comodo", "nota"]},
    }},
    {"type": "function", "function": {
        "name": "falar",
        "description": "Fala uma frase em voz alta agora, no meio da missão (ex.: avisar que está indo).",
        "parameters": {"type": "object", "properties": {
            "texto": {"type": "string"}}, "required": ["texto"]},
    }},
]


class Ferramentas:
    def __init__(self, app):
        self.app = app  # src.main.Robo

    async def executar(self, nome: str, args: dict) -> str:
        f = getattr(self, f"t_{nome}", None)
        if f is None:
            return f"ERRO: ferramenta {nome} não existe"
        if nome not in ("ir_para", "mover", "andar"):
            return await f(**args)
        # Robô andando: interromper a fala não cancela a missão (só "para" cancela)
        self.app.em_movimento = True
        try:
            return await f(**args)
        finally:
            self.app.em_movimento = False

    async def t_listar_locais(self) -> str:
        locais = carregar_landmarks().get("locais", {})
        if not locais:
            return "Nenhum local gravado ainda. Grave com scripts/record_landmark.py."
        return "; ".join(f"{k}: {v.get('descricao', '')}" for k, v in locais.items())

    async def t_ir_para(self, local: str) -> str:
        locais = carregar_landmarks().get("locais", {})
        chave = local.strip().lower().replace(" ", "_")
        if chave not in locais:
            parecidos = [k for k in locais if chave in k or k in chave]
            if len(parecidos) != 1:
                return f"Local '{local}' não existe. Conhecidos: {', '.join(locais) or 'nenhum'}"
            chave = parecidos[0]
        self.app.exigir_robo()
        r = await self.app.nav.seguir(locais[chave]["passos"], self.app.hub.log)
        return f"{chave}: {r}"

    async def t_mover(self, acao: str, valor: int) -> str:
        self.app.exigir_robo()
        r = await self.app.nav.passo(acao, int(valor))
        return r

    async def t_andar(self, segundos: int = 8) -> str:
        self.app.exigir_robo()
        return await self.app.nav.andar(segundos_max=max(2, min(20, int(segundos))))

    async def t_capturar_foto(self, pergunta: str) -> str:
        jpeg = await self.app.hub.tirar_foto()
        arq = DIR_CAPTURAS / f"{time.strftime('%Y%m%d_%H%M%S')}.jpg"
        arq.write_bytes(jpeg)
        await self.app.hub.mostrar(jpeg)
        resposta = await self.app.cerebro.perguntar_imagem(jpeg, pergunta)
        return f"Foto salva em {arq.name}. O que vi: {resposta}"

    async def t_voltar_base(self) -> str:
        self.app.exigir_robo()
        self.app.robo.voltar_base()
        return "voltando pra base"

    async def t_bateria(self) -> str:
        self.app.exigir_robo()
        b = self.app.robo.bateria()
        return f"{b}%" if b is not None else "não consegui ler a bateria"

    async def t_anotar(self, comodo: str, nota: str) -> str:
        from src.config import anotar_memoria

        anotar_memoria(comodo, nota)
        return "anotado"

    async def t_falar(self, texto: str) -> str:
        await self.app.falar(texto)
        return "falei"
