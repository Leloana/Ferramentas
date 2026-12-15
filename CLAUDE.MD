# Diretrizes de Desenvolvimento e Resumo do Projeto (CLAUDE.md)

Este documento serve como guia rápido para desenvolvedores e agentes de IA sobre a arquitetura do repositório, comandos frequentes, regras de código e fluxo de trabalho.

---

## 🛠️ Resumo do Repositório (Ferramentas)

Este repositório (`Ferramentas`) agrupa scripts, automações e ecossistemas independentes voltados à produtividade, automação local e uso de Inteligência Artificial.

### 🟢 Projetos Ativos

#### 1. 🌐 Agent-Remote (`/agent-remote`)
* **Descrição:** Central web minimalista para controle remoto do agente (Ollama) e visualização de aplicações locais em tela dividida (duas abas: Chat + Live Preview), com terminal seguro embutido (whitelist rígida) e túnel criptografado Cloudflare Tunnel (`cloudflared`).
* **Stack:** FastAPI, Uvicorn, WebSockets, Vanilla JS/CSS, Cloudflare Tunnel.
* **Documentação:** [`agent-remote/README.md`](agent-remote/README.md), [`agent-remote/ARQUITETURA.md`](agent-remote/ARQUITETURA.md), [`agent-remote/GUIA_CLOUDFLARE.md`](agent-remote/GUIA_CLOUDFLARE.md).

#### 2. 🗣️🎬 Plataforma de TTS e Vídeos (`/tts_platform_pt`)
* **Descrição:** Plataforma de síntese de voz em português com **ElevenLabs** (padrão dos vídeos, voz grave "David"; chave em `tts_platform_pt/.env`) e **XTTS-v2** local (Coqui, clonagem zero-shot) com normalização via Ollama, geração de imagens com consistência de personagem no ComfyUI (**Qwen-Image-2.1 INT8**) e pipeline orquestrador completo ([`scripts/executar_projeto.py`](tts_platform_pt/scripts/executar_projeto.py)) para produção em lote de vídeos verticais (9:16) para TikTok, Reels e Shorts.
* **Stack:** FastAPI, Vanilla JS, PyTorch (CUDA), Coqui XTTS-v2, ComfyUI API, FFmpeg.
* **Guia de Execução:** [`tts_platform_pt/FLUXO_RECOMENDADO.md`](tts_platform_pt/FLUXO_RECOMENDADO.md).

#### 3. 🎤 Karaoke AI Premium (`/karaoke`)
* **Descrição:** Ecossistema de karaokê de alta performance rodando localmente com separação de faixas (Demucs), transcrição e alinhamento fonético em tempo real (Whisper GPU/CPU + MMS_FA), e suporte multi-dispositivo (TV como tela principal e celulares como microfones via WebSockets).
* **Stack:** FastAPI (Python), Vanilla JS (ES Modules, Web Audio API, AudioWorklets), WebSockets, PyTorch (CUDA).
* **Documentação:** Copiada em `.claude/karaoke/` (dividida entre `onboarding/` para guias e arquitetura, e `resolucoes/` para resoluções de problemas, históricos e notas).

#### 4. ▶️ YouTube Music Playlist Organizer (`/youtube_music_playlist_organizer`)
* **Descrição:** Classificador inteligente de playlists do YouTube Music por vibe, gênero ou clima usando IA local (Ollama). Possui interface CLI retrô-cyberpunk com equalizadores ASCII, cache de faixas e gerenciamento inteligente da cota da API oficial do YouTube.
* **Stack:** Python (Rich, Questionary), YouTube Data API v3, Ollama.

#### 5. 📄 DOCX to PDF Converter (`/docx_to_pdf_converter`)
* **Descrição:** Conversor em lote ou individual de documentos Microsoft Word (`.docx`) para PDF utilizando a API nativa do Word no Windows.
* **Stack:** Python (`pywin32`).

#### 6. 🤖 Local Agent (`/local_agent`)
* **Descrição:** Implementação de agente ReAct minimalista local com tool calling (Ollama, `qwen3.5:9b`), guardrails rígidos e orçamento controlado de VRAM para GPUs de 12GB (RTX 4070).
* **Stack:** Python, Ollama (OpenAI-compatible client), pytest.

#### 7. 🎨 Image Gen (`/image_gen`)
* **Descrição:** Workflows ComfyUI (ex: Krea2 turbo t2i) e documentação de geração de imagens.


#### 8. 🎨 Apresentação PDF (`/apresentacao_pdf`)
* **Descrição:** Gera apresentações em PDF com cara de Canva (7 layouts: capa, cards, comparação, frase, blocos, número, decisões) a partir de um `.toml`. Tema por cores, fontes do Google Fonts, artes opcionais.
* **Stack:** Python 3.11+ (stdlib, `tomllib`), Chrome/Chromium/Edge headless.
* **Documentação:** [`apresentacao_pdf/README.md`](apresentacao_pdf/README.md).

#### 9. 🖼️ Figurinhas (`/figurinhas`)
* **Descrição:** App web que baixa um vídeo por link (TikTok, X, YouTube...) e gera figurinha de WhatsApp (.webp 512x512, animada ≤ 500 KB ou parada), com escolha de trecho, área do enquadramento e texto. Rodar: `cd figurinhas; .\venv\Scripts\python.exe run.py` (porta 8020).
* **Stack:** FastAPI, yt-dlp (+curl-cffi), FFmpeg (libwebp), Vanilla JS.

#### 10. 🎹 Partitura (`/partitura`)
* **Descrição:** Música com vocal → partitura de piano (PDF/MusicXML/MIDI): melodia cantada (Demucs + torchcrepe) na mão direita, acordes detectados na esquerda, cifra, armadura por trecho; `--pop2piano`/`--hibrido` usam IA (Pop2Piano) no acompanhamento; níveis fácil/médio/difícil; interface web com busca no YouTube (`cd partitura; .\venv\Scripts\python.exe run.py`, porta 8030). Linha de comando: `cd partitura; .\venv\Scripts\python.exe gerar.py entrada\musica.wav --titulo "..."`.
* **Stack:** PyTorch (CUDA), Demucs, torchcrepe, librosa, transformers (Pop2Piano), music21, Verovio, Chrome headless.
* **Documentação:** [`partitura/README.md`](partitura/README.md).

#### 11. 🧠 Modelos Locais (`/modelos_locais`)
* **Descrição:** Catálogo do melhor modelo aberto por área (texto/código, imagem, vídeo, música, TTS, STT) para RTX 4070 12GB + 32GB RAM, escolhido por benchmark, com script de download e lançador do LLM (llama.cpp).
* **Stack:** PowerShell, llama.cpp, ComfyUI, `hf` CLI.
* **Documentação:** [`modelos_locais/README.md`](modelos_locais/README.md).

#### 12. 🤖🧹 Robô 2C Agent (`/robo-2c-agent`)
* **Descrição:** Xiaomi Vacuum-Mop 2C (192.168.15.26, miIO na LAN) + Galaxy S23 como cabeça (página web: câmera, mic com VAD, fala, tela azul/verde/vermelha) + IA local (Whisper large-v3-turbo, `qwen3.5:9b` no Ollama com visão e ferramentas, Piper pt-BR). Missões por voz com rotas gravadas e checagem de obstáculo a cada passo. Rodar: `cd robo-2c-agent; .\venv\Scripts\python.exe run.py` (porta 8040).
* **Stack:** FastAPI, WebSockets, python-miio, faster-whisper, Ollama, Piper, Vanilla JS.
* **Documentação:** [`robo-2c-agent/README.md`](robo-2c-agent/README.md).

#### 13. 🖨️ Impressão 3D (`/impressao_3d`)
* **Descrição:** Action figures e objetos para imprimir, tudo local: descrição → referência (Qwen-Image-2.1) → geometria (Hunyuan3D 2.1 nativo do ComfyUI + BiRefNet) → pós em Python (escala em mm, sólido fechado via voxels, reforço de pontas < 1,2 mm, base, cortes com pinos e folga) → OrcaSlicer (Neptune 4 Pro). Rodar: `cd impressao_3d; .\venv\Scripts\python.exe figura.py <nome> "<descrição>" --cortes 0.62,0.43 --base 4`.
* **Stack:** ComfyUI API, trimesh, manifold3d, scipy, embree, OrcaSlicer.
* **Documentação:** [`impressao_3d/README.md`](impressao_3d/README.md).

#### 14. ⚡ Energia do PC (`/energia_pc`)
* **Descrição:** `MedidorEnergia.exe` ("Medidor de Energia do PC", C# compilado pelo `instalar.ps1`) roda em segundo plano (Agendador de Tarefas, ao entrar no Windows) e registra o consumo do PC: processador pelo medidor RAPL do Windows, placa de vídeo pelo `nvidia-smi`, resto estimado; relatório em kWh e R$ (tarifa Copel em `config.json`). Rodar: `cd energia_pc; .\relatorio.ps1`.
* **Stack:** C# (.NET Framework, csc do Windows), PowerShell, contadores de desempenho do Windows, nvidia-smi.
* **Documentação:** [`energia_pc/README.md`](energia_pc/README.md).
---

### 🔴 Projetos Descontinuados / Arquivados (Mantidos para Referência)

* **Ecossistema Híbrido (`/ecosistema`):** *Descontinuado*. Dependia de alterar/remover permissões de sistema no Android que acabavam quebrando tokens NFC e serviços essenciais do celular.
* **Agentic CLI (`/wincli`):** *Descontinuado*. Substituído pelo uso do **Antigravity CLI (`agy`)**.
* **Video Gen (`/video_gen`):** *Retomado em 2026-10-13 com Wan 2.2 14B imagem→vídeo* (LTX-2.3/Sulphur-2 segue descontinuado como `--modelo ltx`). 464x832 leva ~3 min; 720p (`--max-lado 1280`, hi-res fix: movimento em 832 + refino em 720p, porque o nativo treme) leva ~6,4 min; sai a 32fps via interpolação RIFE; `--audio` põe som com MMAudio. Ver [`video_gen/README.md`](video_gen/README.md).

---

## 🚀 Comandos Frequentes por Projeto

### Agent-Remote (agent-remote)
* **Ambiente:** `cd agent-remote; .\venv\Scripts\Activate.ps1` (Windows) ou `source venv/bin/activate` (Linux)
* **Executar Servidor + Cloudflare Tunnel:**
  ```bash
  python run.py
  ```

### Plataforma de TTS e Vídeos (tts_platform_pt)
* **Ambiente:** `cd tts_platform_pt; .\venv\Scripts\Activate.ps1` (Windows) ou `source venv/bin/activate` (Linux)
* **Executar Servidor XTTS-v2:**
  ```bash
  uvicorn server.main:app --port 8011
  ```
* **Executar Produção de Vídeo em Lote:**
  ```bash
  python scripts/executar_projeto.py Projetos/Video_11/musashi_duelo_ganryujima
  ```

### Karaoke AI Premium
* **Ambiente:** `cd karaoke; .\venv\Scripts\Activate.ps1`
* **Executar Servidor (público via Cloudflare Tunnel em https://karaoke.myall.net.br):** alias `karaoke` do perfil do PowerShell (confere o serviço `cloudflared`, libera a porta 8000 e abre o site). Equivalente manual:
  ```powershell
  $env:KARAOKE_PUBLIC_URL = "https://karaoke.myall.net.br"; .\venv\Scripts\Activate.ps1; uvicorn server.main:app --host 127.0.0.1 --port 8000
  ```
* **Executar Servidor (modo antigo, HTTPS só na rede local):** `karaoke -lan`, ou
  ```powershell
  uvicorn server.main:app --host 192.168.15.6 --port 8000 --ssl-keyfile "server/key.pem" --ssl-certfile "server/cert.pem"
  ```
* **Executar Testes Unitários:**
  ```powershell
  .\venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"
  ```

### YouTube Music Playlist Organizer
* **Ambiente:** `cd youtube_music_playlist_organizer; .\venv\Scripts\activate`
* **Configuração Inicial OAuth:**
  ```powershell
  python setup_oauth.py
  ```
* **Executar Interface CLI:**
  ```powershell
  python main.py
  ```

### Apresentação PDF (apresentacao_pdf)
* **Novo modelo:** `python3 apresentacao_pdf/gerar.py novo <pasta>`
* **Gerar PDF:** `python3 apresentacao_pdf/gerar.py <pasta>/slides.toml [--abrir] [--html]`

### DOCX to PDF Converter
* **Ambiente:** Instalar `pip install -r requirements.txt` (com MS Word instalado no Windows).
* **Converter arquivo:**
  ```powershell
  python converter.py "caminho/do/documento.docx"
  ```
* **Converter pasta inteira:**
  ```powershell
  python converter.py "caminho/da/pasta"
  ```

### Plataforma de TTS em Português
* **Ambiente:** `cd tts_platform_pt; .\venv\Scripts\Activate.ps1`
* **Executar Servidor:**
  ```powershell
  uvicorn server.main:app --reload --port 8010
  ```

---

## 📜 Regras de Código e Diretrizes de Desenvolvimento

1. **Regra de Localização de Arquivos (Strict):**
   * Toda nova ferramenta ou script deve seguir a estrutura `raiz/pasta_da_ferramenta/ferramenta`.
   * **NÃO** crie arquivos soltos na raiz do repositório (com exceção de `README.md`, `.gitignore`, `CLAUDE.md`, `.ai_instructions.md`).
2. **Ambientes Virtuais (venv):**
   * Cada pasta de projeto Python deve gerenciar suas dependências dentro de seu próprio `venv` ou `.venv`.
3. **Fluxo Git Obrigatório (Continuous Sync):**
   * **Commit Automatizado e Descritivo:** Qualquer alteração no código deve ser commitada imediatamente com uma mensagem clara e descritiva.
   * **Push Imediato:** O comando `git push` deve ser chamado logo após o commit para garantir que o repositório remoto esteja sincronizado.
   * **Branch Principal:** Todas as edições são feitas diretamente na branch ativa (usualmente `main`).
4. **Tratamento Especial do Karaoke:**
   * Sempre que for alterar o projeto de Karaoke, consulte primeiro o guia mestre: [karaoke/.claude/karaoke/onboarding/PROJECT_GUIDE.md](karaoke/.claude/karaoke/onboarding/PROJECT_GUIDE.md) (cópia oficial em [karaoke/docs/guides/PROJECT_GUIDE.md](karaoke/docs/guides/PROJECT_GUIDE.md)). Ele contém os contratos de dados e fluxos de áudio. A base de conhecimento completa do karaokê está indexada em [karaoke/.claude/karaoke/README.md](karaoke/.claude/karaoke/README.md).
