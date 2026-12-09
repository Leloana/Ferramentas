"""Prepara a mesa e fatia a Neptune 4 Pro pela CLI do OrcaSlicer."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
import trimesh
from scipy.ndimage import gaussian_filter1d

ORCA = Path(r"C:\Program Files\OrcaSlicer\orca-slicer.exe")
MAQUINA = "Elegoo Neptune 4 Pro (0.4 nozzle) - Cópia"
PROCESSO = "0.12mm Fine @Elegoo N4Pro 0.4 nozzle - Cópia"
BASE_MAQUINA = "Elegoo Neptune 4 Pro 0.4 nozzle"
BASE_PROCESSO = "0.12mm Fine @Elegoo N4Pro 0.4 nozzle"
BASE_FILAMENTO = "Elegoo PETG @EN4 Series"
URL_PERFIS = "https://raw.githubusercontent.com/OrcaSlicer/OrcaSlicer/v2.4.0/resources/profiles/"
ARQUIVO_CAMADAS = "Metadata/layer_heights_profile.txt"


def ler_json(caminho):
    return json.loads(caminho.read_text(encoding="utf-8-sig"))


def salvar_json(caminho, dados):
    caminho.write_text(json.dumps(dados, indent=2), encoding="utf-8")
    return caminho


def json_oficial(relativo, cache):
    arquivo = cache / relativo
    if arquivo.is_file():
        return ler_json(arquivo)
    local = ORCA.parent / "resources" / "profiles" / relativo
    if local.is_file():
        return ler_json(local)
    # Distribuições recentes incluem só o cache binário dos perfis.
    with urllib.request.urlopen(URL_PERFIS + urllib.parse.quote(relativo), timeout=30) as r:
        dados = json.load(r)
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    salvar_json(arquivo, dados)
    return dados


def resolver_perfil(nome, indice, cache):
    dados = json_oficial("Elegoo/" + indice[nome], cache)
    pai = dados.pop("inherits", "")
    return (resolver_perfil(pai, indice, cache) if pai else {}) | dados


def perfis_orca(raiz, temporaria, filamento):
    cache = Path(__file__).parent / "projetos" / ".perfis_orca_v2.4.0"
    usuario = raiz / "user" / "default"
    maquina = ler_json(usuario / "machine" / f"{MAQUINA}.json")
    processo = ler_json(usuario / "process" / f"{PROCESSO}.json")
    manifesto = json_oficial("Elegoo.json", cache)
    indice = {item["name"]: item["sub_path"]
              for grupo in ("machine_list", "process_list", "filament_list")
              for item in manifesto[grupo]}

    pai_maquina = maquina.pop("inherits", BASE_MAQUINA)
    if pai_maquina == "Elegoo Neptune 4 Pro (0.4 nozzle)":
        pai_maquina = BASE_MAQUINA
    maquina = resolver_perfil(pai_maquina, indice, cache) | maquina
    processo = resolver_perfil(processo.pop("inherits", BASE_PROCESSO), indice, cache) | processo
    processo.update(wall_generator="arachne", enable_support="1", support_type="tree(auto)",
                    support_style="tree_slim",
                    support_threshold_angle="45", curr_bed_type="Textured PEI Plate",
                    compatible_printers=[MAQUINA], compatible_printers_condition="")

    if filamento:
        material = ler_json(filamento)
        pai = material.pop("inherits", "")
        if pai:
            material = resolver_perfil(pai, indice, cache) | material
    else:
        material = resolver_perfil(BASE_FILAMENTO, indice, cache)
        material.update(name="PETG N4Pro (calibrado)", nozzle_temperature=["240"],
                        nozzle_temperature_initial_layer=["240"])
        for tipo in ("cool_plate", "eng_plate", "hot_plate", "textured_plate",
                     "supertack_plate", "textured_cool_plate"):
            material[f"{tipo}_temp"] = ["75"]
            material[f"{tipo}_temp_initial_layer"] = ["75"]
        inicio = maquina["machine_start_gcode"]
        if "SET_GCODE_OFFSET" not in inicio:
            inicio, n = re.subn(r"^(G28[^\n]*)(\n)", r"\1\2SET_GCODE_OFFSET Z=-1.11 MOVE=0\2",
                                inicio, count=1, flags=re.MULTILINE)
            if not n:
                raise ValueError("Não achei G28 no G-code inicial para aplicar o offset PETG.")
            maquina["machine_start_gcode"] = inicio
    material.update(compatible_printers=[MAQUINA], compatible_printers_condition="",
                    filament_settings_id=[material["name"]])
    maquina.update(printer_settings_id=MAQUINA, name=MAQUINA)
    processo.update(print_settings_id=PROCESSO, name=PROCESSO)
    arquivos = []
    for tipo, dados in (("machine", maquina), ("process", processo), ("filament", material)):
        dados.update(type=tipo, **{"from": "system"})
        arquivos.append(salvar_json(temporaria / f"{tipo}.json", dados))
    return arquivos, float(processo["initial_layer_print_height"])


def rodar_orca(raiz, argumentos, destino_log):
    with destino_log.open("ab") as saida:
        resultado = subprocess.run([str(ORCA), *argumentos], cwd=raiz, stdout=saida,
                                   stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW,
                                   timeout=900)
    if resultado.returncode:
        codigo = int.from_bytes(resultado.returncode.to_bytes(4, "little"), "little", signed=True)
        raise RuntimeError(f"OrcaSlicer falhou ({codigo}). Veja {destino_log}.")


def curva_camadas(stl, primeira_camada):
    """Usa camadas mais finas em superfícies inclinadas, por faixa de altura."""
    malha = trimesh.load_mesh(stl)
    altura = float(malha.extents[2])
    if altura <= primeira_camada:
        return ""
    limites = np.linspace(0, altura, max(2, int(np.ceil(altura)) + 1))
    z = malha.triangles_center[:, 2] - malha.bounds[0, 2]
    area = malha.area_faces
    peso = np.abs(malha.face_normals[:, 2]) * area
    total = gaussian_filter1d(np.histogram(z, limites, weights=area)[0], 1)
    inclinacao = gaussian_filter1d(np.histogram(z, limites, weights=peso)[0], 1)
    proporcao = np.divide(inclinacao, total, out=np.full_like(total, 0.5), where=total > 0)
    grossuras = np.clip(0.16 - 0.11 * proporcao, 0.08, 0.16)
    miolos = (limites[:-1] + limites[1:]) / 2
    curva = [(0, primeira_camada), (primeira_camada, primeira_camada)]
    curva.extend((z, h) for z, h in zip(miolos, grossuras) if z > primeira_camada)
    curva.append((altura, grossuras[-1]))
    return ";".join(f"{v:.6f}" for par in curva for v in par)


def nomes_na_mesa(projeto):
    modelo = ET.fromstring(projeto.read("Metadata/model_settings.config"))
    nomes = {obj.attrib["id"]: Path(nome.attrib["value"]).stem
             for obj in modelo.findall("object")
             if (nome := obj.find("metadata[@key='name']")) is not None}
    geometria = ET.fromstring(projeto.read("3D/3dmodel.model"))
    itens = geometria.findall("{*}build/{*}item")
    ids = dict.fromkeys(item.attrib["objectid"] for item in itens if item.get("printable") != "0")
    return [nomes.get(id_obj) for id_obj in ids]


def inserir_camadas(origem, destino, parte, primeira_camada):
    with ZipFile(origem) as entrada, ZipFile(destino, "w", ZIP_DEFLATED) as saida:
        nomes = nomes_na_mesa(entrada)
        if parte.stem not in nomes:
            raise RuntimeError(f"Peça {parte.name} ausente no 3MF do Orca.")
        indice = nomes.index(parte.stem) + 1
        for item in entrada.infolist():
            if item.filename != ARQUIVO_CAMADAS:
                saida.writestr(item, entrada.read(item))
        curva = curva_camadas(parte, primeira_camada)
        if curva:
            saida.writestr(ARQUIVO_CAMADAS, f"object_id={indice}|{curva}\n")


def fatiar(pasta, partes, peca_adaptativa, filamento, log):
    if not ORCA.is_file():
        raise RuntimeError(f"OrcaSlicer não encontrado em {ORCA}.")
    raiz = Path(os.environ["APPDATA"]) / "OrcaSlicer"
    destino_log = pasta / "orca.log"
    destino_log.write_bytes(b"")
    log(f"[4/4] preparando {len(partes)} peça(s) para a Neptune 4 Pro...")
    with tempfile.TemporaryDirectory(prefix=".orca-", dir=pasta) as tmp:
        tmp = Path(tmp)
        (maquina, processo, material), primeira = perfis_orca(raiz, tmp, filamento)
        opcoes = ["--load-settings", f"{maquina};{processo}", "--load-filaments", str(material)]
        opcoes += ["--outputdir", str(tmp), "--orient", "0"]
        rodar_orca(raiz, [*opcoes, "--arrange", "1", "--export-3mf", "mesa.3mf",
                         *map(str, partes)], destino_log)
        mesa = tmp / "mesa.3mf"
        if peca_adaptativa is not None:
            adaptar = tmp / "adaptativa.3mf"
            inserir_camadas(mesa, adaptar, peca_adaptativa, primeira)
            mesa = adaptar
        rodar_orca(raiz, [*opcoes, "--arrange", "0", "--slice", "0", "--mtcpp", "5000000",
                         "--export-3mf", "impressao.3mf", str(mesa)], destino_log)
        projeto = tmp / "impressao.3mf"
        with ZipFile(projeto) as zipado:
            if set(nomes_na_mesa(zipado)) != {parte.stem for parte in partes}:
                raise RuntimeError(f"O 3MF saiu com peças ausentes da mesa. Veja {destino_log}.")
            placas = [n for n in zipado.namelist() if re.fullmatch(r"Metadata/plate_\d+\.gcode", n)]
            if not placas:
                raise RuntimeError(f"O 3MF saiu sem G-code. Veja {destino_log}.")
            if peca_adaptativa is not None and ARQUIVO_CAMADAS not in zipado.namelist():
                raise RuntimeError("O Orca descartou o perfil de camadas adaptativas.")
            for placa in placas:
                with zipado.open(placa) as fonte, (tmp / Path(placa).name).open("wb") as saida:
                    shutil.copyfileobj(fonte, saida)
        gerados = sorted(tmp.glob("plate_*.gcode"))
        for arquivo in gerados:
            arquivo.replace(pasta / arquivo.name)
            log(f"      {pasta / arquivo.name}")
        projeto.replace(pasta / projeto.name)
        nomes_gerados = {arquivo.name for arquivo in gerados}
        for antigo in pasta.glob("plate_*.gcode"):
            if re.fullmatch(r"plate_\d+\.gcode", antigo.name) and antigo.name not in nomes_gerados:
                antigo.unlink()
        log(f"      {pasta / projeto.name}")
