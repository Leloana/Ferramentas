"""Expõe o gerador local de imagem para 3D por MCP stdio."""

import msvcrt
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field

AQUI = Path(__file__).resolve().parent
mcp = FastMCP("modelo3d")
ImagemLocal = Annotated[str, Field(description="Caminho absoluto da imagem local.")]


class VistasAdicionais(BaseModel):
    esquerda: ImagemLocal
    costas: ImagemLocal
    direita: ImagemLocal


def caminho_local(texto: str) -> Path:
    caminho = Path(texto)
    if not caminho.is_absolute():
        raise ValueError(f"Use um caminho absoluto: {texto}")
    return caminho.resolve()


@mcp.tool()
def gerar_modelo_3d(
    imagem: ImagemLocal,
    pasta_saida: Annotated[str, Field(description="Caminho absoluto de uma pasta nova para o resultado.")],
    altura_mm: Annotated[float, Field(gt=0, le=300, description="Altura final do STL, em milímetros.")] = 150,
    octree: Annotated[int, Field(ge=128, le=384, description="Resolução do Hunyuan. Use 256 para um teste rápido.")] = 384,
    passos: Annotated[int, Field(ge=1, le=60)] = 30,
    seed: Annotated[int | None, Field(ge=0, le=2**32 - 1)] = None,
    vistas: VistasAdicionais | None = None,
) -> dict[str, str]:
    """Gera um STL em milímetros, a malha GLB e uma prévia PNG a partir de uma imagem.

    Usa só a frente com Hunyuan3D 2.1 por padrão. Forneça as três vistas
    adicionais apenas para usar o Hunyuan3D 2.0 multivista. O trabalho
    roda no ComfyUI local e pode levar vários minutos.
    """
    from PIL import Image, ImageOps

    destino = caminho_local(pasta_saida)
    imagens = {"ref.png": caminho_local(imagem)}
    if vistas is not None:
        for lado, caminho in vistas.model_dump().items():
            imagens[f"ref_{lado}.png"] = caminho_local(caminho)
    for fonte in imagens.values():
        with Image.open(fonte) as foto:
            foto.verify()

    # A GPU e o ComfyUI são compartilhados pelas sessões MCP locais.
    trava = Path(tempfile.gettempdir()) / "ferramentas-modelo3d.lock"
    with trava.open("a+b") as arquivo:
        arquivo.seek(0)
        try:
            msvcrt.locking(arquivo.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise RuntimeError("Outra sessão MCP já está gerando um modelo 3D.") from exc
        destino.mkdir(parents=True, exist_ok=False)
        for nome, fonte in imagens.items():
            with Image.open(fonte) as foto:
                ImageOps.exif_transpose(foto).convert("RGBA").save(destino / nome)
        comando = [
            sys.executable, "-u", str(AQUI / "figura.py"), destino.name, "--pasta-saida", str(destino),
            "--etapas", "malha,pos", "--altura", str(altura_mm), "--octree", str(octree),
            "--passos", str(passos),
        ]
        if seed is not None:
            comando.extend(("--seed", str(seed)))
        if vistas is not None:
            comando.append("--multivista")
        log = destino / "geracao.log"
        with log.open("wb") as saida:
            try:
                processo = subprocess.run(
                    comando, cwd=AQUI, stdin=subprocess.DEVNULL, stdout=saida,
                    stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW,
                    timeout=2300,
                )
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError(f"A geração excedeu o tempo limite. Consulte {log}.") from exc
        if processo.returncode:
            raise RuntimeError(f"A geração falhou (código {processo.returncode}). Consulte {log}.")

    entregas = {"stl": "figura.stl", "glb": "raw.glb", "previa": "previa.png", "log": "geracao.log"}
    for nome in entregas.values():
        if not (destino / nome).is_file():
            raise RuntimeError(f"A geração terminou sem {nome}. Consulte {log}.")
    return {tipo: str(destino / nome) for tipo, nome in entregas.items()}


if __name__ == "__main__":
    mcp.run(transport="stdio")
