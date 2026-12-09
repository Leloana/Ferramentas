# Próximos passos (revisão de 2026-12-09)

## Mapa e localização
- [ ] **Montar o mapa no app Xiaomi Home**: ~5 limpezas pelo app, **sempre com o celular fora do robô**
      (na limpeza ele entra embaixo de cama/sofá). O mapa antigo foi resetado; o app estava vazio.
- [ ] Print do mapa (com cômodos divididos e nomeados no app) + rodar `scripts\baixar_mapa.py` de novo.
- [ ] Decifrar o arquivo do mapa: baixa (login com captcha + código por e-mail funciona), mas é base64 +
      AES e o md1808 não está na tabela de chaves do dreame-vacuum. Já testado sem sucesso: chave do
      sufixo `,xxxx` (crua, SHA-256, MD5), token, did, as 13 IVs conhecidas da Dreame, CBC/ECB. Plano B é
      o print. Plano C: capturar o tráfego do app.
- [ ] Rotular as fotos em `http://<ip>:8040/rotulos` (cômodo + para onde olhava) e cruzar com o mapa.
- [ ] Nova volta 360° começando na sala (já ajustada: anda 15 s, prefere lugares não fotografados,
      tapete liso pode).

## Robustez
1. [ ] **Calibrar o movimento** (`scripts\test_move.py --calibrar` + fita métrica): hoje cm/s e °/s são
       chutes; "girar 45" ≈ 40° na prática (9 passos por volta).
2. [ ] **Checagem de obstáculo mais rápida** no modo local: ~2,5 s por foto com o qwen = ~20 cm andados
       às cegas. Ideias: imagem menor, um só prompt curto, ou detector leve só pra "tem algo perto".
3. [ ] **Testar a detecção de "preso"** com o robô travado de verdade (limiar de diferença 6.0 foi chute).
4. [ ] Investigar: quadro preto da câmera (aconteceu uma vez) e o robô ter saído da base sozinho no
       primeiro dia.

## STT (maior incômodo hoje)
- [x] Modo terminal usa Whisper **large-v3** completo (`stt.modelo_terminal`); local segue no turbo.
- [ ] Teste de verdade: falar ~10 frases conhecidas pro celular no robô e comparar com
      `scripts\comparar_stt.py` (as falas gravadas até agora eram quase todas ruído do motor).
- [ ] Se continuar ruim, o problema é o áudio, não o modelo: celular longe da boca e motor do robô.
      Ideias: não transcrever com o robô andando, filtro passa-alta no celular, limiar do VAD maior,
      ou microfone no fone/relógio da pessoa em vez do celular do robô.
- [ ] Alucinação em ruído ("A CIDADE NO BRASIL"): o large-v3 inventa mais; apertar o filtro de
      no_speech_prob/avg_logprob se aparecer muito.

## Código
5. [ ] **Testes do orquestrador** (`src/main.py`): palavra de ativação, "para", fila do modo terminal,
       troca de ordem no meio da resposta. Hoje só 7 testes de partes isoladas.
6. [ ] **Separar o `main.py`** (voz/ativação, ordens, comandos diretos, modo terminal) e levar a rota
       `/falas` pro `server.py` junto com as outras; trocar `on_event("startup")` por lifespan.

## Modo agente no terminal (Claude Code, agy, codex)
- O agente usa a **própria visão**: com `--modo terminal` o qwen nem é carregado e a checagem automática
  fica desligada. `andar`/`frente`/`girar` já tiram uma foto no fim e imprimem `foto: <caminho>` pro
  agente abrir. Guia: [AGENTE.md](AGENTE.md).
- [ ] Testar uma sessão real pilotando neste modo (só testado sem celular).
- [ ] Ideia: como o agente olha só entre movimentos, manter os passos curtos (1–3 s); avaliar uma checagem
      local barata e sem LLM (diferença de quadros / borda do chão) pra frear sozinho no meio do passo.
