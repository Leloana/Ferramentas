"""Compara modelos de STT nas últimas falas gravadas (data/logs/falas/*.wav).

    venv\\Scripts\\python.exe scripts\\comparar_stt.py [modelo ...]

Sem argumentos compara o turbo atual com o large-v3 completo. Mostra o texto de cada modelo
lado a lado e o tempo médio por fala, com as mesmas opções do robô (beam, VAD, hotwords).
"""
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from src import config  # noqa: E402
from src.ai import stt as stt_mod  # noqa: E402  (expõe as DLLs CUDA)

PADRAO = ["mobiuslabsgmbh/faster-whisper-large-v3-turbo", "Systran/faster-whisper-large-v3"]


def main():
    modelos = sys.argv[1:] or PADRAO
    falas = sorted((RAIZ / "data" / "logs" / "falas").glob("*.wav"))
    if not falas:
        sys.exit("Nenhuma fala gravada em data/logs/falas/.")
    cfg = config.carregar()["stt"]
    resultados = {}
    for m in modelos:
        t = stt_mod.Transcritor({**cfg, "modelo": m})
        t._guardar = lambda wav: None  # não regrava as falas de teste
        print(f"carregando {m}...", flush=True)
        t.carregar()
        t.transcrever_wav(falas[0].read_bytes())  # aquece
        textos, inicio = [], time.perf_counter()
        for f in falas:
            textos.append(t.transcrever_wav(f.read_bytes()))
        resultados[m] = (textos, (time.perf_counter() - inicio) / len(falas))
        del t
    nomes = [m.split("/")[-1].replace("faster-whisper-", "") for m in modelos]
    for i, f in enumerate(falas):
        print(f"\n{f.name}")
        for m, n in zip(modelos, nomes):
            print(f"  {n:>16}: {resultados[m][0][i] or '(nada)'}")
    print()
    for m, n in zip(modelos, nomes):
        print(f"{n}: {resultados[m][1] * 1000:.0f} ms por fala")


if __name__ == "__main__":
    main()
