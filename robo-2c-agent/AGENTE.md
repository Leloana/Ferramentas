# Pilotando o Alfred de um agente no terminal (Claude Code, agy, codex...)

O servidor tem dois modos:

| Modo | Quem decide | Comando | GPU |
|---|---|---|---|
| `local` (padrão) | `qwen3.5:9b` no Ollama ouve "Alfred ...", decide e fala | `.\venv\Scripts\python.exe run.py` | ~10 GB (Whisper + qwen) |
| `terminal` | um agente de fora, por estes comandos | `.\venv\Scripts\python.exe run.py --modo terminal` | ~2 GB (só Whisper) |

No modo terminal o qwen não é carregado e a checagem de obstáculo automática fica **desligada**
(quem olha as fotos é você, agente). Para mantê-la ligada mesmo assim: `--modo terminal --checar sim`.

## Comandos (rodar dentro de `robo-2c-agent/`)

```
.\venv\Scripts\python.exe scripts\pilotar.py estado          # servidor, celular, robô, modo
.\venv\Scripts\python.exe scripts\pilotar.py foto             # salva e imprime o caminho do JPG: abra pra ver
.\venv\Scripts\python.exe scripts\pilotar.py falar "texto"    # o celular fala (Piper pt-BR)
.\venv\Scripts\python.exe scripts\pilotar.py ouvir-fila 20    # o que falaram pro robô (espera até 20 s)
.\venv\Scripts\python.exe scripts\pilotar.py andar 3          # anda reto contínuo até 3 s (para se ficar preso)
.\venv\Scripts\python.exe scripts\pilotar.py frente 30        # ~30 cm (calibração aproximada)
.\venv\Scripts\python.exe scripts\pilotar.py girar 90         # positivo = um lado, negativo = outro (~40° por "girar 45")
.\venv\Scripts\python.exe scripts\pilotar.py parar            # freio
.\venv\Scripts\python.exe scripts\pilotar.py base             # volta pra base sozinho
.\venv\Scripts\python.exe scripts\pilotar.py bateria
```

Falas: no modo terminal toda fala transcrita vai pra fila (não precisa dizer "Alfred"), exceto
"para"/"chega", que param o robô na hora. O microfone começa desligado (`voz.ouvir: false`);
`pilotar.py ouvir 1` liga.

## Como pilotar com segurança

1. Leia `data/memoria_casa.md` antes: cômodos, tapetes, perigos.
2. Ciclo: `foto` → olhe → `girar`/`andar` curto (1–3 s) → olhe a foto que o próprio comando já tirou
   (`foto: <caminho>`). Nunca ande sem ter olhado. A visão é sua: nenhum modelo local checa obstáculo.
3. A câmera é a ultra-angular do celular, montada atrás do centro; o corpo do robô ocupa ~40% de
   baixo da imagem. O que está logo à frente do para-choque aparece pouco: ande pouco perto de coisas.
4. **Não entre embaixo de móveis** (cama, sofá, poltrona, rack): o robô cabe, o celular bate e cai.
5. Tapete felpudo, de crochê ou com franja prende a roda: contorne. Tapete liso/sisal pode.
6. Batente da porta sala→cozinha: entre centralizado, a borda do robô bate e a câmera não vê.
7. Avise pela voz quando assumir o controle e o que vai fazer; a pessoa pode dizer "para".
8. Aprendeu algo da casa? Acrescente em `data/memoria_casa.md` sob o cômodo (`- AAAA-MM-DD: nota`).
