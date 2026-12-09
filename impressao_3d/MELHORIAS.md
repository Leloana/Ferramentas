# Melhorias de 2026-12-09

- A referência padrão usa `codex exec` com ImageGen. A alternativa offline é `--motor-imagem qwen`.
- `--multivista` usa a frente como referência para gerar as três vistas complementares e envia as
  quatro ao nó `Hunyuan3Dv2ConditioningMultiView` com o checkpoint Hunyuan3D 2.0 multivista.
- O Orca exporta projeto e G-code com as cópias dos perfis da Neptune 4 Pro e Fine 0,12 mm.
  Usa Arachne, arranjo automático e suportes Tree Slim, que aceitam a curva adaptativa.

- Octree 512 no Hunyuan levou o ComfyUI a 47 GB de memória privada (o `VoxelToMesh` roda na CPU).
  Ficar no 384.
- O ComfyUI guardava os modelos já usados na RAM. Agora o servidor sobe com `--cache-none`.
- Flores e estames finos: o prompt pede "thick and sturdy", mas o Qwen ainda desenha estames
  finíssimos; o reforço de espessura mínima engrossa depois.
- Vaso com lírio-aranha (`projetos/vaso_lirio_aranha`): removida a degeneração na extração da
  superfície. O Taubin usa vizinhança simétrica e a simplificação tem um limite de aresta. O novo
  STL está fechado e tem aresta máxima de 0,336 mm no teste de 150 mm.
