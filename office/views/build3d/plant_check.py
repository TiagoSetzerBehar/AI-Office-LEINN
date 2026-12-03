"""Varredura de plantas soltas (pedido do fundador: "nada solto ou flutuando").

Monta a cena exatamente como export_phase1b.py a deixa antes do bake (luz final, plantas reduzidas para o navegador,
árvores leves) e, para CADA objeto de planta (modelos da Poly Haven, árvore do canteiro, árvores e cartões de folhas),
separa as partes soltas (pedaços de malha sem vértices em comum) e mede a distância de cada parte até a geometria mais
próxima que não seja ela mesma (o resto da planta, o vaso, a terra do canteiro, o piso, a mesa...). Parte com mais de
--gap (padrão 3 cm) de folga = solta no ar. Grava um relatório JSON e sai com código 1 se houver parte solta grande.

Uso: $PY plant_check.py --assets <assets> --cache <rascunho> [--decim plant=ratio,...] [--report <arquivo.json>]
"""
import argparse
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser()
ap.add_argument("--assets", required=True)
ap.add_argument("--cache", required=True)
ap.add_argument("--lookdev-cache", default="")
ap.add_argument("--gap", type=float, default=0.03)
ap.add_argument("--min-verts", type=int, default=8, help="partes menores que isto (uma folha só) contam à parte")
ap.add_argument("--report", default="")
ap.add_argument("--decim", default="", help="troca as reduções do export: pachira_aquatica_01=0.5,potted_plant_01=0.3")
ap.add_argument("--probe", default="", help="x,y,z;x,y,z (Blender): lista os objetos mais próximos de cada ponto e sai")
ap.add_argument("--export-plants", default="", help="grava um GLB só com as plantas (como ficaram) neste caminho")
args = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])

import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Vector  # noqa: E402
from mathutils.bvhtree import BVHTree  # noqa: E402

T0 = time.time()
# cena do export (até as árvores leves e as reduções), sem bake: o export para em --test-only
src = os.path.join(HERE, "export_phase1b.py")
sys.argv = [src, "--assets", args.assets, "--out", os.path.join(args.cache, "out"), "--cache", args.cache,
            "--lookdev-cache", args.lookdev_cache or os.path.join(args.cache, "lookdev_cache"), "--test-only"]
E = {"__name__": "export_phase1b", "__file__": src}
code = open(src).read()
if args.decim:                       # experimenta outras reduções sem mexer no export (antes de gravar a escolha nele)
    import re
    for kv in args.decim.split(","):
        k, r_ = kv.split("=")
        code, n = re.subn(rf'"{k}": [0-9.]+', f'"{k}": {float(r_)}', code, count=1)
        assert n == 1, f"redução {k} não encontrada no export"
# antes de reduzir: o tamanho original de cada modelo (uma redução forte estica triângulos para longe da planta)
_hook = "for _mid, _r in DECIM.items():"
assert _hook in code
code = code.replace(_hook, "ORIG_BB = {_m: (tuple(min(v.co[a] for v in G['LIB'][_m].data.vertices) for a in range(3)), "
                           "tuple(max(v.co[a] for v in G['LIB'][_m].data.vertices) for a in range(3))) for _m in DECIM if G['LIB'].get(_m)}\n" + _hook, 1)
try:
    exec(compile(code, src, "exec"), E)
except SystemExit:
    pass
print(f"[plantas] cena pronta em {time.time() - T0:.0f}s", flush=True)

if args.probe:
    from mathutils.bvhtree import BVHTree as _B
    pts = [Vector([float(c) for c in q.split(",")]) for q in args.probe.split(";")]
    dg = bpy.context.evaluated_depsgraph_get()
    res = {i: [] for i in range(len(pts))}
    for o in bpy.data.objects:
        if o.type != "MESH" or not o.visible_get() or o.hide_render or (o.users_collection and o.users_collection[0].name == "lib"):
            continue
        bvh = _B.FromObject(o, dg)
        inv = o.matrix_world.inverted()
        for i, pt in enumerate(pts):
            hit = bvh.find_nearest(inv @ pt, 1.5)
            if hit[0] is not None:
                res[i].append((round((o.matrix_world @ hit[0] - pt).length, 3), o.name, [round(c, 2) for c in o.matrix_world @ hit[0]]))
    for i, pt in enumerate(pts):
        print("[sonda]", list(pt), sorted(res[i])[:6], flush=True)
    sys.exit(0)
PLANT_RE = ("anthurium", "calathea", "fern_", "shrub_", "pachira", "potted_plant", "tree_wood", "tree_leaves", "exttree_",
            "desk_lamp_arm", "modern_arm_chair")   # também os outros modelos reduzidos da Poly Haven
# o que vai para phase1b/plants.glb (a página tira estes nomes do scene.glb e usa os daqui)
PLANTS_GLB = ("anthurium", "calathea", "fern_", "shrub_", "pachira", "potted_plant")
SKIP_SUPPORT = ("M_glass", "M_facade_glass", "M_glass_rail")


def is_plant(o):
    return o.type == "MESH" and o.name.startswith(PLANT_RE)


def world_mesh(o):
    dg = bpy.context.evaluated_depsgraph_get()
    me = o.evaluated_get(dg).to_mesh()
    mw = o.matrix_world
    v = np.array([mw @ x.co for x in me.vertices], np.float64).reshape(-1, 3)
    tris = []
    me.calc_loop_triangles()
    for t in me.loop_triangles:
        tris.append(tuple(t.vertices))
    o.evaluated_get(dg).to_mesh_clear()
    return v, np.array(tris, np.int64).reshape(-1, 3)


def parts_of(nv, tris):
    parent = np.arange(nv)

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    for a, b, c in tris:
        ra, rb, rc = find(a), find(b), find(c)
        parent[rb] = ra
        parent[find(rc)] = ra
    roots = np.array([find(i) for i in range(nv)])
    used = np.unique(tris.ravel()) if len(tris) else np.array([], np.int64)
    out = {}
    for i in used:
        out.setdefault(roots[i], []).append(i)
    return list(out.values())


# suporte: tudo o que não é planta nem vidro (piso, vasos, terra, mesas, paredes)
sup_v, sup_t, off = [], [], 0
for o in bpy.data.objects:
    if o.type != "MESH" or is_plant(o) or o.hide_render or not o.visible_get():
        continue
    if any(s.material and s.material.name.startswith(SKIP_SUPPORT) for s in o.material_slots):
        continue
    if o.users_collection and o.users_collection[0].name in ("lib", "people", "misc"):
        continue
    v, t = world_mesh(o)
    if not len(t):
        continue
    sup_v.append(v)
    sup_t.append(t + off)
    off += len(v)
SUP = BVHTree.FromPolygons([tuple(x) for x in np.concatenate(sup_v)], [tuple(x) for x in np.concatenate(sup_t)], all_triangles=True)
print(f"[plantas] suporte: {off} vértices", flush=True)

report = {"gap_m": args.gap, "objects": [], "floating": []}
LEAF_NEIGHBOR = 0.2     # folha de copa (losango) sem outra folha a até 20 cm = folha solta
LEAF_NEIGHBOR_CARD = 1.0   # cartão de folhas (árvores de fora, ~0,5–0,8 m de lado) sem outro cartão a até 1 m


def lonely_leaves(o):
    """Folhas da copa (faces de 4 vértices sem nada em comum) sem vizinha a até LEAF_NEIGHBOR: o mesmo critério que a
    página e o export usam para tirar as folhas soltas."""
    from mathutils.kdtree import KDTree
    v, t = world_mesh(o)
    parts = parts_of(len(v), t)
    cents = np.array([v[p].mean(0) for p in parts])
    kd = KDTree(len(cents))
    for i, c in enumerate(cents):
        kd.insert(Vector(c), i)
    kd.balance()
    r = LEAF_NEIGHBOR_CARD if o.name.endswith("_cards") else LEAF_NEIGHBOR     # cartões das árvores de fora são grandes
    return [i for i, c in enumerate(cents) if len(kd.find_range(Vector(c), r)) < 2], cents
for o in sorted([o for o in bpy.data.objects if is_plant(o) and o.visible_get() and not o.hide_render
                 and not (o.users_collection and o.users_collection[0].name in ("lib",))], key=lambda q: q.name):
    v, t = world_mesh(o)
    if not len(t):
        continue
    parts = parts_of(len(v), t)
    own = BVHTree.FromPolygons([tuple(x) for x in v], [tuple(x) for x in t], all_triangles=True)
    floating = []
    for p in parts:
        pv = v[p]
        pset = set(p)
        idx = p if len(p) <= 60 else list(np.array(p)[np.linspace(0, len(p) - 1, 60).astype(int)])
        best, attached = 1e9, False
        for i in idx:
            co = Vector(v[i])
            hit = SUP.find_nearest(co, 2.0)
            if hit[0] is not None:
                best = min(best, hit[3])
            if best <= args.gap or any(not pset.issuperset(t[ti]) for (_l, _n, ti, _d) in own.find_nearest_range(co, args.gap)):
                attached = True
                break
        if attached:
            continue
        if best > args.gap:
            floating.append({"verts": len(p), "gap_m": round(best if best < 1e8 else -1, 3),
                             "center": [round(float(c), 2) for c in pv.mean(0)], "zmin": round(float(pv[:, 2].min()), 2)})
    # a planta inteira precisa encostar no vaso/terra/piso: os vértices mais baixos (até 5 cm acima do mínimo) têm de
    # estar a até --gap de uma superfície de apoio (uma planta pode estar inteira "no ar", com as partes encostadas umas
    # nas outras: o caule que não chega ao vaso)
    zmin = float(v[:, 2].min())
    low = v[v[:, 2] < zmin + 0.05]
    base_gap = min((SUP.find_nearest(Vector(q), 2.0)[3] or 9.0) if SUP.find_nearest(Vector(q), 2.0)[0] is not None else 9.0
                   for q in low[:: max(1, len(low) // 40)])
    if o.name.startswith(("tree_leaves", "exttree_")) and o.name.endswith(("_leaves", "_cards")):
        base_gap = 0.0                                          # copa: conferida pelas folhas sem vizinha
    if base_gap > args.gap:                                     # base enterrada (tronco dentro da terra): há apoio logo acima
        lp = Vector(low[0])
        if SUP.ray_cast(lp, Vector((0, 0, 1)), 0.15)[0] is not None:
            base_gap = 0.0
    # uma planta só: nada a mais de 1,5 m da origem (os arquivos da Poly Haven trazem variantes lado a lado)
    spread = float(np.hypot(v[:, 0] - o.matrix_world.translation.x, v[:, 1] - o.matrix_world.translation.y).max())
    if o.name.startswith(PLANTS_GLB) and spread > 1.5:
        floating.append({"verts": len(v), "gap_m": round(spread, 2), "center": [round(float(c), 2) for c in v.mean(0)],
                         "zmin": round(float(v[:, 2].min()), 2), "spread_m": round(spread, 2)})
    if base_gap > args.gap:
        floating.append({"verts": len(v), "gap_m": round(base_gap, 3), "center": [round(float(c), 2) for c in v.mean(0)],
                         "zmin": round(zmin, 2), "whole_plant": True, "low_pt": [round(float(c), 2) for c in low[0]],
                         "origin": [round(c, 2) for c in o.matrix_world.translation]})
    big = [f for f in floating if f["verts"] >= args.min_verts]
    report["objects"].append({"name": o.name, "parts": len(parts), "floating": len(floating), "floating_big": len(big)})
    for f in floating:
        report["floating"].append({"object": o.name, **f})
    print(f"[plantas] {o.name}: {len(parts)} partes, soltas {len(floating)} (grandes {len(big)}), base a {base_gap:.3f} m do apoio, raio {spread:.2f} m", flush=True)

if args.report:
    json.dump(report, open(args.report, "w"), ensure_ascii=False, indent=1)
if args.export_plants:
    for img in bpy.data.images:                     # mesmo limite do export: texturas da Poly Haven até 512 px
        if img.users and img.size[0] > 512 and not img.name.startswith(("bake_", "lut", "leafcard", "scr_", "ui_")):
            img.scale(512, max(1, round(512 * img.size[1] / img.size[0])))
    for o in list(bpy.context.view_layer.objects):
        o.select_set(o.type == "MESH" and o.name.startswith(PLANTS_GLB) and o.visible_get() and not o.hide_render
                     and not (o.users_collection and o.users_collection[0].name == "lib"))   # as árvores têm luz por vértice no scene.glb
    bpy.ops.export_scene.gltf(filepath=args.export_plants, export_format="GLB", use_selection=True, export_apply=True,
                              export_yup=True, export_image_format="WEBP", export_image_quality=80, export_cameras=False, export_lights=False)
n_big = sum(o["floating_big"] for o in report["objects"])
# malha esticada: o modelo reduzido não pode passar do tamanho do original (2 cm de folga)
report["stretched"] = {}
for mid, (lo, hi) in E.get("ORIG_BB", {}).items():
    me = E["G"]["LIB"][mid].data
    lo2 = [min(v.co[a] for v in me.vertices) for a in range(3)]
    hi2 = [max(v.co[a] for v in me.vertices) for a in range(3)]
    grow = max(max(lo[a] - lo2[a], hi2[a] - hi[a]) for a in range(3))
    report["stretched"][mid] = round(grow, 3)
    print(f"[plantas] {mid}: o reduzido passa do original em {grow:.3f} m", flush=True)
n_big += sum(1 for g in report["stretched"].values() if g > 0.02)
report["lonely_leaves"] = {}
for o in bpy.data.objects:
    if o.type == "MESH" and (o.name == "tree_leaves" or o.name.endswith("_cards")) and o.visible_get():
        lone, cents = lonely_leaves(o)
        report["lonely_leaves"][o.name] = {"leaves": len(cents), "lonely": len(lone),
                                           "examples": [[round(float(x), 2) for x in cents[i]] for i in lone[:5]]}
        print(f"[plantas] {o.name}: {len(lone)} folhas sem vizinha (de {len(cents)})", flush=True)
n_big += sum(x["lonely"] for x in report["lonely_leaves"].values())
report["decim"] = {k: float(v) for k, v in E["DECIM"].items()}
report["tree_leaf_min_z"] = E.get("TREE_LEAF_MIN_Z")
report["floating_big_total"] = n_big
if args.export_plants:
    import hashlib
    report["plants_glb_raw_sha256"] = hashlib.sha256(open(args.export_plants, "rb").read()).hexdigest()
if args.report:
    json.dump(report, open(args.report, "w"), ensure_ascii=False, indent=1)
print(f"[plantas] TOTAL partes soltas grandes: {n_big}; pequenas: {len(report['floating']) - n_big}", flush=True)
sys.exit(1 if n_big else 0)
