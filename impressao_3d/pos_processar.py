"""raw.glb -> figura.stl + partes/*.stl prontas para fatiar.

O que faz, em ordem:
  1. limpa a malha (tira pedaços soltos, fecha furos) e põe em pé (Z para cima);
  2. escala para a altura em milímetros e apoia na mesa (z = 0);
  3. reforça partes finas (pontas de cabelo, dedos, armas) até a espessura mínima;
  4. opcional: base redonda embaixo dos pés;
  5. opcional: corta em partes com pino macho embaixo e furo com folga em cima.

Uso direto:  python pos_processar.py projetos/x/raw.glb projetos/x --altura 150 --cortes 0.84,0.52
"""
import argparse
import math
import shutil
from pathlib import Path

import manifold3d as mf
import numpy as np
import trimesh
from scipy import ndimage


# ---------------------------------------------------------------- conversões

def para_manifold(m: trimesh.Trimesh) -> mf.Manifold:
    malha = mf.Mesh(vert_properties=np.asarray(m.vertices, dtype=np.float32),
                    tri_verts=np.asarray(m.faces, dtype=np.uint32))
    malha.merge()
    man = mf.Manifold(malha)
    if man.status() != mf.Error.NoError:
        raise ValueError(f"malha não é fechada/manifold ({man.status()})")
    return man


def para_trimesh(man: mf.Manifold) -> trimesh.Trimesh:
    m = man.to_mesh()
    return trimesh.Trimesh(vertices=np.asarray(m.vert_properties)[:, :3], faces=np.asarray(m.tri_verts), process=True)


# ---------------------------------------------------------------- 1. carregar e escalar

def carregar(caminho, altura_mm, log):
    m = trimesh.load(caminho, force="mesh")
    if Path(caminho).suffix.lower() in (".glb", ".gltf"):
        # glTF é Y para cima; impressora é Z para cima. (STL vindo do Blender já é Z.)
        m.apply_transform(trimesh.transformations.rotation_matrix(math.pi / 2, [1, 0, 0]))
    m.apply_scale(altura_mm / m.extents[2])
    b = m.bounds
    m.apply_translation([-(b[0][0] + b[1][0]) / 2, -(b[0][1] + b[1][1]) / 2, -b[0][2]])
    log(f"  malha da IA: {len(m.faces):,} triângulos, fechada: {'sim' if m.is_watertight else 'não'}".replace(",", "."))
    return m


# ---------------------------------------------------------------- 2. voxelizar (fecha a malha)

def _paridade_eixo(m, eixo, origem, forma, passo):
    """Lança um raio por coluna da grade ao longo de `eixo` e marca dentro/fora pela paridade.

    Devolve (dentro, valido): raios com número ímpar de batidas atravessaram um furo e
    ficam de fora da votação.
    """
    outros = [a for a in range(3) if a != eixo]
    ii, jj = np.meshgrid(np.arange(forma[outros[0]]), np.arange(forma[outros[1]]), indexing="ij")
    n_raios = ii.size
    orig = np.zeros((n_raios, 3))
    orig[:, outros[0]] = origem[outros[0]] + (ii.ravel() + 0.5) * passo
    orig[:, outros[1]] = origem[outros[1]] + (jj.ravel() + 0.5) * passo
    orig[:, eixo] = origem[eixo] - 1.0
    direc = np.zeros_like(orig)
    direc[:, eixo] = 1.0
    loc, iray, _ = m.ray.intersects_location(orig, direc, multiple_hits=True)

    cont = np.zeros((n_raios, forma[eixo] + 1), dtype=np.int16)
    if len(loc):
        coord = loc[:, eixo]
        # batidas repetidas (raio passando numa aresta) contam uma vez só
        chave = np.unique(np.c_[iray, np.round(coord / 1e-4)], axis=0)
        iray, coord = chave[:, 0].astype(int), chave[:, 1] * 1e-4
        k = np.clip(np.ceil((coord - origem[eixo]) / passo - 0.5).astype(int), 0, forma[eixo])
        np.add.at(cont, (iray, k), 1)
    total = cont.sum(axis=1)
    valido = (total % 2 == 0)
    dentro = (np.cumsum(cont, axis=1)[:, :forma[eixo]] % 2 == 1)
    forma_cols = (forma[outros[0]], forma[outros[1]], forma[eixo])
    dentro = np.moveaxis(dentro.reshape(forma_cols), 2, eixo)
    valido = np.broadcast_to(np.moveaxis(valido.reshape(forma_cols[:2] + (1,)), 2, eixo), dentro.shape)
    return dentro, valido


def voxelizar(m, passo, log):
    """Ocupação sólida numa grade de `passo` mm. Fecha furos, apaga bolhas internas e sujeira solta.

    A malha do Hunyuan costuma ter arestas não-manifold, furos, bolhas internas e milhares
    de pedacinhos soltos. Dentro/fora é decidido por paridade de raios nos três eixos, com
    voto da maioria: um furo só estraga os raios que passam por ele, e os outros eixos
    decidem aqueles voxels.
    """
    pad = 4
    origem = m.bounds[0] - pad * passo
    forma = np.ceil(m.extents / passo).astype(int) + 2 * pad + 1
    votos = np.zeros(forma, dtype=np.int8)
    validos = np.zeros(forma, dtype=np.int8)
    for eixo in range(3):
        d, v = _paridade_eixo(m, eixo, origem, forma, passo)
        votos += (d & v)
        validos += v
    cheio = (votos * 2 > validos) & (validos > 0)
    furados = (validos < 3).mean()
    if furados > 0.05:
        log(f"  malha com furos: {furados:.0%} da grade decidida por menos de 3 eixos")
    # Partes mais finas que o voxel (estames, fios de cabelo) não têm "dentro" para os raios
    # acharem: entram pela casca da superfície, só onde não encostam no sólido (senão a peça
    # toda engordaria meio voxel). O reforço de espessura engrossa depois.
    pts, _ = trimesh.sample.sample_surface(m, int(m.area / (passo * 0.4) ** 2))
    idx = np.clip(np.floor((pts - origem) / passo).astype(int), 0, forma - 1)
    casca = np.zeros(forma, dtype=bool)
    casca[idx[:, 0], idx[:, 1], idx[:, 2]] = True
    perto = ndimage.binary_dilation(cheio, iterations=1)
    finos = casca & ~perto
    if finos.any():
        log(f"  {finos.sum() * passo ** 3:.0f} mm³ de partes mais finas que {passo} mm recuperadas da superfície")
    cheio |= finos

    rot, n = ndimage.label(cheio, structure=np.ones((3, 3, 3)))
    if n > 1:
        tamanhos = ndimage.sum(cheio, rot, range(1, n + 1)) * passo ** 3
        manter = np.flatnonzero(tamanhos >= 1.0) + 1  # só descarta poeira (< 1 mm³)
        cheio = np.isin(rot, manter)
        log(f"  {n} pedaços; {n - len(manter)} grão(s) de poeira descartados, {len(manter)} mantidos")
    log(f"  grade {forma[0]}x{forma[1]}x{forma[2]} de {passo} mm, volume {cheio.sum() * passo ** 3 / 1000:.1f} cm³")
    return cheio, origem


# ---------------------------------------------------------------- 3. partes finas

def reforcar_finos(cheio, espessura_min, passo, log):
    """Engrossa só o que é mais fino que `espessura_min` e se projeta para fora do corpo.

    Abertura morfológica com bola de raio r = espessura/2 remove tudo que é mais fino
    que 2r. Desse resto fica só o que está a mais de r do corpo (assim quinas de
    partes grossas não incham); isso é dilatado em r e somado à figura.
    """
    r = espessura_min / 2
    nucleo = ndimage.distance_transform_edt(cheio) * passo > r
    aberto = ndimage.distance_transform_edt(~nucleo) * passo <= r
    fino = cheio & ~aberto
    saliente = fino & (ndimage.distance_transform_edt(~aberto) * passo > r)
    vol = saliente.sum() * passo ** 3
    if saliente.sum() < 20:
        log(f"  nada mais fino que {espessura_min} mm se projetando: sem reforço")
        return cheio
    _, n = ndimage.label(saliente)
    reforco = ndimage.distance_transform_edt(~saliente) * passo <= r
    novo = cheio | reforco
    log(f"  {n} ponta(s) fina(s) (< {espessura_min} mm, {vol:.1f} mm³) engrossada(s); "
        f"+{(novo.sum() - cheio.sum()) * passo ** 3:.1f} mm³ de material")
    return novo


def _so_pecas_grandes(cheio, passo, log, fracao=0.02):
    """Pedaço solto pequeno não imprime (cai da mesa) e costuma ser artefato: fica só o que conta."""
    rot, n = ndimage.label(cheio, structure=np.ones((3, 3, 3)))
    if n <= 1:
        return cheio
    tam = ndimage.sum(cheio, rot, range(1, n + 1))
    manter = np.flatnonzero(tam >= fracao * tam.max()) + 1
    if len(manter) < n:
        log(f"  {n - len(manter)} pedaço(s) solto(s) pequeno(s) removido(s) "
            f"(maior deles {np.sort(tam)[-len(manter) - 1] * passo ** 3:.0f} mm³)")
    return np.isin(rot, manter)


# ---------------------------------------------------------------- malha a partir da grade

def extrair_malha(cheio, origem, passo, tolerancia, log):
    from skimage import measure
    # campo de distância com sinal, suavizado de leve, para a superfície não ficar em degraus
    sd = (ndimage.distance_transform_edt(~cheio) - ndimage.distance_transform_edt(cheio)).astype(np.float32)
    sd = ndimage.gaussian_filter(sd, 1.0)
    verts, faces, _, _ = measure.marching_cubes(sd, level=0.0, allow_degenerate=False)
    verts = verts * passo + origem + passo / 2
    t = trimesh.Trimesh(verts, faces, process=False)
    t.remove_unreferenced_vertices()
    if t.volume < 0:
        t.invert()
    # Taubin tira os degraus da grade sem encolher a peça
    # Normaliza a vizinhança simétrica de cada vértice em ponto flutuante.
    # Arestas duplicadas em uma matriz booleana podem alterar o peso da média.
    arestas = t.edges_unique
    vizinhanca = trimesh.graph.edges_to_coo(
        np.vstack((arestas, arestas[:, ::-1])), count=len(t.vertices),
        data=np.ones(2 * len(arestas), dtype=np.float64),
    ).tocsr()
    graus = np.asarray(vizinhanca.sum(axis=1)).ravel()
    laplaciano = vizinhanca.multiply((1 / graus)[:, None]).tocsr()
    trimesh.smoothing.filter_taubin(t, lamb=0.5, nu=0.525, iterations=12,
                                    laplacian_operator=laplaciano)
    man = para_manifold(t)
    n0 = man.num_tri()
    simplificada = man.simplify(tolerancia)
    limite_aresta = 8 * passo
    aresta_max = para_trimesh(simplificada).edges_unique_length.max()
    if aresta_max <= limite_aresta:
        man = simplificada
    else:
        log(f"  mantendo malha da grade: a simplificação gerou aresta de {aresta_max:.2f} mm "
            f"(limite {limite_aresta:.2f} mm)")
    log(f"  malha fechada: {n0:,} -> {man.num_tri():,} triângulos (simplificação {tolerancia} mm)".replace(",", "."))
    # A própria conversão para Manifold pode colapsar arestas quase degeneradas.
    exportavel = para_trimesh(man)
    if exportavel.edges_unique_length.max() > limite_aresta and t.is_watertight:
        log("  usando a superfície de marching cubes para o STL sem operações booleanas")
        exportavel = t
    return man, exportavel


# ---------------------------------------------------------------- 4. base

def adicionar_base(man, m, altura_base, log):
    b = m.bounds
    pes = m.vertices[m.vertices[:, 2] < b[0][2] + 0.08 * m.extents[2]]
    centro = pes[:, :2].mean(axis=0)
    raio = np.linalg.norm(pes[:, :2] - centro, axis=1).max() + 6
    base = mf.Manifold.cylinder(altura_base + 0.6, raio, raio * 0.97, 128).translate(
        [centro[0], centro[1], -altura_base])
    log(f"  base redonda Ø{2 * raio:.0f} mm x {altura_base} mm")
    return (man + base).translate([0, 0, altura_base])


# ---------------------------------------------------------------- 5. cortes e pinos

def _pinos_no_corte(man, z):
    """Para cada ilha da seção em z, acha o ponto mais longe da borda e o raio do pino."""
    from shapely.geometry import Polygon
    from shapely.ops import polylabel
    pinos = []
    for ilha in man.slice(z).decompose():
        contornos = [np.asarray(c) for c in ilha.to_polygons() if len(c) >= 3]
        if not contornos:
            continue
        contornos.sort(key=lambda c: -abs(Polygon(c).area))
        poli = Polygon(contornos[0], contornos[1:]).buffer(0)
        for g in getattr(poli, "geoms", [poli]):
            if g.area < 4:
                continue
            c = polylabel(g, tolerance=0.05)
            pinos.append((c.x, c.y, g.boundary.distance(c)))
    return pinos


def _devolver_lascas(pc, pb, z, lim=500.0):
    """Lasca (< lim mm³) que encosta numa peça maior do outro lado do corte volta a ser dela."""
    def contato(a, za, b, zb):
        return (a.slice(za) ^ b.slice(zb)).area() > 0.05

    for lascas, alvos, za, zb in ((pc, pb, z + 0.05, z - 0.05), (pb, pc, z - 0.05, z + 0.05)):
        for q in [q for q in lascas if q.volume() < lim]:
            for i, alvo in enumerate(alvos):
                if alvo.volume() > q.volume() and contato(q, za, alvo, zb):
                    alvos[i] = alvo + q
                    lascas.remove(q)
                    break
    return pc, pb


def cortar(man, cortes_mm, folga, log):
    pecas = [man]
    for z in sorted(cortes_mm, reverse=True):
        novas = []
        for p in pecas:
            zmin, zmax = p.bounding_box()[2], p.bounding_box()[5]
            if not (zmin + 2 < z < zmax - 2):
                novas.append(p)
                continue
            pinos = _pinos_no_corte(p, z)
            cima, baixo = p.split_by_plane([0, 0, 1], z)
            diametros = []
            for (x, y, borda) in pinos:
                r = min(3.0, 0.45 * borda)
                if r < 1.0:
                    continue  # ilha fina demais para pino (cola direto)
                h = min(8.0, max(4.0, 3 * r))
                pino = (mf.Manifold.cylinder(h - 0.6, r, r, 48)
                        + mf.Manifold.cylinder(0.6, r, r - 0.4, 48).translate([0, 0, h - 0.6]))
                furo = mf.Manifold.cylinder(h + 0.4, r + folga, r + folga, 48)
                baixo = baixo + pino.translate([x, y, z - 0.01])
                cima = cima - furo.translate([x, y, z - 0.01])
                diametros.append(f"Ø{2 * r:.1f}")
            log(f"  corte em z={z:.1f} mm: pinos {', '.join(diametros)} mm, folga {folga} mm" if diametros
                else f"  corte em z={z:.1f} mm: seção fina demais para pino, vai colado")
            # lascas pequenas (ponta de cabelo que desce abaixo do corte) voltam para a
            # peça do outro lado; pedaços grandes soltos (mão cortada no pulso) viram partes
            pc, pb = _devolver_lascas(list(cima.decompose()), list(baixo.decompose()), z)
            novas += pc + pb
        pecas = novas
    pecas = [p for p in pecas if not p.is_empty() and p.volume() > 1.0]
    return pecas


# ---------------------------------------------------------------- prévia

def _render(m, eixo_vista, larg=420):
    """Render ortográfico simples (frente ou lado) com sombreamento por normal."""
    from PIL import Image
    b = m.bounds
    h_mm = b[1][2] - b[0][2]
    horiz = 0 if eixo_vista == 1 else 1
    w_mm = b[1][horiz] - b[0][horiz]
    alt = int(larg * h_mm / max(w_mm, 1e-6))
    if alt > 900:
        larg, alt = int(larg * 900 / alt), 900
    xs = np.linspace(b[0][horiz], b[1][horiz], larg)
    zs = np.linspace(b[1][2], b[0][2], alt)
    gx, gz = np.meshgrid(xs, zs)
    orig = np.zeros((gx.size, 3))
    orig[:, horiz] = gx.ravel()
    orig[:, 2] = gz.ravel()
    orig[:, eixo_vista] = b[0][eixo_vista] - 10
    direc = np.zeros_like(orig)
    direc[:, eixo_vista] = 1
    tri = m.ray.intersects_first(orig, direc)
    img = np.full(gx.size, 255, dtype=np.uint8)
    ok = tri >= 0
    n = m.face_normals[tri[ok]]
    luz = np.array([0.4, -0.8, 0.5]) if eixo_vista == 1 else np.array([-0.8, 0.4, 0.5])
    luz = luz / np.linalg.norm(luz)
    img[ok] = (60 + 170 * np.clip(-(n @ (-luz)), 0, 1)).astype(np.uint8)
    return Image.fromarray(img.reshape(alt, larg))


def previa(stls, destino):
    from PIL import Image
    imgs = []
    for f in stls:
        m = trimesh.load(f, force="mesh")
        imgs += [_render(m, 1), _render(m, 0)]
    alt = max(i.height for i in imgs)
    tela = Image.new("L", (sum(i.width for i in imgs) + 10 * len(imgs), alt), 255)
    x = 0
    for i in imgs:
        tela.paste(i, (x, alt - i.height))
        x += i.width + 10
    tela.save(destino)
    return destino


# ---------------------------------------------------------------- principal

def processar(raw, pasta, altura=150.0, espessura_min=1.2, passo=0.2, cortes=(), folga=0.22,
              base=0.0, reforcar=True, tolerancia=0.02, log=print):
    pasta = Path(pasta)
    (pasta / "partes").mkdir(parents=True, exist_ok=True)
    for velho in (pasta / "partes").glob("*.stl"):
        velho.unlink()

    log(f"[pós] carregando e escalando para {altura} mm")
    m = carregar(raw, altura, log)
    log(f"[pós] reconstruindo sólido (voxel {passo} mm)")
    cheio, origem = voxelizar(m, passo, log)
    if reforcar:
        log(f"[pós] procurando partes com menos de {espessura_min} mm")
        cheio = reforcar_finos(cheio, espessura_min, passo, log)
    cheio = _so_pecas_grandes(cheio, passo, log)
    man, m = extrair_malha(cheio, origem, passo, tolerancia, log)
    bb = man.bounding_box()
    man = man.translate([0, 0, -bb[2]])
    m.apply_translation([0, 0, -m.bounds[0][2]])
    e = m.extents
    log(f"  tamanho final: {e[0]:.1f} x {e[1]:.1f} x {e[2]:.1f} mm (L x P x A)")
    if base > 0:
        man = adicionar_base(man, m, base, log)
        m = para_trimesh(man)
    m.export(pasta / "figura.stl")
    log(f"[pós] figura inteira: {pasta / 'figura.stl'}")

    if cortes:
        altura_total = man.bounding_box()[5]
        cortes_mm = [c * altura_total if c <= 1 else c for c in cortes]
        log("[pós] cortando em partes")
        pecas = cortar(man, cortes_mm, folga, log)
        pecas.sort(key=lambda p: -p.bounding_box()[2])
        for i, p in enumerate(pecas, 1):
            t = para_trimesh(p)
            t.apply_translation([0, 0, -t.bounds[0][2]])
            nome = pasta / "partes" / f"parte_{i:02d}.stl"
            t.export(nome)
            e = t.extents
            log(f"  {nome.name}: {e[0]:.0f} x {e[1]:.0f} x {e[2]:.0f} mm, {t.volume / 1000:.1f} cm³")
    else:
        shutil.copyfile(pasta / "figura.stl", pasta / "partes" / "parte_01.stl")
    previa([pasta / "figura.stl"], pasta / "previa.png")
    if cortes:
        previa(sorted((pasta / "partes").glob("*.stl")), pasta / "previa_partes.png")
    log(f"[pós] prévias: {pasta / 'previa.png'}")
    return pasta / "figura.stl"


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("raw")
    ap.add_argument("pasta")
    ap.add_argument("--altura", type=float, default=150)
    ap.add_argument("--espessura-min", type=float, default=1.2)
    ap.add_argument("--passo", type=float, default=0.2, help="voxel (mm) da reconstrução; 0.15 = mais detalhe")
    ap.add_argument("--cortes", default="", help="alturas de corte: fração (0.84) ou mm (126), separadas por vírgula")
    ap.add_argument("--folga", type=float, default=0.22)
    ap.add_argument("--base", type=float, default=0, help="altura da base redonda em mm (0 = sem base)")
    ap.add_argument("--sem-reforco", action="store_true")
    a = ap.parse_args()
    cortes = [float(c) for c in a.cortes.split(",") if c.strip()]
    processar(a.raw, a.pasta, a.altura, a.espessura_min, a.passo, cortes, a.folga, a.base, not a.sem_reforco)
