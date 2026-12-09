# robo-2c-agent

Xiaomi Vacuum-Mop 2C como corpo, Galaxy S23 Ultra (no tripé impresso) como cabeça, e o PC da RTX 4070
como cérebro. Tudo na rede local, sem nuvem da Xiaomi e sem Cloudflare.

Missão alvo: *"vai na cozinha e tira foto do pote de ração pra ver se tem ração"*.

## Como funciona

```
celular (página web)            PC (run.py, porta 8040)                 robô 2C
  mic + VAD  ── WAV 16k ──▶  Whisper large-v3-turbo (GPU)
                             │ texto
  tela VERDE ◀── estado ──── Qwen3.5 9B no Ollama (visão + ferramentas)
  câmera     ◀── "foto" ──── │  ir_para / mover / capturar_foto / ...  ── miIO LAN ──▶ passo curto
             ── JPEG ──────▶ │                                          ◀── ok ──────
  alto-falante ◀── WAV ───── Piper pt-BR (CPU)
  tela AZUL (ouvindo de novo) | VERMELHA (não entendi / erro / parei)
```

- **Navegação X → X+1:** cada local é uma rota gravada a partir da base (passos de frente/giro).
  Antes de cada passo pra frente, tira foto e pergunta ao modelo se tem obstáculo. Para se você disser
  "para", se o celular sumir por mais de 3 s ou se o modelo vir obstáculo.
- **Modelos reaproveitados:** Whisper large-v3-turbo já estava no cache do HF (karaokê), a voz Piper
  `pt_BR-faber-medium` veio do `despertador`. Só o `qwen3.5:9b` foi baixado (Ollama, 6,6 GB; o
  `local_agent` usa o mesmo). VRAM em uso: ~7,7 GB do LLM + ~1,6 GB do Whisper.

## Estado em 2026-12-08

| Etapa | Situação |
| --- | --- |
| Achar o robô na rede | ✅ **192.168.15.26** (did 467054845), mesma rede do PC (192.168.15.x). A Archer C6 (192.168.15.4) está em modo ponte, sem NAT. |
| Token do robô | ✅ pego com o Tokens Extractor (o `pegar_token.py` com micloud dá \"access denied\" na Xiaomi atual) |
| Movimento (Etapa 1) | ⏳ código pronto, não testado no robô (depende do token) |
| Celular (Etapa 2) | ✅ servidor e página prontos; testado com celular simulado. Falta abrir no S23 |
| Rotas (Etapa 3) | ⏳ `record_landmark.py` pronto; precisa do robô |
| Voz + visão + missões (Etapa 4) | ✅ testado de ponta a ponta sem robô: fala → "Sim, o pote de ração tem ração" em **6,3 s** |

## Passo a passo quando voltar

Tudo no PowerShell, dentro de `robo-2c-agent`.

**1. Token do robô** (uma vez):

```powershell
.\venv\Scripts\python.exe scripts\pegar_token.py
```

A Xiaomi atual recusa o login do `micloud` ("access denied" mesmo com a senha certa). Use o
[Xiaomi Cloud Tokens Extractor](https://github.com/PiotrMachowski/Xiaomi-cloud-tokens-extractor)
(tem `.exe` pra Windows) e cole o token no `.env` à mão.

**2. Testar o robô** (fora da base, chão livre):

```powershell
.\venv\Scripts\python.exe scripts\test_move.py            # modelo, bateria e latência, sem mexer
.\venv\Scripts\python.exe scripts\test_move.py --apitar   # ele fala "estou aqui"
.\venv\Scripts\python.exe scripts\test_move.py --mexer    # gira 30° pros dois lados, anda 10 e volta
.\venv\Scripts\python.exe scripts\test_move.py --calibrar # descobre a unidade da distância (trena)
```

O robô é o **dreame.vacuum.md1808** (firmware 4.3.3, latência de 22 ms na LAN). Pelo spec dele, o
controle remoto é `siid 21`: `aiid 1` start-remote (piid 1 = giro, piid 2 = **velocidade**),
`aiid 2` stop-remote. O código reenvia o comando a cada 0,3 s pelo tempo do passo e sempre manda
stop-remote no fim. Voltar pra base é `siid 2 / aiid 1` (Start Charge). **Cuidado:** `siid 3 / aiid 1`
é Start Sweep (começa a aspirar). Rode `--calibrar` e ponha `velocidade_cm_s`/`giro_graus_s` no settings.

**3. Subir o servidor e abrir no celular:**

```powershell
.\venv\Scripts\python.exe run.py
```

Mostra `Abra no celular: http://192.168.15.6:8040`. Câmera e microfone só funcionam em origem segura, então
escolha um:

- **Flag do Chrome (plano original):** no S23, `chrome://flags/#unsafely-treat-insecure-origin-as-secure`,
  coloque `http://192.168.15.6:8040`, ative e reinicie o Chrome.
- **HTTPS:** `run.py --https` gera um certificado pro IP. No celular, aceite o aviso uma vez.

Toque em **Iniciar**. A câmera usada é a traseira (`?camera=frontal` troca). Fale normalmente: o VAD do
celular corta a frase e manda. Tem também um campo pra digitar comandos.

**4. Gravar a rota da cozinha** (robô na base, servidor rodando e celular conectado, pra salvar a foto):

```powershell
.\venv\Scripts\python.exe scripts\record_landmark.py cozinha_pote "pote de ração na cozinha"
```

`w`/`s` andam, `a`/`d` giram, `f` tira a foto de referência, `ok` salva em `config/landmarks.json`.

**5. Missão:** fale *"vai na cozinha e tira foto do pote de ração pra ver se tem ração"*.

## Dois modos: IA local ou agente no terminal

- **Local** (padrão): `.env\Scripts\python.exe run.py` — o qwen no Ollama ouve "Alfred ...", decide e fala.
- **Terminal**: `.env\Scripts\python.exe run.py --modo terminal` — Claude Code, agy ou codex pilotam
  por `scripts\pilotar.py` (foto, andar, girar, falar, ouvir-fila). Não carrega o qwen (GPU livre) e
  desliga a checagem automática de obstáculo (o agente olha as fotos). Guia pro agente: [AGENTE.md](AGENTE.md).

Pendências e ideias: [PROXIMOS_PASSOS.md](PROXIMOS_PASSOS.md).

## Outros comandos

```powershell
.\venv\Scripts\python.exe scripts\descobrir.py                 # acha aparelhos Xiaomi na rede
.\venv\Scripts\python.exe scripts\celular_falso.py --falar "qual é a sua bateria" --imagem foto.jpg
.\venv\Scripts\python.exe -m pytest -q                         # testes sem hardware
```

`http://localhost:8040/status` mostra se o robô e o celular estão conectados e as últimas latências.
Logs em `data/logs/` (`robo.log` e `passos.jsonl`), fotos tiradas em `data/capturas/`.

## Instalação do zero

```powershell
uv venv venv --python 3.11
uv pip install --python venv\Scripts\python.exe -r pyproject.toml
uv pip install --python venv\Scripts\python.exe --no-deps python-miio
ollama pull qwen3.5:9b
```

O `python-miio` vai com `--no-deps` porque a dependência `netifaces` não tem wheel pra Windows e pede
Visual Studio pra compilar; ela só é usada na descoberta e no updater, que o projeto não usa. Os pacotes
`nvidia-cublas-cu12`/`nvidia-cudnn-cu12` são as DLLs CUDA do Whisper (`src/ai/stt.py` aponta pra elas).
A voz Piper fica em `models/` (fora do git): copie `pt_BR-faber-medium.onnx` e o `.onnx.json` de
`despertador/server/bench_tts/modelos/`.

## Portas

8040 (8000 é do karaokê, 8020 figurinhas, 8030 partitura). O firewall do Windows já libera o
`Python311\python.exe` na rede pública.
