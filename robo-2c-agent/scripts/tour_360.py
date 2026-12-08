"""Volta pela casa tirando fotos 360°, pra depois rotular (cômodo e direção) e cruzar com o mapa.

    venv\\Scripts\\python.exe scripts\\tour_360.py --pontos 8

Precisa do servidor rodando (run.py) com o celular conectado. Em cada ponto:
  1. gira em passos e tira uma foto por passo (na 1ª parada, descobre quantos passos dão 360°
     comparando as fotos com a primeira);
  2. checa em cada foto se o chão à frente está livre (sem tapete, móvel baixo, parede);
  3. vira pra direção livre que não seja voltar pra trás e anda até achar obstáculo ou dar o tempo.
Fotos em data/tour/<sessão>/pNN/aKK.jpg e tudo descrito em data/tour/<sessão>/tour.json.
Diga "para" (ou Ctrl+C aqui) pra interromper.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config  # noqa: E402
from src.ai.vlm_agent import Cerebro  # noqa: E402
from src.robot.navigator import diferenca  # noqa: E402

URL = "http://127.0.0.1:8040"


class Tour:
    def __init__(self, a):
        self.a = a
        self.cfg = config.carregar()
        self.cerebro = Cerebro(self.cfg["llm"])
        self.http = httpx.AsyncClient(base_url=URL, timeout=60)
        self.pasta = config.RAIZ / "data" / "tour" / time.strftime("%Y%m%d_%H%M%S")
        self.pasta.mkdir(parents=True, exist_ok=True)
        self.dados = {"inicio": time.strftime("%Y-%m-%d %H:%M:%S"), "passo_giro_comando": a.giro,
                      "passos_por_volta": None, "pontos": []}

    async def foto(self) -> bytes:
        r = await self.http.get("/foto")
        r.raise_for_status()
        return r.content

    async def mover(self, acao: str, valor: int) -> str:
        r = await self.http.post("/mover", json={"acao": acao, "valor": valor})
        if r.status_code != 200:
            raise RuntimeError(r.text)
        return r.json()["resultado"]

    async def falar(self, texto: str):
        print("  fala:", texto)
        await self.http.post("/falar", json={"texto": texto})

    def salvar(self):
        (self.pasta / "tour.json").write_text(json.dumps(self.dados, ensure_ascii=False, indent=2), encoding="utf-8")

    async def girar_e_fotografar(self, idx: int) -> list[dict]:
        pasta = self.pasta / f"p{idx:02d}"
        pasta.mkdir(exist_ok=True)
        fotos, primeira = [], await self.foto()
        n = self.dados["passos_por_volta"]
        maximo = n if n else self.a.max_passos_calibrar
        imgs = [primeira]
        for k in range(maximo):
            img = imgs[-1]
            arq = pasta / f"a{k:02d}.jpg"
            arq.write_bytes(img)
            fotos.append({"arquivo": str(arq.relative_to(self.pasta)).replace("\\", "/"), "passo": k,
                          "hora": time.strftime("%H:%M:%S")})
            await self.mover("girar", self.a.giro)
            await asyncio.sleep(0.6)
            imgs.append(await self.foto())
            if not n and k >= 3:
                # voltou pra onde começou? a foto fica parecida com a primeira
                d = diferenca(primeira, imgs[-1])
                fotos[-1]["dif_primeira_depois"] = round(d, 1)
        if not n:
            difs = [(f.get("dif_primeira_depois", 999), i + 1) for i, f in enumerate(fotos)]
            melhor = min(difs)
            n = melhor[1]
            self.dados["passos_por_volta"] = n
            self.dados["calibracao_difs"] = difs
            graus = 360 / n
            print(f"  calibração: {n} passos de 'girar {self.a.giro}' dão uma volta (~{graus:.0f}° de verdade por passo)")
            await self.falar(f"Calibrei o giro: {n} passos dão uma volta completa.")
            # ele girou 'maximo' passos; volta pra orientação de início do ponto
            sobra = maximo - n
            for _ in range(sobra % n):
                await self.mover("girar", -self.a.giro)
            fotos = fotos[:n]
        for f in fotos:
            f["angulo_estimado"] = round(f["passo"] * 360 / n)
        return fotos

    async def escolher_direcao(self, fotos: list[dict], veio_de: int | None) -> int | None:
        n = len(fotos)
        livres = []
        for f in fotos:
            img = (self.pasta / f["arquivo"]).read_bytes()
            obst, oque = await self.cerebro.checar_obstaculo(img)
            f["livre"] = not obst
            f["obstaculo"] = oque if obst else ""
            if not obst:
                livres.append(f["passo"])
        print("  livres:", livres)
        if not livres:
            return None
        # Prefere o que ainda não viu: quanto mais diferente das fotos dos pontos anteriores, melhor.
        antigas = [self.pasta / f["arquivo"] for q in self.dados["pontos"][:-1] for f in q.get("fotos", [])]
        if antigas:
            import random
            amostra = random.sample(antigas, min(len(antigas), 40))
            novidade = {}
            for p in livres:
                img = (self.pasta / fotos[p]["arquivo"]).read_bytes()
                novidade[p] = min(diferenca(img, a.read_bytes()) for a in amostra)
                fotos[p]["novidade"] = round(novidade[p], 1)
            print("  novidade:", {k: round(v) for k, v in novidade.items()})
        if veio_de is not None:  # evita voltar por onde veio
            costas = (veio_de + n // 2) % n
            nao_volta = [p for p in livres if min((p - costas) % n, (costas - p) % n) > 1]
            if nao_volta:
                livres = nao_volta
        if antigas:
            livres.sort(key=lambda p: -novidade[p])
        elif veio_de is not None:
            livres.sort(key=lambda p: min((p - veio_de) % n, (veio_de - p) % n))
        return livres[0]

    async def rodar(self):
        await self.falar("Vou começar a volta pela casa. Em cada parada eu giro e tiro fotos em volta.")
        veio_de = None
        for i in range(self.a.pontos):
            print(f"ponto {i}")
            ponto = {"id": i, "hora": time.strftime("%H:%M:%S")}
            self.dados["pontos"].append(ponto)
            ponto["fotos"] = await self.girar_e_fotografar(i)
            self.salvar()
            escolha = await self.escolher_direcao(ponto["fotos"], veio_de)
            ponto["direcao_escolhida"] = escolha
            self.salvar()
            if escolha is None:
                await self.falar("Estou cercado, não acho caminho livre. Parei.")
                break
            n = len(ponto["fotos"])
            # ele está de novo virado pro passo 0; gira até a direção escolhida pelo lado mais curto
            giros = escolha if escolha <= n // 2 else escolha - n
            for _ in range(abs(giros)):
                await self.mover("girar", self.a.giro if giros > 0 else -self.a.giro)
            ponto["andou"] = await self.mover("andar", self.a.andar)
            print("  ", ponto["andou"])
            self.salvar()
            veio_de = 0  # depois de virar, "pra frente" é o passo 0 do próximo ponto
            if "preso" in ponto["andou"]:
                await self.falar("Fiquei preso. Pode me ajudar?")
                break
        await self.falar(f"Terminei a volta. Tirei fotos em {len(self.dados['pontos'])} pontos.")
        self.dados["fim"] = time.strftime("%Y-%m-%d %H:%M:%S")
        self.salvar()
        print("fotos em", self.pasta)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pontos", type=int, default=8)
    ap.add_argument("--giro", type=int, default=45, help="valor de 'girar' por passo")
    ap.add_argument("--andar", type=int, default=15, help="segundos máximos andando entre pontos")
    ap.add_argument("--max-passos-calibrar", type=int, default=12)
    a = ap.parse_args()
    t = Tour(a)
    try:
        asyncio.run(t.rodar())
    except KeyboardInterrupt:
        httpx.post(f"{URL}/mover", json={"acao": "parar"})
        t.salvar()


if __name__ == "__main__":
    main()
