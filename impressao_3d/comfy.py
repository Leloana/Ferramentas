"""Cliente mínimo da API do ComfyUI (sobe o servidor headless se estiver fora do ar)."""
import json
import os
import subprocess
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

SERVIDOR = os.environ.get("COMFY_URL", "http://127.0.0.1:8188")

# Instalação do Comfy Desktop. O app espera um clique antes de subir a API,
# então para rodar sozinho a gente chama o main.py direto do venv dele.
_LOCAL = Path(os.environ["LOCALAPPDATA"]) / "Comfy-Desktop"
_RAIZ = _LOCAL / "ComfyUI-Installs" / "ComfyUI"
_COMPARTILHADO = _LOCAL / "ComfyUI-Shared"
_YAML = next((Path(os.environ["APPDATA"]) / "Comfy Desktop" / "instance-model-paths").glob("*.yaml"), None)


def _get(caminho, timeout=30):
    with urllib.request.urlopen(SERVIDOR + caminho, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def no_ar():
    try:
        _get("/system_stats", timeout=3)
        return True
    except Exception:
        return False


def garantir_servidor(espera_max=240):
    if no_ar():
        return
    if not _RAIZ.exists():
        raise RuntimeError(f"ComfyUI não está no ar em {SERVIDOR} e não achei a instalação em {_RAIZ}")
    py = _RAIZ / "ComfyUI" / ".venv" / "Scripts" / "python.exe"
    # --cache-none: não guarda modelos na RAM entre execuções (Qwen + Hunyuan passavam de 20 GB)
    cmd = [str(py), "-s", "ComfyUI/main.py", "--enable-manager", "--cache-none",
           "--input-directory", str(_COMPARTILHADO / "input"),
           "--output-directory", str(_COMPARTILHADO / "output")]
    if _YAML:
        cmd += ["--extra-model-paths-config", str(_YAML)]
    log = open(Path(__file__).parent / "comfy_server.log", "ab")
    print("ComfyUI fora do ar, subindo headless (log em comfy_server.log)...")
    subprocess.Popen(cmd, cwd=_RAIZ, stdout=log, stderr=subprocess.STDOUT,
                     creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS)
    inicio = time.monotonic()
    while time.monotonic() - inicio < espera_max:
        if no_ar():
            print("ComfyUI no ar.")
            return
        time.sleep(3)
    raise TimeoutError("ComfyUI não subiu a tempo; veja impressao_3d/comfy_server.log")


def opcoes(classe, campo):
    """Valores aceitos por um campo combo de um nó (ex.: nomes de modelo)."""
    info = _get(f"/object_info/{classe}")[classe]["input"]
    spec = info.get("required", {}).get(campo) or info.get("optional", {}).get(campo)
    valores = spec[0]
    if isinstance(valores, str) and len(spec) > 1:  # formato novo: ["COMBO", {"options": [...]}]
        valores = spec[1].get("options", [])
    return list(valores)


def enviar_imagem(caminho):
    """Sobe uma imagem para a pasta input do ComfyUI e devolve o nome a usar no LoadImage."""
    caminho = Path(caminho)
    fronteira = uuid.uuid4().hex
    corpo = (
        f"--{fronteira}\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue\r\n"
        f"--{fronteira}\r\nContent-Disposition: form-data; name=\"subfolder\"\r\n\r\nimpressao_3d\r\n"
        f"--{fronteira}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{caminho.name}\"\r\n"
        f"Content-Type: application/octet-stream\r\n\r\n"
    ).encode() + caminho.read_bytes() + f"\r\n--{fronteira}--\r\n".encode()
    req = urllib.request.Request(SERVIDOR + "/upload/image", data=corpo,
                                 headers={"Content-Type": f"multipart/form-data; boundary={fronteira}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        dados = json.loads(r.read())
    return f"{dados['subfolder']}/{dados['name']}" if dados.get("subfolder") else dados["name"]


def rodar(workflow, timeout=1800):
    """Enfileira um workflow (formato API) e espera terminar. Devolve o dict de outputs."""
    req = urllib.request.Request(SERVIDOR + "/prompt", data=json.dumps({"prompt": workflow}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            dados = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"ComfyUI recusou o workflow: {e.read().decode(errors='replace')}") from None
    pid = dados["prompt_id"]
    inicio = time.monotonic()
    while time.monotonic() - inicio < timeout:
        entrada = _get(f"/history/{pid}").get(pid)
        if entrada:
            st = entrada.get("status", {})
            if st.get("status_str") == "error":
                msgs = [m for m in st.get("messages", []) if m[0] == "execution_error"]
                detalhe = msgs[0][1].get("exception_message") if msgs else st
                raise RuntimeError(f"Erro no ComfyUI: {detalhe}")
            if st.get("completed"):
                return entrada["outputs"]
        time.sleep(2)
    raise TimeoutError("ComfyUI não terminou a tempo")


def baixar(item, destino):
    """Baixa um arquivo de saída ({filename, subfolder, type}) para `destino`."""
    q = urllib.parse.urlencode({"filename": item["filename"], "subfolder": item.get("subfolder", ""),
                                "type": item.get("type", "output")})
    with urllib.request.urlopen(f"{SERVIDOR}/view?{q}", timeout=120) as r:
        Path(destino).write_bytes(r.read())
    return Path(destino)


def liberar_vram():
    req = urllib.request.Request(SERVIDOR + "/free", data=json.dumps({"unload_models": True, "free_memory": True}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=30).read()
    except Exception:
        pass
