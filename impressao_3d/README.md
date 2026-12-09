# Impressão 3D de action figures e objetos

Descrição em texto (ou uma imagem) → referência 2D → malha 3D → STL cortado com pinos → OrcaSlicer
(Neptune 4 Pro). A referência usa o ImageGen via Codex CLI por padrão. A geometria roda no
ComfyUI local da RTX 4070, sem custom nodes.

| Etapa | Ferramenta | Entrada → Saída | Tempo (4070) |
| --- | --- | --- | --- |
| 1. Referência | Codex CLI ou Qwen-Image-2.1 | descrição → `ref.png` | variável |
| 2. Geometria | Hunyuan3D 2.1 ou 2.0 multivista + BiRefNet | referência(s) → `raw.glb` | ~2,5 min em 2.1 (octree 384) |
| 3. Pós | Python (trimesh, manifold3d, scipy) | `raw.glb` → `figura.stl`, `partes/*.stl`, `previa*.png` | ~1 min |
| 4. Fatiar | OrcaSlicer CLI | `partes/*.stl` → `impressao.3mf` e `plate_N.gcode` | variável |

Por que esses modelos: TripoSG e Hi3DGen não estavam instalados e precisariam de custom nodes com
dependências compiladas. O ComfyUI 0.37 já traz o Hunyuan3D 2.1 nativo, que gera só a geometria e cabe
em 12 GB. O Qwen-Image-2.1 já estava instalado (`tts_platform_pt`). O TRELLIS.2 também é nativo, e é
a alternativa se um dia faltar detalhe (template `3d_pixal3d_trellis2_image_to_model` no ComfyUI).

Pesos usados (em `%LOCALAPPDATA%\Comfy-Desktop\ComfyUI-Shared\models`):
`checkpoints/hunyuan_3d_v2.1.safetensors` (7,4 GB), `background_removal/birefnet.safetensors` (0,4 GB),
mais os do Qwen-Image-2.1 que já existiam.

## Uso

```powershell
cd impressao_3d
.\venv\Scripts\python.exe figura.py samurai "chibi samurai with spiky hair, armor, katana at the waist" --cortes 0.62,0.43 --base 4
```

Se o ComfyUI estiver fechado, o script sobe ele sozinho em modo headless (log em `comfy_server.log`).
Tudo vai para `projetos/<nome>/`. A etapa `fatiar` salva o projeto e o G-code localmente.

Opções principais:

| Opção | Padrão | O quê |
| --- | --- | --- |
| `--imagem foto.png` | | usa sua imagem em vez de gerar a referência |
| `--motor-imagem` | `codex` | requer Codex CLI autenticado com ImageGen. Use `qwen` para rodar offline |
| `--multivista` | desligado | a geração padrão usa uma frente com Hunyuan3D 2.1. Esta opção usa quatro vistas com Hunyuan3D 2.0 |
| `--pasta-saida` | `projetos/<nome>` | permite guardar a saída em outro projeto |
| `--objeto` | | item que não é personagem (vaso, chaveiro): muda o prompt de estilo |
| `--variacoes 4` | 1 | gera várias referências (`ref_2.png`...); renomeie a melhor para `ref.png` |
| `--etapas` | `ref,malha,pos,fatiar` | refaz só parte do fluxo. `blender` abre a figura para retoque |
| `--seed N` | aleatória | semente do Hunyuan3D (outra semente = outra malha da mesma imagem) |
| `--octree` | 384 | 256 para teste rápido. Use até 384 com 32 GB de RAM |
| `--altura` | 150 | altura da figura em mm (a base soma por cima) |
| `--espessura-min` | 1,2 | mm; pontas mais finas que isso são engrossadas |
| `--passo` | 0,2 | voxel da reconstrução em mm; 0,15 dá mais detalhe e usa mais RAM |
| `--cortes` | | onde cortar: fração da altura (0.62) ou mm (95). Ex.: `0.62,0.43` |
| `--folga` | 0,22 | folga radial do furo do pino em mm (0,20–0,25 no PLA) |
| `--base` | 0 | altura em mm de uma base redonda embaixo dos pés |
| `--filamento perfil.json` | PETG calibrado | usa um preset de filamento do Orca |
| `--peca-adaptativa N` | 1 para personagens | seleciona a parte para camadas variáveis. Com `--objeto`, ficam fixas por padrão |

Fluxo típico:

```powershell
# 1) gerar umas referências e escolher
.\venv\Scripts\python.exe figura.py guerreira "elf warrior girl with long braid and bow" --etapas ref --variacoes 4
# (renomeie a melhor para ref.png)
# 2) gerar a 3D e olhar previa.png; se não gostar, rode de novo com outra --seed
.\venv\Scripts\python.exe figura.py guerreira --etapas malha,pos
# 3) acertar os cortes e gerar o projeto e o G-code com o Orca
.\venv\Scripts\python.exe figura.py guerreira --etapas pos,fatiar --cortes 0.8,0.45 --base 4
```

### Quatro vistas

Passe `--multivista` nas etapas `ref,malha`. Com `--imagem`, o Codex usa a imagem indicada
como frente. Para usar vistas próprias, salve `ref.png`, `ref_esquerda.png`, `ref_costas.png`
e `ref_direita.png` na pasta do projeto e rode `--etapas malha,pos --multivista`.
Use vistas ortográficas na mesma pose e escala.

O modo requer [hunyuan3d-dit-v2-mv_fp16.safetensors](https://huggingface.co/Comfy-Org/hunyuan3D_2.0_repackaged/resolve/main/split_files/hunyuan3d-dit-v2-mv_fp16.safetensors),
o checkpoint do template `3d_hunyuan3d_multiview_to_model`. Salve o arquivo em
`%LOCALAPPDATA%\Comfy-Desktop\ComfyUI-Shared\models\checkpoints` se ele estiver ausente.

## Usar de outra sessão pelo MCP

O servidor local `modelo3d` expõe a ferramenta `gerar_modelo_3d` por MCP stdio. Informe a
imagem e uma pasta de saída nova, ambas com caminho absoluto na máquina que roda o servidor.
O caminho pode apontar para outro projeto. A ferramenta grava e devolve os caminhos de
`figura.stl`, `raw.glb`, `previa.png` e `geracao.log`.

Por padrão, usa uma imagem com Hunyuan3D 2.1 e produz um STL de 150 mm. A chamada aceita
`altura_mm`, `octree`, `passos` e `seed`. Para usar quatro vistas, passe `vistas` com
`esquerda`, `costas` e `direita`. As reconstruções MCP rodam uma de cada vez na GPU local.

Para registrar em outra instalação do Codex, instale as dependências e rode os comandos
abaixo a partir de `impressao_3d`. Use caminhos absolutos no cadastro para que o servidor abra
mesmo quando a sessão começar em outro repositório.

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt
codex mcp add modelo3d -- (Resolve-Path .\venv\Scripts\python.exe).Path (Resolve-Path .\mcp_servidor.py).Path
```

Na seção `[mcp_servers.modelo3d]` do arquivo de configuração do usuário, configure
`tool_timeout_sec = 2400` para dar tempo à reconstrução e ao pós-processamento. Inicie uma
nova sessão para carregar o cadastro.

## O que o pós-processamento faz

1. **Põe em pé e escala** (glTF é Y para cima, impressora é Z) até a altura pedida.
2. **Reconstrói o sólido** numa grade de voxels: a malha crua do Hunyuan vem com furos, arestas
   não-manifold, bolhas internas e milhares de lascas soltas. Dentro/fora é decidido por paridade de
   raios nos 3 eixos com voto da maioria, então furos pequenos não estragam o preenchimento. Sai uma
   malha fechada e suavizada (Taubin). A simplificação só é usada se a maior aresta ficar dentro
   de oito voxels (1,6 mm com o passo padrão).
3. **Reforça partes finas**: o que é mais fino que `--espessura-min` *e se projeta para fora* do corpo
   (pontas de cabelo, dedos, espada) é engrossado. Quinas de partes grossas ficam como estão.
4. **Base** opcional.
5. **Cortes**: em cada altura de corte, cada ilha da seção ganha um pino macho embaixo (no ponto mais
   longe da borda, Ø até 6 mm, ponta chanfrada) e um furo com folga em cima. Ilha fina demais fica sem
   pino (colar). Mãos/antebraços cortados viram partes próprias. Lascas pequenas que cruzam o corte
   voltam para a peça que tocam.
6. **Prévias**: `previa.png` (frente e lado) e `previa_partes.png`.

### Onde cortar

Corte onde a seção é uma ilha só e grossa: pescoço (personagem chibi ~0,62; proporção normal ~0,85)
e cintura acima das mãos. Se o corte passar pelos braços, mãos e antebraços saem como partes soltas
com pino (funciona, mas são peças pequenas). Olhe `previa_partes.png` e ajuste.

### Projeto OrcaSlicer e G-code

O fatiador carrega as cópias dos perfis `Elegoo Neptune 4 Pro (0.4 nozzle) - Cópia` e
`0.12mm Fine @Elegoo N4Pro 0.4 nozzle - Cópia` de `%APPDATA%\OrcaSlicer\user\default`.
Quando os perfis oficiais vêm em `.opc`, a primeira execução baixa os JSONs oficiais do Orca
2.4.0 e os guarda em `projetos/.perfis_orca_v2.4.0/`. A mesa usa objetos separados, arranjo
automático, paredes Arachne e suportes Tree Slim a 45°.

Nos personagens, a curva de camada variável de 0,08 a 0,16 mm usa a inclinação da superfície da
primeira peça, que corresponde à parte mais alta da figura após os cortes. Se a cabeça estiver em
outra peça, passe `--peca-adaptativa N`. Use `--objeto` ao fatiar vasos e outros objetos para manter
a camada de 0,12 mm.

O padrão usa a calibração de PETG da Neptune 4 Pro, com bico a 240 °C, mesa a 75 °C e
`SET_GCODE_OFFSET Z=-1.11` após o homing. A opção `--filamento` troca o material e deixa o
G-code inicial do preset de máquina. Abra `impressao.3mf` para ver a mesa e os suportes.
Cada `plate_N.gcode` corresponde a uma placa desse projeto. O log fica em `orca.log`.

### Retoque e acabamento

- **Cavar olhos e boca**: não dá para automatizar com segurança. O prompt já pede olhos e boca bem
  esculpidos. Se precisar, `--etapas blender` abre a figura; no Sculpt use Draw com Subtract, exporte
  como `retocada.stl` na pasta do projeto e rode `--etapas pos,fatiar` (a etapa pos passa a usar a
  retocada).
- **Acabamento**: lixa d'água, primer, tinta acrílica. Teste o encaixe do pino antes de colar; se
  ficar justo, rode de novo com `--folga 0.25`.

## Arquivos

- `figura.py`: orquestra as etapas.
- `comfy.py`: cliente da API do ComfyUI (sobe headless se estiver fora).
- `pos_processar.py`: pós-processamento (também roda sozinho: `python pos_processar.py raw.glb pasta --altura 150`).
- `fatiar.py`: perfis, arranjo da mesa e exportação de projeto e G-code pelo OrcaSlicer.
- `mcp_servidor.py`: geração de 3D a partir de imagens por MCP stdio.
- `workflows/`: os dois workflows em formato API. Também abrem arrastando para o ComfyUI.
