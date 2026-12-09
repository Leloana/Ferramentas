# Melhorias pendentes (pedidas em 2026-12-09, para 2026-12-10)

1. **Referência gerada pelo Codex, não local.** A imagem 2D vem do Codex (geração de imagem via
   `codex` CLI) em vez do Qwen-Image local, para ter mais qualidade. O Qwen fica como alternativa
   offline.
2. **Mais de uma imagem de referência para a 3D.** Gerar vistas consistentes (frente, costas,
   esquerda, direita) e passar todas para a geometria, para a peça ficar boa em todos os ângulos.
   Caminho provável: `Hunyuan3Dv2ConditioningMultiView` (nativo do ComfyUI, template
   `3d_hunyuan3d_multiview_to_model`), que usa o checkpoint multiview do Hunyuan3D 2.0
   (`hunyuan3d-dit-v2-mv`), não o 2.1.
3. **Modelo sair pronto para imprimir.** Sem passos manuais no Orca: arquivo já fatiado, ou pelo
   menos um projeto 3MF com perfil (0.12 Fine cópia), Arachne, suportes em árvore, camada adaptativa,
   peças separadas e a mesa organizada. Hoje o Orca carrega as partes como um objeto só e com o
   perfil 0.20 Standard, e foi preciso separar e organizar pela interface.

## Achados de 2026-12-09

- Octree 512 no Hunyuan levou o ComfyUI a 47 GB de memória privada (o `VoxelToMesh` roda na CPU).
  Ficar no 384.
- O ComfyUI guardava os modelos já usados na RAM. Agora o servidor sobe com `--cache-none`.
- Flores e estames finos: o prompt pede "thick and sturdy", mas o Qwen ainda desenha estames
  finíssimos; o reforço de espessura mínima engrossa depois.
- Vaso com lírio-aranha (`projetos/vaso_lirio_aranha`): a malha crua do Hunyuan ficou ótima. O pós
  recupera os estames (mais finos que o voxel) e engrossa as pontas. **Bug aberto:** sobram "agulhas"
  retas na prévia. São 355 triângulos compridos (arestas de até 61 mm) presos à peça, criados pela
  `Manifold.simplify()` (ou pelo Taubin). Próximo passo: trocar a simplificação (ou limitar o
  comprimento de aresta) e conferir com `m.edges_unique_length.max()`.
