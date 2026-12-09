"""Baixa o mapa que o robô gera (vSLAM) da nuvem da Xiaomi e salva como imagem.

    venv\\Scripts\\python.exe scripts\\baixar_mapa.py

1. Pede o mapa ao robô pela rede local (ação map-req): ele manda o mapa pra nuvem e devolve o
   nome do arquivo.
2. Faz login na conta Xiaomi (mesmo método do Tokens Extractor: ID + senha, com captcha e
   verificação por e-mail se a Xiaomi pedir). A senha é digitada aqui e não é salva.
3. Baixa o arquivo, decodifica e salva em data/mapa/: mapa_bruto.bin, mapa.json e mapa.png.
"""
from __future__ import annotations

import base64
import hashlib
import json
import struct
import sys
import time
import zlib
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from src import config  # noqa: E402

PASTA = RAIZ / "data" / "mapa"


def pedir_mapa_ao_robo(cfg) -> str:
    from miio import MiotDevice

    d = MiotDevice(cfg["robo"]["ip"], cfg["robo"]["token"], timeout=5, model="dreame.vacuum.md1808")
    # Às vezes a primeira resposta vem sem o nome (o robô ainda está preparando): tenta de novo.
    for _ in range(8):
        r = d.call_action_by(23, 1, [{"piid": 2, "value": '{"req_type":1,"frame_type":"I"}'}])
        for o in r.get("out", []):
            if o.get("piid") == 3:
                return o["value"]
        time.sleep(3)
    raise SystemExit(f"O robô não devolveu o nome do mapa: {r}")


def login():
    sys.argv = [sys.argv[0]]  # o extractor lê argumentos ao ser importado
    sys.path.insert(0, str(Path(__file__).parent / "vendor"))
    import token_extractor as te

    print("Login na conta Xiaomi (use o ID numérico, que funcionou antes).")
    con = te.PasswordXiaomiCloudConnector()
    if not con.login():
        raise SystemExit("Login falhou.")
    return con


def baixar(con, nome_objeto: str, servidores=("us", "sg", "de", "cn", "i2", "ru", "tw", "in")) -> bytes:
    import requests

    for s in servidores:
        url = con.get_api_url(s) + "/v2/home/get_interim_file_url"
        r = con.execute_api_call_encrypted(url, {"data": json.dumps({"obj_name": nome_objeto})})
        link = (r or {}).get("result", {}).get("url") if isinstance(r, dict) else None
        if link:
            print(f"Arquivo achado no servidor {s}")
            return requests.get(link, timeout=60).content
        print(f"  {s}: {r}")
    raise SystemExit("Nenhum servidor devolveu o mapa.")


# ----------------------------------------------------------------- decodificação
def _b64(dados: bytes) -> bytes:
    t = dados.strip().replace(b"_", b"/").replace(b"-", b"+")
    return base64.b64decode(t + b"=" * (-len(t) % 4))


def _aes(dados: bytes, chave: str) -> list[bytes]:
    """Firmwares novos da Dreame criptografam o mapa com a chave que vem depois da vírgula.
    Não sei qual variante este modelo usa, então tenta as conhecidas."""
    from Crypto.Cipher import AES

    saidas = []
    k = chave.encode()
    for chave_aes in (hashlib.sha256(k).digest(), hashlib.sha256(k).hexdigest()[:32].encode(), k.ljust(32, b"\0")[:32]):
        for iv in (b"ABCDEF1234123412", b"\0" * 16, b"ABCDEF0123456789"):
            try:
                saidas.append(AES.new(chave_aes, AES.MODE_CBC, iv=iv).decrypt(dados))
            except Exception:
                pass
    return saidas


def decodificar(bruto: bytes, chave: str | None) -> bytes:
    candidatos = []
    try:
        candidatos.append(_b64(bruto))
    except Exception:
        candidatos.append(bruto)
    if chave:
        candidatos += _aes(candidatos[0], chave)
    for c in candidatos:
        try:
            return zlib.decompress(c)
        except Exception:
            continue
    raise ValueError("não consegui descompactar (talvez outra criptografia)")


def interpretar(dados: bytes) -> dict:
    # Cabeçalho do mapa Dreame (27 bytes): id, tipo, robô (x,y,ângulo), base (x,y,ângulo),
    # tamanho do pixel em mm, largura, altura, origem (x,y). Depois vêm os pixels e um JSON.
    (fid, ftipo, rx, ry, ra, cx, cy, ca, px, w, h, ox, oy) = struct.unpack("<hBhhhhhhhhhhh", dados[:27])
    pixels = dados[27:27 + w * h]
    extra = dados[27 + w * h:]
    try:
        info = json.loads(extra.decode("utf-8", "ignore") or "{}")
    except json.JSONDecodeError:
        info = {"bruto": extra[:200].hex()}
    return {"id": fid, "tipo": chr(ftipo), "robo": [rx, ry, ra], "base": [cx, cy, ca], "pixel_mm": px,
            "largura": w, "altura": h, "origem": [ox, oy], "pixels": pixels, "extra": info}


def desenhar(m: dict, arq: Path):
    from PIL import Image, ImageDraw

    w, h = m["largura"], m["altura"]
    im = Image.new("RGB", (w, h), (30, 30, 30))
    cores = {}
    for i, v in enumerate(m["pixels"]):
        if v == 0:
            continue
        tipo = v & 0x03
        if tipo == 2:
            cor = (240, 240, 240)  # parede
        else:
            sala = v >> 2
            cor = cores.setdefault(sala, ((sala * 70) % 200 + 40, (sala * 130) % 200 + 40, (sala * 50) % 200 + 55))
        im.putpixel((i % w, h - 1 - i // w), cor)
    escala = max(1, 800 // max(w, h))
    im = im.resize((w * escala, h * escala), Image.NEAREST)
    d = ImageDraw.Draw(im)

    def ponto(xy, cor, nome):
        x = (xy[0] - m["origem"][0]) / m["pixel_mm"] * escala
        y = (h - (xy[1] - m["origem"][1]) / m["pixel_mm"]) * escala
        d.ellipse([x - 6, y - 6, x + 6, y + 6], fill=cor)
        d.text((x + 8, y - 6), nome, fill=cor)

    ponto(m["base"], (0, 200, 0), "base")
    ponto(m["robo"], (255, 60, 60), "robô")
    im.save(arq)


def main():
    cfg = config.carregar()
    PASTA.mkdir(parents=True, exist_ok=True)
    resposta = pedir_mapa_ao_robo(cfg)
    nome, _, chave = resposta.partition(",")
    print("Robô mandou o mapa pra nuvem:", nome.split("/")[-1], "(com chave)" if chave else "")
    time.sleep(2)
    con = login()
    bruto = baixar(con, nome)
    (PASTA / "mapa_bruto.bin").write_bytes(bruto)
    (PASTA / "chave.txt").write_text(chave, encoding="utf-8")
    print(f"Baixado: {len(bruto)} bytes -> data/mapa/mapa_bruto.bin")
    try:
        m = interpretar(decodificar(bruto, chave or None))
    except Exception as e:
        print("Baixei, mas não consegui decodificar:", e)
        print("Me avise: com o arquivo bruto eu ajusto o decodificador.")
        return
    desenhar(m, PASTA / "mapa.png")
    m_sem_pixels = {k: v for k, v in m.items() if k != "pixels"}
    (PASTA / "mapa.json").write_text(json.dumps(m_sem_pixels, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Mapa {m['largura']}x{m['altura']} px de {m['pixel_mm']} mm -> data/mapa/mapa.png")


if __name__ == "__main__":
    main()
