"""Fase 1 (T-0020): protótipo arquitetônico do escritório da AI Office.

Gera por código, no Blender (bpy + Cycles), um trecho do prédio: átrio de pé-direito
alto, mezanino com laje e a sala de vidro da Direção, escada com patamar, duas salas de
vidro no térreo (Automação & Tecnologia; Dados & IA), lounge, canteiro com árvore e
fachada envidraçada. A luz é pré-calculada (bake de luz direta + indireta com Cycles)
em lightmaps no 2º UV; o resultado vai para o three.js como GLB + lightmaps + sondas
de ambiente (panoramas HDR renderizados no Cycles).

Uso (Python com o módulo bpy):
    python build_phase1.py --assets <pasta_assets> --out <office/views/prototype> \
        --cache <pasta_rascunho> [--samples 96] [--lm 2048] [--quick] [--ideal]

A pasta de assets vem de fetch_assets.py (Poly Haven, CC0). Nada é baixado aqui.
Saídas em --out: phase1.glb, lm_*.webp, probe_*.hdr, bg.jpg, phase1.json.
Com --ideal: render Cycles "ideal" do mesmo ângulo da referência (ideal.png).
"""
import argparse
import json
import math
import os
import sys
import time

import bpy  # noqa: I001  (bpy precisa vir antes de bmesh/mathutils)
import bmesh
import numpy as np
from mathutils import Vector

# ---------------------------------------------------------------- argumentos
ap = argparse.ArgumentParser()
ap.add_argument("--assets", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--cache", required=True)
ap.add_argument("--samples", type=int, default=96)
ap.add_argument("--lm", type=int, default=2048)
ap.add_argument("--probe-samples", type=int, default=48)
ap.add_argument("--quick", action="store_true", help="tudo em baixa resolução (teste do pipeline)")
ap.add_argument("--ideal", action="store_true", help="render Cycles do ângulo da referência")
ap.add_argument("--ideal-samples", type=int, default=128)
ap.add_argument("--ideal-only", action="store_true", help="só monta a cena e renderiza o ideal")
ap.add_argument("--test-cam", default="", help="render de teste rápido de uma câmera (ref|over|close)")
ap.add_argument("--skip-bake", action="store_true", help="reaproveita lightmaps já gravados em --out")
ap.add_argument("--skip-probes", action="store_true", help="reaproveita sondas e fundo já gravados em --out")
args = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])

ASSETS = os.path.abspath(args.assets)
OUT = os.path.abspath(args.out)
CACHE = os.path.abspath(args.cache)
os.makedirs(OUT, exist_ok=True)
os.makedirs(CACHE, exist_ok=True)
if args.quick:
    args.samples, args.lm, args.probe_samples, args.ideal_samples = 8, 512, 8, 16

T0 = time.time()


def log(*a):
    print(f"[{time.time() - T0:7.1f}s]", *a, flush=True)


# ---------------------------------------------------------------- dimensões (metros, Z para cima)
X0, X1, Y0, Y1 = -16.0, 16.0, -17.0, 13.0      # trecho do prédio
H_CEIL = 7.8                                    # pé-direito do átrio
ML = 3.8                                        # nível do mezanino (topo da laje)
SLAB_T = 0.4
ROOM_H = 3.3                                    # salas do térreo
DIR_H = 3.0                                     # sala da Direção (sobre o mezanino)
RISERS = 21
RISE = ML / RISERS
TREAD = 0.28
STAIR_X0, STAIR_X1 = 11.4, 13.0
WARM = (1.0, 0.50, 0.21)                        # ~3300 K (linear)
WARM_SOFT = (1.0, 0.62, 0.36)                   # ~3800 K para luz geral


def srgb2lin(c):
    c = np.asarray(c, dtype=np.float64) / 255.0
    return tuple(np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4))


# ---------------------------------------------------------------- cena limpa
bpy.ops.wm.read_factory_settings(use_empty=True)
SCN = bpy.context.scene
SCN.render.engine = "CYCLES"
SCN.cycles.device = "CPU"
SCN.view_settings.view_transform = "AgX"
SCN.view_settings.look = "AgX - Medium High Contrast" if "AgX - Medium High Contrast" in [
    i.identifier for i in SCN.view_settings.bl_rna.properties["look"].enum_items] else "None"
SCN.view_settings.exposure = 0.0
SCN.render.use_compositing = False
SCN.render.use_sequencer = False
SCN.cycles.use_light_tree = True
SCN.cycles.max_bounces = 6
SCN.cycles.diffuse_bounces = 4
SCN.cycles.glossy_bounces = 2
SCN.cycles.transparent_max_bounces = 16
SCN.cycles.transmission_bounces = 4
SCN.cycles.caustics_reflective = False
SCN.cycles.caustics_refractive = False
SCN.cycles.sample_clamp_indirect = 8.0
SCN.cycles.blur_glossy = 1.0

COLL = {}
for cname in ["arch", "ceil", "glass", "frame", "led", "furn", "lib", "lights", "text", "misc"]:
    c = bpy.data.collections.new(cname)
    SCN.collection.children.link(c)
    COLL[cname] = c
COLL["lib"].hide_render = True

DATA = {"rooms": [], "seats": [], "cameras": {}, "labels": [], "lightmaps": {}, "probes": [], "walk": {}}


def b2t(v):
    """Blender (x, y, z) Z-up -> three.js (x, y, z) Y-up."""
    return [round(v[0], 4), round(v[2], 4), round(-v[1], 4)]


# ---------------------------------------------------------------- texturas derivadas
def load_img(path):
    return bpy.data.images.load(path, check_existing=True)


def derived_texture(src, name, tint_srgb, contrast=1.0, size=1024, lift=0.0):
    """Mantém o detalhe (luminância) de uma textura CC0 e troca a cor (para casar com a referência)."""
    out_path = os.path.join(CACHE, "tex", name + ".jpg")
    if os.path.exists(out_path):
        return load_img(out_path)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    im = load_img(src)
    if tuple(im.size) != (size, size):
        im.scale(size, size)
    px = np.empty(size * size * 4, np.float32)
    im.pixels.foreach_get(px)
    px = px.reshape(size, size, 4)
    lum = px[..., 0] * 0.2126 + px[..., 1] * 0.7152 + px[..., 2] * 0.0722
    detail = lum / max(1e-4, float(lum.mean()))
    f = 1.0 + contrast * (detail - 1.0) + lift
    t = np.array(tint_srgb, np.float32) / 255.0
    out = np.ones_like(px)
    for c in range(3):
        out[..., c] = np.clip(t[c] * f, 0, 1)
    new = bpy.data.images.new(name, size, size)
    new.pixels.foreach_set(out.ravel())
    new.filepath_raw = out_path
    new.file_format = "JPEG"
    try:
        new.save(quality=90)
    except TypeError:
        new.save()
    bpy.data.images.remove(new)
    bpy.data.images.remove(im)
    return load_img(out_path)


def screen_texture(name, kind, w=512, h=288, seed=0):
    """Telas dos monitores (código, painéis de dados) desenhadas por código."""
    out_path = os.path.join(CACHE, "tex", name + ".png")
    if os.path.exists(out_path):
        return load_img(out_path)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    rng = np.random.default_rng(seed)
    img = np.zeros((h, w, 3), np.float32)
    bg = np.array([0.03, 0.05, 0.12])
    img[:] = bg
    if kind == "code":
        img[:, :] = (0.05, 0.06, 0.10)
        img[:, :70] = (0.08, 0.09, 0.15)
        y = 14
        while y < h - 10:
            indent = rng.integers(0, 4) * 18
            x = 84 + indent
            for _ in range(rng.integers(1, 5)):
                ln = rng.integers(16, 90)
                col = [(0.55, 0.75, 1.0), (0.85, 0.6, 1.0), (0.6, 0.95, 0.7), (1.0, 0.8, 0.45), (0.8, 0.82, 0.88)][rng.integers(0, 5)]
                img[y:y + 5, x:min(w - 10, x + ln)] = col
                x += ln + 10
            y += 13
    else:
        img[:, :] = (0.04, 0.06, 0.13)
        for i, (x0, y0, x1, y1) in enumerate([(12, 12, 250, 140), (262, 12, 500, 140), (12, 152, 170, 276), (182, 152, 340, 276), (352, 152, 500, 276)]):
            img[y0:y1, x0:x1] = (0.07, 0.10, 0.20)
            if i == 0:
                xs = np.arange(x0 + 6, x1 - 6)
                ys = (y1 - 20 - (np.sin(xs / 17.0 + seed) * 0.5 + 0.5) * (y1 - y0 - 40)).astype(int)
                for xx, yy in zip(xs, ys):
                    img[yy:yy + 3, xx] = (0.35, 0.65, 1.0)
            elif i == 1:
                for b in range(10):
                    bh = int(rng.uniform(0.2, 0.95) * (y1 - y0 - 24))
                    bx = x0 + 10 + b * 22
                    img[y1 - 10 - bh:y1 - 10, bx:bx + 14] = (0.55, 0.45, 1.0) if b % 2 else (0.3, 0.7, 1.0)
            else:
                cy, cx, r = (y0 + y1) // 2, (x0 + x1) // 2, 44
                yy, xx = np.mgrid[y0:y1, x0:x1]
                d = np.hypot(yy - cy, xx - cx)
                ang = (np.arctan2(yy - cy, xx - cx) + np.pi) / (2 * np.pi)
                ring = (d < r) & (d > r - 12)
                sub = img[y0:y1, x0:x1]
                sub[ring & (ang < 0.68)] = (0.35, 0.8, 1.0)
                sub[ring & (ang >= 0.68)] = (0.25, 0.25, 0.45)
    new = bpy.data.images.new(name, w, h)
    rgba = np.ones((h, w, 4), np.float32)
    rgba[..., :3] = img[::-1]
    new.pixels.foreach_set(rgba.ravel())
    new.filepath_raw = out_path
    new.file_format = "PNG"
    new.save()
    bpy.data.images.remove(new)
    return load_img(out_path)


# ---------------------------------------------------------------- materiais
def new_mat(name):
    m = bpy.data.materials.new(name)
    try:
        if not m.use_nodes:
            m.use_nodes = True
    except Exception:
        pass
    return m


def principled(m):
    for n in m.node_tree.nodes:
        if n.type == "BSDF_PRINCIPLED":
            return n
    p = m.node_tree.nodes.new("ShaderNodeBsdfPrincipled")
    out = [n for n in m.node_tree.nodes if n.type == "OUTPUT_MATERIAL"][0]
    m.node_tree.links.new(p.outputs[0], out.inputs[0])
    return p


def pbr(name, color=(0.8, 0.8, 0.8), rough=0.5, metal=0.0, tex=None, emis_tex=None, emis_strength=0.0, lightmapped=False):
    m = new_mat(name)
    p = principled(m)
    p.inputs["Base Color"].default_value = (*color, 1.0)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    nt = m.node_tree
    if tex is not None:
        uv = nt.nodes.new("ShaderNodeUVMap")
        uv.uv_map = "UVMap"
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = tex
        nt.links.new(uv.outputs[0], t.inputs[0])
        nt.links.new(t.outputs[0], p.inputs["Base Color"])
    if emis_tex is not None:
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = emis_tex
        nt.links.new(t.outputs[0], p.inputs["Emission Color"])
        p.inputs["Emission Strength"].default_value = emis_strength
        p.inputs["Base Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    m["lightmapped"] = 1 if lightmapped else 0
    return m


def led_mat(name, color=WARM, strength=12.0, camera_only=True):
    """LED aparente. camera_only: só aparece para a câmera/reflexos (a luz real vem das áreas)."""
    m = new_mat(name)
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (*color, 1.0)
    em.inputs["Strength"].default_value = strength
    if camera_only:
        lp = nt.nodes.new("ShaderNodeLightPath")
        mx = nt.nodes.new("ShaderNodeMath")
        mx.operation = "MAXIMUM"
        nt.links.new(lp.outputs["Is Camera Ray"], mx.inputs[0])
        nt.links.new(lp.outputs["Is Glossy Ray"], mx.inputs[1])
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        mix = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(mx.outputs[0], mix.inputs[0])
        nt.links.new(tr.outputs[0], mix.inputs[1])
        nt.links.new(em.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs[0])
    else:
        nt.links.new(em.outputs[0], out.inputs[0])
    m["led_color"] = list(color)
    m["led_strength"] = strength
    return m


def glass_mat(name, tint=(0.92, 0.95, 0.94), refl=0.08):
    m = new_mat(name)
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    tr.inputs[0].default_value = (*tint, 1.0)
    gl = nt.nodes.new("ShaderNodeBsdfGlossy")
    gl.inputs["Roughness"].default_value = 0.02
    fr = nt.nodes.new("ShaderNodeLayerWeight")
    fr.inputs["Blend"].default_value = 0.12
    mth = nt.nodes.new("ShaderNodeMath")
    mth.operation = "MULTIPLY_ADD"
    mth.inputs[1].default_value = 0.35
    mth.inputs[2].default_value = refl
    mth.use_clamp = True
    nt.links.new(fr.outputs["Fresnel"], mth.inputs[0])
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(mth.outputs[0], mix.inputs[0])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(gl.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs[0])
    m["glass"] = 1
    return m


log("texturas")
TX = os.path.join(ASSETS, "textures")
tex_floor = derived_texture(f"{TX}/large_floor_tiles_02/large_floor_tiles_02_diff_2k.jpg", "floor_porcelain2", (190, 184, 175), 0.55, 2048)
tex_oak = load_img(f"{TX}/oak_veneer_01/oak_veneer_01_diff_1k.jpg")
tex_walnut = derived_texture(f"{TX}/natural_walnut_veneer/natural_walnut_veneer_diff_1k.jpg", "walnut", (112, 74, 48), 0.9)
tex_darkwood = derived_texture(f"{TX}/black_oak_veneer/black_oak_veneer_diff_1k.jpg", "dark_panel", (58, 50, 44), 0.8)
tex_plaster = derived_texture(f"{TX}/white_plaster_02/white_plaster_02_diff_1k.jpg", "plaster_warm", (214, 208, 198), 0.25)
tex_plaster_dark = derived_texture(f"{TX}/white_plaster_02/white_plaster_02_diff_1k.jpg", "plaster_dark", (44, 43, 42), 0.35)
tex_fabric = derived_texture(f"{TX}/rough_linen/rough_linen_diff_1k.jpg", "fabric_warmgrey", (150, 142, 131), 1.4)
tex_fabric_light = derived_texture(f"{TX}/rough_linen/rough_linen_diff_1k.jpg", "fabric_light", (186, 178, 166), 1.4)
tex_rug = derived_texture(f"{TX}/rough_linen/rough_linen_diff_1k.jpg", "rug_linen", (136, 128, 117), 1.8)
tex_concrete = derived_texture(f"{TX}/concrete_tile_facade/concrete_tile_facade_diff_1k.jpg", "facade_stone", (92, 88, 84), 0.9)
scr_code = [screen_texture(f"scr_code_{i}", "code", seed=i) for i in range(3)]
scr_dash = [screen_texture(f"scr_dash_{i}", "dash", seed=i) for i in range(2)]
scr_wall = screen_texture("scr_wall", "dash", 1024, 576, seed=7)

M = {
    "floor": pbr("M_floor", tex=tex_floor, rough=0.28, lightmapped=True),
    "mezzfloor": pbr("M_mezzfloor", tex=tex_floor, rough=0.3, lightmapped=True),
    "plaster": pbr("M_plaster", tex=tex_plaster, rough=0.85, lightmapped=True),
    "white": pbr("M_white", color=srgb2lin((226, 222, 214)), rough=0.6, lightmapped=True),
    "ceiling": pbr("M_ceiling", tex=tex_plaster_dark, rough=0.9, lightmapped=True),
    "darkpanel": pbr("M_darkpanel", tex=tex_darkwood, rough=0.6, lightmapped=True),
    "stone": pbr("M_stone", tex=tex_concrete, rough=0.7, lightmapped=True),
    "oak": pbr("M_oak", tex=tex_oak, rough=0.45, lightmapped=True),
    "oak_f": pbr("M_oak_furn", tex=tex_oak, rough=0.42),
    "walnut": pbr("M_walnut", tex=tex_walnut, rough=0.35),
    "steel": pbr("M_blacksteel", color=srgb2lin((22, 22, 23)), rough=0.38, metal=0.6),
    "steel_lm": pbr("M_blacksteel_lm", color=srgb2lin((24, 24, 25)), rough=0.4, lightmapped=True),
    "soil": pbr("M_soil", color=srgb2lin((40, 31, 24)), rough=0.95, lightmapped=True),
    "fabric": pbr("M_fabric", tex=tex_fabric, rough=0.95),
    "fabric_l": pbr("M_fabric_light", tex=tex_fabric_light, rough=0.95),
    "rug": pbr("M_rug", tex=tex_rug, rough=1.0),
    "mesh": pbr("M_chairmesh", color=srgb2lin((30, 30, 32)), rough=0.8),
    "plastic": pbr("M_plastic_dark", color=srgb2lin((38, 38, 40)), rough=0.45),
    "alu": pbr("M_aluminium", color=srgb2lin((170, 170, 172)), rough=0.3, metal=1.0),
    "bezel": pbr("M_bezel", color=srgb2lin((12, 12, 13)), rough=0.3),
    "keys": pbr("M_keyboard", color=srgb2lin((205, 205, 208)), rough=0.5),
    "totem": pbr("M_totem", color=srgb2lin((24, 24, 26)), rough=0.35),
    "glass": glass_mat("M_glass", refl=0.035),
    "glass_rail": glass_mat("M_glass_rail", tint=(0.93, 0.96, 0.95), refl=0.03),
    "led": led_mat("M_LED_warm", WARM, 14.0),
    "led_soft": led_mat("M_LED_soft", WARM_SOFT, 9.0),
    "led_real": led_mat("M_LED_real", WARM, 18.0, camera_only=False),
    "led_ring": led_mat("M_LED_ring", WARM, 30.0, camera_only=False),
}
M["bark"] = pbr("M_bark", color=srgb2lin((70, 58, 48)), rough=0.85)
M["leaf"] = pbr("M_leaf", color=srgb2lin((52, 84, 36)), rough=0.55)
M["leaf2"] = pbr("M_leaf2", color=srgb2lin((78, 110, 44)), rough=0.55)
for _m in (M["leaf"], M["leaf2"]):
    _m.use_backface_culling = False
    principled(_m).inputs["Subsurface Weight"].default_value = 0.0
M_SCR = [pbr(f"M_screen_code_{i}", emis_tex=t, emis_strength=2.2, rough=0.2) for i, t in enumerate(scr_code)]
M_SCR += [pbr(f"M_screen_dash_{i}", emis_tex=t, emis_strength=2.2, rough=0.2) for i, t in enumerate(scr_dash)]
M_WALLSCR = pbr("M_screen_wall", emis_tex=scr_wall, emis_strength=2.6, rough=0.2)
M_SCR_OFF = pbr("M_screen_off", color=(0.005, 0.005, 0.006), rough=0.15)


# ---------------------------------------------------------------- geometria
def mk(name, bm, mats, coll="arch", props=None):
    me = bpy.data.meshes.new(name)
    bm.normal_update()
    bm.to_mesh(me)
    bm.free()
    for m in mats:
        me.materials.append(m)
    ob = bpy.data.objects.new(name, me)
    COLL[coll].objects.link(ob)
    for k, v in (props or {}).items():
        ob[k] = v
    return ob


def add_box(bm, x0, y0, z0, x1, y1, z1, mi=0):
    vs = [bm.verts.new(v) for v in [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
                                     (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]]
    faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    out = []
    for f in faces:
        fa = bm.faces.new([vs[i] for i in f])
        fa.material_index = mi
        out.append(fa)
    return out


def add_prism(bm, pts, z0, z1, mi_top=0, mi_side=0, mi_bot=0, top=True, bottom=True):
    """Prisma vertical a partir de um polígono 2D (anti-horário)."""
    n = len(pts)
    b = [bm.verts.new((x, y, z0)) for x, y in pts]
    t = [bm.verts.new((x, y, z1)) for x, y in pts]
    if bottom:
        f = bm.faces.new(list(reversed(b)))
        f.material_index = mi_bot
    if top:
        f = bm.faces.new(t)
        f.material_index = mi_top
    for i in range(n):
        j = (i + 1) % n
        f = bm.faces.new([b[i], b[j], t[j], t[i]])
        f.material_index = mi_side


def add_cyl(bm, cx, cy, z0, z1, r, seg=24, mi=0, r_top=None):
    r_top = r if r_top is None else r_top
    pts = [(cx + r * math.cos(2 * math.pi * i / seg), cy + r * math.sin(2 * math.pi * i / seg)) for i in range(seg)]
    if r_top == r:
        add_prism(bm, pts, z0, z1, mi, mi, mi)
        return
    b = [bm.verts.new((x, y, z0)) for x, y in pts]
    t = [bm.verts.new((cx + r_top * math.cos(2 * math.pi * i / seg), cy + r_top * math.sin(2 * math.pi * i / seg), z1)) for i in range(seg)]
    bm.faces.new(list(reversed(b))).material_index = mi
    bm.faces.new(t).material_index = mi
    for i in range(seg):
        j = (i + 1) % seg
        bm.faces.new([b[i], b[j], t[j], t[i]]).material_index = mi


def add_ring(bm, cx, cy, z0, z1, r_in, r_out, seg=64, mi_top=0, mi_side=0, a0=0.0, a1=2 * math.pi):
    full = abs(a1 - a0 - 2 * math.pi) < 1e-6
    n = seg if full else seg + 1
    ang = [a0 + (a1 - a0) * i / seg for i in range(n)]
    ib = [bm.verts.new((cx + r_in * math.cos(a), cy + r_in * math.sin(a), z0)) for a in ang]
    ob = [bm.verts.new((cx + r_out * math.cos(a), cy + r_out * math.sin(a), z0)) for a in ang]
    it = [bm.verts.new((cx + r_in * math.cos(a), cy + r_in * math.sin(a), z1)) for a in ang]
    ot = [bm.verts.new((cx + r_out * math.cos(a), cy + r_out * math.sin(a), z1)) for a in ang]
    rng = range(seg)
    for i in rng:
        j = (i + 1) % n
        bm.faces.new([it[i], ot[i], ot[j], it[j]]).material_index = mi_top
        bm.faces.new([ib[j], ob[j], ob[i], ib[i]]).material_index = mi_side
        bm.faces.new([ob[i], ob[j], ot[j], ot[i]]).material_index = mi_side
        bm.faces.new([ib[j], ib[i], it[i], it[j]]).material_index = mi_side
    if not full:
        for k in (0, n - 1):
            q = [ib[k], ob[k], ot[k], it[k]]
            bm.faces.new(list(reversed(q)) if k else q).material_index = mi_side   # tampas voltadas para fora


def add_slab_poly(bm, pts, z0, z1, mi_top, mi_side, mi_bot):
    """Polígono possivelmente côncavo: triangula topo e fundo com bmesh."""
    n = len(pts)
    b = [bm.verts.new((x, y, z0)) for x, y in pts]
    t = [bm.verts.new((x, y, z1)) for x, y in pts]
    ft = bm.faces.new(t)
    fb = bm.faces.new(list(reversed(b)))
    ft.material_index, fb.material_index = mi_top, mi_bot
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new([b[i], b[j], t[j], t[i]]).material_index = mi_side
    bmesh.ops.triangulate(bm, faces=[ft, fb], quad_method="BEAUTY", ngon_method="EAR_CLIP")


def box_obj(name, x0, y0, z0, x1, y1, z1, mat, coll="furn", props=None):
    bm = bmesh.new()
    add_box(bm, x0, y0, z0, x1, y1, z1)
    return mk(name, bm, [mat], coll, props)


def world_uv(ob, tiles):
    """UV0 por projeção cúbica em coordenadas do mundo (metros / tamanho da textura)."""
    me = ob.data
    if not me.uv_layers:
        me.uv_layers.new(name="UVMap")
    uv = me.uv_layers["UVMap"].data
    mw = ob.matrix_world
    for poly in me.polygons:
        tile = tiles.get(poly.material_index, 2.0) if isinstance(tiles, dict) else tiles
        n = mw.to_3x3() @ poly.normal
        ax = max(range(3), key=lambda k: abs(n[k]))
        for li in poly.loop_indices:
            co = mw @ me.vertices[me.loops[li].vertex_index].co
            if ax == 2:
                u, v = co.x, co.y
            elif ax == 0:
                u, v = co.y, co.z
            else:
                u, v = co.x, co.z
            uv[li].uv = (u / tile, v / tile)


def bevel_obj(ob, width=0.006, segs=2):
    mod = ob.modifiers.new("bevel", "BEVEL")
    mod.width = width
    mod.segments = segs
    mod.limit_method = "ANGLE"
    return ob


def rrect(x0, y0, x1, y1, r, seg=6, maxlen=1.5):
    """Retângulo arredondado (anti-horário) -> lista de (x, y, montante?)."""
    pts = []
    corners = [((x1 - r, y0 + r), -math.pi / 2), ((x1 - r, y1 - r), 0.0), ((x0 + r, y1 - r), math.pi / 2), ((x0 + r, y0 + r), math.pi)]
    for k, ((cx, cy), a0) in enumerate(corners):
        for i in range(seg + 1):
            a = a0 + (math.pi / 2) * i / seg
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a), i in (0, seg)))
        nx, ny = corners[(k + 1) % 4][0]
        na = corners[(k + 1) % 4][1]
        ex, ey = cx + r * math.cos(a0 + math.pi / 2), cy + r * math.sin(a0 + math.pi / 2)
        sx, sy = nx + r * math.cos(na), ny + r * math.sin(na)
        L = math.hypot(sx - ex, sy - ey)
        nseg = max(1, math.ceil(L / maxlen))
        for i in range(1, nseg):
            pts.append((ex + (sx - ex) * i / nseg, ey + (sy - ey) * i / nseg, True))
    return pts


def glass_wall(name, path, z0, height, doors=(), solid_edges=(), coll_props=None):
    """Parede de vidro de altura real com perfis pretos finos ao longo de um caminho fechado."""
    bmg, bmf = bmesh.new(), bmesh.new()
    n = len(path)
    door_leaves = []
    for i in range(n):
        x0_, y0_, m0 = path[i]
        x1_, y1_, m1 = path[(i + 1) % n]
        mx, my = (x0_ + x1_) / 2, (y0_ + y1_) / 2
        L = math.hypot(x1_ - x0_, y1_ - y0_)
        if L < 1e-4:
            continue
        dx, dy = (x1_ - x0_) / L, (y1_ - y0_) / L
        nx, ny = -dy, dx
        skip = any(math.hypot(mx - d[0], my - d[1]) < d[2] / 2 for d in doors)
        if any(se(mx, my) for se in solid_edges):
            continue
        t = 0.008
        quad = [(x0_ - nx * t, y0_ - ny * t), (x1_ - nx * t, y1_ - ny * t), (x1_ + nx * t, y1_ + ny * t), (x0_ + nx * t, y0_ + ny * t)]
        if not skip:
            add_prism(bmg, quad, z0 + 0.06, z0 + height - 0.08)
            # trilhos inferior e superior
            tf = 0.03
            q2 = [(x0_ - nx * tf, y0_ - ny * tf), (x1_ - nx * tf, y1_ - ny * tf), (x1_ + nx * tf, y1_ + ny * tf), (x0_ + nx * tf, y0_ + ny * tf)]
            add_prism(bmf, q2, z0, z0 + 0.06)
        else:
            door_leaves.append((x0_, y0_, x1_, y1_, nx, ny))
        tf = 0.03
        q2 = [(x0_ - nx * tf, y0_ - ny * tf), (x1_ - nx * tf, y1_ - ny * tf), (x1_ + nx * tf, y1_ + ny * tf), (x0_ + nx * tf, y0_ + ny * tf)]
        add_prism(bmf, q2, z0 + height - 0.08, z0 + height)
        if m0:
            add_box(bmf, x0_ - 0.022, y0_ - 0.022, z0, x0_ + 0.022, y0_ + 0.022, z0 + height)
    # porta de vidro aberta (~70 graus) com puxador
    for (x0_, y0_, x1_, y1_, nx, ny) in door_leaves:
        L = math.hypot(x1_ - x0_, y1_ - y0_)
        a = math.atan2(y1_ - y0_, x1_ - x0_) + math.radians(70)
        ex, ey = x0_ + L * math.cos(a), y0_ + L * math.sin(a)
        ddx, ddy = (ex - x0_) / L, (ey - y0_) / L
        px_, py_ = -ddy * 0.01, ddx * 0.01
        add_prism(bmg, [(x0_ - px_, y0_ - py_), (ex - px_, ey - py_), (ex + px_, ey + py_), (x0_ + px_, y0_ + py_)], z0 + 0.02, z0 + height - 0.1)
        hx, hy = x0_ + ddx * (L - 0.12), y0_ + ddy * (L - 0.12)
        add_cyl(bmf, hx, hy, z0 + 0.7, z0 + 1.8, 0.015, 8)
    props = dict(coll_props or {})
    g = mk(name + "_glass", bmg, [M["glass"]], "glass", {**props, "role": "glass", "collide": 1})
    f = mk(name + "_frame", bmf, [M["steel"]], "frame", {**props, "role": "frame"})
    return g, f


# ================================================================ ARQUITETURA
log("arquitetura")
LM_OBJS = {"floor": [], "arch": [], "ceil": []}

# piso do térreo: uma placa só (lightmap dedicado)
bm = bmesh.new()
f = bm.faces.new([bm.verts.new(v) for v in [(X0, Y0, 0), (X1, Y0, 0), (X1, Y1, 0), (X0, Y1, 0)]])
floor = mk("LM_floor", bm, [M["floor"]], "arch", {"role": "walk", "lm": "floor"})
world_uv(floor, 3.6)
LM_OBJS["floor"].append(floor)

# laje do mezanino (L com cantos curvos)
def arc(cx, cy, r, a0, a1, seg):
    return [(cx + r * math.cos(a0 + (a1 - a0) * i / seg), cy + r * math.sin(a0 + (a1 - a0) * i / seg)) for i in range(seg + 1)]


SLAB = [(X0, -4.0), (-12.0, -4.0)] + arc(-12.0, -2.5, 1.5, -math.pi / 2, 0, 8)[1:] + \
       [(-10.5, 2.0)] + arc(-8.5, 2.0, 2.0, math.pi, math.pi / 2, 12)[1:] + [(X1, 4.0), (X1, Y1), (X0, Y1)]
# bordas voltadas para o átrio (para guarda-corpo, sanca e LED)
EDGE = SLAB[0:-2]
# topo e fundo feitos de peças convexas (o polígono em L é côncavo); laterais seguem o contorno
SLAB_PIECES = [
    [(X0, 4.0), (X1, 4.0), (X1, Y1), (X0, Y1)],
    [(X0, -2.5), (-10.5, -2.5), (-10.5, 4.0), (X0, 4.0)],
    [(X0, -4.0), (-12.0, -4.0), (-12.0, -2.5), (X0, -2.5)],
    [(-12.0, -2.5)] + arc(-12.0, -2.5, 1.5, -math.pi / 2, 0, 8),
    [(-10.5, 4.0)] + arc(-8.5, 2.0, 2.0, math.pi, math.pi / 2, 12),
]
bm = bmesh.new()
for piece in SLAB_PIECES:
    bm.faces.new([bm.verts.new((x, y, ML)) for x, y in piece]).material_index = 0
    bm.faces.new([bm.verts.new((x, y, ML - SLAB_T)) for x, y in reversed(piece)]).material_index = 2
for i in range(len(SLAB)):
    (xa, ya), (xb, yb) = SLAB[i], SLAB[(i + 1) % len(SLAB)]
    vs = [bm.verts.new(v) for v in [(xa, ya, ML - SLAB_T), (xb, yb, ML - SLAB_T), (xb, yb, ML), (xa, ya, ML)]]
    bm.faces.new(vs).material_index = 1
bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
slab = mk("LM_slab", bm, [M["mezzfloor"], M["white"], M["white"]], "arch", {"role": "walk"})
world_uv(slab, {0: 3.6, 1: 2.0, 2: 2.0})
LM_OBJS["arch"].append(slab)

# paredes: fundo (painel escuro à esquerda + fachada de vidro), lateral esquerda cega, lateral direita de vidro
bm = bmesh.new()
add_box(bm, X0 - 0.3, Y1, 0, -5.0, Y1 + 0.3, H_CEIL, 0)                       # parede do logotipo
add_box(bm, X0 - 0.3, Y0, 0, X0, Y1 + 0.3, H_CEIL, 1)                         # parede cega esquerda
add_box(bm, X1, Y0, 0, X1 + 0.3, -9.0, H_CEIL, 1)                             # trecho cego direito (atrás da sala de Dados)
add_box(bm, -5.0, Y1, ML - SLAB_T, X1 + 0.3, Y1 + 0.3, ML + 0.05, 1)          # viga de borda da fachada
for x in np.arange(-5.0, X1 + 0.01, 1.75):                                    # montantes robustos da fachada (fundo)
    add_box(bm, x - 0.06, Y1 - 0.04, 0, x + 0.06, Y1 + 0.12, H_CEIL, 2)
for y in np.arange(-9.0, Y1 + 0.01, 1.75):                                    # montantes da fachada direita
    add_box(bm, X1 - 0.04, y - 0.06, 0, X1 + 0.12, y + 0.06, H_CEIL, 2)
add_box(bm, X1, -9.0, ML - SLAB_T, X1 + 0.3, Y1, ML + 0.05, 1)
walls = mk("LM_walls", bm, [M["darkpanel"], M["plaster"], M["steel_lm"]], "arch", {"collide": 1})
world_uv(walls, {0: 2.4, 1: 3.0, 2: 1.0})
LM_OBJS["arch"].append(walls)

# vidro da fachada (fundo e direita) e travessas
bm = bmesh.new()
add_box(bm, -5.0, Y1 + 0.02, 0, X1, Y1 + 0.04, H_CEIL)
add_box(bm, X1 + 0.02, -9.0, 0, X1 + 0.04, Y1, H_CEIL)
mk("facade_glass", bm, [M["glass"]], "glass", {"role": "glass", "collide": 1, "facade": 1})
bm = bmesh.new()
for z in (2.6, 6.0):
    add_box(bm, -5.0, Y1 - 0.03, z, X1, Y1 + 0.06, z + 0.06)
    add_box(bm, X1 - 0.03, -9.0, z, X1 + 0.06, Y1, z + 0.06)
mk("facade_frame", bm, [M["steel"]], "frame", {"role": "frame"})

# pilares (do piso ao forro, atravessando a laje)
COLS = [(-10.5, -1.0), (-5.0, 4.0), (1.0, 4.0), (7.0, 4.0), (14.6, 4.0)]
bm = bmesh.new()
for cx, cy in COLS:
    add_cyl(bm, cx, cy, 0, H_CEIL, 0.28, 32)
cols = mk("LM_columns", bm, [M["white"]], "arch", {"collide": 1})
world_uv(cols, 2.0)
LM_OBJS["arch"].append(cols)

# ---------------------------------------------------------------- escada (2 lances + patamar)
log("escada")
yL = 4.0 - 9 * TREAD                    # início do 2º lance
yLand0 = yL - 1.6                       # patamar
yS = yLand0 - 10 * TREAD                # pé da escada
STEPS = []
for j in range(1, 11):
    STEPS.append((yS + (j - 1) * TREAD, yS + j * TREAD, j * RISE))
LAND = (yLand0, yL, 11 * RISE)
for j in range(12, 21):
    STEPS.append((yL + (j - 12) * TREAD, yL + (j - 11) * TREAD, j * RISE))
bm_t, bm_s = bmesh.new(), bmesh.new()
for (a, b, z) in STEPS:
    add_box(bm_t, STAIR_X0 + 0.03, a - 0.03, z - 0.05, STAIR_X1 - 0.03, b, z, 0)
add_box(bm_t, STAIR_X0, LAND[0], LAND[2] - 0.05, STAIR_X1, LAND[1], LAND[2], 0)
add_box(bm_s, STAIR_X0 + 0.1, LAND[0] + 0.1, LAND[2] - 0.3, STAIR_X1 - 0.1, LAND[1] - 0.1, LAND[2] - 0.05, 0)
add_cyl(bm_s, (STAIR_X0 + STAIR_X1) / 2, (LAND[0] + LAND[1]) / 2, 0, LAND[2] - 0.3, 0.07, 16)


def stringer(bm_, x, y0_, z0_, y1_, z1_, depth=0.32, th=0.022):
    pts = [(y0_, z0_ - depth), (y1_, z1_ - depth), (y1_, z1_ + 0.04), (y0_, z0_ + 0.04)]
    v0 = [bm_.verts.new((x - th / 2, py, pz)) for py, pz in pts]
    v1 = [bm_.verts.new((x + th / 2, py, pz)) for py, pz in pts]
    bm_.faces.new(list(reversed(v0)))
    bm_.faces.new(v1)
    for i in range(4):
        j = (i + 1) % 4
        bm_.faces.new([v0[i], v0[j], v1[j], v1[i]])


flights = [(yS, 0.0, LAND[0], LAND[2]), (yL, LAND[2], 4.0, ML)]
for (a, za, b, zb) in flights:
    for x in (STAIR_X0, STAIR_X1):
        stringer(bm_s, x, a, za + 0.02, b, zb, 0.36)
for x in (STAIR_X0, STAIR_X1):
    stringer(bm_s, x, LAND[0], LAND[2], LAND[1], LAND[2], 0.3)
treads = mk("LM_stair_treads", bm_t, [M["oak"]], "arch", {"role": "walk", "stair": 1})
world_uv(treads, 1.8)
strs = mk("LM_stair_steel", bm_s, [M["steel_lm"]], "arch", {"collide": 1})
world_uv(strs, 1.0)
LM_OBJS["arch"] += [treads, strs]

# guarda-corpo de vidro da escada + corrimão
bm_g, bm_h = bmesh.new(), bmesh.new()
segs = [(yS, 0.0, LAND[0], LAND[2]), (LAND[0], LAND[2], LAND[1], LAND[2]), (yL, LAND[2], 4.0, ML)]
for x in (STAIR_X0 - 0.02, STAIR_X1 + 0.02):
    for (a, za, b, zb) in segs:
        quad = [(a, za + 0.05), (b, zb + 0.05), (b, zb + 1.0), (a, za + 1.0)]
        v0 = [bm_g.verts.new((x - 0.006, p, q)) for p, q in quad]
        v1 = [bm_g.verts.new((x + 0.006, p, q)) for p, q in quad]
        bm_g.faces.new(list(reversed(v0)))
        bm_g.faces.new(v1)
        for i in range(4):
            j = (i + 1) % 4
            bm_g.faces.new([v0[i], v0[j], v1[j], v1[i]])
        # corrimão (perfil quadrado) acompanhando a inclinação
        hq = [(a, za + 1.0), (b, zb + 1.0), (b, zb + 1.045), (a, za + 1.045)]
        w0 = [bm_h.verts.new((x - 0.022, p, q)) for p, q in hq]
        w1 = [bm_h.verts.new((x + 0.022, p, q)) for p, q in hq]
        bm_h.faces.new(list(reversed(w0)))
        bm_h.faces.new(w1)
        for i in range(4):
            j = (i + 1) % 4
            bm_h.faces.new([w0[i], w0[j], w1[j], w1[i]])
mk("stair_glass", bm_g, [M["glass_rail"]], "glass", {"role": "glass", "collide": 1})
mk("stair_handrail", bm_h, [M["steel"]], "frame", {"role": "frame"})

# LED sob cada degrau (aparente) + luz real
bm = bmesh.new()
for (a, b, z) in STEPS:
    add_box(bm, STAIR_X0 + 0.08, b - 0.06, z - 0.056, STAIR_X1 - 0.08, b - 0.035, z - 0.05)
mk("LED_stair", bm, [M["led"]], "led", {"role": "led"})

# ---------------------------------------------------------------- guarda-corpo do mezanino, sanca e LED de borda
log("mezanino")


def offset_path(pts, d):
    """Desloca uma polilinha aberta para a esquerda (d>0) — aqui, para dentro da laje."""
    out = []
    for i, (x, y) in enumerate(pts):
        if i == 0:
            dx, dy = pts[1][0] - x, pts[1][1] - y
        elif i == len(pts) - 1:
            dx, dy = x - pts[i - 1][0], y - pts[i - 1][1]
        else:
            dx, dy = pts[i + 1][0] - pts[i - 1][0], pts[i + 1][1] - pts[i - 1][1]
        L = math.hypot(dx, dy)
        out.append((x - dy / L * d, y + dx / L * d))
    return out


def strip_along(bm_, pts, w, z0, z1, gaps=()):
    for i in range(len(pts) - 1):
        (xa, ya), (xb, yb) = pts[i], pts[i + 1]
        mx = (xa + xb) / 2
        if any(g0 <= mx <= g1 and abs((ya + yb) / 2 - 4.0) < 0.6 for g0, g1 in gaps):
            continue
        L = math.hypot(xb - xa, yb - ya)
        nx, ny = -(yb - ya) / L * w / 2, (xb - xa) / L * w / 2
        add_prism(bm_, [(xa - nx, ya - ny), (xb - nx, yb - ny), (xb + nx, yb + ny), (xa + nx, ya + ny)], z0, z1)


def densify(pts, maxlen=1.2):
    out = [pts[0]]
    for i in range(1, len(pts)):
        (xa, ya), (xb, yb) = pts[i - 1], pts[i]
        n = max(1, math.ceil(math.hypot(xb - xa, yb - ya) / maxlen))
        for k in range(1, n + 1):
            out.append((xa + (xb - xa) * k / n, ya + (yb - ya) * k / n))
    return out


# o caminho EDGE vai de (-12,-4) ... até (16,4); a laje fica à esquerda dele? (sentido anti-horário: laje à esquerda)
edge_d = densify(EDGE, 1.25)
rail_path = offset_path(edge_d, 0.12)
GAP = [(STAIR_X0 - 0.05, STAIR_X1 + 0.05)]
bm_g, bm_h = bmesh.new(), bmesh.new()
strip_along(bm_g, rail_path, 0.012, ML + 0.04, ML + 1.05, GAP)
strip_along(bm_h, rail_path, 0.05, ML + 1.05, ML + 1.10, GAP)
strip_along(bm_h, rail_path, 0.04, ML, ML + 0.05, GAP)
for i, (x, y) in enumerate(rail_path):
    if i % 2 == 0 and not (GAP[0][0] <= x <= GAP[0][1] and abs(y - 4.0) < 0.6):
        add_box(bm_h, x - 0.02, y - 0.02, ML, x + 0.02, y + 0.02, ML + 1.05)
mk("mezz_rail_glass", bm_g, [M["glass_rail"]], "glass", {"role": "glass", "collide": 1})
mk("mezz_rail_frame", bm_h, [M["steel"]], "frame", {"role": "frame"})

# filete de LED sob a borda da laje (aparente) e na face da laje
led_path = offset_path(edge_d, 0.18)
bm = bmesh.new()
strip_along(bm, led_path, 0.05, ML - SLAB_T - 0.012, ML - SLAB_T - 0.002)
mk("LED_slab_under", bm, [M["led"]], "led", {"role": "led"})
bm = bmesh.new()
strip_along(bm, offset_path(edge_d, -0.006), 0.012, ML - 0.10, ML - 0.085)
mk("LED_slab_face", bm, [M["led_soft"]], "led", {"role": "led"})

# ---------------------------------------------------------------- forro (camada separada)
log("forro")
bm = bmesh.new()
bm.faces.new([bm.verts.new(v) for v in [(X0, Y0, H_CEIL), (X0, Y1, H_CEIL), (X1, Y1, H_CEIL), (X1, Y0, H_CEIL)]]).material_index = 0
# vigas aparentes escuras
for y in np.arange(-14.0, 12.0, 4.0):
    add_box(bm, X0, y - 0.18, H_CEIL - 0.55, X1, y + 0.18, H_CEIL, 1)
# sanca perimetral rebaixada (forro rebaixado com fresta de luz)
add_box(bm, X0, Y0, H_CEIL - 0.6, X1, Y0 + 1.2, H_CEIL - 0.45, 1)
add_box(bm, X0, Y0, H_CEIL - 0.6, X0 + 1.2, Y1, H_CEIL - 0.45, 1)
add_box(bm, X1 - 1.2, Y0, H_CEIL - 0.6, X1, -9.0, H_CEIL - 0.45, 1)
# forro do mezanino (sob a laje fica a própria laje); forro das salas do térreo
ceil_main = mk("LM_ceiling", bm, [M["ceiling"], M["ceiling"]], "ceil", {"layer": "ceiling"})
world_uv(ceil_main, 3.0)
LM_OBJS["ceil"].append(ceil_main)

# frente (lado da câmera): fachada de vidro — faz parte do corte (some na visão geral)
bm = bmesh.new()
add_box(bm, X0, Y0 - 0.3, 0, X1, Y0, 0.4, 0)
add_box(bm, X0, Y0 - 0.3, H_CEIL - 0.6, X1, Y0, H_CEIL, 0)
for x in np.arange(X0, X1 + 0.01, 1.75):
    add_box(bm, x - 0.06, Y0 - 0.12, 0, x + 0.06, Y0 + 0.04, H_CEIL, 1)
front = mk("LM_front", bm, [M["plaster"], M["steel_lm"]], "ceil", {"layer": "front", "collide": 1})
world_uv(front, 3.0)
LM_OBJS["ceil"].append(front)
bm = bmesh.new()
add_box(bm, X0, Y0 - 0.04, 0.4, X1, Y0 - 0.02, H_CEIL - 0.6)
mk("front_glass", bm, [M["glass"]], "glass", {"role": "glass", "layer": "front", "collide": 1, "facade": 1})

# linhas de luz no forro (aparentes) + luzes de área equivalentes
LIGHTS = []


def area_light(name, loc, size, size_y, power, color=WARM_SOFT, rot=(0, 0, 0), layer=None, spread=None):
    ld = bpy.data.lights.new(name, "AREA")
    ld.shape = "RECTANGLE"
    ld.size, ld.size_y = size, size_y
    ld.energy = power
    ld.color = color
    if spread is not None:
        ld.spread = spread
    ob = bpy.data.objects.new(name, ld)
    ob.location = loc
    ob.rotation_euler = rot
    COLL["lights"].objects.link(ob)
    try:
        ob.visible_camera = False
    except Exception:
        pass
    LIGHTS.append(ob)
    return ob


def point_light(name, loc, power, radius=0.05, color=WARM):
    ld = bpy.data.lights.new(name, "POINT")
    ld.energy = power
    ld.color = color
    ld.shadow_soft_size = radius
    ob = bpy.data.objects.new(name, ld)
    ob.location = loc
    COLL["lights"].objects.link(ob)
    LIGHTS.append(ob)
    return ob


bm = bmesh.new()
for y in np.arange(-15.0, 13.0, 2.0):
    if abs(((y + 10.0) % 4.0)) < 1e-6:
        continue
    for xs in ((-13.5, -6.5), (-4.5, 4.5), (6.5, 13.5)):
        add_box(bm, xs[0], y - 0.03, H_CEIL - 0.012, xs[1], y + 0.03, H_CEIL - 0.002)
        if y < 4.0 or True:
            area_light(f"L_ceil_{y:.0f}_{xs[0]:.0f}", ((xs[0] + xs[1]) / 2, y, H_CEIL - 0.02), xs[1] - xs[0], 0.06, 38.0)
# fresta da sanca perimetral: luz que lava as paredes
add_box(bm, X0 + 1.2, Y0 + 1.2, H_CEIL - 0.47, X0 + 1.25, Y1, H_CEIL - 0.46)
mk("LED_ceiling", bm, [M["led_soft"]], "led", {"role": "led", "layer": "ceiling"})
bl = area_light("L_cove_left", (X0 + 0.9, 0, H_CEIL - 0.65), 0.3, 25.0, 160.0, WARM, rot=(0, math.radians(60), 0), spread=math.radians(90))
area_light("L_wash_logo", (-10.5, Y1 - 1.2, H_CEIL - 0.7), 10.0, 0.2, 140.0, WARM, rot=(math.radians(40), 0, 0), spread=math.radians(80))

def spot(name, loc, target, power, angle_deg=40.0, blend=0.6, color=WARM, radius=0.08):
    ld = bpy.data.lights.new(name, "SPOT")
    ld.energy = power
    ld.color = color
    ld.spot_size = math.radians(angle_deg)
    ld.spot_blend = blend
    ld.shadow_soft_size = radius
    ob = bpy.data.objects.new(name, ld)
    ob.location = loc
    COLL["lights"].objects.link(ob)
    d = Vector(target) - Vector(loc)
    ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    LIGHTS.append(ob)
    return ob


for i, (tx, ty, pw, ang) in enumerate([(-2.6, -7.8, 900, 34), (1.6, -1.2, 1100, 36), (3.4, -9.4, 350, 22), (-2.0, -13.5, 500, 40),
                                       (6.0, -14.0, 450, 40), (-4.0, 0.5, 450, 38), (8.5, 0.0, 450, 38), (-4.2, -15.6, 300, 30)]):
    spot(f"S_pool_{i}", (tx, ty, H_CEIL - 0.05), (tx, ty, 0.0), pw, ang)

# luzes sob a laje: downlights (pontos suaves no forro do térreo sob o mezanino)
for x in np.arange(-14.0, 16.0, 3.0):
    for y in (6.5, 10.5):
        area_light(f"L_under_{x:.0f}_{y:.0f}", (x, y, ML - SLAB_T - 0.01), 0.18, 0.18, 22.0, WARM)
for y in (-2.5, 1.0):
    area_light(f"L_underw_{y:.0f}", (-13.3, y, ML - SLAB_T - 0.01), 0.18, 0.18, 22.0, WARM)
bm = bmesh.new()
for x in np.arange(-14.0, 16.0, 3.0):
    for y in (6.5, 10.5):
        add_cyl(bm, x, y, ML - SLAB_T - 0.006, ML - SLAB_T - 0.001, 0.07, 16)
for y in (-2.5, 1.0):
    add_cyl(bm, -13.3, y, ML - SLAB_T - 0.006, ML - SLAB_T - 0.001, 0.07, 16)
mk("LED_downlights", bm, [M["led"]], "led", {"role": "led"})

# LED da borda da laje: luzes de área ao longo do caminho
for i in range(len(led_path) - 1):
    (xa, ya), (xb, yb) = led_path[i], led_path[i + 1]
    L = math.hypot(xb - xa, yb - ya)
    ang = math.atan2(yb - ya, xb - xa)
    area_light(f"L_slab_{i}", ((xa + xb) / 2, (ya + yb) / 2, ML - SLAB_T - 0.02), L, 0.05, 9.0 * L, WARM, rot=(0, 0, ang), spread=math.radians(120))
# LED sob os degraus
for k, (a, b, z) in enumerate(STEPS):
    area_light(f"L_step_{k}", ((STAIR_X0 + STAIR_X1) / 2, b - 0.05, z - 0.06), STAIR_X1 - STAIR_X0 - 0.2, 0.03, 4.0, WARM)

# ---------------------------------------------------------------- salas de vidro do térreo
log("salas")
ROOMS = [
    {"id": "automacao", "label": "Automação & Tecnologia", "box": (-15.4, -12.4, -6.2, -5.4), "door": (-6.2, -6.6, 1.1),
     "sign": (-6.16, -9.6, ROOM_H - 0.45, math.pi / 2)},
    {"id": "ia-dados", "label": "Dados & IA", "box": (5.0, -12.4, 15.2, -5.4), "door": (6.6, -5.4, 1.1),
     "sign": (4.96, -9.6, ROOM_H - 0.45, -math.pi / 2)},
]
for R in ROOMS:
    x0, y0, x1, y1 = R["box"]
    path = rrect(x0, y0, x1, y1, 1.3, 7, 1.45)
    solid = ()
    if R["id"] == "ia-dados":
        solid = (lambda mx, my, x1=x1: mx > x1 - 0.02,)
        # parede cheia com o telão
        bm = bmesh.new()
        add_box(bm, x1 - 0.12, y0 + 1.3, 0, x1, y1 - 1.3, ROOM_H, 0)
        w = mk("LM_wall_dados", bm, [M["stone"]], "arch", {"collide": 1})
        world_uv(w, 2.0)
        LM_OBJS["arch"].append(w)
    glass_wall("room_" + R["id"], path, 0.0, ROOM_H, doors=[R["door"]], solid_edges=solid, coll_props={"room": R["id"]})
    # forro da sala (camada separada) com luminárias lineares embutidas
    bm = bmesh.new()
    poly = [(p[0], p[1]) for p in path]
    add_prism(bm, poly, ROOM_H, ROOM_H + 0.22, 0, 1, 0)
    rc = mk("LM_roof_" + R["id"], bm, [M["white"], M["white"]], "ceil", {"layer": "ceiling", "room": R["id"]})
    world_uv(rc, 2.0)
    LM_OBJS["ceil"].append(rc)
    bm = bmesh.new()
    strip_along(bm, offset_path([(p[0], p[1]) for p in path] + [path[0][:2]], 0.0), 0.02, ROOM_H + 0.09, ROOM_H + 0.13)
    mk("LED_roofedge_" + R["id"], bm, [M["led_soft"]], "led", {"role": "led", "layer": "ceiling"})
    bm = bmesh.new()
    cx = (x0 + x1) / 2
    for k, yy in enumerate(np.linspace(y0 + 1.6, y1 - 1.6, 3)):
        add_box(bm, x0 + 1.4, yy - 0.04, ROOM_H - 0.012, x1 - 1.4, yy + 0.04, ROOM_H - 0.002)
        area_light(f"L_room_{R['id']}_{k}", (cx, yy, ROOM_H - 0.02), (x1 - x0) - 2.8, 0.08, 75.0, WARM_SOFT)
    mk("LED_roomlines_" + R["id"], bm, [M["led"]], "led", {"role": "led", "layer": "ceiling"})
    R["center"] = ((x0 + x1) / 2, (y0 + y1) / 2)
    DATA["rooms"].append({"id": R["id"], "label": R["label"], "box": [x0, y0, x1, y1], "floor": 0.0,
                          "sign": b2t(R["sign"][:3]), "signRot": R["sign"][3]})

# ---------------------------------------------------------------- Direção (vidro sobre o mezanino)
log("direcao")
DX0, DY0, DX1, DY1 = -1.6, 5.6, 8.2, 12.3
dpath = rrect(DX0, DY0, DX1, DY1, 1.2, 7, 1.45)
glass_wall("room_direcao", dpath, ML, DIR_H, doors=[(DX1, 7.2, 1.1)], coll_props={"room": "direcao"})
bm = bmesh.new()
add_prism(bm, [(p[0], p[1]) for p in dpath], ML + DIR_H, ML + DIR_H + 0.22, 0, 1, 0)
rd = mk("LM_roof_direcao", bm, [M["white"], M["white"]], "ceil", {"layer": "ceiling", "room": "direcao"})
world_uv(rd, 2.0)
LM_OBJS["ceil"].append(rd)
bm = bmesh.new()
strip_along(bm, [(p[0], p[1]) for p in dpath] + [dpath[0][:2]], 0.02, ML + DIR_H + 0.09, ML + DIR_H + 0.13)
mk("LED_roofedge_direcao", bm, [M["led_soft"]], "led", {"role": "led", "layer": "ceiling"})
for k, yy in enumerate((7.4, 9.0, 10.6)):
    area_light(f"L_dir_{k}", (3.3, yy, ML + DIR_H - 0.02), 6.0, 0.08, 55.0, WARM_SOFT)
DATA["rooms"].append({"id": "direcao", "label": "Direção", "sub": "Fundador · Chief of Staff", "box": [DX0, DY0, DX1, DY1],
                      "floor": ML, "sign": b2t((1.0, DY0 - 0.04, ML + DIR_H - 0.45)), "signRot": 0.0})

# ---------------------------------------------------------------- canteiro central, anel de luz, totem
log("canteiro")
PCX, PCY = 1.6, -1.2
bm = bmesh.new()
add_ring(bm, PCX, PCY, 0.0, 0.62, 2.0, 2.25, 72, 0, 0)
add_ring(bm, PCX, PCY, 0.0, 0.5, 0.0001, 2.0, 72, 1, 1)
pl = mk("LM_planter", bm, [M["oak"], M["soil"]], "arch", {"collide": 1})
world_uv(pl, 1.8)
LM_OBJS["arch"].append(pl)
bm = bmesh.new()
add_ring(bm, PCX, PCY, 0.03, 0.05, 2.26, 2.29, 96, 0, 0)
mk("LED_planter", bm, [M["led_real"]], "led", {"role": "led"})
bm = bmesh.new()
add_ring(bm, PCX, PCY, 0.0, 0.004, 4.10, 4.13, 160, 0, 0, a0=math.radians(200), a1=math.radians(520))
mk("LED_floorring", bm, [M["led_ring"]], "led", {"role": "led"})

TOTEM = (3.4, -8.9)
bm = bmesh.new()
add_box(bm, TOTEM[0] - 0.6, TOTEM[1] - 0.09, 0.06, TOTEM[0] + 0.6, TOTEM[1] + 0.09, 2.35)
add_box(bm, TOTEM[0] - 0.55, TOTEM[1] - 0.12, 0.0, TOTEM[0] + 0.55, TOTEM[1] + 0.12, 0.06)
mk("totem", bm, [M["totem"]], "furn", {"collide": 1})
bm = bmesh.new()
add_box(bm, TOTEM[0] - 0.56, TOTEM[1] - 0.13, 0.0, TOTEM[0] + 0.56, TOTEM[1] - 0.12, 0.05)
mk("LED_totem", bm, [M["led_real"]], "led", {"role": "led"})
DATA["totem"] = {"face": b2t((TOTEM[0], TOTEM[1] - 0.095, 1.25)), "w": 1.1, "h": 2.15}

# logotipo na parede do fundo (o texto é desenhado pelo three.js)
DATA["logo"] = {"pos": b2t((-10.5, Y1 - 0.02, 5.7)), "w": 8.0, "h": 1.6}

# ================================================================ MOBILIÁRIO
log("mobiliario: importando modelos")
LIB = {}


def shrink_images(ob, size, drop_normals=False):
    """Reduz texturas de peças pequenas (orçamento do GLB) e, se pedido, tira o normal map."""
    for slot in ob.material_slots:
        m = slot.material
        if not m or not m.node_tree:
            continue
        for n in list(m.node_tree.nodes):
            if n.type == "NORMAL_MAP" and drop_normals:
                m.node_tree.nodes.remove(n)
            elif n.type == "TEX_IMAGE" and n.image and max(n.image.size) > size:
                n.image.scale(size, size)


def import_model(mid, decimate=None, tex=1024, drop_normals=False):
    if mid in LIB:
        return LIB[mid]
    path = os.path.join(ASSETS, "models", mid, f"{mid}_1k.gltf")
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    meshes = [o for o in new if o.type == "MESH"]
    names_new = {o.name for o in new}
    for o in new:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        COLL["lib"].objects.link(o)
    # aplica transformações e junta numa malha só
    for o in meshes:
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = mw
    ctx = bpy.context
    for o in ctx.view_layer.objects:
        o.select_set(False)
    for o in meshes:
        o.select_set(True)
    ctx.view_layer.objects.active = meshes[0]
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    if len(meshes) > 1:
        bpy.ops.object.join()
    ob = ctx.view_layer.objects.active
    keep = ob.name
    for nm in [o.name for o in bpy.data.objects if o.name != keep and o.name in names_new]:
        bpy.data.objects.remove(bpy.data.objects[nm])
    ob.name = "LIB_" + mid
    if decimate:
        mod = ob.modifiers.new("dec", "DECIMATE")
        mod.ratio = decimate
        bpy.ops.object.modifier_apply(modifier="dec")
    # origem no centro da base
    bb = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
    minz = min(v.z for v in bb)
    cx = (min(v.x for v in bb) + max(v.x for v in bb)) / 2
    cy = (min(v.y for v in bb) + max(v.y for v in bb)) / 2
    ob.data.transform(__import__("mathutils").Matrix.Translation((-cx, -cy, -minz)))
    ob.location = (0, 0, 0)
    if tex < 1024 or drop_normals:
        shrink_images(ob, tex, drop_normals)
    LIB[mid] = ob
    return ob


def place(mid, x, y, z=0.0, rot=0.0, s=1.0, name=None, props=None):
    src = LIB[mid] if mid in LIB else import_model(mid)
    o = bpy.data.objects.new(name or mid, src.data)
    o.location = (x, y, z)
    o.rotation_euler = (0, 0, rot)
    o.scale = (s, s, s)
    COLL["furn"].objects.link(o)
    for k, v in (props or {}).items():
        o[k] = v
    return o


# (id, decimação, textura, tirar normal map) — orçamento: GLB <= 12 MB
for mid, dec, tsz, dn in [("sofa_02", None, 1024, False), ("modern_arm_chair_01", None, 1024, False),
                          ("mid_century_lounge_chair", None, 512, False), ("coffee_table_round_01", None, 512, True),
                          ("side_table_01", None, 512, True), ("potted_plant_02", 0.3, 512, True),
                          ("potted_plant_04", 0.5, 256, True), ("fern_02", None, 512, True),
                          ("dining_chair_02", 0.5, 512, True), ("ceramic_vase_01", 0.5, 256, True),
                          ("classic_laptop", 0.35, 512, True), ("desk_lamp_arm_01", 0.3, 256, True),
                          ("modern_ceiling_lamp_01", None, 256, True), ("shrub_04", 0.35, 512, True),
                          ("potted_plant_01", 0.18, 512, True)]:
    import_model(mid, dec, tsz, dn)
log("modelos importados")

# ---------------------------------------------------------------- peças modeladas (cadeira, monitor, teclado, mouse, mesa)
PROTO = {}


def proto(name, build):
    bm = bmesh.new()
    mats = build(bm)
    me = bpy.data.meshes.new("P_" + name)
    bm.normal_update()
    bm.to_mesh(me)
    bm.free()
    for m in mats:
        me.materials.append(m)
    ob = bpy.data.objects.new("P_" + name, me)
    COLL["lib"].objects.link(ob)
    bevel_obj(ob, 0.004, 2)
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    # aplica o bevel numa cópia de contexto
    with bpy.context.temp_override(object=ob, active_object=ob, selected_objects=[ob]):
        bpy.ops.object.modifier_apply(modifier="bevel")
    for p in me.polygons:
        p.use_smooth = True
    world_uv(ob, 1.0)
    PROTO[name] = ob
    return ob


def build_chair(bm):
    """Cadeira ergonômica: base de 5 pés com rodízios, pistão, assento, encosto de malha, braços."""
    for k in range(5):
        a = 2 * math.pi * k / 5
        ca, sa = math.cos(a), math.sin(a)
        L = 0.33
        q = [(-0.02 * sa, 0.02 * ca), (L * ca - 0.015 * sa, L * sa + 0.015 * ca), (L * ca + 0.015 * sa, L * sa - 0.015 * ca), (0.02 * sa, -0.02 * ca)]
        add_prism(bm, q, 0.075, 0.105, 0, 0, 0)
        add_cyl(bm, L * ca, L * sa, 0.0, 0.07, 0.03, 10, 0)
    add_cyl(bm, 0, 0, 0.09, 0.30, 0.04, 16, 0)        # cilindro
    add_cyl(bm, 0, 0, 0.30, 0.43, 0.022, 12, 2)       # pistão cromado
    add_box(bm, -0.13, -0.13, 0.42, 0.13, 0.13, 0.45, 0)
    add_box(bm, -0.25, -0.24, 0.45, 0.25, 0.23, 0.52, 1)   # assento estofado
    add_box(bm, -0.21, 0.20, 0.50, 0.21, 0.24, 0.60, 0)    # suporte do encosto
    # encosto de malha (moldura + tela)
    add_box(bm, -0.235, 0.25, 0.60, 0.235, 0.29, 1.08, 0)
    add_box(bm, -0.215, 0.235, 0.62, 0.215, 0.255, 1.06, 3)
    for sx in (-1, 1):
        add_box(bm, sx * 0.27 - 0.02, -0.02, 0.50, sx * 0.27 + 0.02, 0.02, 0.68, 0)
        add_box(bm, sx * 0.27 - 0.035, -0.17, 0.68, sx * 0.27 + 0.035, 0.10, 0.71, 1)
        add_box(bm, sx * 0.25 - 0.015, 0.0, 0.48, sx * 0.25 + 0.015, 0.02, 0.52, 0)
    return [M["plastic"], M["fabric"], M["alu"], M["mesh"]]


def build_monitor(bm):
    w, h, d = 0.54, 0.32, 0.018
    add_box(bm, -w / 2, -d / 2, 0.15, w / 2, d / 2, 0.15 + h, 0)                 # moldura fina
    add_box(bm, -w / 2 + 0.006, -d / 2 - 0.001, 0.157, w / 2 - 0.006, -d / 2, 0.15 + h - 0.006, 1)  # tela
    add_box(bm, -0.022, d / 2, 0.06, 0.022, d / 2 + 0.03, 0.30, 2)              # haste
    add_box(bm, -0.11, -0.06, 0.0, 0.11, 0.12, 0.012, 2)                        # base
    return [M["bezel"], M_SCR[0], M["alu"]]


def build_keyboard(bm):
    add_box(bm, -0.215, -0.065, 0.0, 0.215, 0.065, 0.012, 0)
    add_box(bm, -0.205, -0.055, 0.012, 0.205, 0.055, 0.017, 1)
    add_box(bm, 0.28, -0.03, 0.0, 0.34, 0.035, 0.022, 0)                        # mouse
    return [M["alu"], M["keys"]]


def build_desk(bm):
    """Mesa 1,6 x 0,8 com tampo de carvalho e estrutura preta em pórtico."""
    add_box(bm, -0.8, -0.4, 0.71, 0.8, 0.4, 0.74, 0)
    for sx in (-1, 1):
        add_box(bm, sx * 0.74 - 0.025, -0.36, 0.0, sx * 0.74 + 0.025, 0.36, 0.035, 1)
        add_box(bm, sx * 0.74 - 0.025, -0.025, 0.035, sx * 0.74 + 0.025, 0.025, 0.71, 1)
        add_box(bm, sx * 0.74 - 0.025, -0.36, 0.68, sx * 0.74 + 0.025, 0.36, 0.71, 1)
    add_box(bm, -0.74, 0.30, 0.62, 0.74, 0.34, 0.68, 1)                          # calha
    add_box(bm, -0.74, 0.38, 0.74, 0.74, 0.40, 1.10, 2)                          # painel acústico
    return [M["oak_f"], M["steel"], M["fabric_l"]]


def build_meeting_table(bm):
    add_box(bm, -2.2, -0.75, 0.72, 2.2, 0.75, 0.76, 0)
    for sx in (-1, 1):
        add_box(bm, sx * 1.5 - 0.06, -0.45, 0.0, sx * 1.5 + 0.06, 0.45, 0.72, 1)
    return [M["walnut"], M["steel"]]


def build_credenza(bm):
    add_box(bm, -1.4, -0.24, 0.12, 1.4, 0.24, 0.72, 0)
    for sx in (-1, 1):
        add_box(bm, sx * 1.3 - 0.02, -0.2, 0.0, sx * 1.3 + 0.02, 0.2, 0.12, 1)
    return [M["walnut"], M["steel"]]


def build_curved_sofa(bm):
    """Sofá curvo modular (arco de 120 graus), base recuada, assento e encosto estofados."""
    R0, a0, a1, seg = 1.55, math.radians(30), math.radians(150), 24
    add_ring(bm, 0, 0, 0.0, 0.12, R0 - 0.02, R0 + 0.7, seg, 0, 0, a0 + 0.02, a1 - 0.02)
    add_ring(bm, 0, 0, 0.12, 0.42, R0 - 0.05, R0 + 0.75, seg, 1, 1, a0, a1)
    add_ring(bm, 0, 0, 0.42, 0.80, R0 + 0.55, R0 + 0.78, seg, 1, 1, a0, a1)
    for k in range(3):
        b0 = a0 + (a1 - a0) * k / 3 + 0.01
        b1 = a0 + (a1 - a0) * (k + 1) / 3 - 0.01
        add_ring(bm, 0, 0, 0.42, 0.50, R0 - 0.03, R0 + 0.56, 8, 1, 1, b0, b1)
    return [M["steel"], M["fabric"]]


def build_pouf(bm):
    add_cyl(bm, 0, 0, 0.0, 0.40, 0.42, 32, 0, r_top=0.36)
    return [M["fabric_l"]]


def build_rug(bm):
    add_cyl(bm, 0, 0, 0.0, 0.012, 2.4, 96, 0)
    return [M["rug"]]


def build_videowall(bm):
    add_box(bm, -1.65, -0.04, 0.0, 1.65, 0.0, 1.86, 0)
    add_box(bm, -1.62, -0.041, 0.03, 1.62, -0.04, 1.83, 1)
    return [M["bezel"], M_WALLSCR]


def build_bench_planter(bm):
    add_box(bm, -1.2, -0.3, 0.0, 1.2, 0.3, 0.55, 0)
    add_box(bm, -1.14, -0.24, 0.45, 1.14, 0.24, 0.5, 1)
    return [M["oak_f"], M["soil"]]


for nm, fn in [("chair", build_chair), ("monitor", build_monitor), ("keyboard", build_keyboard), ("desk", build_desk),
               ("meeting_table", build_meeting_table), ("credenza", build_credenza), ("curved_sofa", build_curved_sofa),
               ("pouf", build_pouf), ("rug", build_rug), ("videowall", build_videowall), ("planter_box", build_bench_planter)]:
    proto(nm, fn)
# monitores com telas diferentes (cópias da malha trocando o material da tela)
MON_VARIANTS = []
for i, ms in enumerate(M_SCR):
    me = PROTO["monitor"].data.copy()
    me.materials[1] = ms
    MON_VARIANTS.append(me)


def put(proto_name, x, y, z=0.0, rot=0.0, name=None, mesh=None, props=None):
    o = bpy.data.objects.new(name or proto_name, mesh or PROTO[proto_name].data)
    o.location = (x, y, z)
    o.rotation_euler = (0, 0, rot)
    COLL["furn"].objects.link(o)
    for k, v in (props or {}).items():
        o[k] = v
    return o


def workstation(x, y, rot, z=0.0, room="", seat_id=None, mon=0, lamp=False):
    """Mesa + cadeira + monitor + teclado/mouse. rot=0: pessoa olha para +Y."""
    c, s = math.cos(rot), math.sin(rot)

    def tr(dx, dy):
        return x + dx * c - dy * s, y + dx * s + dy * c
    put("desk", x, y, z, rot)
    mx, my = tr(0, 0.18)
    put("monitor", mx, my, z + 0.74, rot, mesh=MON_VARIANTS[mon % len(MON_VARIANTS)])
    kx, ky = tr(-0.03, -0.12)
    put("keyboard", kx, ky, z + 0.74, rot)
    cx, cy = tr(0.0, -0.62)
    put("chair", cx, cy, z, rot + math.pi + math.radians(np.random.default_rng(int(abs(x * 7 + y * 13))).uniform(-12, 12)))
    if lamp:
        lx, ly = tr(0.62, 0.22)
        place("desk_lamp_arm_01", lx, ly, z + 0.74, rot + math.pi)
    DATA["seats"].append({"room": room, "pos": b2t((cx, cy, z)), "rotY": round(rot, 4), "desk": b2t((x, y, z + 0.74))})


def build_tree(name, x, y, z0, seed=3):
    """Árvore de interior (tipo ficus) gerada por código: tronco, galhos e ~9 mil folhas."""
    rng = np.random.default_rng(seed)
    bm_w, bm_l = bmesh.new(), bmesh.new()

    def limb(p0, p1, r0, r1, seg=10):
        d = (Vector(p1) - Vector(p0))
        L = d.length
        q = d.to_track_quat("Z", "Y")
        ring0, ring1 = [], []
        for i in range(seg):
            a = 2 * math.pi * i / seg
            ring0.append(bm_w.verts.new(Vector(p0) + q @ Vector((r0 * math.cos(a), r0 * math.sin(a), 0))))
            ring1.append(bm_w.verts.new(Vector(p0) + q @ Vector((r1 * math.cos(a), r1 * math.sin(a), L))))
        for i in range(seg):
            j = (i + 1) % seg
            bm_w.faces.new([ring0[i], ring0[j], ring1[j], ring1[i]])

    base = Vector((x, y, z0 - 0.1))
    top = Vector((x + 0.15, y - 0.1, z0 + 1.7))
    limb(base, top, 0.17, 0.12, 14)
    blobs = []
    for k in range(6):
        a = 2 * math.pi * k / 6 + rng.uniform(-0.3, 0.3)
        rr = rng.uniform(0.9, 1.5)
        end = Vector((x + rr * math.cos(a), y + rr * math.sin(a), z0 + rng.uniform(2.6, 3.4)))
        mid = top.lerp(end, 0.5) + Vector((0, 0, 0.25))
        limb(top, mid, 0.09, 0.07)
        limb(mid, end, 0.07, 0.035)
        blobs.append((end + Vector((0, 0, 0.35)), rng.uniform(0.85, 1.2)))
    blobs.append((Vector((x + 0.1, y - 0.05, z0 + 3.9)), 1.25))
    for c, r in blobs:
        n = int(1150 * r * r)
        for _ in range(n):
            v = Vector(rng.normal(size=3))
            v.normalize()
            p = c + v * (r * rng.uniform(0.55, 1.0)) * Vector((1.0, 1.0, 0.7))
            nrm = (v + Vector(rng.normal(scale=0.5, size=3))).normalized()
            t1 = nrm.orthogonal().normalized()
            t2 = nrm.cross(t1)
            s = rng.uniform(0.07, 0.12)
            a = p - t1 * s
            b = p + t2 * s * 0.38
            cc = p + t1 * s
            d = p - t2 * s * 0.38
            f = bm_l.faces.new([bm_l.verts.new(a), bm_l.verts.new(b), bm_l.verts.new(cc), bm_l.verts.new(d)])
            f.material_index = 0 if rng.random() < 0.6 else 1
    mk(name + "_wood", bm_w, [M["bark"]], "furn")
    lv = mk(name + "_leaves", bm_l, [M["leaf"], M["leaf2"]], "furn")
    for poly in lv.data.polygons:
        poly.use_smooth = False


# --- sala Automação & Tecnologia: 2 ilhas de 4 + mesa do diretor
for (bx, by) in ((-12.6, -9.3), (-8.9, -9.3)):
    for dx in (-0.8, 0.8):
        workstation(bx + dx, by - 0.4, 0.0, room="automacao", mon=int((bx + dx) * 3) % 3)
        workstation(bx + dx, by + 0.4, math.pi, room="automacao", mon=int((bx + dx) * 5 + 1) % 3)
workstation(-13.4, -6.6, math.pi, room="automacao", mon=3, lamp=True)
place("potted_plant_02", -14.6, -11.6, 0, 0.3, 1.1)
place("potted_plant_02", -6.9, -11.7, 0, 1.3, 1.0)

# --- sala Dados & IA: 1 ilha de 4 + 2 mesas voltadas para o telão
for dx in (-0.8, 0.8):
    workstation(8.4 + dx, -9.3, 0.0, room="ia-dados", mon=3 + int(dx > 0))
    workstation(8.4 + dx, -8.5, math.pi, room="ia-dados", mon=int(dx > 0))
for dy in (-0.8, 0.8):
    workstation(12.4, -8.9 + dy, -math.pi / 2, room="ia-dados", mon=4)
put("videowall", 15.06, -8.9, 0.95, -math.pi / 2)
place("potted_plant_02", 5.8, -11.7, 0, 0.0, 1.0)
place("potted_plant_04", 14.3, -11.8, 0.0, 0.5, 1.2)

# --- primeiro plano (como na referência): mesa com notebook e luminária, vasos
workstation(-4.2, -15.6, math.pi, room="frente", mon=0, lamp=True)
place("classic_laptop", -3.7, -15.65, 0.74, math.pi + 0.3)
place("potted_plant_01", 4.6, -15.8, 0.0, 0.3, 1.25)
place("potted_plant_02", -7.0, -16.2, 0.0, 0.9, 1.3)
put("planter_box", 8.2, -14.4, 0.0, 0.0)
place("shrub_04", 7.7, -14.4, 0.48, 0.0, 0.9)
place("fern_02", 8.7, -14.4, 0.48, 1.0, 0.45)

# --- lounge do átrio
LCX, LCY = -2.6, -7.6
put("rug", LCX, LCY - 0.3, 0.0)
put("curved_sofa", LCX, LCY - 0.3, 0.012)
place("coffee_table_round_01", LCX, LCY - 0.1, 0.012, 0, 0.75)
put("pouf", LCX + 1.1, LCY - 1.6, 0.012)
place("modern_arm_chair_01", LCX - 1.7, LCY - 1.3, 0.012, math.radians(125))
place("side_table_01", LCX - 2.35, LCY + 0.6, 0.012, 0.2)
place("ceramic_vase_01", LCX - 2.35, LCY + 0.6, 0.56, 0.0)
place("potted_plant_02", LCX + 2.4, LCY + 1.2, 0.0, 0.8, 1.15)

# --- canteiro: árvore + forração
build_tree("tree", PCX, PCY, 0.5)
for k in range(9):
    a = 2 * math.pi * k / 9 + 0.3
    r = 1.35 if k % 2 == 0 else 1.0
    place("fern_02" if k % 2 == 0 else "shrub_04", PCX + r * math.cos(a), PCY + r * math.sin(a), 0.48, a, 0.7 if k % 2 == 0 else 1.25)

# --- floreiras e vasos no átrio
put("planter_box", 9.0, -4.4, 0.0, 0.0)
place("shrub_04", 8.4, -4.4, 0.48, 0.0, 0.9)
place("fern_02", 9.6, -4.4, 0.48, 1.2, 0.45)
place("potted_plant_02", 14.0, -3.6, 0.0, 0.2, 1.2)
place("potted_plant_01", -5.6, -3.3, 0.0, 1.1, 1.0)
place("potted_plant_02", 10.6, 3.0, 0.0, 2.0, 1.0)

# --- sob o mezanino: mesa coletiva com pendentes
put("meeting_table", 0.0, 8.8, 0.0, 0.0)
for k, x in enumerate((-1.6, -0.55, 0.55, 1.6)):
    place("dining_chair_02", x, 8.8 - 1.05, 0.0, math.pi)
    place("dining_chair_02", x, 8.8 + 1.05, 0.0, 0.0)
for x in (-1.2, 1.2):
    place("modern_ceiling_lamp_01", x, 8.8, ML - SLAB_T - 0.95, 0.0)
    point_light(f"L_pend_{x}", (x, 8.8, ML - SLAB_T - 0.75), 18.0, 0.08)
place("sofa_02", -8.0, 11.9, 0.0, 0.0)
place("coffee_table_round_01", -8.0, 10.6, 0.0, 0.0, 0.6)
place("potted_plant_01", -11.0, 11.9, 0.0, 0.0, 1.0)
place("potted_plant_02", 5.6, 11.9, 0.0, 0.0, 1.1)
place("mid_century_lounge_chair", 8.2, 10.8, 0.0, math.radians(200))
place("mid_century_lounge_chair", 9.8, 10.8, 0.0, math.radians(160))
place("potted_plant_01", 15.2, 12.2, 0.0, 0.5, 1.1)

# --- mezanino: Direção
put("meeting_table", 3.3, 9.0, ML, 0.0)
for x in (1.65, 2.75, 3.85, 4.95):
    place("dining_chair_02", x, 9.0 - 1.08, ML, math.pi)
    place("dining_chair_02", x, 9.0 + 1.08, ML, 0.0)
place("dining_chair_02", 3.3 - 2.75, 9.0, ML, math.pi / 2)
place("dining_chair_02", 3.3 + 2.75, 9.0, ML, -math.pi / 2)
put("credenza", 3.3, 11.85, ML, 0.0)
place("ceramic_vase_01", 2.4, 11.85, ML + 0.72, 0.0)
place("potted_plant_02", -0.6, 11.4, ML, 0.0, 1.1)
place("potted_plant_02", 7.2, 11.4, ML, 1.0, 1.1)
place("potted_plant_04", 4.3, 11.85, ML + 0.72, 0.0, 1.0)
place("classic_laptop", 2.6, 8.75, ML + 0.76, 0.2)
for k, x in enumerate((1.8, 3.3, 4.8)):
    place("modern_ceiling_lamp_01", x, 9.0, ML + DIR_H - 0.95, 0.0, 1.0, props={"layer": "ceiling"})
DATA["seats"].append({"room": "direcao", "pos": b2t((1.65, 9.0 - 1.08, ML)), "rotY": 0.0, "desk": b2t((1.65, 9.0, ML + 0.76))})
DATA["seats"].append({"room": "direcao", "pos": b2t((2.75, 9.0 - 1.08, ML)), "rotY": 0.0, "desk": b2t((2.75, 9.0, ML + 0.76))})

# --- mezanino: ala esquerda (estar) e fundo (mesas)
place("mid_century_lounge_chair", -13.6, -2.4, ML, math.radians(70))
place("mid_century_lounge_chair", -13.6, 0.0, ML, math.radians(110))
place("side_table_01", -14.4, -1.2, ML, 0.0)
place("potted_plant_02", -15.2, -3.4, ML, 0.0, 1.0)
place("potted_plant_01", -15.2, 3.2, ML, 0.4, 1.0)
for i, x in enumerate((-13.0, -11.2, -9.4, -7.6)):
    workstation(x, 7.4, 0.0, ML, room="mezanino", mon=i)
place("potted_plant_02", -5.0, 5.0, ML, 0.0, 1.0)
for x in (-6.6, -3.4):
    put("planter_box", x, 4.75, ML, 0.0)
    place("shrub_04", x, 4.75, ML + 0.48, 0.0, 0.9)
# mezanino direito: estar junto à chegada da escada
place("sofa_02", 13.0, 11.8, ML, 0.0)
place("coffee_table_round_01", 13.0, 10.4, ML, 0.0, 0.6)
place("modern_arm_chair_01", 15.0, 9.4, ML, math.radians(-100))
place("potted_plant_01", 15.3, 5.0, ML, 0.0, 1.0)
place("potted_plant_02", 9.6, 5.0, ML, 0.0, 1.0)

# ================================================================ texto (só para o render ideal; o three.js desenha as placas)
def text_obj(body, x, y, z, size, rot_z=0.0, mat=None, align="LEFT", name="txt"):
    cu = bpy.data.curves.new(name, "FONT")
    cu.body = body
    cu.size = size
    cu.align_x = align
    try:
        cu.font = bpy.data.fonts.load("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", check_existing=True)
    except Exception:
        pass
    o = bpy.data.objects.new(name, cu)
    o.location = (x, y, z)
    o.rotation_euler = (math.pi / 2, 0, rot_z)
    o.data.materials.append(mat or M["led_soft"])
    COLL["text"].objects.link(o)
    return o


M_TXT = led_mat("M_text", (1.0, 0.93, 0.85), 6.0, camera_only=False)
text_obj("AI Office", -14.2, Y1 - 0.03, 5.3, 0.85, 0.0, M_TXT, name="txt_logo")
for R in DATA["rooms"]:
    x, y_, z = R["sign"][0], -R["sign"][2], R["sign"][1]
    rz = R["signRot"]
    # placa escura atrás do texto (vira com a face da sala)
    bm = bmesh.new()
    add_box(bm, -1.6, -0.03, -0.32, 1.6, 0.0, 0.32)
    sp = mk("signpanel_" + R["id"], bm, [M["totem"]], "text")
    sp.location = (x, y_, z)
    sp.rotation_euler = (0, 0, rz)
    fx, fy = math.sin(rz) * 0.035, -math.cos(rz) * 0.035
    text_obj(R["label"], x + fx, y_ + fy, z - 0.1, 0.26, rz, M_TXT, "CENTER", "txt_" + R["id"])
text_obj("AI Office", TOTEM[0], TOTEM[1] - 0.1, 1.95, 0.16, 0.0, M_TXT, "CENTER", "txt_totem")
for k, w in enumerate(["Direção", "Estratégia", "Produto", "Tecnologia", "Operações", "Dados & IA"]):
    text_obj(w, TOTEM[0] - 0.4, TOTEM[1] - 0.1, 1.65 - k * 0.2, 0.085, 0.0, M_TXT, "LEFT", f"txt_totem_{k}")

# ================================================================ mundo (HDRI da noite urbana para as janelas)
world = bpy.data.worlds.new("W")
SCN.world = world
try:
    world.use_nodes = True
except Exception:
    pass
wn = world.node_tree
wn.nodes.clear()
env = wn.nodes.new("ShaderNodeTexEnvironment")
env.image = bpy.data.images.load(os.path.join(ASSETS, "hdri", "shanghai_bund_2k.hdr"))
tc = wn.nodes.new("ShaderNodeTexCoord")
mp = wn.nodes.new("ShaderNodeMapping")
mp.inputs["Rotation"].default_value = (0, 0, math.radians(-75))
bg = wn.nodes.new("ShaderNodeBackground")
bg.inputs["Strength"].default_value = 0.45
wo = wn.nodes.new("ShaderNodeOutputWorld")
wn.links.new(tc.outputs["Generated"], mp.inputs["Vector"])
wn.links.new(mp.outputs[0], env.inputs[0])
wn.links.new(env.outputs[0], bg.inputs[0])
wn.links.new(bg.outputs[0], wo.inputs[0])

# ================================================================ câmeras
def look(cam_ob, target):
    d = Vector(target) - cam_ob.location
    cam_ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


def camera(name, loc, target, vfov_deg=50.0):
    cd = bpy.data.cameras.new(name)
    cd.sensor_fit = "VERTICAL"
    cd.angle_y = math.radians(vfov_deg)
    cd.clip_start = 0.05
    cd.clip_end = 200
    co = bpy.data.objects.new(name, cd)
    co.location = loc
    COLL["misc"].objects.link(co)
    look(co, target)
    DATA["cameras"][name] = {"pos": b2t(loc), "target": b2t(target), "fov": vfov_deg}
    return co


CAM_REF = camera("reference", (-0.6, -16.4, 6.7), (1.4, 1.5, 0.4), 52.0)
CAM_OVER = camera("overview", (-2.0, -36.0, 25.0), (0.5, -2.0, 1.5), 42.0)
CAM_CLOSE = camera("closeup", (-0.6, -14.2, 3.4), (-6.0, -8.0, 0.9), 55.0)
CAM_WALK = camera("walk", (2.2, -11.6, 1.62), (4.0, 2.0, 2.4), 62.0)
DATA["walk"] = {"eye": 1.62, "start": b2t((2.2, -11.6, 0.0))}


def set_res(w, h):
    SCN.render.resolution_x, SCN.render.resolution_y, SCN.render.resolution_percentage = w, h, 100


def render_still(cam, path, w, h, samples, hide_ceiling=False, hide_text=False):
    SCN.camera = cam
    set_res(w, h)
    SCN.cycles.samples = samples
    SCN.cycles.use_denoising = True
    SCN.cycles.denoiser = "OPENIMAGEDENOISE"
    SCN.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    SCN.cycles.denoising_prefilter = "ACCURATE"
    SCN.cycles.filter_width = 1.5
    COLL["ceil"].hide_render = hide_ceiling
    COLL["text"].hide_render = hide_text
    hidden_ceiling_objs = []
    for o in list(COLL["ceil"].objects) + list(COLL["glass"].objects):
        if o.get("layer") == "front" and not o.hide_render:
            o.hide_render = True
            hidden_ceiling_objs.append(o)
    if hide_ceiling:
        for coll in ("led", "furn"):
            for o in COLL[coll].objects:
                if o.get("layer") == "ceiling" and not o.hide_render:
                    o.hide_render = True
                    hidden_ceiling_objs.append(o)
        for o in COLL["glass"].objects:
            if o.get("layer") == "ceiling":
                o.hide_render = True
                hidden_ceiling_objs.append(o)
    SCN.render.image_settings.file_format = "PNG"
    SCN.render.filepath = path
    t = time.time()
    bpy.ops.render.render(write_still=True)
    for o in hidden_ceiling_objs:
        o.hide_render = False
    COLL["ceil"].hide_render = False
    COLL["text"].hide_render = False
    log(f"render {os.path.basename(path)} {w}x{h} {samples}spp em {time.time() - t:.0f}s")


if args.test_cam:
    cam = {"ref": CAM_REF, "over": CAM_OVER, "close": CAM_CLOSE, "walk": CAM_WALK}[args.test_cam]
    render_still(cam, os.path.join(CACHE, f"test_{args.test_cam}.png"), 960, 540, args.samples,
                 hide_ceiling=(args.test_cam == "over"))
    sys.exit(0)

if args.ideal_only:
    render_still(CAM_REF, os.path.join(CACHE, "ideal.png"), 1600, 900, args.ideal_samples)
    sys.exit(0)

# ================================================================ BAKE dos lightmaps
VMAX = 6.0   # faixa de codificação do lightmap (irradiância relativa); sRGB 8 bits


def select_only(objs):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]


def join(objs, name):
    if len(objs) == 1:
        objs[0].name = name
        return objs[0]
    select_only(objs)
    props = {}
    bpy.ops.object.join()
    ob = bpy.context.view_layer.objects.active
    ob.name = name
    return ob


def lightmap_uv(ob, margin=0.004, direct=None):
    me = ob.data
    lm = me.uv_layers.new(name="Lightmap")
    me.uv_layers.active = lm
    if direct:
        x0, y0, x1, y1 = direct
        for li, loop in enumerate(me.loops):
            co = me.vertices[loop.vertex_index].co
            lm.data[li].uv = ((co.x - x0) / (x1 - x0), (co.y - y0) / (y1 - y0))
    else:
        select_only([ob])
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(angle_limit=math.radians(60), island_margin=margin, area_weight=0.0, scale_to_bounds=False)
        bpy.ops.uv.pack_islands(margin=margin, rotate=True)
        bpy.ops.object.mode_set(mode="OBJECT")
    me.uv_layers["UVMap"].active_render = True


def denoise_image(img_name, size):
    """Denoiser OIDN do Cycles aplicado ao lightmap (plano emissivo em câmera ortográfica)."""
    src = bpy.data.images[img_name]
    sc = bpy.data.scenes.new("dn_" + img_name)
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
    sc.render.resolution_x = sc.render.resolution_y = size
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "OPEN_EXR"
    sc.render.image_settings.color_depth = "32"
    me = bpy.data.meshes.new("dnplane")
    me.from_pydata([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], [], [(0, 1, 2, 3)])
    uvl = me.uv_layers.new(name="UVMap")
    for i, uvv in enumerate([(0, 0), (1, 0), (1, 1), (0, 1)]):
        uvl.data[i].uv = uvv
    m = bpy.data.materials.new("dnmat")
    try:
        m.use_nodes = True
    except Exception:
        pass
    nt = m.node_tree
    nt.nodes.clear()
    ti = nt.nodes.new("ShaderNodeTexImage")
    ti.image = src
    ti.interpolation = "Closest"
    em = nt.nodes.new("ShaderNodeEmission")
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(ti.outputs[0], em.inputs[0])
    nt.links.new(em.outputs[0], o.inputs[0])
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
    out_path = os.path.join(CACHE, f"dn_{img_name}.exr")
    sc.render.filepath = out_path
    win_scene = bpy.context.window.scene if bpy.context.window else None
    bpy.ops.render.render(write_still=True, scene=sc.name)
    res = bpy.data.images.load(out_path)
    px = np.empty(size * size * 4, np.float32)
    res.pixels.foreach_get(px)
    bpy.data.images.remove(res)
    bpy.data.scenes.remove(sc)
    return px.reshape(size, size, 4)


def save_lightmap(px, name, size):
    """Codifica irradiância linear em sRGB 8 bits com faixa VMAX e grava WebP."""
    rgb = np.clip(px[..., :3] / VMAX, 0, 1)
    enc = np.where(rgb <= 0.0031308, rgb * 12.92, 1.055 * np.power(rgb, 1 / 2.4) - 0.055)
    out = np.ones((size, size, 4), np.float32)
    out[..., :3] = enc
    im = bpy.data.images.new("enc_" + name, size, size)
    im.pixels.foreach_set(out.ravel())
    path = os.path.join(OUT, f"lm_{name}.webp")
    im.filepath_raw = path
    im.file_format = "WEBP"
    try:
        im.save(quality=90)
    except TypeError:
        im.save()
    bpy.data.images.remove(im)
    return os.path.basename(path)


def cull_hidden(ob):
    """Remove faces que nunca aparecem (lado de fora do prédio, topo de paredes, fundo apoiado no piso)."""
    bm_ = bmesh.new()
    bm_.from_mesh(ob.data)
    dead = []
    for f_ in bm_.faces:
        c_ = f_.calc_center_median()
        n_ = f_.normal
        if c_.x < X0 - 0.05 or c_.x > X1 + 0.05 or c_.y < Y0 - 0.05 or c_.y > Y1 + 0.05:
            dead.append(f_)
        elif c_.z > H_CEIL + 0.01 or (n_.z > 0.5 and c_.z > H_CEIL - 0.01):
            dead.append(f_)
        elif n_.z < -0.5 and c_.z < 0.002:
            dead.append(f_)
    bmesh.ops.delete(bm_, geom=dead, context="FACES")
    bm_.to_mesh(ob.data)
    bm_.free()


PROPS_LM = {"rug", "curved_sofa", "pouf", "meeting_table", "credenza", "planter_box", "desk", "totem"}


def props_for_bake():
    """Peças grandes do mobiliário recebem lightmap próprio (cópias únicas, transformações aplicadas)."""
    objs = []
    for o in list(COLL["furn"].objects):
        base = o.name.split(".")[0]
        if base in PROPS_LM and o.type == "MESH":
            o.data = o.data.copy()
            objs.append(o)
    select_only(objs)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    for o in objs:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        COLL["arch"].objects.link(o)
    return objs


log("juntando grupos de lightmap")
LM_FINAL = {}
LM_FINAL["floor"] = join(LM_OBJS["floor"], "LM_floor")
LM_FINAL["arch"] = join(LM_OBJS["arch"], "LM_arch")
LM_FINAL["props"] = join(props_for_bake(), "LM_props")
LM_FINAL["front"] = join([o for o in LM_OBJS["ceil"] if o.get("layer") == "front"], "LM_front")
LM_FINAL["ceil"] = join([o for o in LM_OBJS["ceil"] if o.get("layer") != "front"], "LM_ceiling")
for _k, _o in LM_FINAL.items():
    if _k != "props":
        cull_hidden(_o)
LM_FINAL["props"]["role"] = "props"
LM_FINAL["props"]["collide"] = 1
LM_FINAL["arch"]["role"] = "walk"
LM_FINAL["arch"]["collide"] = 1
LM_FINAL["ceil"]["layer"] = "ceiling"
LM_FINAL["ceil"]["collide"] = 1
lightmap_uv(LM_FINAL["floor"], direct=(X0, Y0, X1, Y1))
lightmap_uv(LM_FINAL["arch"], margin=0.003)
lightmap_uv(LM_FINAL["ceil"], margin=0.004)
lightmap_uv(LM_FINAL["front"], margin=0.006)
lightmap_uv(LM_FINAL["props"], margin=0.002)
LM_FINAL["front"]["layer"] = "front"
LM_SIZE = {"floor": args.lm, "arch": args.lm, "ceil": max(512, args.lm // 2), "front": 512, "props": args.lm}

# o texto 3D só existe no render ideal: fora do bake (o three.js desenha as placas)
COLL["text"].hide_render = True
bake_cache = os.path.join(CACHE, "bake")
os.makedirs(bake_cache, exist_ok=True)
SCN.render.bake.margin = 6
SCN.render.bake.margin_type = "EXTEND"
SCN.cycles.bake_type = "DIFFUSE"
SCN.render.bake.use_pass_direct = True
SCN.render.bake.use_pass_indirect = True
SCN.render.bake.use_pass_color = False

for key, ob in LM_FINAL.items():
    size = LM_SIZE[key]
    img = bpy.data.images.new("bake_" + key, size, size, float_buffer=True)
    nodes_added = []
    for slot in ob.material_slots:
        m = slot.material
        n = m.node_tree.nodes.new("ShaderNodeTexImage")
        n.image = img
        n.name = "BAKE_TARGET"
        m.node_tree.nodes.active = n
        nodes_added.append((m, n))
    ob.data.uv_layers.active = ob.data.uv_layers["Lightmap"]
    if args.skip_bake and os.path.exists(os.path.join(OUT, f"lm_{key}.webp")):
        log(f"bake {key}: reaproveitado")
    else:
        select_only([ob])
        SCN.cycles.samples = args.samples
        t = time.time()
        bpy.ops.object.bake(type="DIFFUSE", pass_filter={"DIRECT", "INDIRECT"}, use_clear=True, margin=6, target="IMAGE_TEXTURES")
        log(f"bake {key} {size}px {args.samples}spp em {time.time() - t:.0f}s")
        img.filepath_raw = os.path.join(bake_cache, f"raw_{key}.exr")
        img.file_format = "OPEN_EXR"
        img.save()
        px = denoise_image(img.name, size)
        save_lightmap(px, key, size)
    for m, n in nodes_added:
        m.node_tree.nodes.remove(n)
    ob.data.uv_layers.active = ob.data.uv_layers["UVMap"]
    ob["lightmap"] = f"lm_{key}.webp"
    DATA["lightmaps"][ob.name] = {"file": f"lm_{key}.webp", "vmax": VMAX}

# ================================================================ sondas de ambiente (panoramas HDR do Cycles)
log("sondas")


def probe(name, loc, w, h, samples, world_only=False):
    out_file = os.path.join(OUT, "bg.jpg" if world_only else f"probe_{name}.hdr")
    if args.skip_probes and os.path.exists(out_file):
        if not world_only:
            DATA["probes"].append({"id": name, "file": f"probe_{name}.hdr", "pos": b2t(loc)})
        log(f"sonda {name}: reaproveitada")
        return
    cd = bpy.data.cameras.new("probe_" + name)
    cd.type = "PANO"
    try:
        cd.panorama_type = "EQUIRECTANGULAR"
    except Exception:
        cd.cycles.panorama_type = "EQUIRECTANGULAR"
    co = bpy.data.objects.new("probe_" + name, cd)
    co.location = loc
    co.rotation_euler = (math.pi / 2, 0, -math.pi / 2)   # centro da imagem = +X (convenção do three.js)
    COLL["misc"].objects.link(co)
    SCN.camera = co
    set_res(w, h)
    SCN.cycles.samples = samples
    SCN.cycles.use_denoising = True
    SCN.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    SCN.cycles.filter_width = 1.5
    hidden = []
    if world_only:
        for c in COLL.values():
            if not c.hide_render:
                c.hide_render = True
                hidden.append(c)
    vt = SCN.view_settings.view_transform
    SCN.view_settings.view_transform = "Standard"
    if world_only:
        SCN.render.image_settings.file_format = "JPEG"
        SCN.render.image_settings.quality = 88
        SCN.render.filepath = os.path.join(OUT, "bg.jpg")
    else:
        SCN.render.image_settings.file_format = "HDR"
        SCN.render.filepath = os.path.join(OUT, f"probe_{name}.hdr")
    bpy.ops.render.render(write_still=True)
    SCN.view_settings.view_transform = vt
    for c in hidden:
        c.hide_render = False
    if not world_only:
        DATA["probes"].append({"id": name, "file": f"probe_{name}.hdr", "pos": b2t(loc)})
    log(f"sonda {name} pronta")


# o texto do render ideal não entra nas sondas
COLL["text"].hide_render = True
probe("atrium", (0.5, -4.5, 1.7), 1024, 512, args.probe_samples)
probe("automacao", (-10.8, -9.0, 1.5), 512, 256, args.probe_samples)
probe("ia-dados", (10.0, -9.0, 1.5), 512, 256, args.probe_samples)
probe("mezanino", (3.3, 7.0, ML + 1.5), 512, 256, args.probe_samples)
probe("bg", (0, 0, 1.6), 2048, 1024, 4, world_only=True)
COLL["text"].hide_render = False

# ================================================================ render ideal (teto de qualidade)
if args.ideal:
    render_still(CAM_REF, os.path.join(CACHE, "ideal.png"), 1600, 900, args.ideal_samples)

# ================================================================ exportação GLB
log("exportando GLB")
for o in COLL["furn"].objects:
    if o.get("layer") != "ceiling":
        o["role"] = o.get("role", "furn")
export_objs = []
for cname in ("arch", "ceil", "glass", "frame", "led", "furn"):
    export_objs += [o for o in COLL[cname].objects if o.type == "MESH"]
select_only(export_objs)
glb = os.path.join(OUT, "phase1.glb")
bpy.ops.export_scene.gltf(
    filepath=glb, export_format="GLB", use_selection=True, export_apply=True, export_extras=True,
    export_texcoords=True, export_normals=True, export_cameras=False, export_lights=False,
    export_image_format="WEBP", export_image_quality=82, export_yup=True, export_materials="EXPORT",
)
log(f"GLB: {os.path.getsize(glb) / 1e6:.2f} MB")

DATA["meta"] = {
    "built": time.strftime("%Y-%m-%d %H:%M"), "samples": args.samples, "lightmap": args.lm, "quick": args.quick,
    "units": "metros; coordenadas three.js (Y para cima)", "exposure": 1.0, "ml": ML, "ceil": H_CEIL,
    "bounds": [X0, Y0, X1, Y1],
}
DATA["stairs"] = {"x": [STAIR_X0, STAIR_X1], "foot": b2t(((STAIR_X0 + STAIR_X1) / 2, yS - 0.3, 0.0)), "top": b2t(((STAIR_X0 + STAIR_X1) / 2, 4.4, ML))}
with open(os.path.join(OUT, "phase1.json"), "w") as f:
    json.dump(DATA, f, ensure_ascii=False, indent=1)
log("fim")
