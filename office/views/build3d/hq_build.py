"""E5b (T-0032): a sede completa a partir da planta aprovada (layout.json do T-0029), por zonas.

Parte 1 (esta rodada): a CASCA (piso, forro, fachadas, circulação, blocos de apoio, as salas de todas as zonas com
vidro e porta, terreno em volta) e a ALA DE TECNOLOGIA mobiliada (9 salas + sala do diretor, com a identidade da v3).
O coração (trecho atual: átrio, mezanino, Direção, Desenvolvimento e Dados & IA) fica como está: ele continua vindo do
scene.glb da E3; aqui ele só entra na cena para fazer sombra e rebater luz nas áreas novas (não é exportado de novo).

Python com bpy (Blender 5.x). Usa a cena e as funções do look-dev (build_phase1b.py, luz final) para ter os mesmos
materiais, móveis e luz. Faz o bake HDR por grupo (mesma receita do export_phase1b.py), exporta um GLB por zona e o
data_raw.json da sede; hq_pack.py (Python do sistema) codifica e grava em office/views/prototype/phase1b/hq/.

Uso:
    $PY hq_build.py --assets <assets> --cache <rascunho> --layout <layout.json> [--lm 2048] [--samples 64] [--preview]
        [--test-render over] [--test-only] [--no-bake]
    python3 hq_pack.py --cache <rascunho> --out office/views/prototype/phase1b/hq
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
ap.add_argument("--cache", required=True)
ap.add_argument("--lookdev-cache", default="")
ap.add_argument("--layout", required=True, help="layout.json aprovado (T-0029)")
ap.add_argument("--lm", type=int, default=2048)
ap.add_argument("--samples", type=int, default=64)
ap.add_argument("--preview", action="store_true", help="lightmaps 1/4 e poucas amostras")
ap.add_argument("--no-bake", action="store_true")
ap.add_argument("--only", default="")
ap.add_argument("--test-render", default="", help="renders Cycles de teste (over,tec,tec_in,dir)")
ap.add_argument("--test-width", type=int, default=960)
ap.add_argument("--test-samples", type=int, default=24)
ap.add_argument("--test-only", action="store_true")
ap.add_argument("--chair-faces", type=int, default=1800)
ap.add_argument("--agents", default=os.path.join(HERE, "..", "prototype", "phase1b", "agents.json"),
                help="pessoas por sala (office --data-out): mesas = max(planta, pessoas + 1)")
args = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
CACHE = os.path.abspath(args.cache)
os.makedirs(CACHE, exist_ok=True)
T0 = time.time()


def log(*a):
    print(f"[hq {time.time() - T0:7.1f}s]", *a, flush=True)


# ================================================================ 1. cena do look-dev (luz final) + funções
_argv = sys.argv
sys.argv = [os.path.join(HERE, "build_phase1b.py"), "--assets", args.assets, "--out", os.path.join(CACHE, "lookdev"),
            "--cache", args.lookdev_cache or os.path.join(CACHE, "lookdev_cache"), "--cams", "", "--draft", "--mood", "final"]
G = runpy.run_path(sys.argv[0], run_name="build_phase1b")
sys.argv = _argv
SCN = bpy.context.scene
M, COLL, PROTO = G["M"], G["COLL"], G["PROTO"]
mk, add_box, add_cyl, put, place = G["mk"], G["add_box"], G["add_cyl"], G["put"], G["place"]
area_light, line_light, point_light = G["area_light"], G["line_light"], G["point_light"]
K3000, K2700 = G["K3000"], G["K2700"]
G["VEIL"].hide_render = True
log("cena do look-dev montada")

L = json.load(open(args.layout))
B = L["building"]["rect"]
BX0, BY0, BX1, BY1 = B["x0"], B["y0"], B["x1"], B["y1"]
CORE = L["core"]["rect"]
CX0, CY0, CX1, CY1 = CORE["x0"], CORE["y0"], CORE["x1"], CORE["y1"]
WING_H = 3.9                     # forro das alas (laje a 4,2 m; salas com pé-direito livre de 3,65 m)
ROOM_H = 3.65
FASCIA = 4.6
PEOPLE_IN = {}
if os.path.exists(args.agents):                       # um especialista contratado depois da planta ganha mesa sozinho
    for _p in json.load(open(args.agents))["people"]:
        PEOPLE_IN[_p["room"]] = PEOPLE_IN.get(_p["room"], 0) + 1
DEP_NAME = {}
for z in L["zones"]:
    DEP_NAME[z["department"]] = z["name"]


def b2t(v):
    return [round(float(v[0]), 4), round(float(v[2]), 4), round(float(-v[1]), 4)]


def base(o):
    return o.name.split(".")[0]


# o jardim em volta do coração agora é o interior da sede: sai
for o in list(COLL["ext"].objects):
    bpy.data.objects.remove(o, do_unlink=True)
for o in list(bpy.data.objects):
    if o.name.startswith(("exttree_", "ext_")):
        bpy.data.objects.remove(o, do_unlink=True)


# ---------------------------------------------------------------- móveis mais leves para o navegador (mesmas regras do export)
def decimate_mesh(old, ratio, label):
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
    return new


_cr = min(0.4, args.chair_faces / max(1, len(PROTO["chair"].data.polygons)))
PROTO["chair"].data = decimate_mesh(PROTO["chair"].data, _cr, "chair")
for _k, _r in (("desk", 0.22), ("sofa_frame", 0.35), ("sofa_seat", 0.15), ("sofa_back", 0.15), ("cushion", 0.15)):
    PROTO[_k].data = decimate_mesh(PROTO[_k].data, _r, _k)
for _mid, _r in (("modern_arm_chair_01", 0.4), ("pachira_aquatica_01", 0.1)):
    if G["LIB"].get(_mid):
        decimate_mesh(G["LIB"][_mid].data, _r, _mid)
CORE_OBJS = set(bpy.data.objects)
log(f"coração: {len(CORE_OBJS)} objetos (só fazem sombra e rebatem luz; não são exportados)")


# ================================================================ 2. telas próprias de cada sala (sem assets externos)
def paint(name, kind, w=768, h=432, seed=0):
    """Tela emissiva desenhada aqui (numpy): diffs, testes, escudo, diagrama, design, PRs."""
    rng = np.random.default_rng(seed)
    img = np.zeros((h, w, 3), np.float32)
    bg = {"diffs": (0.05, 0.06, 0.07), "prs": (0.06, 0.07, 0.09), "tests": (0.04, 0.07, 0.05), "shield": (0.02, 0.05, 0.10),
          "diagram": (0.03, 0.06, 0.12), "design": (0.10, 0.04, 0.10), "docs": (0.08, 0.07, 0.05)}[kind]
    img[:] = bg

    def rect(x0, y0, x1, y1, c):
        img[max(0, int(y0)):min(h, int(y1)), max(0, int(x0)):min(w, int(x1))] = c
    if kind == "diffs":
        for i in range(30):
            y = 20 + i * 13
            c = [(0.15, 0.55, 0.25), (0.6, 0.18, 0.16), (0.35, 0.37, 0.40)][rng.integers(0, 3)]
            rect(30, y, 30 + rng.integers(120, 640), y + 7, c)
    elif kind == "prs":
        for i in range(8):
            y = 24 + i * 50
            rect(24, y, w - 24, y + 38, (0.13, 0.14, 0.17))
            rect(36, y + 10, 52, y + 28, [(0.2, 0.7, 0.35), (0.65, 0.5, 0.15), (0.35, 0.45, 0.85)][i % 3])
            rect(70, y + 14, 70 + rng.integers(200, 520), y + 24, (0.55, 0.57, 0.6))
    elif kind == "tests":
        for i in range(12):
            for j in range(18):
                ok = rng.random() > 0.03
                rect(30 + j * 40, 30 + i * 32, 30 + j * 40 + 30, 30 + i * 32 + 22, (0.16, 0.62, 0.30) if ok else (0.7, 0.2, 0.18))
    elif kind == "shield":
        yy, xx = np.mgrid[0:h, 0:w]
        cx, cy = w / 2, h / 2
        sh = (np.abs(xx - cx) < 120 * (1 - np.clip((yy - cy - 40) / 130, 0, 1))) & (yy > cy - 150) & (yy < cy + 170)
        img[sh] = (0.12, 0.45, 0.85)
        inner = (np.abs(xx - cx) < 90 * (1 - np.clip((yy - cy - 30) / 120, 0, 1))) & (yy > cy - 120) & (yy < cy + 140)
        img[inner] = (0.05, 0.16, 0.32)
        rect(cx - 12, cy - 60, cx + 12, cy + 60, (0.55, 0.85, 1.0))
        rect(cx - 50, cy - 12, cx + 50, cy + 12, (0.55, 0.85, 1.0))
    elif kind == "diagram":
        boxes = [(80 + (i % 4) * 160, 60 + (i // 4) * 140) for i in range(11)]
        for (x, y) in boxes:
            rect(x, y, x + 110, y + 60, (0.18, 0.42, 0.85))
            rect(x + 6, y + 6, x + 104, y + 54, (0.06, 0.13, 0.28))
        for (x, y) in boxes[:-1]:
            rect(x + 110, y + 28, x + 160, y + 32, (0.4, 0.6, 0.95))
            rect(x + 53, y + 60, x + 57, y + 140, (0.3, 0.5, 0.9))
    elif kind == "design":
        for i in range(9):
            x, y = 40 + (i % 3) * 240, 40 + (i // 3) * 130
            c = [(0.85, 0.30, 0.55), (0.55, 0.30, 0.85), (0.95, 0.65, 0.75), (0.35, 0.25, 0.6)][i % 4]
            rect(x, y, x + 200, y + 100, c)
            rect(x + 14, y + 70, x + 120, y + 84, (0.95, 0.92, 0.95))
    elif kind == "docs":
        for i in range(14):
            rect(40, 30 + i * 28, 40 + rng.integers(300, 680), 30 + i * 28 + 10, (0.7, 0.62, 0.48))
    im = bpy.data.images.new(name, w, h, alpha=False)
    px = np.ones((h, w, 4), np.float32)
    px[..., :3] = img[::-1]
    im.pixels.foreach_set(px.ravel())
    path = os.path.join(CACHE, name + ".png")
    im.filepath_raw = path
    im.file_format = "PNG"
    im.save()
    return bpy.data.images.load(path, check_existing=True)


SCREENS = {}


def screen_mat(kind, strength=3.2, seed=0):
    key = f"{kind}_{seed}"
    if key not in SCREENS:
        if kind in ("kanban", "kanban_dark", "chart", "panel"):
            img = G["ui_texture"](f"ui_hq_{key}", kind, seed * 7 + 11)
        elif kind in ("code", "dash"):
            img = G["screen_texture"](f"scr_hq_{key}", kind, 768, 432, seed=seed + 20)
        else:
            img = paint(f"scr_hq_{key}", kind, seed=seed)
        SCREENS[key] = G["emit_tex"](f"M_scr_hq_{key}", img, strength)
    return SCREENS[key]


def wall_screen(x, y, rot, kind, w=3.0, h=1.7, z=1.0, seed=0, strength=3.0):
    """Tela de parede (moldura preta + imagem), com a face para a direção rot (0 = para +y)."""
    bm_ = bmesh.new()
    add_box(bm_, -w / 2 - 0.03, -0.05, z - 0.03, w / 2 + 0.03, 0.0, z + h + 0.03, 0)
    add_box(bm_, -w / 2, 0.0, z, w / 2, 0.004, z + h, 1)
    for sx in (-w / 2 + 0.25, w / 2 - 0.25):          # a tela fica num pedestal de aço (nada pendurado no ar)
        add_box(bm_, sx - 0.03, -0.09, 0.0, sx + 0.03, -0.03, z, 0)
        add_box(bm_, sx - 0.05, -0.35, 0.0, sx + 0.05, 0.25, 0.02, 0)
    ob = mk(f"hq_screen_{kind}", bm_, [M["bezel"], screen_mat(kind, strength, seed)], "furn")
    ob.location = (x, y, 0)
    ob.rotation_euler = (0, 0, rot)
    return ob


# ================================================================ 3. casca: piso, forro, fachadas, terreno, blocos de apoio
log("casca")
_before = set(bpy.data.objects)
RING = [(BX0, BY0, BX1, CY0), (BX0, CY1, BX1, BY1), (BX0, CY0, CX0, CY1), (CX1, CY0, BX1, CY1)]   # o prédio menos o coração
bm_ = bmesh.new()
for (x0, y0, x1, y1) in RING:
    add_box(bm_, x0, y0, -0.3, x1, y1, 0.0)
mk("hq_floor", bm_, [M["floor"]], "arch")
bm_ = bmesh.new()
for (x0, y0, x1, y1) in RING:
    add_box(bm_, x0, y0, WING_H, x1, y1, WING_H + 0.05)
mk("hq_ceiling", bm_, [M["underslab"]], "ceil")          # forro claro nas alas (no coração o forro escuro continua)
M["plaza"] = G["textured"]("M_plaza", "granite_tile", 1.2, tint=(0.34, 0.34, 0.36), rough=(0.45, 0.8), bump=0.2, sat=0.3)   # mais clara (blue hour)
M["stone_light"] = G["textured"]("M_stone_light", "granite_tile", 0.9, tint=(0.82, 0.8, 0.76), rough=(0.25, 0.5), bump=0.05, sat=0.25)
M["rooftile"] = G["textured"]("M_rooftile", "concrete_tile_facade", 2.0, tint=(0.66, 0.64, 0.6), rough=(0.6, 0.9), bump=0.2, sat=0.4)
bm_ = bmesh.new()                                     # laje e cobertura das alas (vista de fora; some com o forro)
for (x0, y0, x1, y1) in RING:
    add_box(bm_, x0, y0, 4.2, x1, y1, 4.45)
mk("hq_roof", bm_, [M["plaster_dark"]], "ceil")

DOOR_W = 4.0
ENTR = [(e["x"], e["y"]) for e in L["entrances"]]


def facade_side(name, a, b, out_n):
    """Pano de vidro com montantes pretos finos a cada 3 m (revisão do CoS: a 1,5 m a fachada tinha cara de grade),
    peitoril baixo e faixa de concreto em cima (fascia).
    Vão de entrada onde há uma porta da planta."""
    bmg, bmf, bmc = bmesh.new(), bmesh.new(), bmesh.new()
    (ax, ay), (bx, by) = a, b
    Lx = math.hypot(bx - ax, by - ay)
    dx, dy = (bx - ax) / Lx, (by - ay) / Lx
    nx, ny = out_n
    n = max(1, int(round(Lx / 3.0)))
    for i in range(n):
        t0, t1 = i / n, (i + 1) / n
        p0 = (ax + dx * Lx * t0, ay + dy * Lx * t0)
        p1 = (ax + dx * Lx * t1, ay + dy * Lx * t1)
        mid = ((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2)
        door = any(math.hypot(mid[0] - ex, mid[1] - ey) < DOOR_W / 2 for ex, ey in ENTR)
        if not door:
            G["add_prism"](bmg, [(p0[0] - nx * 0.01, p0[1] - ny * 0.01), (p1[0] - nx * 0.01, p1[1] - ny * 0.01),
                                 (p1[0] + nx * 0.01, p1[1] + ny * 0.01), (p0[0] + nx * 0.01, p0[1] + ny * 0.01)], 0.08, WING_H)
            G["add_prism"](bmf, [(p0[0] - nx * 0.04, p0[1] - ny * 0.04), (p1[0] - nx * 0.04, p1[1] - ny * 0.04),
                                 (p1[0] + nx * 0.04, p1[1] + ny * 0.04), (p0[0] + nx * 0.04, p0[1] + ny * 0.04)], 0.0, 0.08)
        # montante (perfil preto) no começo de cada módulo
        add_box(bmf, p0[0] - 0.02 - nx * 0.04, p0[1] - 0.02 - ny * 0.04, 0.0, p0[0] + 0.02 + nx * 0.04, p0[1] + 0.02 + ny * 0.04, WING_H)
    # fascia de concreto claro da laje até a cobertura (por fora) e testeira por dentro
    # fascia em duas peças: a de dentro (0,3 m) apoiada no forro e no vidro, a de fora (0,25 m) em balanço, presa a ela
    xa0, ya0, xa1, ya1 = min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)
    add_box(bmc, xa0 - (0.3 if nx > 0 else 0), ya0 - (0.3 if ny > 0 else 0), WING_H, xa1 + (0.3 if nx < 0 else 0), ya1 + (0.3 if ny < 0 else 0), FASCIA)
    add_box(bmc, xa0 - (0.25 if nx < 0 else 0), ya0 - (0.25 if ny < 0 else 0), WING_H, xa1 + (0.25 if nx > 0 else 0), ya1 + (0.25 if ny > 0 else 0), FASCIA)
    mk(f"hq_facade_glass_{name}", bmg, [M["facade_glass"]], "glass")
    mk(f"hq_facade_frame_{name}", bmf, [M["steel"]], "frame")
    mk(f"hq_fascia_{name}", bmc, [M["fascia"]], "arch")


facade_side("s", (BX0, BY0), (BX1, BY0), (0, -1))
facade_side("n", (BX0, BY1), (BX1, BY1), (0, 1))
facade_side("w", (BX0, BY0), (BX0, BY1), (-1, 0))
facade_side("e", (BX1, BY0), (BX1, BY1), (1, 0))

# terreno em volta (revisão do CoS, parte 1): praça escura de pedra com juntas, borda baixa de paisagismo (floreiras de
# concreto com sebe) e os caminhos claros das duas entradas; sem gramado e sem foto de cidade
bm_ = bmesh.new()
add_box(bm_, -200, -220, -0.06, 200, 190, -0.04)
mk("hq_grass", bm_, [M["plaza"]], "ext")
bm_ = bmesh.new()
add_box(bm_, BX0 - 4, BY0 - 4, -0.04, BX1 + 4, BY1 + 4, -0.02)
for ex, ey in ENTR:                                   # o caminho começa onde a calçada termina (sobrepostos, o bake saía preto)
    sx = 1 if ex > 0 else -1
    add_box(bm_, min(ex + sx * 4, ex + sx * 30), ey - 2.5, -0.04, max(ex + sx * 4, ex + sx * 30), ey + 2.5, -0.02)
mk("hq_paving", bm_, [M["paving"]], "ext")
EDGE = 14.0                                        # anel de floreiras baixas a 14 m da fachada, aberto nos caminhos


def _planter_run(bmc, bmh, x0, y0, x1, y1):
    add_box(bmc, x0, y0, -0.04, x1, y1, 0.45)
    add_box(bmh, x0 + 0.08, y0 + 0.08, 0.45, x1 - 0.08, y1 - 0.08, 0.72)


bmc, bmh = bmesh.new(), bmesh.new()
ex0, ey0, ex1, ey1 = BX0 - EDGE, BY0 - EDGE, BX1 + EDGE, BY1 + EDGE
# floreiras soltas (3 m a cada 7 m) em volta da praça, cada uma com a sua luz quente difusa: nada de anel contínuo
# (revisão final do CoS: o anel contínuo com luz parecia faixa de estrada)
_ring = [(ex0 + 0.6, ey0 + 0.6), (ex1 - 0.6, ey0 + 0.6), (ex1 - 0.6, ey1 - 0.6), (ex0 + 0.6, ey1 - 0.6)]
for k_ in range(4):
    (ax_, ay_), (bx_, by_) = _ring[k_], _ring[(k_ + 1) % 4]
    L_ = math.hypot(bx_ - ax_, by_ - ay_)
    ux_, uy_ = (bx_ - ax_) / L_, (by_ - ay_) / L_
    for t_ in np.arange(2.0, L_ - 3.0, 7.0):
        mx_, my_ = ax_ + ux_ * (t_ + 1.5), ay_ + uy_ * (t_ + 1.5)
        if any(abs(my_ - ey) < 4.0 and abs(mx_ - (ex0 + 0.6 if ex < 0 else ex1 - 0.6)) < 1.0 for ex, ey in ENTR):
            continue                                  # vão do caminho de entrada
        px0, py0 = ax_ + ux_ * t_, ay_ + uy_ * t_
        px1, py1 = px0 + ux_ * 3.0, py0 + uy_ * 3.0
        _planter_run(bmc, bmh, min(px0, px1) - (0.6 if uy_ else 0), min(py0, py1) - (0.6 if ux_ else 0),
                     max(px0, px1) + (0.6 if uy_ else 0), max(py0, py1) + (0.6 if ux_ else 0))
        point_light(f"L_hq_planter_{k_}_{t_:.0f}", (mx_, my_, 1.1), 30.0, 0.45, K2700)
mk("hq_edge_planters", bmc, [M["concrete_dark"]], "ext")
mk("hq_edge_hedge", bmh, [M["hedge"]], "ext")
for k, (ex, ey) in enumerate(ENTR):                 # balizadores baixos ao longo dos caminhos de entrada
    sx = 1 if ex > 0 else -1
    for d_ in np.arange(4.0, 29.0, 4.0):
        for side_ in (-1, 1):
            bm_ = bmesh.new()
            add_cyl(bm_, ex + sx * d_, ey + side_ * 3.0, -0.02, 0.6, 0.07, 12)
            mk(f"hq_bollard_{k}_{d_:.0f}_{side_}", bm_, [M["steel"]], "ext")
            bm_ = bmesh.new()
            add_cyl(bm_, ex + sx * d_, ey + side_ * 3.0, 0.48, 0.56, 0.072, 12)
            mk(f"hq_bollardlamp_{k}_{d_:.0f}_{side_}", bm_, [M["led_warm"]], "led")
            point_light(f"L_hq_bollard_{k}_{d_:.0f}_{side_}", (ex + sx * d_, ey + side_ * 3.0, 0.5), 6.0, 0.05, K2700)
area_light("L_hq_plaza_sky", (0.0, (BY0 + BY1) / 2, 30.0), 140.0, 140.0, 2400.0, (0.55, 0.66, 1.0))   # blue hour na praça: azul, sem ficar escuro

# blocos de apoio (sanitários, copa, sala técnica): núcleo arquitetônico com o concreto do coração, platibanda clara,
# cobertura recuada e um filete de luz na borda (de cima não é uma caixa marrom); placa na página (sala "apoio")
SUPPORT = [s for s in L["support"] if s["id"].startswith("apoio")]
for s in SUPPORT:
    r = s["rect"]
    x0, y0, x1, y1 = r["x0"] + 0.3, r["y0"] + 0.3, r["x1"] - 0.3, r["y1"] - 0.3
    bm_ = bmesh.new()
    add_box(bm_, x0, y0, 0.0, x1, y1, WING_H - 0.06)
    mk(f"hq_support_{s['id']}", bm_, [M["concrete"]], "arch")
    bm_ = bmesh.new()                                 # platibanda (borda de 0,25 m) sobre as paredes
    for (a0, b0, a1, b1) in ((x0, y0, x1, y0 + 0.25), (x0, y1 - 0.25, x1, y1), (x0, y0, x0 + 0.25, y1), (x1 - 0.25, y0, x1, y1)):
        add_box(bm_, a0, b0, WING_H - 0.06, a1, b1, WING_H)
    mk(f"hq_supportcap_{s['id']}", bm_, [M["fascia"]], "arch")
    bm_ = bmesh.new()                                 # cobertura recuada de concreto escuro, com casas de máquinas (de cima é um prédio, não uma caixa lisa)
    add_box(bm_, x0 + 0.25, y0 + 0.25, WING_H - 0.06, x1 - 0.25, y1 - 0.25, WING_H - 0.04)
    _w, _d = x1 - x0, y1 - y0
    for k_, (fx, fy, sx_, sy_, hh) in enumerate(((0.22, 0.3, 2.4, 1.6, 0.45), (0.5, 0.62, 3.2, 1.4, 0.5), (0.78, 0.35, 1.8, 1.8, 0.4))):
        cx_, cy_ = x0 + fx * _w, y0 + fy * _d          # casas de máquinas de metal claro (abaixo da laje de 4,45 m)
        add_box(bm_, cx_ - sx_ / 2, cy_ - sy_ / 2, WING_H - 0.04, cx_ + sx_ / 2, cy_ + sy_ / 2, WING_H - 0.04 + hh, 1)
    mk(f"hq_supportroof_{s['id']}", bm_, [M["rooftile"], M["alu"]], "arch")   # laje com junta (placas de concreto)
    for (ax_, ay_, bx_, by_, nx_, ny_) in ((x0, y0, x1, y0, 0, -1), (x0, y1, x1, y1, 0, 1), (x0, y0, x0, y1, -1, 0), (x1, y0, x1, y1, 1, 0)):
        L_ = math.hypot(bx_ - ax_, by_ - ay_)
        for t_ in np.arange(2.0, L_ - 1.0, 4.0):     # luz rasante quente nas paredes (antes ficavam azuladas, só com a luz de fora)
            px_, py_ = ax_ + (bx_ - ax_) * t_ / L_, ay_ + (by_ - ay_) * t_ / L_
            G["spot"](f"S_hq_supwash_{s['id']}_{nx_}{ny_}_{t_:.0f}", (px_ + nx_ * 0.9, py_ + ny_ * 0.9, WING_H - 0.2),
                      (px_ + nx_ * 0.05, py_ + ny_ * 0.05, 1.2), 110.0, 50, 0.7, K2700, 0.05)
    bm_ = bmesh.new()                                 # filete de luz quente no pé das paredes (como as salas)
    G["strip_along"](bm_, G["offset_path"]([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)], -0.06), 0.03, 0.0, 0.012)
    mk(f"LED_support_{s['id']}", bm_, [M["led_hot"]], "led")

# linhas de luz do forro nos corredores (corpo emissivo + luz de área); a mesma linguagem do coração
CIRC = L["circulation"]
for c in CIRC:
    r = c["rect"]
    w, d = r["x1"] - r["x0"], r["y1"] - r["y0"]
    along_x = w >= d
    a = (r["x0"] + 0.6, (r["y0"] + r["y1"]) / 2) if along_x else ((r["x0"] + r["x1"]) / 2, r["y0"] + 0.6)
    b = (r["x1"] - 0.6, (r["y0"] + r["y1"]) / 2) if along_x else ((r["x0"] + r["x1"]) / 2, r["y1"] - 0.6)
    bm_ = bmesh.new()
    if along_x:
        add_box(bm_, a[0], a[1] - 0.025, WING_H - 0.06, b[0], a[1] + 0.025, WING_H - 0.01)
    else:
        add_box(bm_, a[0] - 0.025, a[1], WING_H - 0.06, a[0] + 0.025, b[1], WING_H - 0.01)
    mk(f"hq_linear_{c['id']}", bm_, [M["linear"]], "ceil")         # some com o forro (nada flutuando na vista de cima)
    line_light(f"L_hq_corr_{c['id']}", a, b, WING_H - 0.12, 45.0 if c["kind"] != "alameda" else 60.0, K3000, 0.1)
    if c["kind"] == "alameda" and along_x:            # forro da alameda: faixas de ripas de nogueira dos dois lados da linha de luz
        bm_ = bmesh.new()
        ym = (r["y0"] + r["y1"]) / 2
        for side_ in (-1, 1):
            for k_ in range(7):
                yy = ym + side_ * (0.32 + k_ * 0.16)
                add_box(bm_, r["x0"] + 0.3, yy - 0.018, WING_H - 0.22, r["x1"] - 0.3, yy + 0.018, WING_H)
        mk(f"hq_baffles_{c['id']}", bm_, [M["walnut"]], "ceil")
# luz para o forro (uplights invisíveis, como no coração): o forro claro dos corredores não fica preto no modo Andar
for c in CIRC:
    r = c["rect"]
    w, d = r["x1"] - r["x0"], r["y1"] - r["y0"]
    along_x = w >= d
    a = (r["x0"] + 1.0, (r["y0"] + r["y1"]) / 2) if along_x else ((r["x0"] + r["x1"]) / 2, r["y0"] + 1.0)
    b = (r["x1"] - 1.0, (r["y0"] + r["y1"]) / 2) if along_x else ((r["x0"] + r["x1"]) / 2, r["y1"] - 1.0)
    line_light(f"L_hq_up_{c['id']}", a, b, WING_H - 0.5, 14.0, (1.0, 0.78, 0.6), max(0.4, min(w, d) * 0.5), down=False)
# a fachada sul do coração vista da alameda: revestimento de ripado de nogueira com luz rasante (não é mais uma parede preta)
# (a parede do trecho tem 0,4 m: a face fica em CY0 - 0,4; o ripado vai na frente dela, com fundo escuro entre as ripas)
FRONT_FACE = CY0 - 0.40
_cl = bmesh.new()
G["slats"](_cl, CX0 + 0.2, FRONT_FACE - 0.06, CX1 - 0.2, FRONT_FACE - 0.06, 0.0, WING_H - 0.08, mi=0, back_mi=1)
mk("hq_core_cladding_s", _cl, [M["walnut"], M["darkwood"]], "arch")
for xx in np.arange(CX0 + 2.0, CX1 - 1.0, 4.0):
    G["spot"](f"S_hq_wash_{xx:.0f}", (float(xx), FRONT_FACE - 0.9, WING_H - 0.2), (float(xx), FRONT_FACE - 0.1, 1.2), 140.0, 50, 0.7, K2700, 0.05)
# portas do coração para os eixos leste e oeste (o vidro da fachada sai nesse vão no export com --hq): portal de aço
CORE_DOORS = [(CX0, -9.5), (CX1, -9.5)]
for k, (dx, dy) in enumerate(CORE_DOORS):
    bm_ = bmesh.new()
    for yy in (dy - 1.05, dy + 1.05):
        add_box(bm_, dx - 0.08, yy - 0.05, 0.0, dx + 0.08, yy + 0.05, 2.7)
    add_box(bm_, dx - 0.08, dy - 1.1, 2.6, dx + 0.08, dy + 1.1, 2.75)
    mk(f"hq_coredoor_{k}", bm_, [M["steel"]], "frame")
# luz de cobertura suave nas entradas e na alameda (preenchimento quente)
for k, c in enumerate([c for c in CIRC if c["kind"] in ("alameda", "corredor")]):
    r = c["rect"]
    for xx in np.arange(r["x0"] + 6, r["x1"] - 3, 12.0):
        area_light(f"L_hq_fill_{k}_{xx:.0f}", (float(xx), (r["y0"] + r["y1"]) / 2, WING_H - 0.2), 4.0, 2.4, 220.0, (1.0, 0.72, 0.5))
CASCA_SHELL = set(bpy.data.objects) - _before


# ================================================================ 4. salas: vidro, porta, luz (todas) + mobília (Tecnologia)
def inside_rect(x, y, r, tol=0.0):
    return r["x0"] - tol <= x <= r["x1"] + tol and r["y0"] - tol <= y <= r["y1"] + tol


def door_side(rect):
    """Lado da sala que dá para a circulação (porta). Ordem: norte, sul, leste, oeste."""
    cx, cy = (rect["x0"] + rect["x1"]) / 2, (rect["y0"] + rect["y1"]) / 2
    for side, (px, py) in (("n", (cx, rect["y1"] + 0.8)), ("s", (cx, rect["y0"] - 0.8)), ("e", (rect["x1"] + 0.8, cy)),
                           ("w", (rect["x0"] - 0.8, cy))):
        if any(inside_rect(px, py, c["rect"]) for c in CIRC):
            return side
    return "n"


ROOM_KIND = {"board": "people", "director": "people", "team": "people", "common": "people"}
TECH_KIND = {"automation/revisao": "code", "automation/qualidade": "code", "automation/seguranca": "code", "automation/arquitetura": "code",
             "automation/produto": "code", "automation/design": "code", "automation/docs": "code", "automation/diretor": "people"}
ROOMS_OUT, SEATS_OUT, DOORS, ROOM_OBJS = [], [], {}, {}
M_COLD = 0.03
DESIGN_LIGHT = {"automation/seguranca": (0.78, 0.88, 1.0)}     # luz fria (identidade da v3)


def room_lights(rid, r, reg, base_power=520.0):
    x0, y0, x1, y1 = r
    w, d = x1 - x0, y1 - y0
    nx, ny = max(1, round(w / 4.2)), max(1, round(d / 4.2))
    col = DESIGN_LIGHT.get(reg, K3000)
    for i in range(nx):
        for j in range(ny):
            px = x0 + (i + 0.5) * w / nx
            py = y0 + (j + 0.5) * d / ny
            area_light(f"L_hq_room_{rid}_{i}_{j}", (px, py, ROOM_H - 0.1), min(2.6, w / nx * 0.6), min(1.6, d / ny * 0.5),
                       base_power * (w * d) / (nx * ny) / 18.0, col)
            bm_ = bmesh.new()                       # luminária linear aparente no teto da sala
            add_box(bm_, px - min(1.2, w / nx * 0.3), py - 0.03, ROOM_H - 0.05, px + min(1.2, w / nx * 0.3), py + 0.03, ROOM_H - 0.01)
            mk(f"hq_roomlinear_{rid}_{i}_{j}", bm_, [M["linear"]], "ceil")


def door_gap(xa, ya, xb, yb, door):
    """O trecho do contorno fica aberto (porta) se o meio dele está na porta OU se ele passa a menos de 0,45 m do ponto da
    porta. Só o meio (regra antiga) deixava a porta das salas do diretor com 0,77 m entre os vidros e a colisão fechada
    (teste E2E, F1): o ponto da porta caía perto da ponta de um trecho."""
    if math.hypot((xa + xb) / 2 - door[0], (ya + yb) / 2 - door[1]) < door[2] / 2:
        return True
    dx, dy = xb - xa, yb - ya
    L2 = dx * dx + dy * dy or 1e-9
    t = max(0.0, min(1.0, ((door[0] - xa) * dx + (door[1] - ya) * dy) / L2))
    return math.hypot(xa + t * dx - door[0], ya + t * dy - door[1]) < door[2] / 2 - 0.1


def hq_glass_room(rid, x0, y0, x1, y1, z0, height, r=0.9, door=None, post_every=2.6):
    """Sala de vidro das alas: o vidro domina. Montantes finos (2,4 cm) só a cada ~2,6 m e nas quinas; perfis de
    topo e base estreitos; rodapé de luz como no coração. Devolve o contorno."""
    path = G["rrect"](x0, y0, x1, y1, r, 9, 0.95)
    n = len(path)
    bmg, bmf = bmesh.new(), bmesh.new()
    run = 0.0
    for i in range(n):
        xa, ya, _ma = path[i]
        xb, yb, _ = path[(i + 1) % n]
        mx, my = (xa + xb) / 2, (ya + yb) / 2
        Ls = math.hypot(xb - xa, yb - ya)
        if Ls < 1e-4:
            continue
        nx_, ny_ = -(yb - ya) / Ls, (xb - xa) / Ls
        is_door = door and door_gap(xa, ya, xb, yb, door)
        t, tf = 0.008, 0.02
        quad = lambda w_: [(xa - nx_ * w_, ya - ny_ * w_), (xb - nx_ * w_, yb - ny_ * w_), (xb + nx_ * w_, yb + ny_ * w_), (xa + nx_ * w_, ya + ny_ * w_)]
        if not is_door:
            G["add_prism"](bmg, quad(t), z0 + 0.05, z0 + height - 0.05)
            G["add_prism"](bmf, quad(tf), z0, z0 + 0.05)
        G["add_prism"](bmf, quad(tf), z0 + height - 0.05, z0 + height)
        run += Ls
        if run >= post_every or (door and not is_door and math.hypot(xa - door[0], ya - door[1]) < door[2] / 2 + 0.6):
            add_box(bmf, xa - 0.012, ya - 0.012, z0, xa + 0.012, ya + 0.012, z0 + height)
            run = 0.0
    mk(f"room_{rid}_glass", bmg, [M["glass"]], "glass")
    mk(f"room_{rid}_frame", bmf, [M["steel"]], "frame")
    bm_ = bmesh.new()
    pts = [(p[0], p[1]) for p in path] + [(path[0][0], path[0][1])]
    gaps = [(path[i][:2], path[(i + 1) % n][:2]) for i in range(n)
            if door and door_gap(path[i][0], path[i][1], path[(i + 1) % n][0], path[(i + 1) % n][1], door)]

    def in_gap(mx, my):                             # o rodapé de luz também abre onde o vidro abre
        for (ax, ay), (bx, by) in gaps:
            dx, dy = bx - ax, by - ay
            t = max(0.0, min(1.0, ((mx - ax) * dx + (my - ay) * dy) / (dx * dx + dy * dy or 1e-9)))
            if math.hypot(ax + t * dx - mx, ay + t * dy - my) < 0.2:
                return True
        return False
    G["strip_along"](bm_, G["offset_path"](pts, -0.07), 0.03, z0, z0 + 0.012, in_gap)
    mk(f"LED_roombase_{rid}", bm_, [M["led_hot"]], "led")
    return path


def build_room_shell(rid, reg_room):
    rect = reg_room["rect"]
    m = 0.18
    x0, y0, x1, y1 = rect["x0"] + m, rect["y0"] + m, rect["x1"] - m, rect["y1"] - m
    side = door_side(rect)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    dpos = {"n": (cx, y1), "s": (cx, y0), "e": (x1, cy), "w": (x0, cy)}[side]
    if side in ("n", "s"):                          # porta perto de uma ponta, como no coração
        dpos = (x0 + min(2.2, (x1 - x0) * 0.25), dpos[1]) if side == "n" else (x1 - min(2.2, (x1 - x0) * 0.25), dpos[1])
    door = (dpos[0], dpos[1], 1.1)
    path = hq_glass_room(rid, x0, y0, x1, y1, 0.0, ROOM_H, r=0.9, door=door)
    # teto da sala (aparece no modo Andar; some na visão geral junto com o forro)
    bm_ = bmesh.new()                                # teto da sala com o mesmo contorno arredondado do vidro
    G["add_prism"](bm_, [(p[0], p[1]) for p in path], ROOM_H, ROOM_H + 0.04)
    mk(f"room_{rid}_ceilplate", bm_, [M["ceiling"]], "ceil")
    inward = {"n": (0, -1), "s": (0, 1), "e": (-1, 0), "w": (1, 0)}[side]
    DOORS[rid] = {"door": (dpos[0], dpos[1]), "inside": (dpos[0] + inward[0] * 1.1, dpos[1] + inward[1] * 1.1), "side": side,
                  "path": [(p[0], p[1]) for p in path], "gap": door}
    return (x0, y0, x1, y1), side


def desks_island(rid, r, n, back_side, mon=0, lead_first=False):
    """n mesas em ilhas de duas fileiras frente a frente (costas dos monitores no meio), ao longo do lado maior."""
    x0, y0, x1, y1 = r
    w, d = x1 - x0, y1 - y0
    cols = math.ceil(n / 2)
    pitch = 1.72
    span = cols * pitch
    # a ilha fica no meio da sala, um pouco para o lado oposto à porta (o lado da porta fica livre para circular)
    shift = {"n": -0.5, "s": 0.5, "e": 0.0, "w": 0.0}[back_side]
    icx, icy = (x0 + x1) / 2, (y0 + y1) / 2 + shift
    seats = []
    k = 0
    for c in range(cols):
        x = icx - span / 2 + pitch * (c + 0.5)
        for rot, yy in ((0.0, icy - 0.45), (math.pi, icy + 0.45)):
            if k >= n:
                break
            G["workstation"](x, yy, rot, 0.0, mon=mon + k)
            k += 1
    return seats


def shelf(x, y, rot, w=2.4, h=2.2, name="hq_shelf"):
    bm_ = bmesh.new()
    add_box(bm_, -w / 2, -0.18, 0.0, w / 2, 0.18, 0.04, 0)
    add_box(bm_, -w / 2, -0.18, h - 0.04, w / 2, 0.18, h, 0)
    for sx in np.linspace(-w / 2, w / 2 - 0.03, 4):
        add_box(bm_, sx, -0.18, 0.0, sx + 0.03, 0.18, h, 0)
    rng = np.random.default_rng(int(abs(x * 31 + y * 17)))
    for lv in np.linspace(0.04, h - 0.45, 5):
        add_box(bm_, -w / 2, -0.18, lv, w / 2, 0.18, lv + 0.025, 0)
        xx = -w / 2 + 0.05
        while xx < w / 2 - 0.12:
            bw = float(rng.uniform(0.03, 0.06))
            bh = float(rng.uniform(0.22, 0.34))
            add_box(bm_, xx, -0.12, lv + 0.025, xx + bw, 0.12, lv + 0.025 + bh, int(rng.integers(1, 4)))
            xx += bw + 0.004
            if rng.random() < 0.08:
                xx += 0.15
    ob = mk(name, bm_, [M["darkwood"], M["book_a"], M["book_b"], M["book_c"]], "furn")
    ob.location = (x, y, 0)
    ob.rotation_euler = (0, 0, rot)
    return ob


def back_of(r, side):
    """Ponto no meio da parede oposta à porta e a direção da tela (para dentro da sala)."""
    x0, y0, x1, y1 = r
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    return {"n": ((cx, y0 + 0.25), 0.0), "s": ((cx, y1 - 0.25), math.pi), "e": ((x0 + 0.25, cy), -math.pi / 2),
            "w": ((x1 - 0.25, cy), math.pi / 2)}[side]


def furnish_tech(reg, rid, r, side, desks):
    (bx, by), brot = back_of(r, side)
    x0, y0, x1, y1 = r
    if reg.endswith("/diretor"):                      # sala do diretor (todos os departamentos): o mesmo padrão da Tecnologia
        # piso de madeira, mesa de nogueira com a cadeira do diretor, painel ripado no fundo, tapete, 2 poltronas, estante
        bm_ = bmesh.new()
        add_box(bm_, x0 + 0.05, y0 + 0.05, 0.0, x1 - 0.05, y1 - 0.05, 0.015)
        mk(f"room_{rid}_woodfloor", bm_, [M["oak"]], "furn")
        bm_ = bmesh.new()
        G["slats"](bm_, x0 + 0.4, by - 0.06 if brot == 0 else by, x1 - 0.4, by if brot == 0 else by + 0.06, 0.0, ROOM_H - 0.1, mi=0)
        mk(f"room_{rid}_slats", bm_, [M["walnut"]], "furn")
        cx = (x0 + x1) / 2
        ty = by + (1.9 if brot == 0 else -1.9)
        bm_ = bmesh.new()
        add_box(bm_, cx - 1.0, ty - 0.45, 0.72, cx + 1.0, ty + 0.45, 0.76, 0)
        add_box(bm_, cx - 0.9, ty - 0.35, 0.0, cx - 0.8, ty + 0.35, 0.72, 1)
        add_box(bm_, cx + 0.8, ty - 0.35, 0.0, cx + 0.9, ty + 0.35, 0.72, 1)
        mk(f"room_{rid}_table", bm_, [M["walnut"], M["steel"]], "furn")
        dirv = 1.0 if brot == 0 else -1.0             # sentado de costas para o ripado, olhando para a porta
        ch = put("chair", cx, ty - 0.75 * dirv, 0.0, brot + math.pi)
        G["SEATS"].append((ch.location.x, ch.location.y, 0.0, brot, 0.0))
        put("monitor", cx, ty + 0.1 * dirv, 0.76, brot, mesh=G["MON"][1])
        ry = (y0 + y1) / 2 + 1.3 * dirv
        bm_ = bmesh.new()
        add_box(bm_, cx - 1.6, ry - 1.1, 0.015, cx + 1.6, ry + 1.1, 0.03, 0)
        mk(f"room_{rid}_rug", bm_, [M["rug"]], "furn")
        place("modern_arm_chair_01", cx - 0.9, ry, 0.03, brot + math.pi * 0.85, 1.0)
        place("modern_arm_chair_01", cx + 0.9, ry, 0.03, brot - math.pi * 0.85, 1.0)
        put("coffee", cx, ry, 0.03, 0.0)
        shelf(x0 + 0.3, (y0 + y1) / 2, math.pi / 2, 2.6)
        put("floorlamp", x1 - 0.6, by + (0.8 if brot == 0 else -0.8), 0.0)
        point_light(f"L_hq_dirlamp_{rid}", (x1 - 0.6, by + (0.8 if brot == 0 else -0.8), 1.5), 25.0, 0.1, K2700)
        return
    desks_island(rid, r, desks, side)
    if desks <= 4 and reg != "automation/produto":
        # canto de conversa perto da porta (poltronas e mesa de centro), como nas salas da v3
        (dx, dy) = DOORS[rid]["inside"]
        ccx = x1 - 1.6 if dx < (x0 + x1) / 2 else x0 + 1.6
        ccy = (y0 + y1) / 2 + (1.9 if side == "n" else -1.9 if side == "s" else 0.0)
        put("coffee", ccx, ccy, 0.0, 0.0)
        place("modern_arm_chair_01", ccx - 0.85, ccy, 0.0, -math.pi / 2 - 0.3, 1.0)
        place("modern_arm_chair_01", ccx + 0.85, ccy, 0.0, math.pi / 2 + 0.3, 1.0)
    if reg == "automation/produto":
        wall_screen(bx, by, brot, "kanban", 3.4, 1.6, 0.95, 1)
        put("meeting_table", (x0 + x1) / 2 + (x1 - x0) * 0.28, (y0 + y1) / 2, 0.0, math.pi / 2)
    elif reg == "automation/arquitetura":
        wall_screen(bx - 1.9, by, brot, "diagram", 3.4, 1.8, 0.9, 2)
        wall_screen(bx + 1.9, by, brot, "dash", 3.0, 1.7, 0.95, 3)
    elif reg == "automation/design":
        wall_screen(bx, by, brot, "design", 4.4, 1.9, 0.85, 4, 2.6)
        # mesa de desenho: cavaletes de aço cujo topo acompanha o tampo inclinado 14°, numa peça só (nada solto)
        bm_ = bmesh.new()
        ang = math.radians(14)
        ztop = lambda yy: 0.92 + yy * math.tan(ang)
        for sx in (-0.72, 0.72):
            pts = [(sx - 0.03, -0.48), (sx + 0.03, -0.48), (sx + 0.03, 0.48), (sx - 0.03, 0.48)]
            vb = [bm_.verts.new((x_, y_, 0.0)) for x_, y_ in pts]
            vt = [bm_.verts.new((x_, y_, ztop(y_) - 0.02)) for x_, y_ in pts]
            f_ = [bm_.faces.new((vb[i], vb[(i + 1) % 4], vt[(i + 1) % 4], vt[i])) for i in range(4)] + [bm_.faces.new(vt)]
            for ff in f_:
                ff.material_index = 1
        tv = []
        for (x_, y_) in ((-0.75, -0.5), (0.75, -0.5), (0.75, 0.5), (-0.75, 0.5)):
            tv.append((x_, y_ * math.cos(ang), ztop(0) + y_ * math.sin(ang) - 0.02))
        vb = [bm_.verts.new(v) for v in tv]
        vt = [bm_.verts.new((v[0], v[1], v[2] + 0.04)) for v in tv]
        bm_.faces.new(vt)
        bm_.faces.new(list(reversed(vb)))
        for i in range(4):
            bm_.faces.new((vb[i], vb[(i + 1) % 4], vt[(i + 1) % 4], vt[i]))
        ob = mk(f"room_{rid}_drafting", bm_, [M["oak"], M["steel"]], "furn")
        ob.location = (x1 - 1.4, (y0 + y1) / 2, 0)
    elif reg == "automation/revisao":
        wall_screen(bx - 2.4, by, brot, "diffs", 3.6, 1.8, 0.9, 5)
        wall_screen(bx + 2.4, by, brot, "prs", 3.6, 1.8, 0.9, 6)
    elif reg == "automation/qualidade":
        wall_screen(bx, by, brot, "tests", 4.2, 1.9, 0.85, 7)
    elif reg == "automation/seguranca":
        wall_screen(bx, by, brot, "shield", 2.4, 1.5, 1.0, 8, 3.6)
    elif reg == "automation/docs":
        shelf(bx - 1.4, by + (0.2 if brot == 0 else -0.2), brot, 2.6)
        shelf(bx + 1.4, by + (0.2 if brot == 0 else -0.2), brot, 2.6)
        place("modern_arm_chair_01", x1 - 1.3, (y0 + y1) / 2, 0.0, -math.pi / 2, 1.0)
        put("floorlamp", x1 - 0.7, (y0 + y1) / 2 + 0.8, 0.0)
        point_light(f"L_hq_readlamp_{rid}", (x1 - 0.7, (y0 + y1) / 2 + 0.8, 1.5), 25.0, 0.1, K2700)


def chairs_around(cx, cy, length, rot_table=0.0, per_side=3, gap=0.75):
    """Cadeiras dos dois lados de uma mesa (comprimento ao longo de x local), viradas para a mesa."""
    c, s_ = math.cos(rot_table), math.sin(rot_table)
    for side_ in (-1, 1):
        for i in range(per_side):
            lx = -length / 2 + length * (i + 0.5) / per_side
            ly = side_ * gap
            put("chair", cx + lx * c - ly * s_, cy + lx * s_ + ly * c, 0.0, rot_table + (0.0 if side_ < 0 else math.pi) + math.pi)


def rug(name, cx, cy, w, d, rot=0.0):
    bm_ = bmesh.new()
    add_box(bm_, -w / 2, -d / 2, 0.0, w / 2, d / 2, 0.015)
    ob = mk(name, bm_, [M["rug"]], "furn")
    ob.location = (cx, cy, 0.0)
    ob.rotation_euler = (0, 0, rot)
    return ob


def plant_pot(x, y, s_=0.9):
    """Vaso grande com a pachira (só a variante da origem; o caule nasce na terra do vaso)."""
    put("pot_big", x, y, 0.0)
    place("pachira_aquatica_01", x, y, 0.85, float((x * 7 + y * 3) % 6.28), s_)


def lounge_pod(name, cx, cy, rot=0.0, plant=True):
    """Canto de estar para as áreas livres (reservas e pontas das alas): tapete, 2 poltronas, mesa, luminária e planta."""
    c, s_ = math.cos(rot), math.sin(rot)
    tr = lambda lx, ly: (cx + lx * c - ly * s_, cy + lx * s_ + ly * c)
    rug(f"bk_rug_{name}", cx, cy, 3.0, 2.2, rot)
    for lx in (-0.9, 0.9):
        x_, y_ = tr(lx, 0.0)
        place("modern_arm_chair_01", x_, y_, 0.015, rot + (-math.pi / 2 - 0.3 if lx < 0 else math.pi / 2 + 0.3), 1.0)
    put("coffee", cx, cy, 0.015, 0.0)
    lx_, ly_ = tr(1.9, 0.6)
    put("floorlamp", lx_, ly_, 0.0)
    point_light(f"L_hq_pod_{name}", (lx_, ly_, 1.5), 22.0, 0.1, K2700)
    if plant:
        px_, py_ = tr(-1.9, 0.7)
        plant_pot(px_, py_)


def counter(name, x0, y0, x1, y1, h=1.05):
    bm_ = bmesh.new()
    add_box(bm_, x0 + 0.05, y0 + 0.05, 0.0, x1 - 0.05, y1 - 0.05, h - 0.04, 0)
    add_box(bm_, x0, y0, h - 0.04, x1, y1, h, 1)
    mk(name, bm_, [M["darkwood"], M["walnut"]], "furn")


def stool(name, x, y):
    bm_ = bmesh.new()
    add_cyl(bm_, x, y, 0.0, 0.02, 0.2, 20, 0)
    add_cyl(bm_, x, y, 0.02, 0.68, 0.025, 10, 0)
    add_cyl(bm_, x, y, 0.68, 0.74, 0.19, 24, 1)
    mk(name, bm_, [M["steel"], M["leather"]], "furn")


def furnish_common(reg, rid, r, side):
    """Áreas comuns da v3: Criação, Reuniões, Projetos (o painel com os projetos reais é desenhado pela página na parede do
    fundo), Café & Lounge."""
    x0, y0, x1, y1 = r
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    (bx, by), brot = back_of(r, side)
    if reg == "comum/criacao":
        put("meeting_table", cx, cy + (0.4 if side == "s" else -0.4), 0.0, 0.0)
        chairs_around(cx, cy + (0.4 if side == "s" else -0.4), 4.0, 0.0, 3, 0.85)
        wall_screen(bx, by, brot, "design", 4.4, 1.9, 0.85, 11, 2.6)
        G["make_sofa"](x0 + 1.3, cy, 0.0, -math.pi / 2, False)
    elif reg == "comum/reunioes":
        for k, xx in enumerate((cx - (x1 - x0) * 0.24, cx + (x1 - x0) * 0.24)):
            put("meeting_table", xx, cy, 0.0, math.pi / 2)
            chairs_around(xx, cy, 3.6, math.pi / 2, 3, 0.85)
        wall_screen(bx, by, brot, "dash", 3.4, 1.8, 0.9, 12)
    elif reg == "comum/projetos":
        put("meeting_table", cx, cy + (0.8 if side == "s" else -0.8), 0.0, 0.0)
        chairs_around(cx, cy + (0.8 if side == "s" else -0.8), 4.0, 0.0, 3, 0.85)
        wall_screen(x1 - 0.25, cy, math.pi / 2, "kanban", 3.0, 1.6, 0.95, 13)
    elif reg == "comum/lounge":
        counter(f"bk_counter_{rid}", x0 + 1.0, y0 + 1.0, x0 + 5.6, y0 + 1.75)
        for k in range(4):
            stool(f"bk_stool_{rid}_{k}", x0 + 1.6 + k * 1.05, y0 + 2.35)
        for k, xx in enumerate((cx + 1.0, x1 - 3.2)):
            rug(f"bk_rug_{rid}_{k}", xx, cy + 0.6, 3.4, 2.6)
            G["make_sofa"](xx, cy + 1.6, 0.015, math.pi, False)
            put("coffee", xx, cy + 0.4, 0.015, 0.0)
            place("modern_arm_chair_01", xx, cy - 0.8, 0.015, 0.0, 1.0)
        plant_pot(x1 - 0.8, y1 - 0.8)
        plant_pot(x0 + 0.8, y1 - 0.8)


def furnish_reception(rect):
    """Recepção (revisão final do CoS: era o ponto mais fraco). Parede de fundo de nogueira lisa com o letreiro "AI Office"
    iluminado e ripado espaçado só nas laterais; balcão de pedra clara com frente ripada e base de luz; espera com um par
    de poltronas e mesa lateral; planta grande no chão; luz quente de destaque no balcão e no letreiro. Sem gente."""
    x0, y0, x1, y1 = rect["x0"] + 0.6, rect["y0"] + 0.6, rect["x1"] - 0.6, rect["y1"] - 0.6
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    wx0, wx1 = cx - 4.6, cx + 4.6
    bm_ = bmesh.new()                                 # painel de fundo (do piso ao forro) e rodapé recuado com luz
    add_box(bm_, wx0, y0, 0.06, wx1, y0 + 0.18, WING_H, 0)
    add_box(bm_, wx0 + 0.04, y0, 0.0, wx1 - 0.04, y0 + 0.14, 0.06, 1)
    mk("bk_reception_wall", bm_, [M["walnut"], M["darkwood"]], "furn")
    bm_ = bmesh.new()
    add_box(bm_, wx0 + 0.04, y0 + 0.14, 0.012, wx1 - 0.04, y0 + 0.16, 0.03, 0)
    mk("LED_reception_wall", bm_, [M["led_warm"]], "led")
    bm_ = bmesh.new()                                 # ripado espaçado só nas laterais do painel
    G["slats"](bm_, wx0 - 1.7, y0 + 0.05, wx0 - 0.15, y0 + 0.05, 0.0, WING_H - 0.1, pitch=0.16, mi=0)
    G["slats"](bm_, wx1 + 0.15, y0 + 0.05, wx1 + 1.7, y0 + 0.05, 0.0, WING_H - 0.1, pitch=0.16, mi=0)
    mk("bk_reception_slats", bm_, [M["walnut"]], "furn")
    _t = G["text_obj"]("AI Office", cx, y0 + 0.19, 2.05, 0.66, math.pi, M["logo"], "CENTER", "txt_logo_recepcao", bold=True, extrude=0.012)
    for _o in bpy.context.view_layer.objects:
        _o.select_set(False)
    _t.select_set(True)
    bpy.context.view_layer.objects.active = _t
    bpy.ops.object.convert(target="MESH")           # vira malha (o export das zonas só leva malhas); o nome txt_logo mantém a luz no bake
    for xx in (cx - 3.0, cx, cx + 3.0):              # luz rasante quente no painel e no letreiro
        G["spot"](f"S_hq_recep_wall_{xx:.0f}", (xx, y0 + 1.1, WING_H - 0.15), (xx, y0 + 0.2, 1.6), 130.0, 55, 0.7, K2700, 0.05)
    # balcão: tampo de pedra clara, frente de ripas de nogueira, base recuada com luz
    bx0, bx1, by0, by1 = cx - 2.3, cx + 2.3, y0 + 2.3, y0 + 3.1
    bm_ = bmesh.new()
    add_box(bm_, bx0 + 0.04, by0 + 0.04, 0.08, bx1 - 0.04, by1 - 0.06, 1.03, 0)          # corpo
    add_box(bm_, bx0 + 0.1, by0 + 0.1, 0.0, bx1 - 0.1, by1 - 0.12, 0.08, 0)              # base recuada
    add_box(bm_, bx0, by0, 1.03, bx1, by1, 1.08, 1)                                     # tampo
    G["slats"](bm_, bx0 + 0.06, by1 - 0.06, bx1 - 0.06, by1 - 0.06, 0.08, 1.03, pitch=0.07, w=0.04, d=0.04, mi=2)
    mk("bk_reception_desk", bm_, [M["darkwood"], M["stone_light"], M["walnut"]], "furn")
    bm_ = bmesh.new()
    add_box(bm_, bx0 + 0.12, by1 - 0.13, 0.012, bx1 - 0.12, by1 - 0.11, 0.03, 0)
    mk("LED_reception_desk", bm_, [M["led_warm"]], "led")
    for xx in (cx - 0.9, cx + 0.9):
        put("chair", xx, by0 - 0.55, 0.0, math.pi)
    G["spot"]("S_hq_recep_desk", (cx, by0 + 0.4, WING_H - 0.15), (cx, by0 + 0.4, 1.08), 170.0, 70, 0.6, K2700, 0.05)
    # espera: par de poltronas e mesa lateral sobre tapete, perto da fachada
    wx, wy = x1 - 2.4, cy + 0.9
    rug("bk_rug_reception", wx, wy, 3.4, 2.6)
    for lx in (-0.85, 0.85):
        place("modern_arm_chair_01", wx + lx, wy, 0.015, -math.pi / 2 - 0.25 if lx < 0 else math.pi / 2 + 0.25, 1.0)
    put("coffee", wx, wy + 0.1, 0.015, 0.0)
    put("floorlamp", wx + 1.7, wy - 0.9, 0.0)
    point_light("L_hq_recep_lamp", (wx + 1.7, wy - 0.9, 1.5), 22.0, 0.1, K2700)
    plant_pot(x0 + 1.1, y0 + 1.0, 1.2)               # planta grande no chão (vaso no piso)
    plant_pot(x1 - 0.9, y0 + 0.9, 1.0)
    for k, (px, py) in enumerate(((cx - 3, cy + 0.5), (cx + 3, cy + 0.5))):
        area_light(f"L_hq_recep_{k}", (px, py, WING_H - 0.2), 3.0, 2.0, 480.0, (1.0, 0.8, 0.6))


def rid_of(reg_id):
    return "hq-" + reg_id.replace("/", "-")


ZONE_OF_DEP = {"automation": "tecnologia", "operations": "oeste", "strategy": "oeste", "finance": "oeste",
               "commercial": "leste", "marketing": "leste"}
ZONE_OF_ROOM = {}
for reg in L["rooms"]:
    if reg.get("in_core") or reg["kind"] == "board":
        continue
    rid = rid_of(reg["id"])
    tech = reg["department"] == "automation"
    zone = ZONE_OF_DEP.get(reg["department"], "comuns") if reg["kind"] != "common" or reg["id"] != "comum/lounge" else "leste"
    ZONE_OF_ROOM[rid] = zone
    _b = set(bpy.data.objects)
    _seats0 = len(G["SEATS"])
    r, side = build_room_shell(rid, reg)
    room_lights(rid, r, reg["id"], 520.0 if reg.get("status", "active") != "planned" else 170.0)   # "em breve": luz baixa
    if reg["kind"] == "common":
        furnish_common(reg["id"], rid, r, side)
    else:
        furnish_tech(reg["id"], rid, r, side, max(reg["desks"], PEOPLE_IN.get(reg["id"], 0) + (0 if reg["kind"] == "director" else 1)))
    ROOM_OBJS[rid] = set(bpy.data.objects) - _b
    for (sx, sy, sz, srot, sjit) in G["SEATS"][_seats0:]:
        SEATS_OUT.append({"room": rid, "pos": b2t((sx, sy, sz)), "rot": round(srot + sjit, 4),
                          "lead": reg["kind"] == "director"})
    x0, y0, x1, y1 = r
    d = DOORS[rid]
    sg = {"n": (d["door"][0], y1 + 0.02), "s": (d["door"][0], y0 - 0.02), "e": (x1 + 0.02, d["door"][1]), "w": (x0 - 0.02, d["door"][1])}[side]
    dep = reg.get("department")
    ROOMS_OUT.append({"id": rid, "reg": reg["id"], "zone": zone, "label": reg["name"] if reg["kind"] != "director" else "Sala do diretor",
                      "sub": DEP_NAME.get(dep, "Áreas comuns") if dep else "Áreas comuns", "box": [x0, y0, x1, y1], "floor": 0.0,
                      "kind": TECH_KIND.get(reg["id"], ROOM_KIND.get(reg["kind"], "people")), "status": reg.get("status", "active"),
                      "sign": b2t((sg[0], sg[1], 2.95)), "enter": b2t((*d["inside"], 0.0)), "door": b2t((*d["door"], 0.0)),
                      "signW": 3.0 if len(reg["name"]) > 16 else 2.4, "identity": reg.get("identity", "")})
# recepção (área aberta da planta, junto à entrada principal) e os blocos de apoio: placas e fichas na página
for sp in L["support"]:
    r_ = sp["rect"]
    _b = set(bpy.data.objects)
    if sp["id"] == "recepcao":
        furnish_reception(r_)
        zone_ = "comuns"
    else:
        zone_ = "casca"
    sid = "hq-" + sp["id"]
    ROOM_OBJS[sid] = set(bpy.data.objects) - _b
    ZONE_OF_ROOM[sid] = zone_
    cxs, cys = (r_["x0"] + r_["x1"]) / 2, (r_["y0"] + r_["y1"]) / 2
    rec = sp["id"] == "recepcao"
    ROOMS_OUT.append({"id": sid, "reg": None, "zone": zone_, "label": "Recepção" if rec else "Apoio",
                      "sub": "Entrada principal" if rec else "Copa · sanitários · sala técnica", "box": [r_["x0"], r_["y0"], r_["x1"], r_["y1"]],
                      "floor": 0.0, "kind": "area" if rec else "support", "status": "active",
                      "sign": b2t((cxs, r_["y1"] - (0.3 if rec else 0.28), 2.95)), "enter": b2t((cxs, cys + 2.5, 0.0)) if rec else None,
                      "door": None, "signW": 2.4, "identity": sp["name"], "open": rec})
# áreas livres (reservas dos departamentos e pontas das alas da Tecnologia): cantos de estar, nada de "estacionamento" vazio
ZONE_OF_FOR = {**ZONE_OF_DEP}
for e in L["expansion"]:
    if not e.get("inside"):
        continue
    r_ = e["rect"]
    _b = set(bpy.data.objects)
    w_, d_ = r_["x1"] - r_["x0"], r_["y1"] - r_["y0"]
    along_x = w_ >= d_
    n = max(1, int((w_ * d_) // 45))
    for k in range(n):
        t = (k + 0.5) / n
        cx_ = r_["x0"] + w_ * t if along_x else (r_["x0"] + r_["x1"]) / 2
        cy_ = (r_["y0"] + r_["y1"]) / 2 if along_x else r_["y0"] + d_ * t
        lounge_pod(f"{e['id']}_{k}", cx_, cy_, 0.0 if along_x else math.pi / 2)
    zid = "pod-" + e["id"]
    ROOM_OBJS[zid] = set(bpy.data.objects) - _b
    ZONE_OF_ROOM[zid] = ZONE_OF_FOR.get(e.get("for"), "comuns")
log(f"salas: {len(ROOMS_OUT)} ({sum(1 for z in ZONE_OF_ROOM.values() if z == 'tecnologia')} da Tecnologia), assentos {len(SEATS_OUT)}")

HQ_OBJS = set(bpy.data.objects) - CORE_OBJS


# ---------------------------------------------------------------- varredura de objetos soltos (nada flutuando)
def _hull(pts):
    pts = sorted(set(pts))
    if len(pts) < 3:
        return pts
    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, up = [], []
    for p_ in pts:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p_) <= 0:
            lo.pop()
        lo.append(p_)
    for p_ in reversed(pts):
        while len(up) >= 2 and cross(up[-2], up[-1], p_) <= 0:
            up.pop()
        up.append(p_)
    return lo[:-1] + up[:-1]


def _inside_hull(pt, hull, tol):
    if len(hull) < 3:
        return False
    n = len(hull)
    for i in range(n):
        a, b = hull[i], hull[(i + 1) % n]
        ex, ey = b[0] - a[0], b[1] - a[1]
        L = math.hypot(ex, ey) or 1e-9
        if (ex * (pt[1] - a[1]) - ey * (pt[0] - a[0])) / L < -tol:      # à direita da aresta = fora (com folga)
            return False
    return True


def float_scan(objs, gap=0.03):
    """Nada solto ou flutuando (revisão do CoS e do code-reviewer, parte 2), objeto por objeto:
    - no chão (algum vértice em z ≈ 0): os vértices de baixo precisam estar sobre piso/terreno de verdade (raio para baixo);
    - acima do chão: apoio REAL, não um vértice: ao menos 3 pontos de contato (a até `gap` de outra superfície) e o centro
      de massa (média dos vértices, em planta) dentro do polígono de contato (folga de 12 cm);
    - no forro: o mesmo, com o topo encostado no forro/teto."""
    from mathutils.bvhtree import BVHTree
    dg = bpy.context.evaluated_depsgraph_get()
    meshes = [o for o in bpy.data.objects if o.type == "MESH" and not o.hide_render and o.users_collection
              and o.users_collection[0].name not in ("lib", "misc", "people")]
    trees = {o.name: (BVHTree.FromObject(o, dg), o.matrix_world.inverted(), o.matrix_world) for o in meshes}
    bad, checked = [], 0

    def touching(o, v):
        for nm, (t, inv, mw) in trees.items():
            if nm == o.name:
                continue
            hit = t.find_nearest(inv @ v, gap)
            if hit[0] is not None and ((mw @ hit[0]) - v).length <= gap:
                return True
        return False

    def ground_below(o, v):
        for nm, (t, inv, mw) in trees.items():
            if nm == o.name:
                continue
            org = inv @ (v + Vector((0, 0, 0.05)))
            d_ = (inv.to_3x3() @ Vector((0, 0, -1))).normalized()
            hit = t.ray_cast(org, d_, 0.15)
            if hit[0] is not None:
                return True
        return False
    for o in objs:
        if o.type != "MESH" or not o.users_collection or o.users_collection[0].name in ("lib", "misc", "lights", "people"):
            continue
        me = o.evaluated_get(dg).to_mesh()
        vs = [o.matrix_world @ v.co for v in me.vertices]
        o.evaluated_get(dg).to_mesh_clear()
        if not vs:
            continue
        checked += 1
        zmin = min(v.z for v in vs)
        if o.name in ("hq_grass", "hq_floor", "hq_paving"):
            continue                                   # o próprio chão
        if zmin <= 0.001:
            low = [v for v in vs if v.z <= 0.02][:: max(1, len(vs) // 200)][:12]
            if not all(ground_below(o, v) for v in low):
                bad.append({"name": o.name, "z": round(zmin, 3), "why": "no chão sem piso embaixo", "at": [round(c, 2) for c in low[0]]})
            continue
        ceil = o.users_collection[0].name == "ceil"
        com = (sum(v.x for v in vs) / len(vs), sum(v.y for v in vs) / len(vs))
        ok_any = False
        for key in ((lambda v: v.z), (lambda v: -v.z)) if ceil else ((lambda v: v.z),):
            lim = key(min(vs, key=key))
            ends = [v for v in vs if key(v) < lim + 0.02]
            ends = ends[:: max(1, len(ends) // 120)][:120]
            contacts = [(round(v.x, 3), round(v.y, 3)) for v in ends if touching(o, v)]
            if len(set(contacts)) >= 3 and _inside_hull(com, _hull(contacts), 0.12):
                ok_any = True
                break
        if not ok_any:
            bad.append({"name": o.name, "z": round(zmin, 3), "why": "sem apoio real (menos de 3 contatos ou centro fora)",
                        "at": [round(c, 2) for c in vs[0]]})
    return checked, bad


FLOAT_CHECKED, FLOAT_BAD = float_scan(sorted(set(bpy.data.objects) - CORE_OBJS, key=lambda o: o.name))
log(f"varredura de objetos soltos: {FLOAT_CHECKED} objetos, soltos: {len(FLOAT_BAD)} {[(b['name'], b['z'], b['why'][:12]) for b in FLOAT_BAD]}")
FURN_ZONES = ("tecnologia", "oeste", "leste", "comuns")          # zonas mobiliadas (um GLB e um lightmap de móveis cada)
ZONE_OBJS = {z: set().union(*([ROOM_OBJS[r] for r, zz in ZONE_OF_ROOM.items() if zz == z] or [set()])) for z in FURN_ZONES}
TECH_OBJS = set().union(*ZONE_OBJS.values())                   # tudo o que não é casca
CORE_NAMES = {o.name for o in CORE_OBJS}                 # nomes: os objetos juntados no bake deixam de existir
ZONE_NAMES = {o.name: z for z, objs in ZONE_OBJS.items() for o in objs}


# ================================================================ renders de teste (antes do bake)
def test_cam(key):
    cams = {"over": ((-38.0, -95.0, 70.0), (0.0, -16.0, 0.0), 40.0), "tec": ((0.0, -62.0, 26.0), (0.0, -37.0, 0.0), 46.0),
            "tec_in": ((-20.5, -29.6, 1.7), (-17.0, -35.0, 1.0), 62.0), "dir": ((1.6, -29.4, 1.65), (-0.6, -35.5, 1.1), 62.0),
            "recep": ((28.5, -13.6, 1.65), (25.5, -24.0, 1.4), 62.0)}
    loc, tgt, fov = cams[key]
    cd = bpy.data.cameras.new("cam_" + key)
    cd.sensor_fit = "VERTICAL"
    cd.angle_y = math.radians(fov * 9 / 16 * 16 / 9 * 0.62)
    co = bpy.data.objects.new("cam_" + key, cd)
    co.location = loc
    co.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    COLL["misc"].objects.link(co)
    return co


for key in [k for k in args.test_render.split(",") if k]:
    SCN.camera = test_cam(key)
    cut = key in ("over", "tec")
    COLL["ceil"].hide_render = cut
    COLL["front"].hide_render = cut
    SCN.view_settings.exposure = 1.5 if cut else 0.3
    SCN.render.resolution_x, SCN.render.resolution_y, SCN.render.resolution_percentage = args.test_width, round(args.test_width * 9 / 16), 100
    SCN.cycles.samples = args.test_samples
    SCN.cycles.use_denoising = True
    SCN.render.image_settings.file_format = "PNG"
    SCN.render.filepath = os.path.join(CACHE, f"test_{key}.png")
    t = time.time()
    bpy.ops.render.render(write_still=True)
    COLL["ceil"].hide_render = False
    COLL["front"].hide_render = False
    log(f"render de teste {key} em {time.time() - t:.0f}s")
if args.test_only:
    sys.exit(0)


# ================================================================ 5. colisão (modo Andar) das áreas novas
SEGS = []


def seg(a, b):
    SEGS.append([round(a[0], 3), round(-a[1], 3), round(b[0], 3), round(-b[1], 3)])


def poly(pts, closed=True, skip=None):
    n = len(pts)
    for i in range(n if closed else n - 1):
        a, b = pts[i], pts[(i + 1) % n]
        if skip and skip((a[0] + b[0]) / 2, (a[1] + b[1]) / 2):
            continue
        seg(a, b)


# perímetro (com as duas entradas abertas) e blocos de apoio
for (a, b) in (((BX0, BY0), (BX1, BY0)), ((BX0, BY1), (BX1, BY1)), ((BX0, BY0), (BX0, BY1)), ((BX1, BY0), (BX1, BY1))):
    n = max(1, int(round(math.hypot(b[0] - a[0], b[1] - a[1]) / 3.0)))      # os mesmos módulos de 3 m da fachada (vão da porta igual)
    for i in range(n):
        p0 = (a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n)
        p1 = (a[0] + (b[0] - a[0]) * (i + 1) / n, a[1] + (b[1] - a[1]) * (i + 1) / n)
        mid = ((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2)
        if not any(math.hypot(mid[0] - ex, mid[1] - ey) < DOOR_W / 2 for ex, ey in ENTR):
            seg(p0, p1)
for s in SUPPORT:
    r = s["rect"]
    poly([(r["x0"] + 0.3, r["y0"] + 0.3), (r["x1"] - 0.3, r["y0"] + 0.3), (r["x1"] - 0.3, r["y1"] - 0.3), (r["x0"] + 0.3, r["y1"] - 0.3)])
for rid, d in DOORS.items():
    _p = d["path"]
    for i in range(len(_p)):                        # a mesma regra do vidro (door_gap): a passagem a pé é a porta que se vê
        a, b = _p[i], _p[(i + 1) % len(_p)]
        if not door_gap(a[0], a[1], b[0], b[1], d["gap"]):
            seg(a, b)
COLLIDE = {"desk", "meeting_table", "coffee", "hq_shelf", "modern_arm_chair_01", "floorlamp"}
for o in HQ_OBJS:
    if o.type == "MESH" and (base(o) in COLLIDE or o.name.endswith(("_table", "_drafting"))
                             or o.name.startswith(("bk_reception_wall", "bk_reception_desk", "bk_counter"))):   # balcões e o painel da recepção
        mw = o.matrix_world
        bb = [mw @ Vector(c) for c in o.bound_box]
        zs = [v.z for v in bb]
        pts = [(v.x, v.y) for v in bb if abs(v.z - min(zs)) < 1e-4][:4]
        if len(pts) == 4 and max(zs) - min(zs) > 0.25:
            ccx, ccy = sum(p[0] for p in pts) / 4, sum(p[1] for p in pts) / 4
            pts.sort(key=lambda p: math.atan2(p[1] - ccy, p[0] - ccx))
            poly(pts)
log(f"colisão: {len(SEGS)} segmentos")


# ================================================================ 6. grupos de lightmap e bake (mesma receita do export_phase1b)
def select_only(objs):
    bpy.context.view_layer.update()
    for o in list(bpy.context.view_layer.objects):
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


def join(objs, name, cname):
    for o in objs:
        make_single(o)
        for c in list(o.users_collection):
            c.objects.unlink(o)
        COLL[cname].objects.link(o)
        if not o.data.uv_layers:
            G["world_uv"](o, 1.0)
        for uvl in list(o.data.uv_layers)[1:]:
            o.data.uv_layers.remove(uvl)
    if len(objs) > 1:
        select_only(objs)
        bpy.ops.object.join()
    ob = objs[0] if len(objs) == 1 else bpy.context.view_layer.objects.active
    ob.name = name
    return ob


def lightmap_uv(ob, size, planar=None):
    me = ob.data
    if not me.uv_layers:
        me.uv_layers.new(name="UVMap")
    me.uv_layers[0].name = "UVMap"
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


def pick(objs, pred):
    return [o for o in objs if o.type == "MESH" and len(o.data.polygons) and pred(o)]


SC = 4 if args.preview else 1
LMR = args.lm
SHELL = HQ_OBJS - TECH_OBJS
BAKED_FURN = ("desk", "meeting_table", "coffee", "hq_shelf", "sofa_frame", "sofa_seat", "sofa_back", "cushion", "pot_big")
BAKED_END = ("_woodfloor", "_slats", "_table", "_rug", "_drafting")
GROUPS = {
    # chave: (objetos, coleção, (w, h), planar, camada, zona)
    "hq_floor": (pick(SHELL, lambda o: o.name == "hq_floor"), "arch", (LMR, round(LMR * (BY1 - BY0) / (BX1 - BX0))), (BX0, BY0, BX1, BY1), None, "casca"),
    "hq_ceil": (pick(SHELL, lambda o: o.name in ("hq_ceiling", "hq_roof") or o.name.startswith("hq_baffles_")), "ceil", (LMR // 2, LMR // 2), None, "ceiling", "casca"),
    # a cobertura dos blocos de apoio fica FORA do bake: embaixo do forro ela sai preta, e só aparece na vista de cima
    # (sem forro); com a sonda ela tem o tom de concreto que se vê de cima
    "hq_arch": (pick(SHELL, lambda o: o.name.startswith(("hq_fascia", "hq_support_", "hq_supportcap_", "hq_core_cladding", "hq_edge_planters"))),
                "arch", (LMR // 2, LMR // 2), None, None, "casca"),
    "hq_ext": (pick(SHELL, lambda o: o.name == "hq_grass"), "ext", (LMR // 2, LMR // 2), (-200.0, -220.0, 200.0, 190.0), None, "casca"),
    # calçada e caminhos num lightmap planar próprio: em cima da praça, com o mesmo UV planar, o bake saía preto
    "hq_pave": (pick(SHELL, lambda o: o.name == "hq_paving"), "ext", (LMR // 2, LMR // 4), (BX0 - 35.0, BY0 - 5.0, BX1 + 35.0, BY1 + 5.0), None, "casca"),
}
for _z, _key in (("tecnologia", "hq_tech"), ("oeste", "hq_oeste"), ("leste", "hq_leste"), ("comuns", "hq_comuns")):
    _objs = pick(ZONE_OBJS[_z], lambda o: base(o) in BAKED_FURN or o.name.startswith("bk_") or o.name.endswith(BAKED_END))
    if _objs:
        GROUPS[_key] = (_objs, "furn", (LMR, LMR), None, None, _z)
GROUP_SPP = {"hq_floor": 1.0, "hq_ceil": 0.4, "hq_arch": 0.6, "hq_ext": 0.4, "hq_pave": 0.5, "hq_tech": 0.75, "hq_oeste": 0.75, "hq_leste": 0.75, "hq_comuns": 0.75}
LMOBJ, ZONE_OF = {}, {}
for key, (objs, cname, size, planar, layer, zone) in GROUPS.items():
    assert objs, f"grupo {key} vazio"
    objs = sorted(objs, key=lambda o: o.name)        # ordem fixa: o mesmo UV de lightmap a cada build (permite refazer só um grupo)
    ob = join(objs, "LM_" + key, cname)
    w, h = max(64, size[0] // SC), max(64, size[1] // SC)
    lightmap_uv(ob, w, planar)
    ob["lm"] = key
    if layer:
        ob["layer"] = layer
    LMOBJ[key] = (ob, w, h)
    ZONE_OF[ob.name] = zone
    log(f"grupo {key}: {len(objs)} objetos, {len(ob.data.polygons)} faces, lightmap {w}x{h}")


def denoise(img, w, h):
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
    t = time.time()
    raw = np.zeros(w * h * 4, np.float32)
    for _try in range(2):
        bpy.ops.object.bake(type="DIFFUSE", pass_filter={"DIRECT", "INDIRECT"}, use_clear=True, margin=8, target="IMAGE_TEXTURES")
        img.pixels.foreach_get(raw)
        if float(raw.max()) > 0.0:
            break
        log(f"AVISO: bake {key} voltou vazio; repetindo")
    dn = denoise(img, w, h)
    np.save(os.path.join(CACHE, f"lm_{key}.npy"), np.flipud(dn[..., :3]).astype(np.float16))
    log(f"bake {key} {w}x{h} {SCN.cycles.samples}spp em {time.time() - t:.0f}s; mediana {float(np.median(dn[..., :3])):.3f}")
    for m, n in added:
        m.node_tree.nodes.remove(n)
    ob.data.uv_layers.active = ob.data.uv_layers["UVMap"]


for o in COLL["text"].objects:
    if o.name.startswith(("sign_", "txt_", "txts_")) and not o.name.startswith(("txt_totem", "txt_logo")):
        o.hide_render = True
COLL["people"].hide_render = True
only = {k.strip() for k in args.only.split(",") if k.strip()}
if not args.no_bake:
    for key in LMOBJ:
        if not only or key in only:
            bake_lightmap(key)

# ================================================================ 7. materiais (mesmo manifesto do export_phase1b) e GLB por zona
EXP = runpy.run_path(os.path.join(HERE, "hq_describe.py"), init_globals={"bpy": bpy, "np": np, "os": os, "CACHE": CACHE, "G": G})
describe = EXP["describe"]
HQ_EXPORT = [o for o in bpy.data.objects if o.type == "MESH" and o.name not in CORE_NAMES and len(o.data.polygons)
             and o.users_collection and o.users_collection[0].name not in ("lib", "misc", "lights", "people")]
MATS = {}
for o in HQ_EXPORT:
    for s in o.material_slots:
        if s.material and s.material.name.startswith(("M_", "E_")) and s.material.name not in MATS:
            MATS[s.material.name] = describe(s.material)
log(f"materiais: {len(MATS)}")
NEED_UV = {"pbr", "floor", "emit_tex", "leafcard"}


def screen_uv(me):
    """Faces de tela (emit_tex) recebem UV 0..1 no plano da tela (largura em x, altura em z, como no export do trecho)."""
    scr = {i for i, m in enumerate(me.materials) if m and m.name.startswith(("M_scr", "M_ui"))}
    if not scr:
        return False
    if not me.uv_layers:
        me.uv_layers.new(name="UVMap")
    uv = me.uv_layers[0].data
    vs = [me.vertices[me.loops[li].vertex_index].co for p in me.polygons if p.material_index in scr for li in p.loop_indices]
    x0, x1 = min(v.x for v in vs), max(v.x for v in vs)
    z0, z1 = min(v.z for v in vs), max(v.z for v in vs)
    for p in me.polygons:
        for li in p.loop_indices:
            co = me.vertices[me.loops[li].vertex_index].co
            uv[li].uv = ((co.x - x0) / max(1e-6, x1 - x0), (co.z - z0) / max(1e-6, z1 - z0)) if p.material_index in scr else (0.0, 0.0)
    return True


for _me in {o.data for o in HQ_EXPORT}:
    screen_uv(_me)
_seen = set()
for o in HQ_EXPORT:
    me = o.data
    if me.name in _seen or o.get("lm"):
        continue
    _seen.add(me.name)
    mats = [m for m in me.materials if m]
    if not me.uv_layers and any(MATS.get(m.name, {}).get("kind") in NEED_UV for m in mats):
        G["world_uv"](o, 1.0)
    if mats and all(m.name in MATS and MATS[m.name]["kind"] not in NEED_UV for m in mats):
        for uvl in list(me.uv_layers):
            me.uv_layers.remove(uvl)
for o in HQ_EXPORT:
    if o.users_collection[0] == COLL["ceil"] or o.name.endswith("_ceilplate"):
        o["layer"] = "ceiling"
    for rid in ROOM_OBJS:
        if o.name.startswith(f"room_{rid}_") or o.name.startswith(f"LED_roombase_{rid}"):
            o["room"] = rid
for name in MATS:
    m = bpy.data.materials[name]
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    p = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(p.outputs[0], out.inputs[0])
    c = MATS[name].get("color") or MATS[name].get("tint") or [0.5, 0.5, 0.5]
    p.inputs["Base Color"].default_value = (*c[:3], 1.0)
for o in HQ_EXPORT:
    if o.parent:
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = mw
ZONES = {"casca": [], **{z: [] for z in FURN_ZONES}}
for o in HQ_EXPORT:
    ZONES[ZONE_OF.get(o.name) or ZONE_NAMES.get(o.name, "casca")].append(o)
ZONES = {z: objs for z, objs in ZONES.items() if objs}
for z, objs in ZONES.items():
    select_only(objs)
    glb = os.path.join(CACHE, f"{z}_raw.glb")
    bpy.ops.export_scene.gltf(filepath=glb, export_format="GLB", use_selection=True, export_apply=True, export_extras=True,
                              export_texcoords=True, export_normals=True, export_cameras=False, export_lights=False,
                              export_image_format="WEBP", export_image_quality=80, export_yup=True, export_materials="EXPORT",
                              export_vertex_color="NONE")
    log(f"GLB {z}: {os.path.getsize(glb) / 1e6:.2f} MB, {len(objs)} objetos")

# ================================================================ 8. data_raw.json da sede
ZONE_TITLE = {"casca": "Casca da sede (piso, forro, fachadas, circulação, apoio)", "tecnologia": "Ala de Tecnologia",
              "oeste": "Operações, Estratégia e Finanças", "leste": "Comercial, Marketing e Café & Lounge",
              "comuns": "Criação, Reuniões, Projetos e Recepção"}
ZONE_BOX = {}
for z in FURN_ZONES:                                   # caixa de cada zona (three: x0, z0, x1, z1) para carregar por proximidade
    bx = [r["box"] for r in ROOMS_OUT if r["zone"] == z]
    if bx:
        ZONE_BOX[z] = [min(b[0] for b in bx), -max(b[3] for b in bx), max(b[2] for b in bx), -min(b[1] for b in bx)]
cx, cy = (BX0 + BX1) / 2, (BY0 + BY1) / 2
PROBES = {r["id"]: b2t(((r["box"][0] + r["box"][2]) / 2, (r["box"][1] + r["box"][3]) / 2, 1.5)) for r in ROOMS_OUT}
for c in CIRC:
    rr = c["rect"]
    PROBES["hq-" + c["id"]] = b2t(((rr["x0"] + rr["x1"]) / 2, (rr["y0"] + rr["y1"]) / 2, 1.6))
DATA = {
    "meta": {"floatCheck": {"checked": FLOAT_CHECKED, "floating": FLOAT_BAD, "gap_m": 0.03}, "built": time.strftime("%Y-%m-%d %H:%M"), "preview": args.preview, "samples": args.samples, "lm": args.lm, "mood": "final",
             "bounds": [BX0, BY0, BX1, BY1], "core": [CX0, CY0, CX1, CY1], "wingCeil": WING_H, "roomH": ROOM_H,
             "units": "metros; coordenadas three.js (Y para cima, Z = -Y do Blender)", "layout": "T-0029 layout.json"},
    "zones": [{"id": z, "file": f"{z}.glb", "name": ZONE_TITLE[z], "box": ZONE_BOX.get(z)} for z in ZONES],
    "coreDoors": [b2t((x, y, 0.0)) for x, y in CORE_DOORS],
    "cameras": {"overview": {"pos": b2t((cx - 42.0, cy - 88.0, 72.0)), "target": b2t((cx, cy, 1.5)), "fov": 42.0, "shiftY": 0.0}},
    "rooms": ROOMS_OUT,
    "seats": SEATS_OUT,
    "walk": {"segs": SEGS},
    "probes": PROBES,
    "materials": MATS,
    "lightmaps": {k: {"w": w, "h": h, "zone": ZONE_OF["LM_" + k]} for k, (_o, w, h) in LMOBJ.items()},
}
with open(os.path.join(CACHE, "data_raw.json"), "w") as f:
    json.dump(DATA, f, ensure_ascii=False, indent=1)
log("fim; rode hq_pack.py")
