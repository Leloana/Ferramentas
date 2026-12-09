# Instruções para o próximo agente (impressao_3d)

**Contexto:** repositório `C:\Users\mf827\Documents\Ferramentas`, pasta `impressao_3d/`. É uma ferramenta
local que gera modelos 3D para imprimir (action figures e objetos) numa RTX 4070 (12 GB) com 32 GB de
RAM. Impressora Elegoo Neptune 4 Pro, fatiador OrcaSlicer. Leia também `impressao_3d/README.md` e
`impressao_3d/MELHORIAS.md`. Regras do repositório no `CLAUDE.md` da raiz: commit e push logo após cada
mudança, direto na `main`.

## Como funciona hoje

`figura.py` orquestra, `comfy.py` fala com a API do ComfyUI, `pos_processar.py` faz o pós.

1. **Referência 2D:** Qwen-Image-2.1 no ComfyUI (`workflows/referencia_qwen_t2i.json`).
2. **Geometria:** Hunyuan3D 2.1 nativo do ComfyUI + BiRefNet para tirar o fundo
   (`workflows/malha_hunyuan3d_21.json`), saída `raw.glb`. Octree 384; o 512 estoura a RAM porque o
   `VoxelToMesh` roda na CPU.
3. **Pós em Python:**
   - Escala para mm.
   - Reconstrói um sólido fechado numa grade de voxels de 0,2 mm, decidindo dentro/fora por paridade
     de raios nos 3 eixos (embree) com voto da maioria.
   - Recupera pela casca as partes mais finas que o voxel.
   - Engrossa pontas com menos de 1,2 mm.
   - Remove pedaços soltos pequenos.
   - Extrai a malha com marching cubes, suaviza com Taubin e simplifica com `Manifold.simplify`.
   - Opcional: base, e cortes com pino e folga de 0,22 mm.
   - Gera as prévias `previa.png` e `previa_partes.png`.
4. **Fatiar:** abre o OrcaSlicer com as partes.

O ComfyUI é o do Comfy Desktop (`%LOCALAPPDATA%\Comfy-Desktop`). O `comfy.py` sobe ele headless com
`--cache-none` se estiver fora do ar. O usuário não quer modelos parados na RAM: libere VRAM e RAM
depois de usar. Rodar sempre com `.\venv\Scripts\python.exe` dentro de `impressao_3d`.

Projetos de teste em `impressao_3d/projetos/` (pasta no .gitignore):
- `teste_samurai`: funcionou de ponta a ponta, 5 peças com pinos.
- `vaso_lirio_aranha`: vaso com flor lírio-aranha cheia de pontas. A malha crua do Hunyuan está ótima.

## Tarefas, em ordem

1. **Bug das agulhas** (`vaso_lirio_aranha`): o `figura.stl` final tem 355 triângulos compridos, com
   arestas de até 61 mm, que aparecem como linhas retas descendo da flor. Provavelmente vêm do
   `Manifold.simplify()` ou do Taubin em `extrair_malha()` no `pos_processar.py`.
   - Corrija trocando ou limitando a simplificação. Por exemplo, simplificar com limite de comprimento
     de aresta, ou usar outra decimação que preserve a forma.
   - Confira com `m.edges_unique_length.max()`, que deve ficar abaixo de ~2 mm, e olhando a
     `previa.png`.
   - Reprocesse com `figura.py vaso_lirio_aranha --etapas pos --altura 150`.

2. **Referência gerada pelo Codex em vez do Qwen local**, para ganhar qualidade. Use a geração de
   imagem via `codex` CLI. O Qwen fica como alternativa offline, por exemplo com uma opção
   `--motor-imagem codex|qwen`. Mantenha o estilo atual do prompt: protótipo de resina cinza, fundo
   branco liso, luz neutra sem sombras fortes, corpo inteiro, pose em A para personagens.

3. **Mais de uma imagem de referência para a 3D**, para a peça ficar boa em todos os ângulos.
   - Gere vistas consistentes do mesmo objeto: frente, costas, esquerda e direita.
   - Passe todas para a geometria. Caminho provável: o nó nativo `Hunyuan3Dv2ConditioningMultiView`,
     com o template `3d_hunyuan3d_multiview_to_model` que vem junto do ComfyUI (pacote
     `comfyui_workflow_templates_json`). Ele usa o checkpoint multiview do Hunyuan3D 2.0
     (`hunyuan3d-dit-v2-mv`), que ainda precisa ser baixado.
   - Veja no template o nome e a URL exata do modelo. Se algum modelo necessário já existir em
     `ComfyUI-Shared\models`, não baixe de novo.

4. **Sair pronto para imprimir**, sem ajustes manuais no Orca. Hoje, ao abrir as partes, o Orca junta
   tudo num objeto só com as peças sobrepostas, e usa o perfil `0.20mm Standard`. O usuário quer:
   - impressora `Elegoo Neptune 4 Pro (0.4 nozzle) - Cópia`;
   - processo `0.12mm Fine @Elegoo N4Pro 0.4 nozzle - Cópia` (presets em
     `%APPDATA%\OrcaSlicer\user\default\`);
   - paredes Arachne, suportes em árvore e altura de camada adaptativa no rosto;
   - peças separadas e mesa organizada.

   O ideal é gerar o G-code (ou um 3MF de projeto já configurado) automaticamente. Atenção: os perfis
   de sistema do Orca, de que esses presets herdam, ficam em `.opc` binário em
   `%APPDATA%\OrcaSlicer\system\`. Para usar a linha de comando do Orca (`--slice`, `--arrange`,
   `--load-settings`) talvez seja preciso montar JSONs completos sem herança, ou gerar o 3MF direto.

Atualize o `README.md` e o `MELHORIAS.md` conforme for concluindo, e faça commit e push a cada etapa.
