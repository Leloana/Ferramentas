# Melhorias pendentes (pedidas em 2026-12-09, para 2026-12-10)

3. **Modelo sair pronto para imprimir.** Sem passos manuais no Orca: arquivo já fatiado, ou pelo
   menos um projeto 3MF com perfil (0.12 Fine cópia), Arachne, suportes em árvore, camada adaptativa,
   peças separadas e a mesa organizada. Hoje o Orca carrega as partes como um objeto só e com o
   perfil 0.20 Standard, e foi preciso separar e organizar pela interface.

## Achados de 2026-12-09

- A referência padrão usa `codex exec` com ImageGen. A alternativa offline é `--motor-imagem qwen`.
- `--multivista` usa a frente como referência para gerar as três vistas complementares e envia as
  quatro ao nó `Hunyuan3Dv2ConditioningMultiView` com o checkpoint Hunyuan3D 2.0 multivista.

- Octree 512 no Hunyuan levou o ComfyUI a 47 GB de memória privada (o `VoxelToMesh` roda na CPU).
  Ficar no 384.
- O ComfyUI guardava os modelos já usados na RAM. Agora o servidor sobe com `--cache-none`.
- Flores e estames finos: o prompt pede "thick and sturdy", mas o Qwen ainda desenha estames
  finíssimos; o reforço de espessura mínima engrossa depois.
- Vaso com lírio-aranha (`projetos/vaso_lirio_aranha`): removida a degeneração na extração da
  superfície. O Taubin usa vizinhança simétrica e a simplificação tem um limite de aresta.
