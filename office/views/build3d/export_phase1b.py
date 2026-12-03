"""Correção da Fase 1, etapa 2 (T-0022): do look-dev aprovado (build_phase1b.py) para o navegador.

O que este script faz (Python com o módulo bpy, Blender 5.x):
  1. Monta a cena aprovada do look-dev executando build_phase1b.py (sem renderizar nada).
  2. Aplica os ajustes pedidos no gate (meios-tons mais claros e dourados, piso do átrio mais brilhante,
     sofá greige, tapete mais escuro, linhas do forro mais discretas).
  3. Troca as árvores por versões leves (copa de cartões com textura de folhas) que o navegador aguenta.
  4. Faz o bake da luz difusa (direta + indireta) em HDR, por grupo de objetos, no 2º UV (lightmaps) e,
     nas árvores, sebes e balizadores, por vértice. Os valores ficam em float (.npy) no --cache;
     pack_phase1b.py os codifica em LogRGB 8 bits (sem decoders de CDN).
  5. Opcional: renders Cycles de teste das câmeras do look-dev e o panorama 360° do átrio.
  6. Exporta o GLB (geometria + 2 UVs + cores de vértice), a LUT do tone mapping (AgX + look do Blender)
     e o data.json com materiais, câmeras, salas, assentos, áreas de caminhada e lightmaps.

Uso:
    python export_phase1b.py --assets <assets> --out <pasta_assets_da_pagina> --cache <rascunho> \
        [--lm 2048] [--samples 96] [--preview] [--test-cams ref,walk] [--pano 4096] [--no-bake]
Depois: python3 pack_phase1b.py --cache <rascunho> --out <pasta_assets_da_pagina>
"""
import argparse
import json
import math
import os
import runpy
import sys
import time

import bpy  # noqa: I001
import bmesh
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser()
ap.add_argument("--assets", required=True)
ap.add_argument("--out", required=True, help="pasta dos assets da página (GLB, data.json)")
ap.add_argument("--cache", required=True, help="rascunho: bakes em float, renders de teste, panorama")
ap.add_argument("--lookdev-cache", default="", help="cache de texturas do build_phase1b (telas)")
ap.add_argument("--lm", type=int, default=2048, help="resolução dos lightmaps principais")
ap.add_argument("--samples", type=int, default=96)
ap.add_argument("--vsamples", type=int, default=64, help="amostras do bake por vértice")
ap.add_argument("--preview", action="store_true", help="bake rápido (lightmaps 1/4, poucas amostras)")
ap.add_argument("--no-bake", action="store_true", help="reaproveita os .npy do --cache")
ap.add_argument("--only", default="", help="só estes grupos de bake (vírgulas)")
ap.add_argument("--test-cams", default="", help="renders Cycles de teste (ref,over,room,walk)")
ap.add_argument("--test-width", type=int, default=800)
ap.add_argument("--test-samples", type=int, default=24)
ap.add_argument("--test-only", action="store_true", help="só os renders de teste (sem bake/exportação)")
ap.add_argument("--pano", type=int, default=0, help="largura do panorama 360° (0 = não renderiza)")
ap.add_argument("--pano-samples", type=int, default=64)
ap.add_argument("--no-export", action="store_true")
ap.add_argument("--mood", choices=("final", "night"), default="final",
                help="luz da cena: final = luz do projeto (T-0027, padrão desde a E3/T-0028); night = r2 do gate (etapa 2/T-0022)")
ap.add_argument("--chair-faces", type=int, default=1800, help="faces da cadeira premium no navegador (LOD)")
ap.add_argument("--hq", action="store_true", help="E5b: o coração dentro da sede: o GLB não leva o jardim nem as plantas da "
                "Poly Haven (vêm do plants.glb) e a fachada de vidro abre as portas para os eixos leste e oeste")
args = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])

OUT = os.path.abspath(args.out)
CACHE = os.path.abspath(args.cache)
os.makedirs(OUT, exist_ok=True)
os.makedirs(CACHE, exist_ok=True)
T0 = time.time()


def log(*a):
    print(f"[exp {time.time() - T0:7.1f}s]", *a, flush=True)


# ================================================================ 1. cena aprovada do look-dev
_argv = sys.argv
sys.argv = [os.path.join(HERE, "build_phase1b.py"), "--assets", args.assets, "--out", os.path.join(CACHE, "lookdev"),
            "--cache", args.lookdev_cache or os.path.join(CACHE, "lookdev_cache"), "--cams", "", "--draft",
            "--mood", args.mood]   # E3 (T-0028): luz final por padrão; --mood night reproduz a página da etapa 2
G = runpy.run_path(sys.argv[0], run_name="build_phase1b")
sys.argv = _argv
FINAL = args.mood == "final"
log(f"cena do look-dev montada (luz {args.mood})")

SCN = bpy.context.scene
M, COLL, CAMS = G["M"], G["COLL"], G["CAMS"]
X0, X1, Y0, Y1, H_CEIL, ML, UNDER = (G[k] for k in ("X0", "X1", "Y0", "Y1", "H_CEIL", "ML", "UNDER"))
K2700, K3000 = G["K2700"], G["K3000"]


def b2t(v):
    """Blender (Z para cima) -> three.js (Y para cima)."""
    return [round(float(v[0]), 4), round(float(v[2]), 4), round(float(-v[1]), 4)]


# ================================================================ 2. ajustes do gate (T-0021 r2 -> etapa 2)
def node_of(m, typ, pred=None):
    for n in m.node_tree.nodes:
        if n.type == typ and (pred is None or pred(n)):
            return n
    return None


def set_tint(m, tint):
    n = node_of(m, "VECT_MATH", lambda n: n.operation == "MULTIPLY")
    n.inputs[1].default_value = tint


def lookdev_deltas():
    # meios-tons: preenchimento quente do átrio e do térreo (+0,5 a +1 stop nos meios-tons)
    for o in bpy.data.objects:
        if o.type != "LIGHT":
            continue
        if o.name.startswith("L_fill_low_"):
            o.data.energy *= 2.6
        elif o.name.startswith("L_fill_"):
            o.data.energy *= 2.2
        elif o.name.startswith("S_pool_"):
            o.data.energy *= 1.35
    # mais preenchimento dourado sob a laje (térreo) e no centro do átrio
    for k, (fx, fy) in enumerate([(-9.0, 4.5), (-2.0, 3.6), (9.5, 4.8), (-9.5, -9.5), (9.0, -9.5)]):
        G["area_light"](f"L_fill_t2_{k}", (fx, fy, UNDER - 0.05 if fy > 0 else H_CEIL - 1.1), 4.5, 4.5, 260.0, (1.0, 0.66, 0.42))
    # piso no centro do átrio: poça larga e quente (mais brilho e luz refletida, como no alvo)
    G["spot"]("S_pool_center", (1.0, -5.2, H_CEIL - 0.75), (1.0, -5.2, 0.0), 900.0, 48, 0.85, K3000, 0.08)
    G["area_light"]("L_atrium_glow", (1.0, -5.0, H_CEIL - 1.4), 7.0, 6.0, 520.0, (1.0, 0.70, 0.46))
    # piso um pouco mais liso (reflexo mais presente, ainda acetinado)
    rr = [n for n in M["floor"].node_tree.nodes if n.type == "MAP_RANGE" and abs(n.inputs["To Min"].default_value - 0.07) < 1e-4]
    if rr:
        rr[0].inputs["To Min"].default_value = 0.055
        rr[0].inputs["To Max"].default_value = 0.10
    # sofá greige/bege mais quente; tapete um pouco mais escuro
    set_tint(M["boucle"], (0.19, 0.16, 0.125))
    set_tint(M["rug"], (0.14, 0.125, 0.11))
    set_tint(M["rug_border"], (0.10, 0.09, 0.08))
    # linhas do forro mais discretas
    node_of(M["linear"], "EMISSION").inputs["Strength"].default_value = 1.8


if FINAL:
    # luz final: a cena já vem pronta do build_phase1b (apply_bluehour + BH_FINAL). O véu do céu da visão geral
    # fica fora do bake (a luz do navegador é a do prédio fechado; o corte da visão geral é só de câmera).
    G["VEIL"].hide_render = True
    FLOOR_ROUGH = tuple(G["BH"]["floor_rough"])
    log("luz final: véu do céu fora do bake")
else:
    lookdev_deltas()
    FLOOR_ROUGH = (0.055, 0.10)
    log("ajustes do gate aplicados")


def cam_expo(key):
    """Exposição (stops) da câmera do look-dev na luz escolhida (a mesma do render Cycles)."""
    return G["BH_EXPO"][key] if FINAL else CAMS[key][3]


# ================================================================ renders Cycles (teste e panorama)
def render_cam(key, w, samples, path):
    cam, _fname, cutaway, _expo = CAMS[key]
    SCN.view_settings.exposure = cam_expo(key)
    SCN.camera = cam
    SCN.render.resolution_x, SCN.render.resolution_y, SCN.render.resolution_percentage = w, round(w * 9 / 16), 100
    SCN.cycles.samples = samples
    SCN.cycles.use_denoising = True
    SCN.cycles.denoiser = "OPENIMAGEDENOISE"
    SCN.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    COLL["ceil"].hide_render = cutaway
    COLL["front"].hide_render = cutaway or key == "ref"
    SCN.render.image_settings.file_format = "PNG"
    SCN.render.filepath = path
    t = time.time()
    bpy.ops.render.render(write_still=True)
    COLL["ceil"].hide_render = False
    COLL["front"].hide_render = False
    log(f"render {key} {w}px {samples}spp em {time.time() - t:.0f}s -> {path}")


TEST_CAMS = [k.strip() for k in args.test_cams.split(",") if k.strip()]


# ================================================================ 3. árvores leves (o navegador não aguenta 1 milhão de folhas)
def leaf_card_texture(path, size=512, seed=3):
    """Textura RGBA de um tufo de folhas (gerada aqui, sem assets externos)."""
    if os.path.exists(path):
        return bpy.data.images.load(path, check_existing=True)
    rng = np.random.default_rng(seed)
    img = np.zeros((size, size, 4), np.float32)
    ys, xs = np.mgrid[0:size, 0:size].astype(np.float32) / size
    base = [np.array(c) / 255.0 for c in ((70, 104, 46), (92, 124, 54), (58, 88, 40), (108, 132, 60))]
    for _ in range(115):
        r = 0.40 * math.sqrt(rng.random())
        a = rng.random() * 2 * math.pi
        cx, cy = 0.5 + r * math.cos(a), 0.5 + r * math.sin(a)
        L = rng.uniform(0.06, 0.11)
        W = L * rng.uniform(0.36, 0.48)
        th = rng.random() * math.pi
        x0, x1 = int(max(0, (cx - L) * size)), int(min(size, (cx + L) * size + 1))
        y0, y1 = int(max(0, (cy - L) * size)), int(min(size, (cy + L) * size + 1))
        dx, dy = xs[y0:y1, x0:x1] - cx, ys[y0:y1, x0:x1] - cy
        u = dx * math.cos(th) + dy * math.sin(th)
        v = -dx * math.sin(th) + dy * math.cos(th)
        q = (u / L) ** 2 + (v / (W * (1.0 - 0.55 * (u / L) ** 2 + 0.2))) ** 2
        inside = q < 1.0
        col = base[rng.integers(0, 4)] * rng.uniform(0.7, 1.12)
        shade = (1.0 - 0.35 * np.abs(v) / W) * (0.9 + 0.2 * (u / L))     # nervura central mais clara
        sub = img[y0:y1, x0:x1]
        sub[inside, :3] = np.clip(col[None, :] * shade[inside][:, None], 0, 1)
        sub[inside, 3] = 1.0
    im = bpy.data.images.new("leafcard", size, size, alpha=True)
    im.pixels.foreach_set(img[::-1].ravel())
    im.filepath_raw = path
    im.file_format = "PNG"
    im.save()
    bpy.data.images.remove(im)
    return bpy.data.images.load(path, check_existing=True)


def leafcard_mat(name, img):
    m = G["new_mat"](name)
    nt = m.node_tree
    p = G["principled"](m)
    t = nt.nodes.new("ShaderNodeTexImage")
    t.image = img
    nt.links.new(t.outputs["Color"], p.inputs["Base Color"])
    nt.links.new(t.outputs["Alpha"], p.inputs["Alpha"])
    p.inputs["Roughness"].default_value = 0.6
    m.use_backface_culling = False
    return m


def light_tree(name, x, y, height, crown, seed, n_cards, mat):
    """Tronco + galhos simples + copa de cartões com textura de folhas (~110 quads por árvore)."""
    rng = np.random.default_rng(seed)
    bm_w, bm_c = bmesh.new(), bmesh.new()
    uvl = bm_c.loops.layers.uv.new("UVMap")

    def limb(p0, p1, r0, r1, seg=7):
        d = Vector(p1) - Vector(p0)
        q = d.to_track_quat("Z", "Y")
        ring0 = [bm_w.verts.new(Vector(p0) + q @ Vector((r0 * math.cos(2 * math.pi * i / seg), r0 * math.sin(2 * math.pi * i / seg), 0))) for i in range(seg)]
        ring1 = [bm_w.verts.new(Vector(p0) + q @ Vector((r1 * math.cos(2 * math.pi * i / seg), r1 * math.sin(2 * math.pi * i / seg), d.length))) for i in range(seg)]
        for i in range(seg):
            j = (i + 1) % seg
            bm_w.faces.new([ring0[i], ring0[j], ring1[j], ring1[i]])

    base = Vector((x, y, -0.05))
    top = Vector((x + rng.normal(0, 0.1), y + rng.normal(0, 0.1), height * 0.42))
    limb(base, top, 0.032 * height, 0.022 * height, 8)
    cz = height - crown * 0.42
    for k in range(4):
        a = 2 * math.pi * k / 4 + rng.uniform(-0.4, 0.4)
        end = Vector((x + math.cos(a) * crown * 0.3, y + math.sin(a) * crown * 0.3, cz + rng.uniform(-0.2, 0.5)))
        limb(top, end, 0.016 * height, 0.008 * height, 6)
    for _ in range(n_cards):
        v = Vector(rng.normal(size=3)).normalized()
        rr = rng.random() ** 0.4
        c = Vector((x + v.x * crown * 0.5 * rr, y + v.y * crown * 0.5 * rr, cz + v.z * crown * 0.36 * rr + crown * 0.05))
        n = (v * 0.7 + Vector(rng.normal(scale=0.5, size=3)) + Vector((0, 0, 0.3))).normalized()
        t1 = n.orthogonal().normalized()
        ang = rng.random() * math.pi
        t1 = (t1 * math.cos(ang) + n.cross(t1) * math.sin(ang)).normalized()
        t2 = n.cross(t1)
        s = rng.uniform(0.45, 0.75) * crown / 3.6
        vs = [bm_c.verts.new(c + (t1 * sx + t2 * sy) * s) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        f = bm_c.faces.new(vs)
        for lp, uv in zip(f.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
            lp[uvl].uv = uv
    w = G["mk"](name + "_wood", bm_w, [M["bark"]], "ext", smooth=True)
    c = G["mk"](name + "_cards", bm_c, [mat], "ext")
    return w, c


# E5a (T-0031): árvores do jardim leste cuja copa aparecia "voando" pelo vidro alto, vista do átrio (o tronco fica atrás
# da sala Dados & IA e da laje do mezanino). Mantém a numeração das outras (a página usa a mesma lista: EXT_TREES_SKIP).
EXT_TREES_SKIP = (0, 9, 10)


def rebuild_trees():
    for o in list(bpy.data.objects):
        if o.name.startswith(("ext_tree_", "tree_wood", "tree_leaves")):
            bpy.data.objects.remove(o, do_unlink=True)
    img = leaf_card_texture(os.path.join(CACHE, "leafcard.png"))
    M["leafcard"] = leafcard_mat("M_leafcard", img)
    for k, (tx, ty, th, cr) in enumerate(G["EXT_TREES"]):
        if k in EXT_TREES_SKIP:
            continue
        light_tree(f"exttree_{k}", tx, ty, th, cr, 40 + k, 110, M["leafcard"])
    # árvore do canteiro: folhas reais (losangos), em número que o navegador aguenta
    G["build_tree"]("tree", G["PCX"], G["PCY"], 0.5, 4.0, 4.6, 11000, 4, leaf_size=(0.065, 0.115), fill=0.25, up=0.12,
                    spread_rng=(0.6, 0.95), cluster=(0.12, 0.2))


rebuild_trees()
TREE_LEAF_MIN_Z = 1.8     # R2 da E5a: folhas abaixo da altura dos galhos (penduradas à altura da cintura) saem


def trim_low_leaves(ob, zmin):
    bm_ = bmesh.new()
    bm_.from_mesh(ob.data)
    mw = ob.matrix_world
    dead = [f for f in bm_.faces if (mw @ f.calc_center_median()).z < zmin]
    bmesh.ops.delete(bm_, geom=dead, context="FACES")
    bm_.to_mesh(ob.data)
    bm_.free()
    return len(dead)


def trim_lonely_leaves(ob, radius=0.2, passes=3):
    """Folhas da copa sem outra folha a até `radius` (soltas no ar) saem. Mesmo critério da página e do plant_check."""
    from mathutils.kdtree import KDTree
    total = 0
    for _ in range(passes):
        bm_ = bmesh.new()
        bm_.from_mesh(ob.data)
        cents = [f.calc_center_median() for f in bm_.faces]
        kd = KDTree(len(cents))
        for i, c in enumerate(cents):
            kd.insert(c, i)
        kd.balance()
        dead = [f for f, c in zip(bm_.faces, cents) if len(kd.find_range(c, radius)) < 2]
        bmesh.ops.delete(bm_, geom=dead, context="FACES")
        bm_.to_mesh(ob.data)
        bm_.free()
        total += len(dead)
        if not dead:
            break
    return total


_tl = bpy.data.objects["tree_leaves"]
log(f"árvores leves prontas; folhas baixas removidas: {trim_low_leaves(_tl, TREE_LEAF_MIN_Z)}; soltas: {trim_lonely_leaves(_tl)}")

# malhas mais leves para o navegador: plantas da Poly Haven (até 115 mil vértices cada), cadeiras e figuras
def decimate_mesh(old, ratio, label):
    n0 = len(old.vertices)
    tmp = bpy.data.objects.new("dec_tmp", old)
    SCN.collection.objects.link(tmp)
    mod = tmp.modifiers.new("dec", "DECIMATE")
    mod.ratio = ratio
    new = bpy.data.meshes.new_from_object(tmp.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    new.name = old.name + "_lite"
    for o in bpy.data.objects:
        if o.type == "MESH" and o.data == old:
            o.data = new
    bpy.data.objects.remove(tmp)
    log(f"  {label}: {n0} -> {len(new.vertices)} vértices")
    return new


# R2 da E5a (T-0031): 5% e 10% partiam as plantas (galhos e folhas soltos a até 2,6 m do vaso). Com estas reduções a
# varredura (plant_check.py) não acha nenhuma parte solta; o navegador recebe as plantas num GLB próprio (plants.glb).
DECIM = {"potted_plant_01": 0.3, "pachira_aquatica_01": 0.5, "potted_plant_02": 0.4, "anthurium_botany_01": 0.08,
         "shrub_02": 0.15, "desk_lamp_arm_01": 0.08, "calathea_orbifolia_01": 0.4, "fern_02": 0.25, "modern_arm_chair_01": 0.4}
for _mid, _r in DECIM.items():
    if G["LIB"].get(_mid):
        decimate_mesh(G["LIB"][_mid].data, _r, _mid)
# cadeira premium (~21 mil faces no Cycles): LOD do navegador com --chair-faces faces (padrão 1800)
_chair_ratio = min(0.4, args.chair_faces / max(1, len(G["PROTO"]["chair"].data.polygons))) if FINAL else 0.4
for _k, _r in (("chair", _chair_ratio), ("fig_sit", 0.4), ("fig_sit2", 0.4), ("fig_stand", 0.4), ("fig_tablet", 0.4), ("fig_walk", 0.4)):
    G["PROTO"][_k].data = decimate_mesh(G["PROTO"][_k].data, _r, _k)
if FINAL:
    # móveis premium mais leves para o navegador (a forma continua; sobra o detalhe que só o Cycles vê de perto)
    for _k, _r in (("desk", 0.5), ("sofa_frame", 0.35), ("sofa_seat", 0.15), ("sofa_back", 0.15), ("cushion", 0.15)):
        G["PROTO"][_k].data = decimate_mesh(G["PROTO"][_k].data, _r, _k)
    for _k in ("CUSH_A", "CUSH_B"):
        decimate_mesh(G[_k], 0.15, _k)
# texto 3D (logotipo e totem) com menos subdivisões de curva
for _o in COLL["text"].objects:
    if _o.type == "FONT":
        _o.data.resolution_u = 3

# ================================================================ renders de teste (depois dos ajustes e das árvores leves)
for _key in TEST_CAMS:
    render_cam(_key, args.test_width, args.test_samples, os.path.join(CACHE, f"test_{_key}.png"))
if args.test_only:
    log("fim (só testes)")
    sys.exit(0)

# ================================================================ 4. dados de cena antes de juntar os objetos
RA, RD = G["RA"], G["RD"]
DX0, DY0, DX1, DY1 = G["DX0"], G["DY0"], G["DX1"], G["DY1"]
ROOM_BOX = {"automacao": (RA, 0.0), "ia-dados": (RD, 0.0), "direcao": ((DX0, DY0, DX1, DY1), ML)}


def base(o):
    return o.name.split(".")[0]


def room_of(x, y, z):
    for rid, ((x0, y0, x1, y1), fl) in ROOM_BOX.items():
        if x0 < x < x1 and y0 < y < y1 and fl - 0.3 < z < fl + 2.5:
            return rid
    return None


def world_footprint(o):
    """Retângulo orientado (4 cantos, coordenadas do Blender) do objeto em planta."""
    mw = o.matrix_world
    bb = [mw @ Vector(c) for c in o.bound_box]
    zs = [v.z for v in bb]
    pts = [(v.x, v.y) for v in bb if abs(v.z - min(zs)) < 1e-4][:4]
    if len(pts) < 4:
        pts = [(v.x, v.y) for v in bb[:4]]
    # ordena em volta do centro
    cx, cy = sum(p[0] for p in pts) / 4, sum(p[1] for p in pts) / 4
    pts.sort(key=lambda p: math.atan2(p[1] - cy, p[0] - cx))
    return pts, min(zs), max(zs)


COLLIDE_FURN = {"desk", "sofa_frame", "coffee", "meeting_table", "direcao_table", "planter_box", "pot", "pot_big", "pot_light",
                "front_planters", "modern_arm_chair_01", "videowall", "direcao_shelf", "totem"}
SEGS = {0: [], 1: []}


def seg(level, a, b):
    SEGS[level].append([round(a[0], 3), round(-a[1], 3), round(b[0], 3), round(-b[1], 3)])   # three: (x, z = -y)


def poly_segs(level, pts, closed=True, skip=None):
    n = len(pts)
    for i in range(n if closed else n - 1):
        a, b = pts[i], pts[(i + 1) % n]
        if skip and skip((a[0] + b[0]) / 2, (a[1] + b[1]) / 2):
            continue
        seg(level, a, b)


for o in COLL["furn"].objects:
    if o.type == "MESH" and base(o) in COLLIDE_FURN:
        pts, z0, z1 = world_footprint(o)
        lvl = 1 if z0 > ML - 0.3 else 0
        if z1 - z0 > 0.25:
            poly_segs(lvl, pts)
# paredes do perímetro (os dois níveis)
for lvl in (0, 1):
    poly_segs(lvl, [(X0 + 0.05, Y0 + 0.05), (X1 - 0.05, Y0 + 0.05), (X1 - 0.05, Y1 - 0.05), (X0 + 0.05, Y1 - 0.05)])
    for cx, cy in G["COLS"]:
        poly_segs(lvl, [(cx - 0.3, cy - 0.3), (cx + 0.3, cy - 0.3), (cx + 0.3, cy + 0.3), (cx - 0.3, cy + 0.3)])
# salas de vidro (com o vão real da porta: os trechos sem vidro no glass_room do look-dev)
DOORS = {}
for rid, (x0, y0, x1, y1), r, door, lvl in (("automacao", RA, 1.6, (-5.3, -1.0, 1.0), 0), ("ia-dados", RD, 1.4, (7.1, 0.6, 1.0), 0),
                                           ("direcao", (DX0, DY0, DX1, DY1), 1.8, (DX1, 6.2, 1.0), 1)):
    path = [(p[0], p[1]) for p in G["rrect"](x0, y0, x1, y1, r, 9, 0.95)]
    gap = []
    for i in range(len(path)):
        a, b = path[i], path[(i + 1) % len(path)]
        if math.hypot((a[0] + b[0]) / 2 - door[0], (a[1] + b[1]) / 2 - door[1]) < door[2] / 2:
            gap += [a, b]
    gx, gy = sum(p[0] for p in gap) / len(gap), sum(p[1] for p in gap) / len(gap)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    L = math.hypot(cx - gx, cy - gy)
    DOORS[rid] = {"door": (gx, gy), "inside": (gx + (cx - gx) / L * 1.0, gy + (cy - gy) / L * 1.0), "z": 0.0 if lvl == 0 else ML}
    poly_segs(lvl, path, skip=lambda mx, my, d=door: math.hypot(mx - d[0], my - d[1]) < d[2] / 2)
# canteiro e totem (térreo)
PCX, PCY, PR = G["PCX"], G["PCY"], G["PR"]
poly_segs(0, [(PCX + (PR + 0.05) * math.cos(2 * math.pi * i / 28), PCY + (PR + 0.05) * math.sin(2 * math.pi * i / 28)) for i in range(28)])
# guarda-corpo do mezanino (com o vão da escada)
poly_segs(1, G["offset_path"](G["edge_d"], 0.14), closed=False, skip=G["stair_gap"])
# escada: laterais (nos dois níveis) e o vão por baixo dela no térreo
ST_TOP, ST_ANG, ST_X0, ST_X1, ST_YBOT, TREAD = (G[k] for k in ("ST_TOP", "ST_ANG", "ST_X0", "ST_X1", "ST_YBOT", "TREAD"))
ST_V0 = ST_YBOT - TREAD


def stair_world(u, v):
    c, s = math.cos(ST_ANG), math.sin(ST_ANG)
    return ST_TOP[0] + u * c - v * s, ST_TOP[1] + u * s + v * c


for lvl in (0, 1):
    for u in (ST_X0 - 0.05, ST_X1 + 0.05):
        seg(lvl, stair_world(u, ST_V0 + 0.2), stair_world(u, 0.0))
seg(0, stair_world(ST_X0 - 0.05, -2.2), stair_world(ST_X1 + 0.05, -2.2))       # não passa por baixo da escada

# assentos (cadeiras) por sala e pessoas do look-dev
SEATS = []
for o in COLL["furn"].objects:
    if base(o) == "chair":
        x, y, z = o.matrix_world.translation
        rid = room_of(x, y, z)
        if rid:
            SEATS.append({"room": rid, "pos": b2t((x, y, z)), "rot": round(o.rotation_euler.z - math.pi, 4),
                          "lead": bool(rid == "automacao" and math.hypot(x + 11.6, y + 5.6) < 0.3)})
SEATS.sort(key=lambda s: (s["room"], s["pos"][0], s["pos"][2]))
AMBIENT = []
for o in COLL["people"].objects:
    x, y, z = o.matrix_world.translation
    if room_of(x, y, z):
        continue                                   # dentro das salas: a página põe as pessoas do registro
    AMBIENT.append({"kind": base(o), "pos": b2t((x, y, z)), "rot": round(o.rotation_euler.z, 4),
                    "alt": bool(o.data.materials and o.data.materials[0].name.startswith("M_figure2"))})
log(f"assentos: {len(SEATS)}, figuras de ambiente: {len(AMBIENT)}, segmentos de colisão: {len(SEGS[0])}+{len(SEGS[1])}")


# ================================================================ 5. UV de cor (metros) e telas
def screen_uv(me):
    """Faces com material de tela (emit_tex) recebem UV 0..1 no plano da tela."""
    if not me.uv_layers:
        me.uv_layers.new(name="UVMap")
    uv = me.uv_layers[0].data
    scr = {i for i, m in enumerate(me.materials) if m and (m.name.startswith("M_scr") or m.name.startswith("M_ui"))}
    if not scr:
        return False
    vs = [me.vertices[me.loops[li].vertex_index].co for p in me.polygons if p.material_index in scr for li in p.loop_indices]
    x0, x1 = min(v.x for v in vs), max(v.x for v in vs)
    z0, z1 = min(v.z for v in vs), max(v.z for v in vs)
    for p in me.polygons:
        for li in p.loop_indices:
            co = me.vertices[me.loops[li].vertex_index].co
            uv[li].uv = ((co.x - x0) / max(1e-6, x1 - x0), (co.z - z0) / max(1e-6, z1 - z0)) if p.material_index in scr else (0.0, 0.0)
    return True


def local_uv(me):
    """UV em metros no espaço da própria malha (projeção pelo eixo dominante), para malhas instanciadas."""
    if not me.uv_layers:
        me.uv_layers.new(name="UVMap")
    uv = me.uv_layers[0].data
    for p in me.polygons:
        n = p.normal
        ax = max(range(3), key=lambda k: abs(n[k]))
        for li in p.loop_indices:
            co = me.vertices[me.loops[li].vertex_index].co
            uv[li].uv = (co.x, co.y) if ax == 2 else ((co.y, co.z) if ax == 0 else (co.x, co.z))


_done = set()
for o in bpy.data.objects:
    if o.type == "MESH" and o.data.name not in _done and not o.data.uv_layers:
        _done.add(o.data.name)
        if not screen_uv(o.data):
            local_uv(o.data)
    elif o.type == "MESH" and o.data.name not in _done:
        _done.add(o.data.name)
        screen_uv(o.data)


# ================================================================ 6. grupos de lightmap
def select_only(objs):
    bpy.context.view_layer.update()
    for o in list(bpy.context.selected_objects) + list(bpy.context.view_layer.objects):
        o.select_set(False)
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]


def make_single(o):
    mw = o.matrix_world.copy()
    if o.data.users > 1:
        o.data = o.data.copy()
    o.parent = None
    o.data.transform(mw)
    o.matrix_world = Matrix.Identity(4)


def move_to(o, cname):
    for c in list(o.users_collection):
        c.objects.unlink(o)
    COLL[cname].objects.link(o)


def join(objs, name, cname):
    for o in objs:
        make_single(o)
        move_to(o, cname)
        G["world_uv"](o, 1.0)
        for uvl in list(o.data.uv_layers)[1:]:
            o.data.uv_layers.remove(uvl)
    if len(objs) > 1:
        select_only(objs)
        assert len(bpy.context.selected_objects) == len(objs), f"seleção errada ao juntar {name}"
        bpy.ops.object.join()
    ob = objs[0] if len(objs) == 1 else bpy.context.view_layer.objects.active
    ob.name = name
    return ob


def cull_hidden(ob):
    """Remove faces que nunca aparecem: fundos apoiados no piso/laje e faces externas das paredes do perímetro."""
    bm_ = bmesh.new()
    bm_.from_mesh(ob.data)
    dead = []
    for f_ in bm_.faces:
        c_, n_ = f_.calc_center_median(), f_.normal
        if n_.z < -0.5 and (abs(c_.z) < 0.015 or abs(c_.z - ML) < 0.015):
            dead.append(f_)
        elif (c_.x < X0 - 0.3 and n_.x < -0.5) or (c_.x > X1 + 0.3 and n_.x > 0.5) or (c_.y > Y1 + 0.3 and n_.y > 0.5) or (c_.y < Y0 - 0.3 and n_.y < -0.5):
            dead.append(f_)
    bmesh.ops.delete(bm_, geom=dead, context="FACES")
    bm_.to_mesh(ob.data)
    bm_.free()


def lightmap_uv(ob, size, planar=None):
    me = ob.data
    lm = me.uv_layers.new(name="Lightmap")
    if planar:
        x0, y0, x1, y1 = planar
        for li, loop in enumerate(me.loops):
            co = me.vertices[loop.vertex_index].co
            lm.data[li].uv = ((co.x - x0) / (x1 - x0), (co.y - y0) / (y1 - y0))
    else:
        margin = 6.0 / size
        me.uv_layers.active = lm
        select_only([ob])
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=margin, area_weight=0.0, scale_to_bounds=False)
        bpy.ops.uv.pack_islands(margin=margin, rotate=True)
        bpy.ops.object.mode_set(mode="OBJECT")
    me.uv_layers.active = me.uv_layers["UVMap"]
    me.uv_layers["UVMap"].active_render = True


def objs_by_base(names, colls=("arch", "furn", "ceil", "front", "ext")):
    out = []
    for c in colls:
        out += [o for o in COLL[c].objects if o.type == "MESH" and base(o) in names]
    return out


# laje: o topo (piso do mezanino) vira um objeto próprio com lightmap planar
_slab = bpy.data.objects["slab"]
make_single(_slab)
_top = _slab.copy()
_top.data = _slab.data.copy()
_top.name = "slab_top"
COLL["arch"].objects.link(_top)
for ob_, keep_top in ((_slab, False), (_top, True)):
    bm_ = bmesh.new()
    bm_.from_mesh(ob_.data)
    bmesh.ops.delete(bm_, geom=[f for f in bm_.faces if (f.material_index == 0) != keep_top], context="FACES")
    bm_.to_mesh(ob_.data)
    bm_.free()
# grama: recorta o plano de 180 m para 120 m (o resto nunca aparece)
_g = bpy.data.objects["ext_grass"]
for v in _g.data.vertices:
    v.co.x = max(-60.0, min(60.0, v.co.x))
    v.co.y = max(-60.0, min(60.0, v.co.y))

SC = 4 if args.preview else 1
LM = args.lm
_ymin_slab = min(p[1] for p in G["SLAB_POLY"])
GROUPS = {
    # chave: (objetos, coleção, (largura, altura), planar, camada)
    "floor0": (["floor"], "arch", (LM, round(LM * (Y1 - Y0) / (X1 - X0))), (X0, Y0, X1, Y1), None),
    "floor1": (["slab_top"], "arch", (LM, round(LM * (Y1 - _ymin_slab) / (X1 - X0))), (X0, _ymin_slab, X1, Y1), None),
    "arch": (["slab", "walls", "columns", "wall_dados", "direcao_roof", "planter", "planter_plinth", "stair_treads",
              "stair_stringers", "stair_landing", "totem"], "arch", (LM, LM), None, None),
    "slats": (["direcao_slats", "ground_slatwall", "upper_slatwalls"], "arch", (LM * 3 // 4, LM * 3 // 4), None, None),
    "ceil": (["ceiling", "ceil_cove_box", "linear_body"], "ceil", (LM // 2, LM // 2), None, "ceiling"),
    "front": (["front_wall"], "front", (LM // 4, LM // 4), None, "front"),
    "furn": (["desk", "sofa_frame", "sofa_seat", "sofa_back", "cushion", "coffee", "pot", "pot_big", "pot_light", "planter_box",
              "front_planters", "rug", "rug_front", "meeting_table", "direcao_table", "direcao_shelf", "books", "pendant_ring",
              "table_pendant", "globe_base"], "furn", (LM, LM), None, None),
    "ext": (["ext_grass", "ext_paving", "ext_paths"], "ext", (LM // 2, LM // 2), (-60.0, -60.0, 60.0, 60.0), None),
}
GROUP_SPP = {"floor0": 1.0, "floor1": 1.0, "arch": 0.75, "slats": 0.6, "furn": 0.75, "ceil": 0.5, "front": 0.5, "ext": 0.5}
VCOL = ["tree_wood", "tree_leaves", "ext_hedges", "ext_bollards", "ext_far_trees"]
LMOBJ = {}
for key, (names, cname, size, planar, layer) in GROUPS.items():
    objs = objs_by_base(names)
    assert objs, f"grupo {key} vazio"
    _fc = {}
    for _o in objs:
        _fc[base(_o)] = _fc.get(base(_o), 0) + len(_o.evaluated_get(bpy.context.evaluated_depsgraph_get()).data.polygons)
    log(f"  {key}: faces por peça {sorted(_fc.items(), key=lambda t: -t[1])[:8]}")
    ob = join(objs, "LM_" + key, cname)
    if key in ("arch", "slats", "furn"):
        cull_hidden(ob)
    w, h = max(64, size[0] // SC), max(64, size[1] // SC)
    lightmap_uv(ob, w, planar)
    ob["lm"] = key
    if layer:
        ob["layer"] = layer
    LMOBJ[key] = (ob, w, h)
    log(f"grupo {key}: {len(objs)} objetos, {len(ob.data.polygons)} faces, lightmap {w}x{h}")
    for _k, (_o, _w, _h) in LMOBJ.items():
        try:
            _o.name
        except ReferenceError:
            log(f"ERRO: o objeto do grupo {_k} sumiu depois do grupo {key}")
VOBJ = [o for o in bpy.data.objects if o.type == "MESH" and (base(o) in VCOL or o.name.startswith("exttree_"))]
for o in VOBJ:
    make_single(o)
    o["vc"] = 1
# sebes: caixas longas com poucos vértices espalhariam a luz de um balizador pela sebe inteira; corta a cada 0,5 m
_h = bpy.data.objects["ext_hedges"]
_bm = bmesh.new()
_bm.from_mesh(_h.data)
for _ax in (0, 1):
    _lo = min(v.co[_ax] for v in _bm.verts)
    _hi = max(v.co[_ax] for v in _bm.verts)
    for _c in np.arange(math.floor(_lo) + 0.25, _hi, 0.5):
        _no = (1.0, 0.0, 0.0) if _ax == 0 else (0.0, 1.0, 0.0)
        _co = (_c, 0.0, 0.0) if _ax == 0 else (0.0, _c, 0.0)
        bmesh.ops.bisect_plane(_bm, geom=_bm.verts[:] + _bm.edges[:] + _bm.faces[:], plane_co=_co, plane_no=_no)
_bm.to_mesh(_h.data)
_bm.free()
log(f"sebes subdivididas: {len(_h.data.vertices)} vértices")


# ================================================================ 7. bake HDR (float) + denoiser
def denoise(img, w, h):
    """Denoiser OIDN do Cycles aplicado ao lightmap (plano emissivo numa câmera ortográfica)."""
    sc = bpy.data.scenes.new("dn")
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 1
    sc.cycles.use_denoising = True
    sc.cycles.denoiser = "OPENIMAGEDENOISE"
    sc.cycles.denoising_input_passes = "RGB"
    sc.cycles.denoising_prefilter = "NONE"
    sc.cycles.filter_width = 0.01
    sc.render.use_compositing = False
    sc.render.use_sequencer = False
    sc.view_settings.view_transform = "Standard"
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = w, h, 100
    sc.render.image_settings.file_format = "OPEN_EXR"
    sc.render.image_settings.color_depth = "32"
    ax, ay = (1.0, h / w) if w >= h else (w / h, 1.0)
    me = bpy.data.meshes.new("dnplane")
    me.from_pydata([(-ax, -ay, 0), (ax, -ay, 0), (ax, ay, 0), (-ax, ay, 0)], [], [(0, 1, 2, 3)])
    uvl = me.uv_layers.new(name="UVMap")
    for i, uvv in enumerate([(0, 0), (1, 0), (1, 1), (0, 1)]):
        uvl.data[i].uv = uvv
    m = bpy.data.materials.new("dnmat")
    nt = m.node_tree
    nt.nodes.clear()
    ti = nt.nodes.new("ShaderNodeTexImage")
    ti.image = img
    ti.interpolation = "Closest"
    em = nt.nodes.new("ShaderNodeEmission")
    o_ = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(ti.outputs[0], em.inputs[0])
    nt.links.new(em.outputs[0], o_.inputs[0])
    me.materials.append(m)
    p = bpy.data.objects.new("dnplane", me)
    sc.collection.objects.link(p)
    cd = bpy.data.cameras.new("dncam")
    cd.type = "ORTHO"
    cd.ortho_scale = 2
    co = bpy.data.objects.new("dncam", cd)
    co.location = (0, 0, 5)
    sc.collection.objects.link(co)
    sc.camera = co
    sc.world = bpy.data.worlds.new("dnw")
    path = os.path.join(CACHE, f"dn_{img.name}.exr")
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True, scene=sc.name)
    res = bpy.data.images.load(path)
    px = np.empty(w * h * 4, np.float32)
    res.pixels.foreach_get(px)
    bpy.data.images.remove(res)
    bpy.data.scenes.remove(sc)
    return px.reshape(h, w, 4)


def bake_lightmap(key):
    ob, w, h = LMOBJ[key]
    img = bpy.data.images.new("bake_" + key, w, h, float_buffer=True)
    added = []
    for slot in ob.material_slots:
        m = slot.material
        n = m.node_tree.nodes.new("ShaderNodeTexImage")
        n.image = img
        m.node_tree.nodes.active = n
        added.append((m, n))
    ob.data.uv_layers.active = ob.data.uv_layers["Lightmap"]
    select_only([ob])
    SCN.cycles.samples = max(4, round(args.samples * GROUP_SPP.get(key, 1.0)) // (4 if args.preview else 1))
    SCN.render.bake.margin = 8
    SCN.render.bake.margin_type = "EXTEND"
    t = time.time()
    raw = np.zeros(w * h * 4, np.float32)
    for _try in range(2):
        bpy.ops.object.bake(type="DIFFUSE", pass_filter={"DIRECT", "INDIRECT"}, use_clear=True, margin=8, target="IMAGE_TEXTURES")
        img.pixels.foreach_get(raw)
        if float(raw.max()) > 0.0:
            break
        # o 1º bake logo depois de um render de teste pode voltar vazio (estado do Cycles): repete uma vez
        log(f"AVISO: bake {key} voltou vazio; repetindo")
    dn = denoise(img, w, h)
    np.save(os.path.join(CACHE, f"lm_{key}.npy"), np.flipud(dn[..., :3]).astype(np.float16))   # linha 0 = topo (glTF)
    log(f"bake {key} {w}x{h} {SCN.cycles.samples}spp em {time.time() - t:.0f}s; máx {float(dn[..., :3].max()):.1f}, "
        f"mediana {float(np.median(dn[..., :3])):.3f}")
    for m, n in added:
        m.node_tree.nodes.remove(n)
    ob.data.uv_layers.active = ob.data.uv_layers["UVMap"]


def bake_vertex(objs):
    for o in objs:
        ca = o.data.color_attributes.new("LM", "FLOAT_COLOR", "POINT")
        o.data.color_attributes.active_color = ca
    select_only(objs)
    SCN.cycles.samples = max(8, args.vsamples // (4 if args.preview else 1))
    # os cantos dos cartões de folhas caem em pixels transparentes (o bake daria zero): durante este bake os cartões
    # usam um material opaco da mesma cor média
    opaque = G["flat"]("M_leafcard_bake", (0.06, 0.11, 0.035), 0.6)
    swapped = []
    cards = [o for o in objs if o.name.startswith("exttree_") and o.name.endswith("_cards")]
    for o in cards:                       # folhas são translúcidas: os cartões não fazem sombra uns nos outros neste bake
        o.visible_shadow = False
    for o in objs:
        for slot in o.material_slots:
            if slot.material == M["leafcard"]:
                swapped.append((slot, slot.material))
                slot.material = opaque
    t = time.time()
    bpy.ops.object.bake(type="DIFFUSE", pass_filter={"DIRECT", "INDIRECT"}, target="VERTEX_COLORS")
    for slot, m in swapped:
        slot.material = m
    for o in cards:
        o.visible_shadow = True
    out = {}
    for o in objs:
        px = np.empty(len(o.data.vertices) * 4, np.float32)
        o.data.color_attributes["LM"].data.foreach_get("color", px)
        out[o.name] = px.reshape(-1, 4)[:, :3]
    np.savez_compressed(os.path.join(CACHE, "vcol.npz"), **out)
    allv = np.concatenate(list(out.values()))
    log(f"bake por vértice: {len(objs)} objetos, {len(allv)} vértices em {time.time() - t:.0f}s; p99 {float(np.percentile(allv, 99)):.2f}")


# o que não existe no navegador da mesma forma fica fora do bake: placas das salas (viram placas que olham para a câmera)
# e as figuras do look-dev (a página põe as pessoas do registro nos assentos)
HIDE_IN_BAKE = [o for o in COLL["text"].objects if o.name.startswith(("sign_", "txt_", "txts_")) and not o.name.startswith("txt_totem")
                and not o.name.startswith("txt_logo")]
for o in HIDE_IN_BAKE:
    o.hide_render = True
COLL["people"].hide_render = True
only = {k.strip() for k in args.only.split(",") if k.strip()}
if not args.no_bake:
    for key in LMOBJ:
        if not only or key in only:
            bake_lightmap(key)
    if not only or "vcol" in only:
        bake_vertex(VOBJ)
# cores por vértice gravadas (do bake atual ou de um anterior)
VC = dict(np.load(os.path.join(CACHE, "vcol.npz")))
VSCALE = 8.0
for o in VOBJ:
    if o.name in VC and len(VC[o.name]) == len(o.data.vertices):
        if "LM" not in o.data.color_attributes:
            o.data.color_attributes.new("LM", "FLOAT_COLOR", "POINT")
        rgba = np.ones((len(o.data.vertices), 4), np.float32)
        rgba[:, :3] = np.clip(VC[o.name] / VSCALE, 0, 1)                 # exportado em 0..1; a página multiplica por VSCALE
        o.data.color_attributes["LM"].data.foreach_set("color", rgba.ravel())
        o.data.color_attributes.active_color = o.data.color_attributes["LM"]
    else:
        log(f"AVISO: sem cor por vértice para {o.name}")
for o in HIDE_IN_BAKE:
    o.hide_render = False
COLL["people"].hide_render = False


# ================================================================ 8. panorama 360° do átrio (Cycles) para comparação
if args.pano:
    cam_w, _f, _c, _e = CAMS["walk"]
    expo = cam_expo("walk")
    loc = cam_w.matrix_world.translation.copy()
    tgt = Vector((4.6, 0.6, 2.2))
    yaw = math.atan2(-(tgt.x - loc.x), tgt.y - loc.y)
    cd = bpy.data.cameras.new("pano")
    cd.type = "PANO"
    try:
        cd.panorama_type = "EQUIRECTANGULAR"
    except Exception:
        cd.cycles.panorama_type = "EQUIRECTANGULAR"
    co = bpy.data.objects.new("pano", cd)
    co.location = loc
    co.rotation_euler = (math.pi / 2, 0, yaw)
    COLL["misc"].objects.link(co)
    SCN.camera = co
    SCN.view_settings.exposure = expo
    SCN.render.resolution_x, SCN.render.resolution_y, SCN.render.resolution_percentage = args.pano, args.pano // 2, 100
    SCN.cycles.samples = args.pano_samples
    SCN.cycles.use_denoising = True
    SCN.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    SCN.render.image_settings.file_format = "JPEG"
    SCN.render.image_settings.quality = 90
    SCN.render.filepath = os.path.join(CACHE, "atrio360.jpg")
    t = time.time()
    bpy.ops.render.render(write_still=True)
    log(f"panorama {args.pano}px {args.pano_samples}spp em {time.time() - t:.0f}s; yaw {yaw:.3f}")
    PANO = {"file": "atrio360.jpg", "pos": b2t(loc), "yaw": round(yaw, 4), "exposure": expo}
else:
    PANO = {"file": "atrio360.jpg", "pos": b2t(CAMS["walk"][0].matrix_world.translation), "yaw": -0.4769, "exposure": cam_expo("walk")}

if args.no_export:
    log("fim (sem exportação)")
    sys.exit(0)


# ================================================================ 9. LUT do tone mapping (AgX + look do Blender, exposição 0)
def make_lut(path, n=33):
    lo, hi = -12.47393, 12.5260688117
    vals = 2.0 ** (lo + np.linspace(0.0, 1.0, n) * (hi - lo))
    img = bpy.data.images.new("lut", n * n, n, float_buffer=True)
    px = np.ones((n, n * n, 4), np.float32)
    for b in range(n):
        for g in range(n):
            px[g, b * n:(b + 1) * n, 0] = vals
            px[g, b * n:(b + 1) * n, 1] = vals[g]
            px[g, b * n:(b + 1) * n, 2] = vals[b]
    img.pixels.foreach_set(px.ravel())
    SCN.view_settings.exposure = 0.0
    SCN.render.image_settings.file_format = "PNG"
    SCN.render.image_settings.color_depth = "16"
    SCN.render.image_settings.color_mode = "RGB"
    img.save_render(path, scene=SCN)
    SCN.render.image_settings.color_depth = "8"
    log(f"LUT AgX ({SCN.view_settings.look}) gravada: {path}")


make_lut(os.path.join(CACHE, "agx_lut16.png"))


# ================================================================ 10. materiais: manifesto para a página + materiais simples no GLB
def lin(c):
    return [round(float(v), 4) for v in c[:3]]


EMIT_EVAL = {}


def emit_rgb(m):
    """Cor linear (já com a intensidade) de um emissor cuja cor vem de nós (ex.: corpo negro da luz final).
    Renderiza um plano com o material numa cena à parte (câmera ortográfica, 8x8 px, sem tone mapping)."""
    if m.name in EMIT_EVAL:
        return EMIT_EVAL[m.name]
    sc = bpy.data.scenes.new("emit_eval")
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 1
    sc.cycles.use_denoising = False
    sc.cycles.filter_width = 0.01
    sc.render.use_compositing = False
    sc.render.use_sequencer = False
    sc.view_settings.view_transform = "Standard"
    sc.render.resolution_x = sc.render.resolution_y = 8
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "OPEN_EXR"
    sc.render.image_settings.color_depth = "32"
    me = bpy.data.meshes.new("emit_plane")
    me.from_pydata([(-2, -2, 0), (2, -2, 0), (2, 2, 0), (-2, 2, 0)], [], [(0, 1, 2, 3)])
    me.materials.append(m)
    p = bpy.data.objects.new("emit_plane", me)
    sc.collection.objects.link(p)
    cd = bpy.data.cameras.new("emit_cam")
    cd.type = "ORTHO"
    cd.ortho_scale = 1
    co = bpy.data.objects.new("emit_cam", cd)
    co.location = (0, 0, 3)
    sc.collection.objects.link(co)
    sc.camera = co
    sc.world = bpy.data.worlds.new("emit_w")
    path = os.path.join(CACHE, f"emit_{m.name}.exr")
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True, scene=sc.name)
    res = bpy.data.images.load(path)
    px = np.empty(8 * 8 * 4, np.float32)
    res.pixels.foreach_get(px)
    bpy.data.images.remove(res)
    bpy.data.scenes.remove(sc)
    bpy.data.objects.remove(p)
    bpy.data.objects.remove(co)
    rgb = [float(v) for v in px.reshape(8, 8, 4)[4, 4, :3]]
    EMIT_EVAL[m.name] = rgb
    return rgb


def describe(m):
    nt = m.node_tree
    nodes = nt.nodes
    if m.name == "M_floor":
        return {"kind": "floor", "rough": list(FLOOR_ROUGH), "tile": 6.0}
    if m.name == "M_leafcard":
        return {"kind": "leafcard"}
    em = node_of(m, "EMISSION")
    if em and not node_of(m, "BSDF_PRINCIPLED"):
        if em.inputs["Color"].is_linked:            # luz final: cor de corpo negro (nó Blackbody) — avalia no Cycles
            rgb = emit_rgb(m)
            s_ = max(max(rgb), 1e-6)
            return {"kind": "emit", "color": [round(v / s_, 4) for v in rgb], "strength": round(s_, 4)}
        return {"kind": "emit", "color": lin(em.inputs["Color"].default_value), "strength": em.inputs["Strength"].default_value}
    if node_of(m, "BSDF_TRANSPARENT"):
        ma = node_of(m, "MATH")
        return {"kind": "glass", "tint": lin(node_of(m, "BSDF_TRANSPARENT").inputs[0].default_value),
                "refl": round(ma.inputs[2].default_value + 0.04, 3)}
    if node_of(m, "BSDF_TRANSLUCENT"):
        p = node_of(m, "BSDF_PRINCIPLED")
        return {"kind": "leaf", "color": lin(p.inputs["Base Color"].default_value)}
    p = node_of(m, "BSDF_PRINCIPLED")
    if node_of(m, "TEX_NOISE"):
        ramp = node_of(m, "VALTORGB")
        c1, c2 = ramp.color_ramp.elements[0].color, ramp.color_ramp.elements[1].color
        return {"kind": "flat", "color": [round((a + b) / 2, 4) for a, b in zip(c1[:3], c2[:3])], "rough": p.inputs["Roughness"].default_value, "metal": 0.0}
    texs = [n for n in nodes if n.type == "TEX_IMAGE" and n.image]
    if p.inputs["Emission Strength"].default_value > 0 and texs:
        return {"kind": "emit_tex", "src": bpy.path.abspath(texs[0].image.filepath), "strength": p.inputs["Emission Strength"].default_value}
    if texs:
        diff = [t for t in texs if "_diff_" in os.path.basename(t.image.filepath)][0]
        tid = os.path.basename(os.path.dirname(bpy.path.abspath(diff.image.filepath)))
        sc = node_of(m, "VECT_MATH", lambda n: n.operation == "SCALE")
        mul = node_of(m, "VECT_MATH", lambda n: n.operation == "MULTIPLY")
        hs = node_of(m, "HUE_SAT")
        mr = node_of(m, "MAP_RANGE")
        bump = node_of(m, "BUMP")
        d = {"kind": "pbr", "tid": tid, "size": round(1.0 / sc.inputs["Scale"].default_value, 4) if sc else 1.0,
             "tint": lin(mul.inputs[1].default_value) if mul else [1, 1, 1], "sat": round(hs.inputs["Saturation"].default_value, 3) if hs else 1.0,
             "metal": p.inputs["Metallic"].default_value, "coat": p.inputs["Coat Weight"].default_value,
             "bump": round(bump.inputs["Strength"].default_value, 3) if bump else 0.0}
        if mr:
            d["rough"] = [mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value]
            d["roughFrom"] = [mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value]
        else:
            d["roughConst"] = p.inputs["Roughness"].default_value
        return d
    return {"kind": "flat", "color": lin(p.inputs["Base Color"].default_value), "rough": round(p.inputs["Roughness"].default_value, 3),
            "metal": p.inputs["Metallic"].default_value, "coat": p.inputs["Coat Weight"].default_value}


# texto do logotipo e do totem vira malha; as placas das salas são desenhadas pela página (olham para a câmera)
for o in list(COLL["text"].objects):
    if o in HIDE_IN_BAKE:
        bpy.data.objects.remove(o, do_unlink=True)
_fonts = [o for o in COLL["text"].objects if o.type == "FONT"]
if _fonts:
    select_only(_fonts)
    bpy.ops.object.convert(target="MESH")
for o in COLL["text"].objects:
    if o.type == "MESH":
        make_single(o)
        o["emit"] = 1

# protótipos das figuras (a página instancia as pessoas a partir deles)
PROTO_OBJS = []
for k, src in G["PROTO"].items():
    if k.startswith("fig_") and not FINAL:          # na luz final (E3) as pessoas são os funcionários Rocketbox
        o = bpy.data.objects.new("proto_" + k, src.data)
        COLL["misc"].objects.link(o)
        o["proto"] = k
        PROTO_OBJS.append(o)

EXPORT = []
for cname in ("arch", "ceil", "front", "glass", "frame", "led", "furn", "ext", "text"):
    EXPORT += [o for o in COLL[cname].objects if o.type == "MESH" and len(o.data.polygons)]
EXPORT += PROTO_OBJS
HQ_PLANTS = ("anthurium_botany_01", "calathea_orbifolia_01", "fern_02", "shrub_02", "pachira_aquatica_01", "potted_plant_01",
             "potted_plant_02")
HQ_DOORS = [(X0, -9.5), (X1, -9.5)]             # o mesmo vão do hq_build.py (CORE_DOORS): 2,1 m de largura, 2,6 m de altura
if args.hq:
    # R7 (desempenho): o jardim em volta e as plantas da Poly Haven não vão no scene.glb (a página os descartava)
    EXPORT = [o for o in EXPORT if not (o.name.startswith(HQ_PLANTS) or (o.users_collection and o.users_collection[0] == COLL["ext"]))]
    for _nm in ("facade_glass", "facade_frame"):
        _o = bpy.data.objects.get(_nm)
        if not _o:
            continue
        make_single(_o)
        _bm = bmesh.new()
        _bm.from_mesh(_o.data)
        for _co, _no in (((0, 0, 2.7), (0, 0, 1)), ((0, -9.5 - 1.05, 0), (0, 1, 0)), ((0, -9.5 + 1.05, 0), (0, 1, 0))):
            bmesh.ops.bisect_plane(_bm, geom=_bm.verts[:] + _bm.edges[:] + _bm.faces[:], plane_co=_co, plane_no=_no)
        _dead = [f for f in _bm.faces if any(abs(f.calc_center_median().x - dx) < 0.35 and abs(f.calc_center_median().y - dy) < 1.05
                                             and f.calc_center_median().z < 2.7 for dx, dy in HQ_DOORS)]
        bmesh.ops.delete(_bm, geom=_dead, context="FACES")
        _bm.to_mesh(_o.data)
        _bm.free()
        log(f"--hq: {_nm} sem {len(_dead)} faces nas portas leste/oeste")
MATS = {}
for o in EXPORT:
    for s in o.material_slots:
        if s.material and s.material.name.startswith(("M_", "E_")) and s.material.name not in MATS:
            MATS[s.material.name] = describe(s.material)
log(f"materiais próprios: {len(MATS)}")
# UV só onde há textura (folhas, perfis, LEDs e figuras não precisam de TEXCOORD_0)
NEED_UV = {"pbr", "floor", "emit_tex", "leafcard"}
_seen = set()
for o in EXPORT:
    me = o.data
    if me.name in _seen or o.get("lm"):
        continue
    _seen.add(me.name)
    mats = [m for m in me.materials if m]
    if mats and all(m.name in MATS and MATS[m.name]["kind"] not in NEED_UV for m in mats):
        for uvl in list(me.uv_layers):
            me.uv_layers.remove(uvl)

# camadas e marcas para a página
for o in EXPORT:
    if o.users_collection and o.users_collection[0] == COLL["ceil"]:
        o["layer"] = "ceiling"
    if o.users_collection and o.users_collection[0] == COLL["front"]:
        o["layer"] = "front"
    for rid, pre in (("automacao", "room_automacao_"), ("ia-dados", "room_dados_"), ("direcao", "room_direcao_")):
        if o.name.startswith(pre):
            o["room"] = rid

# imagens dos modelos da Poly Haven: no máximo 512 px dentro do GLB
for img in bpy.data.images:
    if img.users and img.size[0] > 512 and not img.name.startswith(("bake_", "lut", "leafcard")):
        if any(img.name.startswith(t) for t in ("scr_", "ui_")):
            continue
        img.scale(512, max(1, round(512 * img.size[1] / img.size[0])))

# materiais próprios viram materiais simples (a página monta os de verdade pelo manifesto)
for name in MATS:
    m = bpy.data.materials[name]
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    p = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(p.outputs[0], out.inputs[0])
    c = MATS[name].get("color") or MATS[name].get("tint") or [0.5, 0.5, 0.5]
    p.inputs["Base Color"].default_value = (*c[:3], 1.0)

for o in EXPORT:                     # os pais vazios (pivô da escada, raiz do sofá) não vão para o GLB
    if o.parent:
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = mw
select_only(EXPORT)
glb = os.path.join(CACHE, "scene_raw.glb")          # pack_phase1b.py quantiza e grava em --out
bpy.ops.export_scene.gltf(
    filepath=glb, export_format="GLB", use_selection=True, export_apply=True, export_extras=True,
    export_texcoords=True, export_normals=True, export_cameras=False, export_lights=False,
    export_image_format="WEBP", export_image_quality=80, export_yup=True, export_materials="EXPORT",
    export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_active_vertex_color_when_no_material=False,
)
log(f"GLB: {os.path.getsize(glb) / 1e6:.2f} MB, {len(EXPORT)} objetos")


# ================================================================ 11. data.json
def cam_json(key, view_offset=True):
    cam = CAMS[key][0]
    mw = cam.matrix_world
    pos = mw.translation
    fwd = mw.to_3x3() @ Vector((0, 0, -1))
    tgt = pos + fwd * 10.0
    return {"pos": b2t(pos), "target": b2t(tgt), "fov": round(math.degrees(cam.data.angle_y), 3),
            "shiftY": round(cam.data.shift_y, 4) if view_offset else 0.0, "exposure": cam_expo(key)}


ST_T = G["ST_TOP"]
DATA = {
    "meta": {"built": time.strftime("%Y-%m-%d %H:%M"), "preview": args.preview, "samples": args.samples, "lm": args.lm, "mood": args.mood,
             "whiteBalance": SCN.view_settings.white_balance_temperature if SCN.view_settings.use_white_balance else None,
             "ml": ML, "ceil": H_CEIL, "bounds": [X0, Y0, X1, Y1], "vscale": VSCALE, "look": SCN.view_settings.look,
             "units": "metros; coordenadas three.js (Y para cima, Z = -Y do Blender)"},
    "cameras": {"overview": cam_json("over"), "reference": cam_json("ref"), "walk": cam_json("walk"), "room": cam_json("room"),
                "closeup": {"pos": b2t((-6.5, -21.0, 9.5)), "target": b2t((0.8, -2.0, 2.0)), "fov": 44.0, "shiftY": 0.0, "exposure": 1.5}},
    "exposure": {"overview": cam_expo("over"), "reference": cam_expo("ref"), "walk": cam_expo("walk"), "room": cam_expo("room"), "closeup": 1.5},
    "rooms": [
        {"id": "automacao", "label": "Automação & Tecnologia", "sub": "", "box": list(RA), "floor": 0.0, "kind": "code",
         "sign": b2t((-9.3, -6.05, 2.75)), "enter": b2t((*DOORS["automacao"]["inside"], 0.0)), "door": b2t((*DOORS["automacao"]["door"], 0.0)), "signW": 3.4},
        {"id": "ia-dados", "label": "Dados & IA", "sub": "", "box": list(RD), "floor": 0.0, "kind": "db",
         "sign": b2t((9.9, -5.15, 2.75)), "enter": b2t((*DOORS["ia-dados"]["inside"], 0.0)), "door": b2t((*DOORS["ia-dados"]["door"], 0.0)), "signW": 2.4},
        {"id": "direcao", "label": "Direção", "sub": "Fundadores · Chief of Staff", "box": [DX0, DY0, DX1, DY1], "floor": ML, "kind": "people",
         "sign": b2t((-0.6, DY0 - 0.05, ML + 2.65)), "enter": b2t((*DOORS["direcao"]["inside"], ML)), "door": b2t((*DOORS["direcao"]["door"], ML)), "signW": 3.0},
    ],
    "seats": SEATS,
    "ambient": AMBIENT,
    "walk": {"eye": 1.62, "radius": 0.3, "segs": SEGS, "slab": [b2t((x, y, ML)) for x, y in G["SLAB_POLY"]],
             "stair": {"top": [ST_T[0], ST_T[1]], "ang": ST_ANG, "u": [ST_X0 - 0.05, ST_X1 + 0.05], "v": [ST_V0, 0.0], "landing": [0.0, 1.4],
                       "ml": ML, "note": "coordenadas do Blender (x, y); a página converte"},
             "start": cam_json("walk")["pos"]},
    "probes": {"atrio": b2t((1.0, -6.0, 1.7)), "automacao": b2t((-9.6, -2.4, 1.5)), "ia-dados": b2t((10.0, -1.5, 1.5)),
               "sob-mezanino": b2t((-2.4, 6.0, 1.5)), "mezanino-esq": b2t((-9.0, -1.0, ML + 1.5)),
               "direcao": b2t((0.3, 5.6, ML + 1.5)), "mezanino-dir": b2t((10.5, 3.0, ML + 1.5)),
               "exterior": b2t((0.0, -40.0, 6.0))},
    "totem": {"pos": b2t((G["TOTEM"][0], G["TOTEM"][1], 1.1)), "size": [1.3, 2.3, 0.25]},
    "pano": PANO,
    "materials": MATS,
    "lightmaps": {k: {"w": w, "h": h} for k, (_o, w, h) in LMOBJ.items()},
}
with open(os.path.join(CACHE, "data_raw.json"), "w") as f:
    json.dump(DATA, f, ensure_ascii=False, indent=1)
log("fim da exportação; rode pack_phase1b.py")
