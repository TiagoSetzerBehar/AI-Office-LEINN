"""Correção da Fase 1, etapa 1 (T-0021): look-dev no Blender (Cycles), sem exportação.

Reconstrói o trecho do prédio da AI Office pela direção de arte do alvo
(office/views/reference/alvo-fase1-v2.webp): base escura, poucas fontes quentes e fortes,
piso de pedra escura acetinada (reflexo difuso, não espelho), forro escuro com vigas e
lineares suspensas, laje grossa com sanca de luz, salas de vidro curvas com rodapé de luz,
Direção de vidro com ripado de madeira e pendente, escada com degraus de madeira e LED,
canteiro com ripado e anel de luz, lounge denso, figuras de arquitetura e jardim noturno
visto pelas janelas (sem foto de cidade).

Uso (Python com o módulo bpy, Blender 5.x):
    python build_phase1b.py --assets <pasta_assets> --out <pasta_renders> --cache <rascunho> \
        [--cams ref,over,room,walk,pilot,furn_a,furn_b] [--width 1600] [--samples 128] [--draft]
        [--mood final|night|bluehour] [--rocketbox <clone>] [--prefix p]

--mood final (padrão, T-0027) é a luz do projeto: a blue hour v1 do T-0023 (céu procedural, luz azul pelas
fachadas, quente como acento, WB 4500 K) com o melhor da v2 (piso mais polido, poças quentes no átrio, Direção
dourada, lado esquerdo legível, menos plantas) e os móveis premium (cadeira ergonômica, mesa com calha, sofá
greige). Com --rocketbox <clone>, 4 funcionários Rocketbox na sala de Automação (rocketbox_people.py).
--mood night reproduz a r2 do gate do T-0021; --mood bluehour reproduz a blue hour v2 do T-0023.

Assets: fetch_assets.py + fetch_assets_phase1b.py (Poly Haven, CC0). Nada é baixado aqui.
Saídas em --out: alvo-angulo.png, visao-geral.png, sala.png, andar.png (conforme --cams).
Esta etapa NÃO exporta nada para o navegador.
"""
import argparse
import math
import os
import sys
import time

import bpy  # noqa: I001  (bpy precisa vir antes de bmesh/mathutils)
import bmesh
import numpy as np
from mathutils import Matrix, Vector
from mathutils.geometry import tessellate_polygon

# ---------------------------------------------------------------- argumentos
ap = argparse.ArgumentParser()
ap.add_argument("--assets", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--cache", required=True)
ap.add_argument("--cams", default="ref,over,room,walk")
ap.add_argument("--width", type=int, default=1600)
ap.add_argument("--samples", type=int, default=128)
ap.add_argument("--draft", action="store_true", help="pré-visualização rápida (poucas amostras, menos folhas)")
ap.add_argument("--exposure", type=float, default=0.0)
ap.add_argument("--look", default="AgX - Medium High Contrast")
ap.add_argument("--save-blend", default="", help="grava o .blend da cena (para inspeção)")
ap.add_argument("--mood", choices=("final", "night", "bluehour"), default="final",
                help="atmosfera: final = luz do projeto (T-0027: blue hour v1 + o melhor da v2, móveis premium); "
                     "night = r2 do gate (T-0021); bluehour = blue hour v2 (T-0023, rodada 1 de ajustes)")
ap.add_argument("--rocketbox", default="",
                help="pasta de um clone do Microsoft-Rocketbox: põe o piloto de 4 funcionários na sala de Automação "
                     "(só no modo final; sem ela ficam as figuras de arquitetura)")
ap.add_argument("--prefix", default="", help="prefixo dos arquivos de saída (ex.: 'bluehour-')")
args = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])

ASSETS = os.path.abspath(args.assets)
OUT = os.path.abspath(args.out)
CACHE = os.path.abspath(args.cache)
os.makedirs(OUT, exist_ok=True)
os.makedirs(CACHE, exist_ok=True)
DRAFT = args.draft
MOOD = args.mood
FINAL = MOOD == "final"                  # luz final + móveis premium (T-0027)
PILOT = FINAL and bool(args.rocketbox)   # piloto Rocketbox na sala de Automação
T0 = time.time()
RNG = np.random.default_rng(11)


def log(*a):
    print(f"[{time.time() - T0:7.1f}s]", *a, flush=True)


# ---------------------------------------------------------------- dimensões (metros, Z para cima, Y para o fundo)
X0, X1, Y0, Y1 = -14.0, 14.0, -12.5, 10.0
H_CEIL = 8.4
ML = 4.2                      # topo da laje do mezanino
SLAB_T = 0.55                 # laje grossa (como no alvo)
UNDER = ML - SLAB_T           # face inferior da laje = altura das salas do térreo
RISERS = 22
RISE = ML / RISERS
TREAD = 0.29
# escada: construída em coordenadas locais (topo em v = 0, sobe para +v) e girada em planta,
# subindo da esquerda/frente para a direita/fundo como no alvo; chega ao mezanino em ST_TOP
ST_TOP = (5.55, 3.6)
ST_ANG = math.radians(-25.0)
ST_X0, ST_X1 = -0.95, 0.95
ST_YTOP = 0.0
ST_YBOT = ST_YTOP - (RISERS - 1) * TREAD
DX0, DY0, DX1, DY1 = -3.6, 2.7, 4.3, 8.6   # Direção (sobre o mezanino, avançando sobre o átrio)
DIR_H = 3.0

# cores de luz (lineares)
# (equivalentes já 'balanceados' para ~3800 K, como numa foto: quente sem dominante laranja/sépia)
K2700 = (1.0, 0.52, 0.24)
K3000 = (1.0, 0.59, 0.31)
K3300 = (1.0, 0.65, 0.39)
COLD = (0.35, 0.55, 1.0)


def srgb2lin(c):
    c = np.asarray(c, dtype=np.float64) / 255.0
    return tuple(float(v) for v in np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4))


# ---------------------------------------------------------------- cena limpa
bpy.ops.wm.read_factory_settings(use_empty=True)
SCN = bpy.context.scene
SCN.render.engine = "CYCLES"
SCN.cycles.device = "CPU"
SCN.view_settings.view_transform = "AgX"
for want in (args.look, "AgX - Medium High Contrast", "Medium High Contrast"):
    try:
        SCN.view_settings.look = want     # (a lista de looks só é preenchida em tempo de execução)
        break
    except TypeError:
        continue
SCN.view_settings.exposure = args.exposure
print("look:", SCN.view_settings.look, flush=True)
SCN.render.use_persistent_data = True
SCN.cycles.use_light_tree = True
SCN.cycles.max_bounces = 8
SCN.cycles.diffuse_bounces = 3
SCN.cycles.glossy_bounces = 3
SCN.cycles.transparent_max_bounces = 24
SCN.cycles.transmission_bounces = 6
SCN.cycles.caustics_reflective = False
SCN.cycles.caustics_refractive = False
SCN.cycles.sample_clamp_indirect = 6.0
SCN.cycles.blur_glossy = 0.6
SCN.cycles.use_adaptive_sampling = True
SCN.cycles.adaptive_threshold = 0.015

COLL = {}
for cname in ["arch", "ceil", "front", "glass", "frame", "led", "furn", "people", "lib", "lights", "text", "ext", "misc"]:
    c = bpy.data.collections.new(cname)
    SCN.collection.children.link(c)
    COLL[cname] = c
COLL["lib"].hide_render = True


# ---------------------------------------------------------------- materiais
def load_img(path, noncolor=False):
    im = bpy.data.images.load(path, check_existing=True)
    if noncolor:
        im.colorspace_settings.name = "Non-Color"
    return im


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


def flat(name, color, rough=0.5, metal=0.0, coat=0.0, sheen=0.0):
    m = new_mat(name)
    p = principled(m)
    p.inputs["Base Color"].default_value = (*color, 1.0)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    if coat:
        p.inputs["Coat Weight"].default_value = coat
        p.inputs["Coat Roughness"].default_value = 0.08
    if sheen:
        p.inputs["Sheen Weight"].default_value = sheen
    return m


TX = os.path.join(ASSETS, "textures")


def tmap(tid, kind):
    d = os.path.join(TX, tid)
    for f in sorted(os.listdir(d)):
        if f"_{kind}_" in f:
            return os.path.join(d, f)
    return None


def textured(name, tid, size_m, tint=(1, 1, 1), rough=(0.3, 0.7), rough_const=None, bump=0.0, normal=0.0,
             use_uv=False, metal=0.0, coat=0.0, sat=1.0, rough_from=(0.0, 1.0)):
    """PBR completo da Poly Haven: cor (x tint, sem clarear), rugosidade (mapa remapeado), relevo.
    use_uv: usa o UV (world_uv) e normal map em espaço tangente; senão projeção em caixa por posição."""
    m = new_mat(name)
    nt = m.node_tree
    p = principled(m)
    p.inputs["Metallic"].default_value = metal
    if coat:
        p.inputs["Coat Weight"].default_value = coat
        p.inputs["Coat Roughness"].default_value = 0.07
    if use_uv:
        uvn = nt.nodes.new("ShaderNodeUVMap")
        uvn.uv_map = "UVMap"
        vec = uvn.outputs[0]
    else:
        geo = nt.nodes.new("ShaderNodeNewGeometry")
        sc = nt.nodes.new("ShaderNodeVectorMath")
        sc.operation = "SCALE"
        sc.inputs["Scale"].default_value = 1.0 / size_m
        nt.links.new(geo.outputs["Position"], sc.inputs[0])
        vec = sc.outputs[0]

    def img(path, nonc):
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = load_img(path, nonc)
        if not use_uv:
            t.projection = "BOX"
            t.projection_blend = 0.3
        t.interpolation = "Cubic" if use_uv else "Linear"
        nt.links.new(vec, t.inputs[0])
        return t

    dif = img(tmap(tid, "diff"), False)
    col = dif.outputs[0]
    if sat != 1.0:
        hs = nt.nodes.new("ShaderNodeHueSaturation")
        hs.inputs["Saturation"].default_value = sat
        nt.links.new(col, hs.inputs["Color"])
        col = hs.outputs[0]
    mul = nt.nodes.new("ShaderNodeVectorMath")
    mul.operation = "MULTIPLY"
    mul.inputs[1].default_value = tint
    nt.links.new(col, mul.inputs[0])
    nt.links.new(mul.outputs[0], p.inputs["Base Color"])
    rp = tmap(tid, "rough")
    if rough_const is not None or rp is None:
        p.inputs["Roughness"].default_value = rough_const if rough_const is not None else (rough[0] + rough[1]) / 2
    else:
        r = img(rp, True)
        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.inputs["From Min"].default_value = rough_from[0]
        mr.inputs["From Max"].default_value = rough_from[1]
        mr.inputs["To Min"].default_value = rough[0]
        mr.inputs["To Max"].default_value = rough[1]
        nt.links.new(r.outputs[0], mr.inputs["Value"])
        nt.links.new(mr.outputs[0], p.inputs["Roughness"])
    npth = tmap(tid, "nor_gl")
    if use_uv and normal > 0 and npth:
        n = img(npth, True)
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.uv_map = "UVMap"
        nm.inputs["Strength"].default_value = normal
        nt.links.new(n.outputs[0], nm.inputs["Color"])
        nt.links.new(nm.outputs[0], p.inputs["Normal"])
    elif bump > 0:
        b = nt.nodes.new("ShaderNodeBump")
        b.inputs["Strength"].default_value = bump
        b.inputs["Distance"].default_value = 0.01
        nt.links.new(dif.outputs[0], b.inputs["Height"])
        nt.links.new(b.outputs[0], p.inputs["Normal"])
    return m


def emit(name, color, strength):
    m = new_mat(name)
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (*color, 1.0)
    em.inputs["Strength"].default_value = strength
    nt.links.new(em.outputs[0], out.inputs[0])
    return m


def emit_tex(name, image, strength):
    m = new_mat(name)
    p = principled(m)
    nt = m.node_tree
    t = nt.nodes.new("ShaderNodeTexImage")
    t.image = image
    nt.links.new(t.outputs[0], p.inputs["Emission Color"])
    p.inputs["Emission Strength"].default_value = strength
    p.inputs["Base Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    p.inputs["Roughness"].default_value = 0.12
    return m


def glass(name, tint=(0.97, 0.985, 0.98), refl=0.05, rough=0.0):
    """Vidro arquitetônico fino: transparência + reflexo de Fresnel (sem refração dupla)."""
    m = new_mat(name)
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    tr.inputs[0].default_value = (*tint, 1.0)
    gl = nt.nodes.new("ShaderNodeBsdfGlossy")
    gl.inputs["Roughness"].default_value = rough
    fr = nt.nodes.new("ShaderNodeFresnel")
    fr.inputs["IOR"].default_value = 1.5
    mth = nt.nodes.new("ShaderNodeMath")
    mth.operation = "MULTIPLY_ADD"
    mth.inputs[1].default_value = 0.8
    mth.inputs[2].default_value = refl - 0.04
    mth.use_clamp = True
    nt.links.new(fr.outputs[0], mth.inputs[0])
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(mth.outputs[0], mix.inputs[0])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(gl.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs[0])
    return m


def leaf_mat(name, color, trans=0.25):
    m = new_mat(name)
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    p = nt.nodes.new("ShaderNodeBsdfPrincipled")
    p.inputs["Base Color"].default_value = (*color, 1.0)
    p.inputs["Roughness"].default_value = 0.5
    tl = nt.nodes.new("ShaderNodeBsdfTranslucent")
    tl.inputs[0].default_value = (color[0] * 1.6, color[1] * 1.6, color[2] * 0.9, 1.0)
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.inputs[0].default_value = trans
    nt.links.new(p.outputs[0], mix.inputs[1])
    nt.links.new(tl.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs[0])
    m.use_backface_culling = False
    return m


def noise_mat(name, c1, c2, rough=0.9, scale=2.0, bump=0.2):
    m = new_mat(name)
    nt = m.node_tree
    p = principled(m)
    p.inputs["Roughness"].default_value = rough
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = scale
    nz.inputs["Detail"].default_value = 8.0
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (*c1, 1)
    ramp.color_ramp.elements[1].color = (*c2, 1)
    nt.links.new(nz.outputs[0], ramp.inputs[0])
    nt.links.new(ramp.outputs[0], p.inputs["Base Color"])
    if bump:
        b = nt.nodes.new("ShaderNodeBump")
        b.inputs["Strength"].default_value = bump
        nt.links.new(nz.outputs[0], b.inputs["Height"])
        nt.links.new(b.outputs[0], p.inputs["Normal"])
    return m


log("materiais")
M = {}
# piso: porcelanato/pedra grafite quente, acetinado; rugosidade vem do mapa (0,14–0,42) -> reflexo difuso
def floor_mat(name):
    """Porcelanato/pedra polida grafite quente em placas de 1,2 x 0,6 m com juntas finas.
    Variação de tom sutil vem da textura granite_tile (Poly Haven, só a luminância, em escala grande);
    rugosidade 0,12–0,20 com variação suave (ruído) e 0,55 nas juntas -> reflexo contínuo, nunca espelho."""
    m = new_mat(name)
    nt = m.node_tree
    p = principled(m)
    uvn = nt.nodes.new("ShaderNodeUVMap")
    uvn.uv_map = "UVMap"
    br = nt.nodes.new("ShaderNodeTexBrick")
    br.offset = 0.5
    br.offset_frequency = 2
    br.inputs["Scale"].default_value = 1.0
    br.inputs["Mortar Size"].default_value = 0.0035
    br.inputs["Mortar Smooth"].default_value = 0.3
    br.inputs["Bias"].default_value = 0.0
    br.inputs["Brick Width"].default_value = 1.2
    br.inputs["Row Height"].default_value = 0.6
    br.inputs["Color1"].default_value = (*srgb2lin((70, 66, 61)), 1)
    br.inputs["Color2"].default_value = (*srgb2lin((64, 61, 57)), 1)
    p.inputs["Specular IOR Level"].default_value = 0.6
    br.inputs["Mortar"].default_value = (*srgb2lin((46, 44, 41)), 1)
    nt.links.new(uvn.outputs[0], br.inputs["Vector"])
    gimg = load_img(tmap("granite_tile", "diff"))
    px = np.empty(gimg.size[0] * gimg.size[1] * 4, np.float32)
    gimg.pixels.foreach_get(px)
    px = px.reshape(-1, 4)
    gmean = float((px[:, 0] * 0.2126 + px[:, 1] * 0.7152 + px[:, 2] * 0.0722).mean())
    sc = nt.nodes.new("ShaderNodeVectorMath")
    sc.operation = "SCALE"
    sc.inputs["Scale"].default_value = 1.0 / 3.0
    nt.links.new(uvn.outputs[0], sc.inputs[0])
    gt = nt.nodes.new("ShaderNodeTexImage")
    gt.image = gimg
    nt.links.new(sc.outputs[0], gt.inputs[0])
    bw = nt.nodes.new("ShaderNodeRGBToBW")
    nt.links.new(gt.outputs[0], bw.inputs[0])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.clamp = False
    mr.inputs["From Min"].default_value = 0.0
    mr.inputs["From Max"].default_value = 2 * gmean
    mr.inputs["To Min"].default_value = 0.75
    mr.inputs["To Max"].default_value = 1.25
    nt.links.new(bw.outputs[0], mr.inputs["Value"])
    mul = nt.nodes.new("ShaderNodeVectorMath")
    mul.operation = "SCALE"
    nt.links.new(br.outputs["Color"], mul.inputs[0])
    nt.links.new(mr.outputs[0], mul.inputs["Scale"])
    nt.links.new(mul.outputs[0], p.inputs["Base Color"])
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 0.7
    nz.inputs["Detail"].default_value = 3.0
    nt.links.new(uvn.outputs[0], nz.inputs["Vector"])
    rr = nt.nodes.new("ShaderNodeMapRange")
    rr.inputs["From Min"].default_value = 0.3
    rr.inputs["From Max"].default_value = 0.7
    rr.inputs["To Min"].default_value = 0.07
    rr.inputs["To Max"].default_value = 0.12
    nt.links.new(nz.outputs["Fac"], rr.inputs["Value"])
    jm = nt.nodes.new("ShaderNodeMath")
    jm.operation = "MULTIPLY"
    jm.inputs[1].default_value = 0.55
    nt.links.new(br.outputs["Fac"], jm.inputs[0])
    mx = nt.nodes.new("ShaderNodeMath")
    mx.operation = "MAXIMUM"
    nt.links.new(rr.outputs[0], mx.inputs[0])
    nt.links.new(jm.outputs[0], mx.inputs[1])
    nt.links.new(mx.outputs[0], p.inputs["Roughness"])
    bp = nt.nodes.new("ShaderNodeBump")
    bp.invert = True
    bp.inputs["Strength"].default_value = 0.3
    bp.inputs["Distance"].default_value = 0.002
    nt.links.new(br.outputs["Fac"], bp.inputs["Height"])
    nt.links.new(bp.outputs[0], p.inputs["Normal"])
    return m


M["floor"] = floor_mat("M_floor")
M["concrete_dark"] = textured("M_concrete_dark", "concrete_wall_008", 4.0, tint=(0.30, 0.29, 0.28), rough=(0.6, 0.9), bump=0.25, sat=0.5)
M["concrete"] = textured("M_concrete", "brushed_concrete", 2.5, tint=(0.62, 0.60, 0.57), rough=(0.55, 0.85), bump=0.15, sat=0.6)
M["fascia"] = textured("M_fascia", "brushed_concrete", 2.5, tint=(0.85, 0.82, 0.78), rough=(0.5, 0.8), bump=0.1, sat=0.4)
M["oak"] = textured("M_oak", "oak_veneer_01", 1.2, tint=(0.95, 0.85, 0.75), rough=(0.35, 0.6), bump=0.05)
M["walnut"] = textured("M_walnut", "natural_walnut_veneer", 1.2, tint=(0.85, 0.80, 0.75), rough=(0.3, 0.55), bump=0.05)
M["beam"] = textured("M_beam", "natural_walnut_veneer", 1.6, tint=(0.45, 0.40, 0.36), rough=(0.4, 0.65), bump=0.05)
M["darkwood"] = textured("M_darkwood", "black_oak_veneer", 1.2, tint=(0.7, 0.7, 0.7), rough=(0.3, 0.55), bump=0.05)
M["boucle"] = textured("M_boucle", "rough_linen", 0.45, tint=(0.82, 0.70, 0.55), rough_const=0.95, bump=0.45, sat=0.0)
M["sofa_base"] = textured("M_sofa_base", "black_oak_veneer", 1.0, tint=(0.6, 0.6, 0.6), rough=(0.4, 0.6))
M["fabric_dark"] = textured("M_fabric_dark", "rough_linen", 0.35, tint=(0.22, 0.19, 0.16), rough_const=0.95, bump=0.3, sat=0.0)
M["fabric_mid"] = textured("M_fabric_mid", "rough_linen", 0.4, tint=(0.40, 0.34, 0.27), rough_const=0.95, bump=0.3, sat=0.0)
M["leather"] = textured("M_leather", "fabric_leather_02", 0.8, tint=(0.75, 0.60, 0.50), rough=(0.32, 0.55), bump=0.08)
M["rug"] = textured("M_rug", "rough_linen", 0.6, tint=(0.27, 0.24, 0.21), rough_const=1.0, bump=0.8, sat=0.0)
M["rug_border"] = textured("M_rug_border", "rough_linen", 0.6, tint=(0.17, 0.15, 0.14), rough_const=1.0, bump=0.6, sat=0.0)
M["ceiling"] = flat("M_ceiling", srgb2lin((34, 32, 30)), 0.9)
M["steel"] = flat("M_blacksteel", srgb2lin((16, 16, 17)), 0.35, 0.7)
M["matteblack"] = flat("M_matteblack", srgb2lin((14, 14, 15)), 0.6)
M["plaster_dark"] = flat("M_plaster_dark", srgb2lin((48, 45, 42)), 0.85)
M["underslab"] = flat("M_underslab", srgb2lin((150, 144, 136)), 0.85)
M["desk"] = textured("M_desktop", "oak_veneer_01", 1.2, tint=(0.85, 0.78, 0.70), rough=(0.35, 0.55), bump=0.03)
M["soil"] = noise_mat("M_soil", srgb2lin((24, 19, 15)), srgb2lin((40, 32, 25)), 1.0, 30.0, 0.5)
M["pot"] = textured("M_pot", "brushed_concrete", 0.8, tint=(0.42, 0.40, 0.38), rough=(0.6, 0.85), bump=0.2)
M["pot_light"] = textured("M_pot_light", "brushed_concrete", 0.8, tint=(0.80, 0.77, 0.72), rough=(0.6, 0.85), bump=0.2)
M["mesh"] = flat("M_chairmesh", srgb2lin((20, 20, 22)), 0.75)
M["plastic"] = flat("M_plastic", srgb2lin((24, 24, 26)), 0.45)
M["alu"] = flat("M_alu", srgb2lin((160, 160, 162)), 0.3, 1.0)
M["bezel"] = flat("M_bezel", srgb2lin((10, 10, 11)), 0.3)
M["keys"] = flat("M_keys", srgb2lin((200, 200, 203)), 0.5)
M["totem"] = flat("M_totem", srgb2lin((20, 20, 21)), 0.3, coat=0.4)
M["figure"] = flat("M_figure", srgb2lin((150, 145, 138)), 0.7)
M["figure2"] = flat("M_figure2", srgb2lin((96, 92, 88)), 0.7)
M["glass"] = glass("M_glass")
M["glass_rail"] = glass("M_glass_rail", (0.95, 0.975, 0.97), 0.06)
M["facade_glass"] = glass("M_facade_glass", (0.90, 0.93, 0.93), 0.07)
M["bark"] = flat("M_bark", srgb2lin((58, 48, 40)), 0.85)
M["leaf"] = leaf_mat("M_leaf", srgb2lin((70, 92, 36)), 0.4)
M["leaf2"] = leaf_mat("M_leaf2", srgb2lin((104, 122, 50)), 0.4)
M["leaf_ext"] = leaf_mat("M_leaf_ext", srgb2lin((52, 78, 36)), 0.35)
M["grass"] = noise_mat("M_grass", srgb2lin((22, 34, 16)), srgb2lin((44, 60, 26)), 0.95, 40.0, 0.3)
M["paving"] = textured("M_paving", "brushed_concrete", 1.5, tint=(0.30, 0.29, 0.28), rough=(0.6, 0.9), bump=0.2)
M["hedge"] = noise_mat("M_hedge", srgb2lin((16, 30, 12)), srgb2lin((36, 56, 22)), 0.8, 18.0, 1.0)
M["book_a"] = flat("M_book_a", srgb2lin((120, 92, 64)), 0.6)
M["book_b"] = flat("M_book_b", srgb2lin((60, 58, 54)), 0.6)
M["book_c"] = flat("M_book_c", srgb2lin((170, 160, 140)), 0.6)
# fontes de luz aparentes (emissão real: aparecem nos reflexos do piso)
M["led_warm"] = emit("E_led_warm", K3000, 18.0)
M["led_soft"] = emit("E_led_soft", K3300, 9.0)
M["led_hot"] = emit("E_led_hot", K2700, 40.0)
M["linear"] = emit("E_linear", K3000, 4.0)
M["globe"] = emit("E_globe", (1.0, 0.76, 0.52), 14.0)
M["logo"] = emit("E_logo", (1.0, 0.92, 0.82), 5.0)
M["signtxt"] = emit("E_signtxt", (1.0, 0.95, 0.88), 2.2)
M["bollard"] = emit("E_bollard", K2700, 25.0)


def screen_texture(name, kind, w=512, h=288, seed=0):
    out_path = os.path.join(CACHE, "tex", name + ".png")
    if os.path.exists(out_path):
        return load_img(out_path)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    rng = np.random.default_rng(seed)
    img = np.zeros((h, w, 3), np.float32)
    if kind == "code":
        img[:, :] = (0.035, 0.045, 0.09)
        img[:, :70] = (0.06, 0.07, 0.13)
        y = 14
        while y < h - 10:
            x = 84 + rng.integers(0, 4) * 18
            for _ in range(rng.integers(1, 5)):
                ln = rng.integers(16, 90)
                col = [(0.45, 0.65, 1.0), (0.75, 0.55, 1.0), (0.5, 0.9, 0.7), (1.0, 0.75, 0.4), (0.75, 0.78, 0.85)][rng.integers(0, 5)]
                img[y:y + 5, x:min(w - 10, x + ln)] = col
                x += ln + 10
            y += 13
    else:
        img[:, :] = (0.03, 0.05, 0.11)
        for i, (x0, y0, x1, y1) in enumerate([(12, 12, 250, 140), (262, 12, 500, 140), (12, 152, 170, 276), (182, 152, 340, 276), (352, 152, 500, 276)]):
            img[y0:y1, x0:x1] = (0.06, 0.09, 0.18)
            if i == 0:
                xs = np.arange(x0 + 6, x1 - 6)
                ys = (y1 - 20 - (np.sin(xs / 17.0 + seed) * 0.5 + 0.5) * (y1 - y0 - 40)).astype(int)
                for xx, yy in zip(xs, ys):
                    img[yy:yy + 3, xx] = (0.3, 0.6, 1.0)
            elif i == 1:
                for b in range(10):
                    bh = int(rng.uniform(0.2, 0.95) * (y1 - y0 - 24))
                    bx = x0 + 10 + b * 22
                    img[y1 - 10 - bh:y1 - 10, bx:bx + 14] = (0.5, 0.42, 1.0) if b % 2 else (0.28, 0.65, 1.0)
            else:
                cy, cx, r = (y0 + y1) // 2, (x0 + x1) // 2, 44
                yy, xx = np.mgrid[y0:y1, x0:x1]
                d = np.hypot(yy - cy, xx - cx)
                ang = (np.arctan2(yy - cy, xx - cx) + np.pi) / (2 * np.pi)
                ring = (d < r) & (d > r - 12)
                sub = img[y0:y1, x0:x1]
                sub[ring & (ang < 0.68)] = (0.3, 0.75, 1.0)
                sub[ring & (ang >= 0.68)] = (0.22, 0.22, 0.4)
    new = bpy.data.images.new(name, w, h)
    rgba = np.ones((h, w, 4), np.float32)
    rgba[..., :3] = img[::-1]
    new.pixels.foreach_set(rgba.ravel())
    new.filepath_raw = out_path
    new.file_format = "PNG"
    new.save()
    bpy.data.images.remove(new)
    return load_img(out_path)


def ui_texture(name, kind, seed, w=640, h=360):
    """Interfaces claras e variadas (painel, kanban, gráfico, chat) para os monitores."""
    out_path = os.path.join(CACHE, "tex", name + ".png")
    if os.path.exists(out_path):
        return load_img(out_path)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    rng = np.random.default_rng(seed)
    dark = kind in ("kanban_dark", "chart")
    bg = np.array((0.06, 0.07, 0.10) if dark else (0.90, 0.91, 0.93))
    card = np.array((0.11, 0.13, 0.18) if dark else (1.0, 1.0, 1.0))
    acc = [np.array(c) for c in ((0.25, 0.55, 1.0), (0.98, 0.62, 0.25), (0.3, 0.8, 0.55), (0.62, 0.45, 0.95))]
    img = np.zeros((h, w, 3), np.float32)
    img[:] = bg
    img[:, :54] = (0.12, 0.14, 0.2) if not dark else (0.03, 0.04, 0.06)          # barra lateral
    img[:26, 54:] = card * 0.97
    for k in range(6):
        img[40 + k * 34:52 + k * 34, 14:40] = (0.6, 0.65, 0.75)
    if kind.startswith("kanban"):
        for c in range(4):
            x0 = 70 + c * 142
            img[40:52, x0:x0 + 70] = acc[c] * 0.9
            y = 62
            for _ in range(rng.integers(2, 5)):
                hh = int(rng.integers(40, 70))
                img[y:y + hh, x0:x0 + 130] = card
                img[y + 8:y + 14, x0 + 8:x0 + int(rng.integers(50, 110))] = (0.35, 0.37, 0.42) if not dark else (0.7, 0.72, 0.78)
                img[y + hh - 14:y + hh - 8, x0 + 8:x0 + 30] = acc[int(rng.integers(0, 4))]
                y += hh + 8
    elif kind == "chart":
        img[40:200, 70:620] = card
        xs = np.arange(80, 610)
        for j, a in enumerate(acc[:3]):
            ys = (180 - (np.sin(xs / (23.0 + 9 * j) + seed + j) * 0.5 + 0.5) * 110 - j * 8).astype(int)
            for xx, yy in zip(xs, ys):
                img[yy:yy + 3, xx] = a
        for b in range(12):
            bh = int(rng.uniform(20, 120))
            img[340 - bh:340, 80 + b * 45:110 + b * 45] = acc[b % 4]
    else:  # painel com cartões e conversa
        for c in range(3):
            x0 = 70 + c * 188
            img[40:120, x0:x0 + 176] = card
            img[56:76, x0 + 12:x0 + 90] = acc[c]
            img[90:98, x0 + 12:x0 + 150] = (0.5, 0.52, 0.58)
        img[134:350, 70:420] = card
        y = 146
        while y < 330:
            ww = int(rng.integers(120, 300))
            right = rng.random() < 0.5
            x0 = 400 - ww if right else 84
            img[y:y + 26, x0:x0 + ww] = acc[0] if right else (0.86, 0.87, 0.9)
            y += 36
        img[134:350, 432:620] = card
        for k in range(8):
            img[150 + k * 24:160 + k * 24, 446:446 + int(rng.integers(60, 160))] = acc[k % 4] * 0.85
    new = bpy.data.images.new(name, w, h)
    rgba = np.ones((h, w, 4), np.float32)
    rgba[..., :3] = np.clip(img[::-1], 0, 1) ** 2.2
    new.pixels.foreach_set(rgba.ravel())
    new.filepath_raw = out_path
    new.file_format = "PNG"
    new.save()
    bpy.data.images.remove(new)
    return load_img(out_path)


M_SCR = [emit_tex(f"M_scr_code_{i}", screen_texture(f"scr_code_{i}", "code", seed=i), 5.0) for i in range(2)]
M_SCR += [emit_tex(f"M_scr_dash_{i}", screen_texture(f"scr_dash_{i}", "dash", seed=i), 5.0) for i in range(1)]
M_SCR += [emit_tex(f"M_ui_{k}_{i}", ui_texture(f"ui_{k}_{i}", k, i * 7 + 3), 2.6 if k in ("kanban", "panel") else 4.5)
          for i in range(2) for k in ("kanban", "chart", "panel", "kanban_dark")]
M_WALLSCR = emit_tex("M_scr_wall", screen_texture("scr_wall", "dash", 1024, 576, seed=7), 2.4)


# ---------------------------------------------------------------- geometria (bmesh)
def mk(name, bm, mats, coll="arch", smooth=False):
    me = bpy.data.meshes.new(name)
    bm.normal_update()
    bm.to_mesh(me)
    bm.free()
    for m in mats:
        me.materials.append(m)
    if smooth:
        for p in me.polygons:
            p.use_smooth = True
    ob = bpy.data.objects.new(name, me)
    COLL[coll].objects.link(ob)
    return ob


def add_box(bm, x0, y0, z0, x1, y1, z1, mi=0):
    vs = [bm.verts.new(v) for v in [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
                                     (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]]
    for f in [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]:
        bm.faces.new([vs[i] for i in f]).material_index = mi


def add_prism(bm, pts, z0, z1, mi_top=0, mi_side=0, mi_bot=0, top=True, bottom=True):
    n = len(pts)
    b = [bm.verts.new((x, y, z0)) for x, y in pts]
    t = [bm.verts.new((x, y, z1)) for x, y in pts]
    if bottom:
        bm.faces.new(list(reversed(b))).material_index = mi_bot
    if top:
        bm.faces.new(t).material_index = mi_top
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new([b[i], b[j], t[j], t[i]]).material_index = mi_side


def add_cyl(bm, cx, cy, z0, z1, r, seg=24, mi=0, r_top=None):
    r_top = r if r_top is None else r_top
    b = [bm.verts.new((cx + r * math.cos(2 * math.pi * i / seg), cy + r * math.sin(2 * math.pi * i / seg), z0)) for i in range(seg)]
    t = [bm.verts.new((cx + r_top * math.cos(2 * math.pi * i / seg), cy + r_top * math.sin(2 * math.pi * i / seg), z1)) for i in range(seg)]
    bm.faces.new(list(reversed(b))).material_index = mi
    bm.faces.new(t).material_index = mi
    for i in range(seg):
        j = (i + 1) % seg
        bm.faces.new([b[i], b[j], t[j], t[i]]).material_index = mi


def add_ring(bm, cx, cy, z0, z1, r_in, r_out, seg=64, mi_top=0, mi_side=0, a0=0.0, a1=2 * math.pi, mi_bot=None):
    full = abs(a1 - a0 - 2 * math.pi) < 1e-6
    n = seg if full else seg + 1
    ang = [a0 + (a1 - a0) * i / seg for i in range(n)]
    ib = [bm.verts.new((cx + r_in * math.cos(a), cy + r_in * math.sin(a), z0)) for a in ang]
    ob = [bm.verts.new((cx + r_out * math.cos(a), cy + r_out * math.sin(a), z0)) for a in ang]
    it = [bm.verts.new((cx + r_in * math.cos(a), cy + r_in * math.sin(a), z1)) for a in ang]
    ot = [bm.verts.new((cx + r_out * math.cos(a), cy + r_out * math.sin(a), z1)) for a in ang]
    mb = mi_side if mi_bot is None else mi_bot
    for i in range(seg):
        j = (i + 1) % n
        bm.faces.new([it[i], ot[i], ot[j], it[j]]).material_index = mi_top
        bm.faces.new([ib[j], ob[j], ob[i], ib[i]]).material_index = mb
        bm.faces.new([ob[i], ob[j], ot[j], ot[i]]).material_index = mi_side
        bm.faces.new([ib[j], ib[i], it[i], it[j]]).material_index = mi_side
    if not full:
        for k in (0, n - 1):
            q = [ib[k], ob[k], ot[k], it[k]]
            bm.faces.new(list(reversed(q)) if k else q).material_index = mi_side


def box_obj(name, x0, y0, z0, x1, y1, z1, mat, coll="furn"):
    bm = bmesh.new()
    add_box(bm, x0, y0, z0, x1, y1, z1)
    return mk(name, bm, [mat], coll)


def world_uv(ob, tile):
    me = ob.data
    if not me.uv_layers:
        me.uv_layers.new(name="UVMap")
    uv = me.uv_layers["UVMap"].data
    mw = ob.matrix_world
    for poly in me.polygons:
        n = mw.to_3x3() @ poly.normal
        ax = max(range(3), key=lambda k: abs(n[k]))
        for li in poly.loop_indices:
            co = mw @ me.vertices[me.loops[li].vertex_index].co
            u, v = (co.x, co.y) if ax == 2 else ((co.y, co.z) if ax == 0 else (co.x, co.z))
            uv[li].uv = (u / tile, v / tile)


def apply_mods(ob):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = ob.evaluated_get(dg)
    me = bpy.data.meshes.new_from_object(ev)
    old = ob.data
    ob.modifiers.clear()
    ob.data = me
    bpy.data.meshes.remove(old)
    return ob


def bevel(ob, width=0.01, segs=2, smooth=True):
    mod = ob.modifiers.new("bevel", "BEVEL")
    mod.width = width
    mod.segments = segs
    mod.limit_method = "ANGLE"
    mod.harden_normals = False
    apply_mods(ob)
    if smooth:
        for p in ob.data.polygons:
            p.use_smooth = True
        try:
            ob.data.set_sharp_from_angle(angle=math.radians(40))
        except Exception:
            pass
    return ob


def arc(cx, cy, r, a0, a1, seg):
    return [(cx + r * math.cos(a0 + (a1 - a0) * i / seg), cy + r * math.sin(a0 + (a1 - a0) * i / seg)) for i in range(seg + 1)]


def rrect(x0, y0, x1, y1, r, seg=8, maxlen=1.3):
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


def offset_path(pts, d):
    """Desloca uma polilinha para a esquerda (d>0)."""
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


def strip_along(bm_, pts, w, z0, z1, skip=None, mi=0):
    for i in range(len(pts) - 1):
        (xa, ya), (xb, yb) = pts[i], pts[i + 1]
        if skip and skip((xa + xb) / 2, (ya + yb) / 2):
            continue
        L = math.hypot(xb - xa, yb - ya)
        if L < 1e-5:
            continue
        nx, ny = -(yb - ya) / L * w / 2, (xb - xa) / L * w / 2
        add_prism(bm_, [(xa - nx, ya - ny), (xb - nx, yb - ny), (xb + nx, yb + ny), (xa + nx, ya + ny)], z0, z1, mi, mi, mi)


def densify(pts, maxlen=1.0):
    out = [pts[0]]
    for i in range(1, len(pts)):
        (xa, ya), (xb, yb) = pts[i - 1], pts[i]
        n = max(1, math.ceil(math.hypot(xb - xa, yb - ya) / maxlen))
        for k in range(1, n + 1):
            out.append((xa + (xb - xa) * k / n, ya + (yb - ya) * k / n))
    return out


def slats(bm_, x0, y0, x1, y1, z0, z1, pitch=0.075, w=0.036, d=0.045, mi=0, back_mi=None):
    """Ripado vertical ao longo de uma reta (com painel de fundo escuro opcional)."""
    L = math.hypot(x1 - x0, y1 - y0)
    ux, uy = (x1 - x0) / L, (y1 - y0) / L
    nx, ny = -uy, ux                      # normal para a esquerda do segmento (face visível)
    n = int(L / pitch)
    for i in range(n):
        s = (i + 0.5) * pitch + (L - n * pitch) / 2
        cx, cy = x0 + ux * s, y0 + uy * s
        q = [(cx - ux * w / 2, cy - uy * w / 2), (cx + ux * w / 2, cy + uy * w / 2),
             (cx + ux * w / 2 + nx * d, cy + uy * w / 2 + ny * d), (cx - ux * w / 2 + nx * d, cy - uy * w / 2 + ny * d)]
        add_prism(bm_, q, z0, z1, mi, mi, mi)
    if back_mi is not None:
        q = [(x0 - nx * 0.02, y0 - ny * 0.02), (x1 - nx * 0.02, y1 - ny * 0.02), (x1, y1), (x0, y0)]
        add_prism(bm_, q, z0, z1, back_mi, back_mi, back_mi)


# ---------------------------------------------------------------- luzes
def area_light(name, loc, size, size_y, power, color=K3000, rot=(0, 0, 0), spread=None, shape="RECTANGLE", visible=False):
    ld = bpy.data.lights.new(name, "AREA")
    ld.shape = shape
    ld.size, ld.size_y = size, size_y
    ld.energy = power
    ld.color = color
    if spread is not None:
        ld.spread = spread
    ob = bpy.data.objects.new(name, ld)
    ob.location = loc
    ob.rotation_euler = rot
    COLL["lights"].objects.link(ob)
    ob.visible_camera = visible
    ob.visible_glossy = visible
    return ob


def point_light(name, loc, power, radius=0.05, color=K3000):
    ld = bpy.data.lights.new(name, "POINT")
    ld.energy = power
    ld.color = color
    ld.shadow_soft_size = radius
    ob = bpy.data.objects.new(name, ld)
    ob.location = loc
    COLL["lights"].objects.link(ob)
    return ob


def spot(name, loc, target, power, angle_deg=40.0, blend=0.6, color=K3000, radius=0.06):
    ld = bpy.data.lights.new(name, "SPOT")
    ld.energy = power
    ld.color = color
    ld.spot_size = math.radians(angle_deg)
    ld.spot_blend = blend
    ld.shadow_soft_size = radius
    ob = bpy.data.objects.new(name, ld)
    ob.location = loc
    ob.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    COLL["lights"].objects.link(ob)
    return ob


def line_light(name, a, b, z, w_per_m, color=K3000, width=0.05, down=True, spread=None):
    L = math.hypot(b[0] - a[0], b[1] - a[1])
    ang = math.atan2(b[1] - a[1], b[0] - a[0])
    rot = (0, 0, ang) if down else (math.pi, 0, ang)
    return area_light(name, ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, z), L, width, w_per_m * L, color, rot, spread)


# ================================================================ ARQUITETURA
log("arquitetura")
# piso único (térreo)
bm = bmesh.new()
bm.faces.new([bm.verts.new(v) for v in [(X0, Y0, 0), (X1, Y0, 0), (X1, Y1, 0), (X0, Y1, 0)]])
floor = mk("floor", bm, [M["floor"]])
world_uv(floor, 1.0)

# borda interna do mezanino em U (sentido: ala esquerda -> fundo -> ala direita; a laje fica à esquerda)
EDGE = [(X0, -6.5)] + arc(-6.3, -5.0, 1.5, -math.pi / 2, 0, 10)[0:] + arc(-2.8, 0.4, 2.0, math.pi, math.pi / 2, 12)[0:] + \
       arc(3.0, 3.6, 1.2, -math.pi / 2, 0, 8) + [(6.4, 3.6)] + [(6.4, -4.0)] + arc(7.9, -4.0, 1.5, math.pi, 1.5 * math.pi, 10) + [(X1, -5.5)]
EDGE = [p for i, p in enumerate(EDGE) if i == 0 or math.hypot(p[0] - EDGE[i - 1][0], p[1] - EDGE[i - 1][1]) > 1e-4]
SLAB_POLY = EDGE + [(X1, Y1), (X0, Y1)]
bm = bmesh.new()
n = len(SLAB_POLY)
tv = [bm.verts.new((x, y, ML)) for x, y in SLAB_POLY]
bv = [bm.verts.new((x, y, UNDER)) for x, y in SLAB_POLY]
for tri in tessellate_polygon([[Vector((x, y, 0.0)) for x, y in SLAB_POLY]]):   # polígono côncavo: triangulação robusta
    a_, b_, c_ = tri
    ft = bm.faces.new([tv[a_], tv[b_], tv[c_]])
    fb = bm.faces.new([bv[c_], bv[b_], bv[a_]])
    ft.normal_update()
    if ft.normal.z < 0:
        ft.normal_flip()
        fb.normal_flip()
    ft.material_index, fb.material_index = 0, 2
for i in range(n):
    j = (i + 1) % n
    bm.faces.new([bv[i], bv[j], tv[j], tv[i]]).material_index = 1
slab = mk("slab", bm, [M["floor"], M["fascia"], M["underslab"]])
world_uv(slab, 1.0)

edge_d = densify(EDGE, 0.8)


def stair_local(mx, my):
    dx, dy = mx - ST_TOP[0], my - ST_TOP[1]
    c, s_ = math.cos(-ST_ANG), math.sin(-ST_ANG)
    return dx * c - dy * s_, dx * s_ + dy * c


def stair_gap(mx, my):
    u, v = stair_local(mx, my)
    return abs(u) < ST_X1 + 0.25 and -0.8 < v < 1.6


# guarda-corpo de vidro com corrimão preto
rail = offset_path(edge_d, 0.14)
bm_g, bm_h = bmesh.new(), bmesh.new()
strip_along(bm_g, rail, 0.014, ML + 0.06, ML + 1.06, stair_gap)
strip_along(bm_h, rail, 0.05, ML + 1.06, ML + 1.11, stair_gap)
strip_along(bm_h, rail, 0.05, ML, ML + 0.06, stair_gap)
mk("mezz_rail_glass", bm_g, [M["glass_rail"]], "glass")
mk("mezz_rail_frame", bm_h, [M["steel"]], "frame")
# sanca: frisos de LED na face inferior da laje, junto à borda (luz que lava a face e o piso abaixo)
led_path = offset_path(edge_d, 0.22)
bm = bmesh.new()
strip_along(bm, led_path, 0.035, UNDER - 0.012, UNDER - 0.002, stair_gap)
mk("LED_slab_under", bm, [M["led_warm"]], "led")
bm = bmesh.new()
strip_along(bm, offset_path(edge_d, -0.012), 0.012, ML - 0.11, ML - 0.095, stair_gap)
mk("LED_slab_face", bm, [M["led_soft"]], "led")
for i in range(0, len(led_path) - 1, 2):
    a, b = led_path[i], led_path[min(i + 2, len(led_path) - 1)]
    if stair_gap((a[0] + b[0]) / 2, (a[1] + b[1]) / 2):
        continue
    line_light(f"L_cove_{i}", a, b, UNDER - 0.03, 22.0, K3000, 0.06, spread=math.radians(110))

# downlights embutidos na laje (luz quente em poças sob o mezanino, fora das salas)
bm = bmesh.new()
_DL = [(x, y) for x in np.arange(-12.5, 14.0, 2.6) for y in (5.4, 8.2)] + [(8.5, 3.0), (11.0, 3.0), (13.0, 3.0), (-6.0, 2.6), (-9.0, 2.6), (-12.0, 2.6)]
for (x, y) in _DL:
    add_cyl(bm, x, y, UNDER - 0.004, UNDER - 0.001, 0.06, 16)
    spot(f"S_dl_{x:.1f}_{y:.1f}", (x, y, UNDER - 0.02), (x, y, 0.0), 120.0, 60, 0.7, K3000, 0.04)
mk("LED_downlights", bm, [M["led_warm"]], "led")
# paredes do perímetro
bm = bmesh.new()
add_box(bm, X0 - 0.35, Y0, 0, X0, Y1 + 0.35, H_CEIL, 0)                   # lateral esquerda cega
add_box(bm, X0 - 0.35, Y1, 0, 1.0, Y1 + 0.35, H_CEIL, 0)                  # fundo esquerdo (logotipo no andar de cima)
add_box(bm, X1, Y0, 0, X1 + 0.35, -9.0, H_CEIL, 0)                        # lateral direita: trecho cego da frente
walls = mk("walls", bm, [M["concrete_dark"]])

# fachadas de vidro: fundo (x > 1) e lateral direita (y > -12), montantes robustos e travessas
FAC = [((1.0, Y1), (X1, Y1)), ((X1, -9.0), (X1, Y1))]
bm_gl, bm_fr = bmesh.new(), bmesh.new()
for (ax, ay), (bx, by) in FAC:
    horiz = abs(ay - by) < 1e-6
    if horiz:
        add_box(bm_gl, ax, ay + 0.05, 0, bx, ay + 0.07, H_CEIL)
        for x in np.arange(ax, bx + 0.01, 1.6):
            add_box(bm_fr, x - 0.05, ay - 0.06, 0, x + 0.05, ay + 0.16, H_CEIL)
        for z in (0.0, UNDER, ML + 0.02, 6.4, H_CEIL - 0.12):
            add_box(bm_fr, ax, ay - 0.02, z, bx, ay + 0.12, z + 0.12)
    else:
        add_box(bm_gl, ax + 0.05, ay, 0, ax + 0.07, by, H_CEIL)
        for y in np.arange(ay, by + 0.01, 1.6):
            add_box(bm_fr, ax - 0.06, y - 0.05, 0, ax + 0.16, y + 0.05, H_CEIL)
        for z in (0.0, UNDER, ML + 0.02, 6.4, H_CEIL - 0.12):
            add_box(bm_fr, ax - 0.02, ay, z, ax + 0.12, by, z + 0.12)
mk("facade_glass", bm_gl, [M["facade_glass"]], "glass")
mk("facade_frame", bm_fr, [M["matteblack"]], "frame")

# pilares de concreto (do piso ao forro)
COLS = [(7.4, 4.6), (X0 + 0.6, -6.9)]
bm = bmesh.new()
for cx, cy in COLS:
    add_box(bm, cx - 0.3, cy - 0.3, 0, cx + 0.3, cy + 0.3, H_CEIL)
cols = mk("columns", bm, [M["concrete"]])
bevel(cols, 0.02, 2, smooth=False)

# ---------------------------------------------------------------- forro escuro, vigas aparentes, lineares suspensas
log("forro")
bm = bmesh.new()
bm.faces.new([bm.verts.new(v) for v in [(X0, Y0, H_CEIL), (X0, Y1, H_CEIL), (X1, Y1, H_CEIL), (X1, Y0, H_CEIL)]]).material_index = 0
for y in np.arange(Y0 + 1.6, Y1, 3.2):
    add_box(bm, X0, y - 0.2, H_CEIL - 0.7, X1, y + 0.2, H_CEIL, 1)       # vigas principais
for x in np.arange(X0 + 3.5, X1, 7.0):
    add_box(bm, x - 0.15, Y0, H_CEIL - 0.45, x + 0.15, Y1, H_CEIL, 1)    # vigas secundárias
ceil_ob = mk("ceiling", bm, [M["ceiling"], M["beam"]], "ceil")
# lineares suspensas (perfil preto + difusor aceso), em linhas contínuas no sentido da profundidade
LIN_X = (-8.5, -2.0, 4.5, 10.5)
bm_body, bm_dif, bm_cab = bmesh.new(), bmesh.new(), bmesh.new()
for x in LIN_X:
    for (ya, yb) in ((Y0 + 1.0, -4.0), (-2.6, (1.4 if DX0 - 0.5 < x < DX1 + 0.5 else Y1 - 1.0))):
        zl = H_CEIL - 0.95
        add_box(bm_body, x - 0.025, ya, zl, x + 0.025, yb, zl + 0.06)
        add_box(bm_dif, x - 0.012, ya + 0.02, zl - 0.004, x + 0.012, yb - 0.02, zl)
        for yc in (ya + 0.3, yb - 0.3):
            add_cyl(bm_cab, x, yc, zl + 0.07, H_CEIL - 0.7, 0.003, 6)
        line_light(f"L_lin_{x:.0f}_{ya:.0f}", (x, ya), (x, yb), zl - 0.01, 9.0, K3000, 0.05, spread=math.radians(120))
mk("linear_body", bm_body, [M["matteblack"]], "ceil")
mk("linear_diffuser", bm_dif, [M["linear"]], "ceil")
mk("linear_cables", bm_cab, [M["matteblack"]], "ceil")
# sanca perimetral do forro (lava a parede do logotipo e a lateral)
bm = bmesh.new()
add_box(bm, X0, Y1 - 1.0, H_CEIL - 0.75, 1.0, Y1, H_CEIL - 0.7, 0)
add_box(bm, X0, Y0, H_CEIL - 0.75, X0 + 1.0, Y1, H_CEIL - 0.7, 0)
mk("ceil_cove_box", bm, [M["ceiling"]], "ceil")
area_light("L_wash_logo", (-6.5, Y1 - 0.6, H_CEIL - 0.85), 14.0, 0.2, 260.0, K3000, (math.radians(25), 0, 0), math.radians(60))
area_light("L_wash_left", (X0 + 0.6, -4.0, H_CEIL - 0.85), 0.2, 26.0, 260.0, K3000, (0, math.radians(-25), 0), math.radians(60))

# parede da frente (atrás da câmera; some na visão geral)
bm = bmesh.new()
add_box(bm, X0, Y0 - 0.35, 0, X1, Y0, H_CEIL, 0)
mk("front_wall", bm, [M["concrete_dark"]], "front")

# ---------------------------------------------------------------- escada imponente: degraus de madeira com LED, longarinas pretas, vidro
log("escada")
_before_stair = set(bpy.data.objects)
bm_t, bm_s, bm_led = bmesh.new(), bmesh.new(), bmesh.new()
for j in range(1, RISERS + 1):
    z = j * RISE
    ya = ST_YBOT + (j - 2) * TREAD
    yb = ya + TREAD + 0.02
    if j == RISERS:
        ya, yb = ST_YTOP - 0.3, ST_YTOP
    add_box(bm_t, ST_X0, ya, z - 0.06, ST_X1, yb, z, 0)                   # degrau maciço de madeira
    add_box(bm_led, ST_X0 + 0.06, ya + 0.005, z - 0.075, ST_X1 - 0.06, ya + 0.03, z - 0.06)
    if j < RISERS and j % 2 == 0:
        area_light(f"L_step_{j}", ((ST_X0 + ST_X1) / 2, ya + 0.02, z - 0.08), ST_X1 - ST_X0 - 0.15, 0.04,
                   10.0, K3000, (0, 0, 0), math.radians(140))
treads = mk("stair_treads", bm_t, [M["oak"]])
bevel(treads, 0.008, 2)
mk("LED_steps", bm_led, [M["led_hot"]], "led")


def stringer(bm_, x, y0_, z0_, y1_, z1_, depth=0.42, th=0.05):
    pts = [(y0_, z0_ - depth), (y1_, z1_ - depth), (y1_, z1_ + 0.05), (y0_, z0_ + 0.05)]
    v0 = [bm_.verts.new((x - th / 2, py, pz)) for py, pz in pts]
    v1 = [bm_.verts.new((x + th / 2, py, pz)) for py, pz in pts]
    bm_.faces.new(list(reversed(v0)))
    bm_.faces.new(v1)
    for i in range(4):
        j = (i + 1) % 4
        bm_.faces.new([v0[i], v0[j], v1[j], v1[i]])


ya0 = ST_YBOT - TREAD
stringer(bm_s, ST_X0 - 0.03, ya0, 0.0, ST_YTOP, ML)
stringer(bm_s, ST_X1 + 0.03, ya0, 0.0, ST_YTOP, ML)
mk("stair_stringers", bm_s, [M["steel"]])
# guarda-corpo de vidro dos dois lados + corrimão
bm_g, bm_h = bmesh.new(), bmesh.new()
for x in (ST_X0 - 0.03, ST_X1 + 0.03):
    quad = [(ya0, 0.08), (ST_YTOP, ML + 0.08), (ST_YTOP, ML + 1.0), (ya0 + 0.3, 1.0)]
    v0 = [bm_g.verts.new((x - 0.007, p, q)) for p, q in quad]
    v1 = [bm_g.verts.new((x + 0.007, p, q)) for p, q in quad]
    bm_g.faces.new(list(reversed(v0)))
    bm_g.faces.new(v1)
    for i in range(4):
        k = (i + 1) % 4
        bm_g.faces.new([v0[i], v0[k], v1[k], v1[i]])
    hq = [(ya0 + 0.3, 1.0), (ST_YTOP, ML + 1.0), (ST_YTOP, ML + 1.05), (ya0 + 0.3, 1.05)]
    w0 = [bm_h.verts.new((x - 0.025, p, q)) for p, q in hq]
    w1 = [bm_h.verts.new((x + 0.025, p, q)) for p, q in hq]
    bm_h.faces.new(list(reversed(w0)))
    bm_h.faces.new(w1)
    for i in range(4):
        k = (i + 1) % 4
        bm_h.faces.new([w0[i], w0[k], w1[k], w1[i]])
mk("stair_glass", bm_g, [M["glass_rail"]], "glass")
mk("stair_handrail", bm_h, [M["steel"]], "frame")
bm = bmesh.new()                                     # patamar de chegada (encaixa na laje)
add_box(bm, ST_X0 - 0.03, -0.3, ML - 0.3, ST_X1 + 0.03, 1.4, ML - 0.003)
land = mk("stair_landing", bm, [M["floor"]])
world_uv(land, 1.0)
_pivot = bpy.data.objects.new("stair_pivot", None)
COLL["misc"].objects.link(_pivot)
_pivot.location = (ST_TOP[0], ST_TOP[1], 0.0)
_pivot.rotation_euler = (0, 0, ST_ANG)
for _o in set(bpy.data.objects) - _before_stair - {_pivot}:
    _o.parent = _pivot
bpy.context.view_layer.update()
world_uv(land, 1.0)


# ---------------------------------------------------------------- salas de vidro com cantos curvos, perfis pretos e rodapé de luz
def glass_room(rid, x0, y0, x1, y1, z0, height, r=1.4, door=None, solid=None, base_led=True):
    path = rrect(x0, y0, x1, y1, r, 9, 0.95)
    n = len(path)
    bmg, bmf = bmesh.new(), bmesh.new()
    for i in range(n):
        xa, ya, ma = path[i]
        xb, yb, _ = path[(i + 1) % n]
        mx, my = (xa + xb) / 2, (ya + yb) / 2
        L = math.hypot(xb - xa, yb - ya)
        if L < 1e-4 or (solid and solid(mx, my)):
            continue
        dx, dy = (xb - xa) / L, (yb - ya) / L
        nx, ny = -dy, dx
        is_door = door and math.hypot(mx - door[0], my - door[1]) < door[2] / 2
        t = 0.008
        if not is_door:
            add_prism(bmg, [(xa - nx * t, ya - ny * t), (xb - nx * t, yb - ny * t), (xb + nx * t, yb + ny * t), (xa + nx * t, ya + ny * t)],
                      z0 + 0.07, z0 + height - 0.07)
            tf = 0.028
            add_prism(bmf, [(xa - nx * tf, ya - ny * tf), (xb - nx * tf, yb - ny * tf), (xb + nx * tf, yb + ny * tf), (xa + nx * tf, ya + ny * tf)],
                      z0, z0 + 0.07)
        tf = 0.028
        add_prism(bmf, [(xa - nx * tf, ya - ny * tf), (xb - nx * tf, yb - ny * tf), (xb + nx * tf, yb + ny * tf), (xa + nx * tf, ya + ny * tf)],
                  z0 + height - 0.07, z0 + height)
        if ma:
            add_box(bmf, xa - 0.02, ya - 0.02, z0, xa + 0.02, ya + 0.02, z0 + height)
    mk(f"room_{rid}_glass", bmg, [M["glass"]], "glass")
    mk(f"room_{rid}_frame", bmf, [M["steel"]], "frame")
    pts = [(p[0], p[1]) for p in path] + [(path[0][0], path[0][1])]
    if base_led:
        # rodapé de luz: filete quente no piso, logo fora do vidro (marca o piso e reflete)
        bm_ = bmesh.new()
        outer = offset_path(pts, -0.07)
        strip_along(bm_, outer, 0.03, z0 + 0.0, z0 + 0.012,
                    (lambda mx, my: (door and math.hypot(mx - door[0], my - door[1]) < door[2] / 2) or (solid and solid(mx, my))))
        mk(f"LED_roombase_{rid}", bm_, [M["led_hot"]], "led")
    return path


log("salas")
ROOMS = {}
# Automação & Tecnologia (sob a ala esquerda)
RA = (-13.6, -6.0, -5.3, 1.6)
glass_room("automacao", *RA, 0.0, UNDER, r=1.6, door=(-5.3, -1.0, 1.0))
ROOMS["automacao"] = RA
# Dados & IA (sob a ala direita; parede cheia com telão no fundo)
RD = (7.1, -5.1, 13.6, 2.4)
glass_room("dados", *RD, 0.0, UNDER, r=1.4, door=(7.1, 0.6, 1.0), solid=lambda mx, my: mx > 13.55)
ROOMS["dados"] = RD
bm = bmesh.new()
add_box(bm, 13.45, -3.7, 0, 13.6, 1.0, UNDER)
mk("wall_dados", bm, [M["concrete_dark"]])

# luz das salas: lineares embutidas na laje + luz geral
for rid, (x0, y0, x1, y1) in (("automacao", RA), ("dados", RD)):
    bm = bmesh.new()
    for k, xx in enumerate(np.linspace(x0 + 1.4, x1 - 1.4, 3)):
        add_box(bm, xx - 0.03, y0 + 1.2, UNDER - 0.012, xx + 0.03, y1 - 1.2, UNDER - 0.001)
        area_light(f"L_room_{rid}_{k}", (xx, (y0 + y1) / 2, UNDER - 0.02), 0.08, (y1 - y0) - 2.4, 380.0, K3300, spread=math.radians(130))
    mk(f"LED_roomlines_{rid}", bm, [M["linear"]], "led")

# ---------------------------------------------------------------- Direção: volume de vidro no mezanino, ripado, estante iluminada, pendente
log("direcao")
glass_room("direcao", DX0, DY0, DX1, DY1, ML, DIR_H, r=1.8, door=(DX1, 6.2, 1.0), solid=lambda mx, my: my > DY1 - 0.05, base_led=True)
bm = bmesh.new()
add_prism(bm, [(p[0], p[1]) for p in rrect(DX0, DY0, DX1, DY1, 1.8, 9, 1.25)], ML + DIR_H, ML + DIR_H + 0.35, 0, 1, 2)
mk("direcao_roof", bm, [M["ceiling"], M["fascia"], M["underslab"]])
bm = bmesh.new()
strip_along(bm, offset_path([(p[0], p[1]) for p in rrect(DX0, DY0, DX1, DY1, 1.8, 9, 1.25)] + [rrect(DX0, DY0, DX1, DY1, 1.8, 9, 1.25)[0][:2]], -0.01),
            0.012, ML + DIR_H + 0.12, ML + DIR_H + 0.14)
mk("LED_direcao_roof", bm, [M["led_soft"]], "led")
# ripado de madeira na parede do fundo da Direção e estante iluminada
bm = bmesh.new()
slats(bm, DX0 + 0.4, DY1 - 0.06, -0.2, DY1 - 0.06, ML, ML + DIR_H, mi=0, back_mi=1)
add_box(bm, DX0 + 0.4, DY1 - 0.25, ML + DIR_H - 0.12, -0.2, DY1 - 0.02, ML + DIR_H, 1)
mk("direcao_slats", bm, [M["walnut"], M["matteblack"]])
area_light("L_dir_slatwash", ((DX0 - 0.2) / 2 + 0.1, DY1 - 0.3, ML + DIR_H - 0.15), 3.2, 0.1, 500.0, K2700, (math.radians(-20), 0, 0), math.radians(60))
bm, bm_l = bmesh.new(), bmesh.new()
SH_X0, SH_X1 = 0.2, 3.4
add_box(bm, SH_X0, DY1 - 0.45, ML, SH_X1, DY1 - 0.05, ML + 0.06)
for z in np.arange(ML + 0.45, ML + DIR_H - 0.2, 0.55):
    add_box(bm, SH_X0, DY1 - 0.45, z, SH_X1, DY1 - 0.05, z + 0.035)
    add_box(bm_l, SH_X0 + 0.05, DY1 - 0.43, z - 0.006, SH_X1 - 0.05, DY1 - 0.40, z)
    point_light(f"L_shelf_{z:.2f}", ((SH_X0 + SH_X1) / 2, DY1 - 0.3, z - 0.05), 30.0, 0.4, K2700)
for x in np.linspace(SH_X0, SH_X1, 4):
    add_box(bm, x - 0.02, DY1 - 0.45, ML, x + 0.02, DY1 - 0.05, ML + DIR_H - 0.2)
add_box(bm, SH_X0, DY1 - 0.07, ML, SH_X1, DY1 - 0.05, ML + DIR_H - 0.2)
mk("direcao_shelf", bm, [M["darkwood"]], "furn")
mk("LED_shelves", bm_l, [M["led_warm"]], "led")
# livros (blocos variados) nas prateleiras
bm = bmesh.new()
rngb = np.random.default_rng(5)
for z in np.arange(ML + 0.06, ML + DIR_H - 0.6, 0.55):
    x = SH_X0 + 0.08
    while x < SH_X1 - 0.15:
        if rngb.random() < 0.18:
            x += rngb.uniform(0.15, 0.35)
            continue
        w = rngb.uniform(0.025, 0.05)
        h = rngb.uniform(0.2, 0.32)
        add_box(bm, x, DY1 - 0.38, z + 0.035, x + w, DY1 - 0.15, z + 0.035 + h, int(rngb.integers(0, 3)))
        x += w + 0.004
mk("books", bm, [M["book_a"], M["book_b"], M["book_c"]], "furn")
# mesa da Direção (nogueira) e pendente circular grande
bm = bmesh.new()
add_box(bm, -2.2, 3.8, ML + 0.72, 2.6, 5.0, ML + 0.77, 0)
for sx in (-1.4, 1.8):
    add_box(bm, sx - 0.05, 4.1, ML, sx + 0.05, 4.7, ML + 0.72, 1)
mk("direcao_table", bm, [M["walnut"], M["steel"]], "furn")
bm, bm_e = bmesh.new(), bmesh.new()
PX, PY, PZ = 0.2, 4.4, ML + 2.0
add_ring(bm, PX, PY, PZ, PZ + 0.22, 1.0, 1.05, 112, 0, 0)
add_cyl(bm_e, PX, PY, PZ + 0.02, PZ + 0.03, 1.0, 112)
for a in (0, 2.1, 4.2):
    add_cyl(bm, PX + 0.5 * math.cos(a), PY + 0.5 * math.sin(a), PZ + 0.16, ML + DIR_H, 0.003, 6)
mk("pendant_ring", bm, [M["walnut"]], "furn")
mk("pendant_diffuser", bm_e, [emit("E_pendant", (1.0, 0.78, 0.55), 9.0)], "led")
area_light("L_pendant", (PX, PY, PZ + 0.0), 2.0, 2.0, 900.0, K2700, shape="DISK", spread=math.radians(120))
area_light("L_dir_fill", (0.3, 5.8, ML + DIR_H - 0.03), 6.5, 4.5, 900.0, K3000)
area_light("L_dir_front", (0.3, 3.2, ML + DIR_H - 0.03), 6.0, 0.6, 350.0, K2700)
for _k, _x in enumerate((-2.6, 3.4)):
    spot(f"S_dir_wall_{_k}", (_x, DY1 - 0.9, ML + DIR_H - 0.05), (_x, DY1 - 0.1, ML + 0.6), 220.0, 45, 0.8, K2700, 0.03)

# ---------------------------------------------------------------- muro ripado do térreo (fundo, sob o mezanino) e luz rasante
bm = bmesh.new()
slats(bm, X0 + 0.2, Y1 - 0.05, 0.9, Y1 - 0.05, 0.0, UNDER, mi=0, back_mi=1)
mk("ground_slatwall", bm, [M["oak"], M["matteblack"]])
for k, xx in enumerate(np.arange(-12.0, 0.5, 2.5)):
    spot(f"S_slat_{k}", (xx, Y1 - 0.5, UNDER - 0.06), (xx, Y1 - 0.05, 0.4), 320.0, 50, 0.9, K2700, 0.03)

# ---------------------------------------------------------------- canteiro circular com borda de ripas, anel de luz e árvore com uplight
log("canteiro")
PCX, PCY, PR = -0.4, -1.5, 2.0
bm = bmesh.new()
add_ring(bm, PCX, PCY, 0.08, 0.62, PR - 0.16, PR - 0.02, 96, 1, 1)
add_ring(bm, PCX, PCY, 0.0, 0.5, 0.0001, PR - 0.16, 96, 2, 2)
nsl = 150
for i in range(nsl):
    a = 2 * math.pi * i / nsl
    c, s = math.cos(a), math.sin(a)
    r0, r1, hw = PR - 0.03, PR + 0.03, 0.028
    q = [(PCX + r0 * c - hw * -s, PCY + r0 * s - hw * c), (PCX + r1 * c - hw * -s, PCY + r1 * s - hw * c),
         (PCX + r1 * c + hw * -s, PCY + r1 * s + hw * c), (PCX + r0 * c + hw * -s, PCY + r0 * s + hw * c)]
    add_prism(bm, q, 0.09, 0.62, 0, 0, 0)
add_ring(bm, PCX, PCY, 0.62, 0.66, PR - 0.2, PR + 0.06, 96, 0, 0)
pl = mk("planter", bm, [M["oak"], M["matteblack"], M["soil"]])
bm = bmesh.new()
add_ring(bm, PCX, PCY, 0.0, 0.09, PR - 0.06, PR - 0.02, 128, 0, 0)
mk("planter_plinth", bm, [M["matteblack"]])
bm = bmesh.new()
add_ring(bm, PCX, PCY, 0.02, 0.07, PR + 0.0, PR + 0.025, 160, 0, 0)
mk("LED_planter", bm, [M["led_hot"]], "led")
for k in range(3):
    a = 2 * math.pi * k / 3 + 0.4
    spot(f"S_tree_up_{k}", (PCX + 1.3 * math.cos(a), PCY + 1.3 * math.sin(a), 0.55), (PCX, PCY, 3.0), 1300.0, 55, 0.8, K2700, 0.05)
spot("S_tree_top", (PCX - 1.5, PCY - 3.5, H_CEIL - 0.8), (PCX, PCY, 2.6), 1400.0, 32, 0.7, K3000, 0.1)
spot("S_tree_top2", (PCX + 2.0, PCY - 2.5, H_CEIL - 0.8), (PCX, PCY, 2.6), 900.0, 30, 0.7, K3000, 0.1)

# focos do forro: poças de luz no piso do átrio (zonas com intensidades diferentes)
for k, (tx, ty, pw, ang) in enumerate([(-2.0, -7.0, 260, 30), (2.2, -8.6, 450, 22), (-0.5, -4.0, 500, 26), (3.5, -2.5, 450, 24),
                                       (-1.0, 1.2, 400, 26), (5.2, -6.0, 400, 26), (-4.0, -10.5, 350, 26)]):
    spot(f"S_pool_{k}", (tx, ty, H_CEIL - 0.75), (tx, ty, 0.0), pw, ang, 0.75, K3000, 0.05)

# preenchimento dourado suave sobre o átrio e sob a laje (simula a luz indireta das sancas)
for k, (fx, fy) in enumerate([(-1.5, -7.5), (3.5, -7.5), (-1.5, -2.0), (3.5, -2.0), (0.5, 1.6)]):
    area_light(f"L_fill_{k}", (fx, fy, H_CEIL - 1.1), 5.0, 5.0, 220.0, (1.0, 0.66, 0.42))
for k, (fx, fy) in enumerate([(-9.5, -9.0), (9.5, -8.0), (-6.0, 6.5), (2.0, 6.5), (10.0, 5.0)]):
    area_light(f"L_fill_low_{k}", (fx, fy, (H_CEIL - 1.1) if fy < -6 else (UNDER - 0.05)), 4.0, 4.0, 100.0, (1.0, 0.66, 0.42))

# ---------------------------------------------------------------- totem
TOTEM = (2.1, -8.4)
bm = bmesh.new()
add_box(bm, TOTEM[0] - 0.62, TOTEM[1] - 0.08, 0.05, TOTEM[0] + 0.62, TOTEM[1] + 0.08, 2.25)
add_box(bm, TOTEM[0] - 0.56, TOTEM[1] - 0.1, 0.0, TOTEM[0] + 0.56, TOTEM[1] + 0.1, 0.05)
totem = mk("totem", bm, [M["totem"]], "furn")
bevel(totem, 0.012, 2, smooth=False)
bm = bmesh.new()
add_box(bm, TOTEM[0] - 0.6, TOTEM[1] - 0.105, 0.0, TOTEM[0] + 0.6, TOTEM[1] + 0.105, 0.035)
mk("LED_totem", bm, [M["led_hot"]], "led")
area_light("L_totem_glow", (TOTEM[0], TOTEM[1] - 0.2, 0.05), 1.2, 0.1, 25.0, K2700, (math.radians(180), 0, 0))

# ================================================================ MOBILIÁRIO
log("mobiliario")
LIB = {}


def import_model(mid):
    if mid in LIB:
        return LIB[mid]
    path = os.path.join(ASSETS, "models", mid, f"{mid}_1k.gltf")
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    meshes = [o for o in new if o.type == "MESH"]
    # R2 da E5a (T-0031): vários modelos de planta da Poly Haven trazem 4 a 6 VARIANTES no mesmo arquivo, lado a lado
    # (pachira a -2, 0, 2 e 4 m; anthurium e calathea numa grade de 1 m; samambaia; arbusto até 3,3 m). Juntar tudo
    # punha plantas extras soltas no ar, fora do vaso e do canteiro. Fica só a variante da origem (as peças de uma mesma
    # planta, como vaso, terra e folhas, ficam todas perto da origem).
    far = [o for o in meshes if math.hypot(o.matrix_world.translation.x, o.matrix_world.translation.y) > 0.3]
    if far and len(far) < len(meshes):
        far_names = {o.name for o in far}
        meshes = [o for o in meshes if o.name not in far_names]
        new = [o for o in new if o.name not in far_names]
        for nm in far_names:
            bpy.data.objects.remove(bpy.data.objects[nm], do_unlink=True)
    names_new = {o.name for o in new}
    for o in new:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        COLL["lib"].objects.link(o)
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
    if mid == "desk_lamp_arm_01":                       # luminária de mesa preta fosca (o modelo original é vermelho)
        for slot in ob.material_slots:
            slot.material = M["matteblack"]
    for slot in ob.material_slots:
        if slot.material and "pillow" in slot.material.name:
            slot.material = M["leather"]
    bb = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
    minz = min(v.z for v in bb)
    cx = (min(v.x for v in bb) + max(v.x for v in bb)) / 2
    cy = (min(v.y for v in bb) + max(v.y for v in bb)) / 2
    ob.data.transform(Matrix.Translation((-cx, -cy, -minz)))
    ob.location = (0, 0, 0)
    LIB[mid] = ob
    return ob


def place(mid, x, y, z=0.0, rot=0.0, s=1.0, coll="furn"):
    src = import_model(mid)
    o = bpy.data.objects.new(mid, src.data)
    o.location = (x, y, z)
    o.rotation_euler = (0, 0, rot)
    o.scale = (s, s, s)
    COLL[coll].objects.link(o)
    return o


def model_height(mid):
    ob = import_model(mid)
    return max(v.co.z for v in ob.data.vertices)


PROTO = {}


def proto(name, build, bev=0.006, segs=2, subsurf=0):
    bm_ = bmesh.new()
    mats = build(bm_)
    me = bpy.data.meshes.new("P_" + name)
    bm_.normal_update()
    bm_.to_mesh(me)
    bm_.free()
    for m in mats:
        me.materials.append(m)
    ob = bpy.data.objects.new("P_" + name, me)
    COLL["lib"].objects.link(ob)
    if bev:
        mod = ob.modifiers.new("bevel", "BEVEL")
        mod.width = bev
        mod.segments = segs
        mod.limit_method = "ANGLE"
    if subsurf:
        mod = ob.modifiers.new("sub", "SUBSURF")
        mod.levels = subsurf
        mod.render_levels = subsurf
    apply_mods(ob)
    for p in ob.data.polygons:
        p.use_smooth = True
    PROTO[name] = ob
    return ob


def put(proto_name, x, y, z=0.0, rot=0.0, mesh=None, coll="furn"):
    o = bpy.data.objects.new(proto_name, mesh or PROTO[proto_name].data)
    o.location = (x, y, z)
    o.rotation_euler = (0, 0, rot)
    COLL[coll].objects.link(o)
    return o


def build_chair(bm_):
    """Cadeira ergonômica de malha: base de 5 pés, pistão, assento, encosto curvo de malha, braços."""
    for k in range(5):
        a = 2 * math.pi * k / 5
        ca, sa = math.cos(a), math.sin(a)
        L = 0.33
        q = [(-0.022 * sa, 0.022 * ca), (L * ca - 0.014 * sa, L * sa + 0.014 * ca), (L * ca + 0.014 * sa, L * sa - 0.014 * ca), (0.022 * sa, -0.022 * ca)]
        add_prism(bm_, q, 0.075, 0.105, 0, 0, 0)
        add_cyl(bm_, L * ca, L * sa, 0.0, 0.065, 0.028, 10, 0)
    add_cyl(bm_, 0, 0, 0.09, 0.30, 0.035, 16, 0)
    add_cyl(bm_, 0, 0, 0.30, 0.43, 0.02, 12, 2)
    add_box(bm_, -0.12, -0.12, 0.42, 0.12, 0.12, 0.45, 0)
    seat = [(0.24 * math.cos(2 * math.pi * i / 32) * (1.0 if math.sin(2 * math.pi * i / 32) < 0 else 0.92),
             -0.01 + 0.235 * math.sin(2 * math.pi * i / 32)) for i in range(32)]
    add_prism(bm_, seat, 0.45, 0.53, 1, 1, 1)                                  # assento arredondado
    add_box(bm_, -0.035, 0.18, 0.47, 0.035, 0.29, 0.64, 0)
    # encosto curvo contínuo: moldura preta + tela de malha
    def back_ring(R, t, z0, z1, mi, a_deg=36, seg=18):
        pts_o, pts_i = [], []
        for i in range(seg + 1):
            a = math.radians(-a_deg + 2 * a_deg * i / seg)
            pts_o.append((R * math.sin(a), 0.27 + t - R * (1 - math.cos(a))))
            pts_i.append((R * math.sin(a), 0.27 - R * (1 - math.cos(a))))
        add_prism(bm_, pts_i + list(reversed(pts_o)), z0, z1, mi, mi, mi)
    back_ring(0.42, 0.025, 0.60, 1.10, 3)
    back_ring(0.425, 0.035, 0.585, 0.61, 0)
    back_ring(0.425, 0.035, 1.09, 1.115, 0)
    for sx in (-1, 1):
        add_box(bm_, sx * 0.27 - 0.018, -0.02, 0.50, sx * 0.27 + 0.018, 0.02, 0.68, 0)
        add_box(bm_, sx * 0.27 - 0.035, -0.17, 0.68, sx * 0.27 + 0.035, 0.10, 0.71, 0)
    return [M["plastic"], M["mesh"], M["alu"], M["mesh"]]


def build_monitor(bm_):
    w, h, d = 0.6, 0.35, 0.02
    add_box(bm_, -w / 2, -d / 2, 0.15, w / 2, d / 2, 0.15 + h, 0)
    add_box(bm_, -w / 2 + 0.008, -d / 2 - 0.001, 0.158, w / 2 - 0.008, -d / 2, 0.15 + h - 0.008, 1)
    add_box(bm_, -0.022, d / 2, 0.06, 0.022, d / 2 + 0.03, 0.32, 2)
    add_box(bm_, -0.11, -0.06, 0.0, 0.11, 0.12, 0.012, 2)
    return [M["bezel"], M_SCR[0], M["alu"]]


def build_keyboard(bm_):
    add_box(bm_, -0.215, -0.065, 0.0, 0.215, 0.065, 0.012, 0)
    add_box(bm_, -0.205, -0.055, 0.012, 0.205, 0.055, 0.016, 1)
    add_box(bm_, 0.28, -0.03, 0.0, 0.34, 0.035, 0.022, 0)
    return [M["alu"], M["keys"]]


def build_desk(bm_):
    add_box(bm_, -0.8, -0.4, 0.71, 0.8, 0.4, 0.745, 0)
    for sx in (-1, 1):
        add_box(bm_, sx * 0.74 - 0.025, -0.36, 0.0, sx * 0.74 + 0.025, 0.36, 0.035, 1)
        add_box(bm_, sx * 0.74 - 0.025, -0.025, 0.035, sx * 0.74 + 0.025, 0.025, 0.71, 1)
        add_box(bm_, sx * 0.74 - 0.025, -0.36, 0.68, sx * 0.74 + 0.025, 0.36, 0.71, 1)
    add_box(bm_, -0.74, 0.30, 0.62, 0.74, 0.34, 0.68, 1)
    return [M["desk"], M["steel"]]


def build_sofa_frame(bm_):
    """Estrutura do sofá (2,8 x 1,0 m): base recuada de madeira escura, caixa, braços e encosto estofados."""
    add_box(bm_, -1.32, -0.42, 0.0, 1.32, 0.42, 0.07, 1)
    add_box(bm_, -1.4, -0.5, 0.07, 1.4, 0.5, 0.36, 0)
    for sx in (-1, 1):
        add_box(bm_, sx * 1.3 - 0.1, -0.5, 0.36, sx * 1.3 + 0.1, 0.5, 0.62, 0)
    add_box(bm_, -1.2, 0.27, 0.36, 1.2, 0.5, 0.76, 0)
    return [M["boucle"], M["sofa_base"]]


def build_sofa_seat(bm_):
    add_box(bm_, -0.39, -0.38, 0.0, 0.39, 0.38, 0.19, 0)
    return [M["boucle"]]


def build_sofa_back(bm_):
    add_box(bm_, -0.385, -0.11, 0.0, 0.385, 0.11, 0.44, 0)
    return [M["boucle"]]


def build_cushion(bm_):
    add_box(bm_, -0.21, -0.07, 0.0, 0.21, 0.07, 0.42, 0)
    return [M["leather"]]


def build_coffee(bm_):
    add_cyl(bm_, 0, 0, 0.0, 0.05, 0.42, 64, 1)
    add_cyl(bm_, 0, 0, 0.05, 0.36, 0.40, 64, 0)
    add_cyl(bm_, 0, 0, 0.36, 0.40, 0.55, 64, 0)
    return [M["darkwood"], M["matteblack"]]


def build_pot(bm_):
    add_cyl(bm_, 0, 0, 0.0, 0.62, 0.30, 40, 0, r_top=0.36)
    add_cyl(bm_, 0, 0, 0.55, 0.6, 0.33, 40, 1)
    return [M["pot"], M["soil"]]


def build_pot_big(bm_):
    add_cyl(bm_, 0, 0, 0.0, 0.9, 0.42, 48, 0, r_top=0.48)
    add_cyl(bm_, 0, 0, 0.82, 0.87, 0.45, 48, 1)
    return [M["pot"], M["soil"]]


def build_pot_light(bm_):
    add_cyl(bm_, 0, 0, 0.0, 0.5, 0.26, 40, 0, r_top=0.30)
    add_cyl(bm_, 0, 0, 0.44, 0.48, 0.28, 40, 1)
    return [M["pot_light"], M["soil"]]


def build_videowall(bm_):
    add_box(bm_, -1.8, -0.04, 0.0, 1.8, 0.0, 2.0, 0)
    add_box(bm_, -1.77, -0.041, 0.03, 1.77, -0.04, 1.97, 1)
    return [M["bezel"], M_WALLSCR]


def build_meeting_table(bm_):
    add_box(bm_, -2.4, -0.6, 0.72, 2.4, 0.6, 0.76, 0)
    for sx in (-1, 1):
        add_box(bm_, sx * 1.7 - 0.05, -0.4, 0.0, sx * 1.7 + 0.05, 0.4, 0.72, 1)
    return [M["oak"], M["steel"]]


def build_floorlamp(bm_):
    add_cyl(bm_, 0, 0, 0.0, 0.02, 0.16, 32, 0)
    add_cyl(bm_, 0, 0, 0.02, 1.45, 0.012, 8, 0)
    add_cyl(bm_, 0, 0, 1.30, 1.62, 0.21, 40, 1, r_top=0.17)
    return [M["steel"], emit("E_lampshade", (1.0, 0.62, 0.32), 3.0)]


for nm, fn, bv, sub in [("chair", build_chair, 0.01, 0), ("monitor", build_monitor, 0.003, 0), ("keyboard", build_keyboard, 0.002, 0),
                        ("desk", build_desk, 0.004, 0), ("sofa_frame", build_sofa_frame, 0.035, 0), ("sofa_seat", build_sofa_seat, 0.06, 1),
                        ("sofa_back", build_sofa_back, 0.07, 1), ("cushion", build_cushion, 0.05, 1),
                        ("coffee", build_coffee, 0.01, 0), ("pot", build_pot, 0.01, 0), ("pot_big", build_pot_big, 0.01, 0),
                        ("pot_light", build_pot_light, 0.01, 0), ("videowall", build_videowall, 0.004, 0),
                        ("meeting_table", build_meeting_table, 0.006, 0), ("floorlamp", build_floorlamp, 0.004, 0)]:
    proto(nm, fn, bv, 4 if nm.startswith("sofa") else 2, sub)


# ---------------------------------------------------------------- móveis premium (T-0027, só no modo final)
# Cadeira ergonômica (encosto de malha com moldura, braços, pistão, base de 5 pés com rodízios), mesa com tampo de
# madeira, pés de metal e calha de cabos, e sofá greige com almofadas de volume real. Substituem os protótipos
# "chair" e "desk" e a função make_sofa antes de o mobiliário ser distribuído.
def add_cyl_axis(bm_, p0, p1, r, seg=16, mi=0):
    """Cilindro entre dois pontos quaisquer (eixos de rodízio, tubos inclinados)."""
    a, b = Vector(p0), Vector(p1)
    d = b - a
    rot = d.normalized().to_track_quat("Z", "Y").to_matrix().to_4x4()
    mtx = Matrix.Translation((a + b) / 2) @ rot
    res = bmesh.ops.create_cone(bm_, cap_ends=True, cap_tris=False, segments=seg, radius1=r, radius2=r, depth=d.length,
                                matrix=mtx)
    for v in res["verts"]:
        for f in v.link_faces:
            f.material_index = mi


def soft_box(bm_, cx, cy, cz, sx, sy, sz, puff=0.12, res=6, mi=0, rx=0.0):
    """Almofada: caixa subdividida e "inflada" no meio das faces (com subdivisão vira estofado de verdade)."""
    tb = bmesh.new()
    bmesh.ops.create_cube(tb, size=1.0)
    bmesh.ops.subdivide_edges(tb, edges=list(tb.edges), cuts=res, use_grid_fill=True)
    for v in tb.verts:
        u = [max(-1.0, min(1.0, c * 2.0)) for c in v.co]
        k = [1.0 + puff * (1 - u[(i + 1) % 3] ** 2) * (1 - u[(i + 2) % 3] ** 2) for i in range(3)]
        co = Vector((u[0] * sx / 2 * k[0], u[1] * sy / 2 * k[1], u[2] * sz / 2 * k[2]))
        if rx:
            co = Matrix.Rotation(rx, 3, "X") @ co
        v.co = co + Vector((cx, cy, cz))
    for f in tb.faces:
        f.material_index = mi
    tme = bpy.data.meshes.new("_soft_tmp")
    tb.to_mesh(tme)
    tb.free()
    bm_.from_mesh(tme)
    bpy.data.meshes.remove(tme)


def curved_panel(bm_, w0, w1, z0, h, y0, tilt_deg, R, th, keep, nu=40, nv=44, mi=0, lumbar=0.0):
    """Painel curvo (encosto): grade (u, v) sobre um retângulo arredondado; keep(u, v) decide as células (anel = moldura).
    x = u·w(v)/2, z = z0 + v·h, y = y0 + v·h·tan(tilt) + x²/(2R) - lumbar(v); espessura `th` para +Y."""
    t = math.tan(math.radians(tilt_deg))

    def P(u, v, off):
        w = w0 + (w1 - w0) * v
        x = u * w / 2
        y = y0 + v * h * t + x * x / (2 * R) - lumbar * math.exp(-((v - 0.28) / 0.16) ** 2) + off
        return (x, y, z0 + v * h)
    us = [-1 + 2 * i / nu for i in range(nu + 1)]
    vv = [j / nv for j in range(nv + 1)]
    cells = {(i, j) for i in range(nu) for j in range(nv) if keep((us[i] + us[i + 1]) / 2, (vv[j] + vv[j + 1]) / 2)}
    F, B = {}, {}

    def vert(D, i, j, off):
        if (i, j) not in D:
            D[(i, j)] = bm_.verts.new(P(us[i], vv[j], off))
        return D[(i, j)]
    for (i, j) in cells:
        bm_.faces.new([vert(F, i, j, 0), vert(F, i + 1, j, 0), vert(F, i + 1, j + 1, 0), vert(F, i, j + 1, 0)]).material_index = mi
        bm_.faces.new([vert(B, i, j + 1, th), vert(B, i + 1, j + 1, th), vert(B, i + 1, j, th), vert(B, i, j, th)]).material_index = mi
        for (di, dj, a, b) in ((0, -1, (i, j), (i + 1, j)), (1, 0, (i + 1, j), (i + 1, j + 1)),
                               (0, 1, (i + 1, j + 1), (i, j + 1)), (-1, 0, (i, j + 1), (i, j))):
            if (i + di, j + dj) not in cells:
                bm_.faces.new([vert(F, *b, 0), vert(F, *a, 0), vert(B, *a, th), vert(B, *b, th)]).material_index = mi


def _rr_keep(rx, ry, inner=None):
    """Retângulo arredondado normalizado (u em -1..1, v em 0..1); inner = (margem u, margem v) para um anel."""
    def inside(u, v, mu, mv, r):
        x, y = abs(u) - (1 - mu - r), abs(v - 0.5) * 2 - (1 - mv - r)
        return not (x > 0 and y > 0 and x * x + y * y > r * r) and abs(u) <= 1 - mu and abs(v - 0.5) * 2 <= 1 - mv

    def keep(u, v):
        if not inside(u, v, 0.0, 0.0, rx):
            return False
        return inner is None or not inside(u, v, inner[0], inner[1], ry)
    return keep


M["alu_polish"] = flat("M_alu_polish", srgb2lin((185, 186, 190)), 0.16, 1.0)
M["seat_fabric"] = flat("M_seat_fabric", srgb2lin((30, 30, 33)), 0.9, sheen=0.08)
M["greige"] = textured("M_greige", "rough_linen", 0.4, tint=(0.38, 0.34, 0.29), rough_const=0.95, bump=0.35, sat=0.0)
principled(M["greige"]).inputs["Sheen Weight"].default_value = 0.1
M["chairmesh"] = new_mat("M_chairmesh_net")          # malha técnica: fios escuros com furos (vê-se através de perto)
_nt = M["chairmesh"].node_tree
_p = principled(M["chairmesh"])
_p.inputs["Base Color"].default_value = (*srgb2lin((22, 22, 24)), 1)
_p.inputs["Roughness"].default_value = 0.7
_p.inputs["Sheen Weight"].default_value = 0.3
_tc = _nt.nodes.new("ShaderNodeTexCoord")
_ck = _nt.nodes.new("ShaderNodeTexWave")
_ck.wave_type = "BANDS"
_ck.inputs["Scale"].default_value = 420.0
_ck.inputs["Distortion"].default_value = 0.0
_ck2 = _nt.nodes.new("ShaderNodeTexWave")
_ck2.wave_type = "BANDS"
_ck2.bands_direction = "Y"
_ck2.inputs["Scale"].default_value = 420.0
_nt.links.new(_tc.outputs["Object"], _ck.inputs["Vector"])
_nt.links.new(_tc.outputs["Object"], _ck2.inputs["Vector"])
_mx = _nt.nodes.new("ShaderNodeMath")
_mx.operation = "MAXIMUM"
_nt.links.new(_ck.outputs["Fac"], _mx.inputs[0])
_nt.links.new(_ck2.outputs["Fac"], _mx.inputs[1])
_al = _nt.nodes.new("ShaderNodeMapRange")
_al.inputs["From Min"].default_value, _al.inputs["From Max"].default_value = 0.55, 0.95
_al.inputs["To Min"].default_value, _al.inputs["To Max"].default_value = 0.45, 1.0
_nt.links.new(_mx.outputs[0], _al.inputs["Value"])
_nt.links.new(_al.outputs[0], _p.inputs["Alpha"])


def build_chair_base(bm_):
    """Base de 5 pés de alumínio polido, cubo central e capa do pistão."""
    for k in range(5):
        a = 2 * math.pi * k / 5 + math.pi / 2
        ca, sa = math.cos(a), math.sin(a)
        q = [(0.05 * ca + 0.026 * sa, 0.05 * sa - 0.026 * ca), (0.33 * ca + 0.017 * sa, 0.33 * sa - 0.017 * ca),
             (0.33 * ca - 0.017 * sa, 0.33 * sa + 0.017 * ca), (0.05 * ca - 0.026 * sa, 0.05 * sa + 0.026 * ca)]
        add_prism(bm_, q, 0.085, 0.12, 0, 0, 0)
        add_prism(bm_, q, 0.075, 0.085, 0, 0, 0)
    add_cyl(bm_, 0, 0, 0.07, 0.13, 0.055, 32, 0)
    return [M["alu_polish"]]


def build_chair_mech(bm_):
    """Rodízios duplos, pistão, mecanismo sob o assento, braços e coluna do encosto."""
    for k in range(5):
        a = 2 * math.pi * k / 5 + math.pi / 2
        ca, sa = math.cos(a), math.sin(a)
        tx, ty = -sa, ca
        cx, cy = 0.325 * ca, 0.325 * sa
        add_cyl(bm_, cx, cy, 0.062, 0.08, 0.012, 12, 1)                                   # haste
        add_box(bm_, cx - 0.02, cy - 0.02, 0.05, cx + 0.02, cy + 0.02, 0.066, 0)           # garfo
        for s in (-1, 1):
            o = 0.016 * s
            add_cyl_axis(bm_, (cx + tx * (o - 0.008) + ca * 0.012, cy + ty * (o - 0.008) + sa * 0.012, 0.03),
                         (cx + tx * (o + 0.008) + ca * 0.012, cy + ty * (o + 0.008) + sa * 0.012, 0.03), 0.03, 20, 0)
    add_cyl(bm_, 0, 0, 0.13, 0.29, 0.027, 24, 0)            # capa do pistão (preta)
    add_cyl(bm_, 0, 0, 0.29, 0.39, 0.015, 20, 1)            # pistão cromado
    add_box(bm_, -0.12, -0.13, 0.38, 0.12, 0.11, 0.42, 0)   # mecanismo
    add_box(bm_, 0.10, -0.06, 0.385, 0.20, -0.04, 0.40, 0)  # alavanca
    for sx in (-1, 1):                                        # braços: suporte em L + apoio estofado
        add_box(bm_, sx * 0.17, -0.05, 0.395, sx * 0.265, 0.01, 0.415, 0)
        add_box(bm_, sx * 0.265 - 0.022, -0.05, 0.395, sx * 0.265 + 0.022, 0.0, 0.64, 0)
    # coluna do encosto: do mecanismo para trás e para cima
    add_box(bm_, -0.035, 0.08, 0.385, 0.035, 0.27, 0.41, 0)
    add_box(bm_, -0.035, 0.25, 0.39, 0.035, 0.285, 0.66, 0)
    return [M["plastic"], M["alu_polish"]]


def build_chair_seat(bm_):
    soft_box(bm_, 0.0, -0.01, 0.455, 0.50, 0.48, 0.07, puff=0.10, res=5, mi=0)
    add_box(bm_, -0.235, -0.225, 0.415, 0.235, 0.205, 0.43, 1)        # concha sob o assento
    for sx in (-1, 1):
        soft_box(bm_, sx * 0.265, -0.04, 0.655, 0.075, 0.25, 0.032, puff=0.05, res=3, mi=1)
    return [M["seat_fabric"], M["plastic"]]


def build_chair_back_frame(bm_):
    curved_panel(bm_, 0.44, 0.47, 0.58, 0.56, 0.255, 13.0, 0.42, 0.028, _rr_keep(0.32, 0.26, (0.075, 0.07)), nu=96,
                 nv=104, mi=0, lumbar=0.02)
    return [M["plastic"]]


def build_chair_back_mesh(bm_):
    curved_panel(bm_, 0.44, 0.47, 0.58, 0.56, 0.262, 13.0, 0.42, 0.006, _rr_keep(0.30, 0.26, None), nu=80, nv=88,
                 mi=0, lumbar=0.02)
    return [M["chairmesh"]]


def build_desk_premium(bm_):
    """Mesa 1,6 x 0,8 m: tampo de carvalho (borda chanfrada), pés em T de aço, travessa e calha de cabos."""
    add_box(bm_, -0.8, -0.4, 0.72, 0.8, 0.4, 0.745, 0)
    for sx in (-1, 1):
        x = sx * 0.72
        add_box(bm_, x - 0.02, -0.36, 0.0, x + 0.02, 0.36, 0.03, 1)                # sapata
        add_box(bm_, x - 0.02, -0.04, 0.03, x + 0.02, 0.04, 0.69, 1)               # coluna 40 x 80
        add_box(bm_, x - 0.02, -0.36, 0.69, x + 0.02, 0.36, 0.72, 1)               # braço sob o tampo
        for y in (-0.33, 0.33):
            add_cyl(bm_, x, y, -0.005, 0.0, 0.015, 12, 1)                          # niveladores
    add_box(bm_, -0.70, 0.27, 0.665, 0.70, 0.31, 0.705, 1)                         # travessa
    # calha de cabos (perfil em U) e coluna de cabos articulada (vértebras)
    add_box(bm_, -0.66, 0.12, 0.60, 0.66, 0.36, 0.608, 1)
    add_box(bm_, -0.66, 0.12, 0.608, 0.66, 0.128, 0.66, 1)
    add_box(bm_, -0.66, 0.352, 0.608, 0.66, 0.36, 0.66, 1)
    for k in range(17):
        z = 0.02 + k * 0.035
        add_cyl(bm_, 0.52, 0.3, z, z + 0.028, 0.03, 16, 1)
    return [M["desk"], M["steel"]]


def build_sofa_premium(bm_):
    """Sofá de 2,6 m em greige: base de madeira recuada, caixa estofada, braços e encosto arredondados."""
    add_box(bm_, -1.22, -0.40, 0.0, 1.22, 0.40, 0.07, 1)
    add_box(bm_, -1.30, -0.48, 0.07, 1.30, 0.48, 0.36, 0)
    for sx in (-1, 1):
        add_box(bm_, sx * 1.30 - (0.20 if sx > 0 else 0), -0.48, 0.36, sx * 1.30 + (0.0 if sx > 0 else 0.20), 0.48, 0.60, 0)
    add_box(bm_, -1.10, 0.26, 0.36, 1.10, 0.48, 0.70, 0)
    return [M["greige"], M["sofa_base"]]


def proto_multi(name, parts):
    """Protótipo feito de partes com bevel/subdivisão próprios, juntadas numa malha só."""
    obs = [proto(f"{name}__{i}", fn, bev, segs, sub) for i, (fn, bev, segs, sub) in enumerate(parts)]
    ctx = bpy.context
    for o in ctx.view_layer.objects:
        o.select_set(False)
    for o in obs:
        o.select_set(True)
    ctx.view_layer.objects.active = obs[0]
    bpy.ops.object.join()
    ob = ctx.view_layer.objects.active
    ob.name = "P_" + name
    ob.data.name = "P_" + name
    PROTO[name] = ob
    return ob


if FINAL:
    proto_multi("chair", [(build_chair_base, 0.006, 3, 0), (build_chair_mech, 0.004, 2, 0), (build_chair_seat, 0.0, 2, 2),
                          (build_chair_back_frame, 0.004, 2, 1), (build_chair_back_mesh, 0.0, 2, 0)])
    proto("desk", build_desk_premium, 0.003, 2, 0)
    proto("sofa_frame", build_sofa_premium, 0.06, 5, 1)

    def _seat_cushion(bm_):
        soft_box(bm_, 0, 0, 0.09, 0.70, 0.72, 0.18, puff=0.07, res=6, mi=0)
        return [M["greige"]]

    def _back_cushion(bm_):
        soft_box(bm_, 0, 0, 0.21, 0.70, 0.20, 0.42, puff=0.10, res=6, mi=0)
        return [M["greige"]]

    def _pillow(bm_):
        soft_box(bm_, 0, 0, 0.21, 0.42, 0.11, 0.42, puff=0.22, res=6, mi=0)
        return [M["leather"]]
    proto("sofa_seat", _seat_cushion, 0.0, 2, 2)
    proto("sofa_back", _back_cushion, 0.0, 2, 2)
    proto("cushion", _pillow, 0.0, 2, 2)
def make_sofa(x, y, z, rot, pillows=True):
    """Sofá montado: estrutura + 3 almofadas de assento + 3 de encosto (+ almofadas soltas)."""
    root = bpy.data.objects.new("sofa", None)
    root.location = (x, y, z)
    root.rotation_euler = (0, 0, rot)
    COLL["furn"].objects.link(root)

    def part(name, loc, rx=0.0, ry=0.0, mesh=None):
        o = put(name, 0, 0, 0, 0, mesh=mesh)
        o.parent = root
        o.location = loc
        o.rotation_euler = (rx, ry, 0)
        return o
    part("sofa_frame", (0, 0, 0))
    if FINAL:                                   # sofá premium: 3 + 3 almofadas volumosas, 3 almofadas soltas
        for cx in (-0.735, 0.0, 0.735):
            part("sofa_seat", (cx, -0.11, 0.355))
            part("sofa_back", (cx, 0.15, 0.52), math.radians(-11))
        if pillows:
            for k, (dx, ang) in enumerate(((-0.82, 0.16), (-0.42, -0.1), (0.78, -0.12))):
                part("cushion", (dx, -0.10, 0.53), math.radians(-16), ang, mesh=CUSH_B if k == 1 else CUSH_A)
        return root
    for cx in (-0.8, 0.0, 0.8):
        part("sofa_seat", (cx, -0.11, 0.35))
        part("sofa_back", (cx, 0.13, 0.50), math.radians(-9))
    if pillows:
        for k, (dx, ang) in enumerate(((-0.98, 0.18), (-0.55, -0.08), (0.62, 0.1), (1.0, -0.15))):
            part("cushion", (dx, -0.25, 0.52), math.radians(-18), ang, mesh=CUSH_B if k in (1, 2) else CUSH_A)
    return root


CUSH_A = PROTO["cushion"].data.copy()
CUSH_A.materials[0] = M["fabric_dark"]
CUSH_B = PROTO["cushion"].data.copy()
CUSH_B.materials[0] = M["fabric_mid"]
MON = []
for i, ms in enumerate(M_SCR):
    me = PROTO["monitor"].data.copy()
    me.materials[1] = ms
    MON.append(me)
SEATS = []
CHAIRS = []


def workstation(x, y, rot, z=0.0, mon=0, seat=True, lamp=False):
    c, s = math.cos(rot), math.sin(rot)

    def tr(dx, dy):
        return x + dx * c - dy * s, y + dx * s + dy * c
    put("desk", x, y, z, rot)
    mx, my = tr(0, 0.16)
    put("monitor", mx, my, z + 0.745, rot, mesh=MON[mon % len(MON)])
    kx, ky = tr(-0.03, -0.12)
    put("keyboard", kx, ky, z + 0.745, rot)
    cx, cy = tr(0.0, -0.6)
    jit = math.radians(float(np.random.default_rng(int(abs(x * 7 + y * 13) * 10)).uniform(-14, 14)))
    CHAIRS.append(put("chair", cx, cy, z, rot + math.pi + jit) if seat else None)
    SEATS.append((cx, cy, z, rot, jit))
    if lamp:
        lx, ly = tr(0.6, 0.2)
        place("desk_lamp_arm_01", lx, ly, z + 0.745, rot + math.pi * 0.85, 0.56)
        lx2, ly2 = tr(0.45, 0.0)
        point_light(f"L_desklamp_{x:.1f}_{y:.1f}", (lx2, ly2, z + 1.15), 9.0, 0.05, K2700)
    return (cx, cy, z, rot)


# ---------------------------------------------------------------- figuras de arquitetura (Skin + Subdivision, proporções reais)
def figure_mesh(name, joints, edges, radii, head, head_r):
    me = bpy.data.meshes.new(name + "_sk")
    me.from_pydata([tuple(j) for j in joints], edges, [])
    ob = bpy.data.objects.new(name + "_sk", me)
    COLL["lib"].objects.link(ob)
    ob.modifiers.new("skin", "SKIN")
    if len(me.skin_vertices) == 0:
        me.skin_vertices.new()
    sv = me.skin_vertices[0].data
    for i, r in enumerate(radii):
        sv[i].radius = (r[0], r[1]) if isinstance(r, tuple) else (r, r)
    sv[0].use_root = True
    sub = ob.modifiers.new("sub", "SUBSURF")
    sub.levels = sub.render_levels = 2
    apply_mods(ob)
    bm_ = bmesh.new()
    bm_.from_mesh(ob.data)
    mtx = Matrix.Translation(head) @ Matrix.Diagonal((0.86, 1.0, 1.12, 1.0))
    bmesh.ops.create_uvsphere(bm_, u_segments=28, v_segments=18, radius=head_r, matrix=mtx)
    bm_.to_mesh(ob.data)
    bm_.free()
    for p in ob.data.polygons:
        p.use_smooth = True
    ob.data.materials.append(M["figure"])
    PROTO[name] = ob
    return ob


def sym(j):
    return [(-j[0], j[1], j[2]), (j[0], j[1], j[2])]


def body(pelvis, spine, chest, neck, sh, el, wr, hd, hip, kn, an, to, sh_r=None, el_r=None, wr_r=None, hd_r=None,
         hip_r=None, kn_r=None, an_r=None, to_r=None):
    """Monta articulações; cada membro: (esquerdo, direito) — se só um ponto, espelha."""
    J = [pelvis, spine, chest, neck]
    R = [(0.155, 0.12), (0.13, 0.10), (0.165, 0.11), (0.052, 0.052)]
    E = [(0, 1), (1, 2), (2, 3)]

    def side(p):
        return p if isinstance(p[0], (tuple, list)) else sym(p)
    for s in (0, 1):
        i0 = len(J)
        J += [side(sh)[s], side(el)[s], side(wr)[s], side(hd)[s]]
        R += [(0.058, 0.055), (0.043, 0.043), (0.032, 0.03), (0.034, 0.02)]
        E += [(2, i0), (i0, i0 + 1), (i0 + 1, i0 + 2), (i0 + 2, i0 + 3)]
        i1 = len(J)
        J += [side(hip)[s], side(kn)[s], side(an)[s], side(to)[s]]
        R += [(0.085, 0.085), (0.056, 0.056), (0.04, 0.04), (0.034, 0.028)]
        E += [(0, i1), (i1, i1 + 1), (i1 + 1, i1 + 2), (i1 + 2, i1 + 3)]
    return J, E, R


# sentado digitando (olha para +Y)
J, E, R = body((0, -0.03, 0.53), (0, -0.05, 0.70), (0, -0.04, 0.90), (0, -0.01, 1.04),
               (0.185, -0.03, 0.98), (0.22, 0.12, 0.76), (0.17, 0.36, 0.77), (0.15, 0.44, 0.765),
               (0.1, 0.0, 0.50), (0.11, 0.43, 0.53), (0.11, 0.48, 0.09), (0.11, 0.61, 0.03))
figure_mesh("fig_sit", J, E, R, (0, 0.02, 1.155), 0.091)
# sentado recostado, conversando (braços no colo)
J, E, R = body((0, -0.05, 0.53), (0, -0.09, 0.70), (0, -0.11, 0.90), (0, -0.09, 1.04),
               (0.185, -0.11, 0.98), (0.21, -0.02, 0.74), (0.12, 0.2, 0.62), (0.06, 0.26, 0.6),
               (0.1, 0.0, 0.50), [(-0.12, 0.44, 0.53), (0.08, 0.40, 0.62)], [(-0.12, 0.5, 0.09), (-0.02, 0.62, 0.30)],
               [(-0.12, 0.63, 0.03), (-0.06, 0.66, 0.24)])
figure_mesh("fig_sit2", J, E, R, (0, -0.06, 1.155), 0.091)
# em pé, braços ao longo do corpo
J, E, R = body((0, 0, 0.98), (0, -0.01, 1.16), (0, 0.0, 1.37), (0, 0.01, 1.51),
               (0.19, 0.0, 1.44), (0.225, -0.03, 1.16), (0.235, 0.0, 0.92), (0.235, 0.01, 0.84),
               (0.1, 0.0, 0.94), (0.11, 0.02, 0.52), (0.11, -0.02, 0.09), (0.11, 0.12, 0.03))
figure_mesh("fig_stand", J, E, R, (0, 0.02, 1.625), 0.095)
# em pé, segurando um tablet (conversando)
J, E, R = body((0, 0, 0.98), (0, -0.01, 1.16), (0, 0.0, 1.37), (0, 0.02, 1.51),
               [(-0.19, 0.0, 1.44), (0.19, 0.0, 1.44)], [(-0.225, -0.02, 1.16), (0.22, 0.10, 1.17)],
               [(-0.235, 0.0, 0.92), (0.10, 0.30, 1.13)], [(-0.235, 0.01, 0.84), (0.04, 0.34, 1.13)],
               (0.1, 0.0, 0.94), [(-0.11, 0.0, 0.52), (0.12, 0.08, 0.53)], [(-0.11, -0.02, 0.09), (0.13, 0.02, 0.09)],
               [(-0.11, 0.12, 0.03), (0.15, 0.15, 0.03)])
figure_mesh("fig_tablet", J, E, R, (0, 0.04, 1.625), 0.095)
# caminhando
J, E, R = body((0, 0, 0.97), (0, 0.01, 1.15), (0, 0.02, 1.36), (0, 0.03, 1.50),
               (0.19, 0.02, 1.43), [(-0.22, 0.12, 1.17), (0.22, -0.1, 1.17)], [(-0.22, 0.2, 0.94), (0.23, -0.15, 0.93)],
               [(-0.22, 0.22, 0.86), (0.23, -0.17, 0.86)], (0.1, 0.0, 0.93),
               [(-0.1, 0.18, 0.54), (0.1, -0.12, 0.54)], [(-0.1, 0.3, 0.09), (0.1, -0.33, 0.14)],
               [(-0.1, 0.43, 0.03), (0.1, -0.24, 0.03)])
figure_mesh("fig_walk", J, E, R, (0, 0.05, 1.615), 0.095)
FIG2 = {}
for k in list(PROTO):
    if k.startswith("fig_"):
        me = PROTO[k].data.copy()
        me.materials[0] = M["figure2"]
        FIG2[k] = me


def person(kind, x, y, z, rot, alt=False):
    return put(kind, x, y, z, rot, mesh=FIG2[kind] if alt else None, coll="people")


def seat_person(seat, kind="fig_sit", alt=False):
    cx, cy, z, rot, jit = seat
    # a figura olha para a mesa (+Y local = rot)
    return person(kind, cx, cy - 0.0, z, rot + jit * 0.4, alt)


# --- Automação & Tecnologia: 2 ilhas de 4 (frente a frente) + mesa do diretor
x0, y0, x1, y1 = RA
for bx in (-11.9, -8.6):
    for dx in (-0.8, 0.8):
        workstation(bx + dx, -2.9, 0.0, mon=int(abs(bx + dx) * 3) % len(MON), lamp=(dx < 0))
        workstation(bx + dx, -2.1, math.pi, mon=int(abs(bx + dx) * 5 + 1) % len(MON), lamp=(dx > 0))
workstation(-11.6, -5.0, 0.0, mon=3)
if PILOT:
    PILOT_SEATS = (3, 5)                     # o piloto Rocketbox entra depois (bloco "piloto de funcionários")
else:
    seat_person(SEATS[1])
    seat_person(SEATS[3], alt=True)
    seat_person(SEATS[4])
    seat_person(SEATS[6], alt=True)
    seat_person(SEATS[8])
    person("fig_tablet", -6.6, -4.3, 0.0, math.radians(150))

# --- piloto de funcionários (T-0027): 4 homens Rocketbox, 2 sentados trabalhando e 2 em pé conversando
PILOT_OBS = {}
if PILOT:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import rocketbox_people as rbp
    RB_CACHE = os.path.join(CACHE, "rocketbox")
    os.makedirs(RB_CACHE, exist_ok=True)
    # (avatar, animação, quadro, recoloração da roupa); o Male_Adult_03 fica sem os cartões de cabelo (listras escuras)
    PILOT_CAST = {
        "sit_a": ("Professions/Business_Male_06", "m_sit_table_idle_neutral_01", 300, None),          # camisa branca
        "sit_b": ("Adults/Male_Adult_03", "m_sit_table_idle_neutral_01", 700,                         # blazer de tweed
                  {"body": [{"hue": 0.975, "width": 0.035, "sat_min": 0.35, "to": (0.80, 0.85, 0.92)}]}),  # camisa azul-clara
        "talk": ("Professions/Business_Male_02", "m_gestic_talk_neutral_01", 220, None),              # terno azul-marinho
        "listen": ("Professions/Business_Male_05", "m_gestic_listen_accept_01", 160,                  # terno grafite
                   {"body": [{"hue": 0.79, "width": 0.07, "sat_min": 0.2, "to": (0.93, 0.93, 0.92)}]}),  # camisa branca
    }
    for key, (av, anim, fr, rc) in PILOT_CAST.items():
        PILOT_OBS[key] = rbp.make_person(args.rocketbox, av, anim, fr, COLL["people"], recolor=rc, cache=RB_CACHE,
                                         name="rb_" + key, hair_cards=not av.endswith("Male_Adult_03"))
    # sentados: nas cadeiras voltadas para a frente da sala; a cadeira gira junto com a pessoa
    for key, si in zip(("sit_a", "sit_b"), PILOT_SEATS):
        cx, cy, z, rot, _j = SEATS[si]
        ob = PILOT_OBS[key]
        ob.location = (cx, cy, z)                # quadril sobre o centro da cadeira
        ob.rotation_euler = (0, 0, rot)
        if CHAIRS[si] is not None:
            CHAIRS[si].rotation_euler = (0, 0, rot + math.pi)

    def _face(ob, x, y, tx, ty, cam_xy, w_cam=0.45):
        d = Vector((tx - x, ty - y)).normalized() * (1 - w_cam) + Vector((cam_xy[0] - x, cam_xy[1] - y)).normalized() * w_cam
        ob.location = (x, y, 0.0)
        ob.rotation_euler = (0, 0, math.atan2(d.y, d.x) - math.pi / 2)
    # em pé: conversa junto à ponta da bancada, girados um pouco para quem olha da frente da sala
    _face(PILOT_OBS["talk"], -6.45, -3.05, -6.85, -2.15, (-13.2, -4.1), 0.35)
    _face(PILOT_OBS["listen"], -6.85, -2.15, -6.45, -3.05, (-13.2, -4.1), 0.30)
place("calathea_orbifolia_01", -13.0, 0.9, 0.0, 0.3, 1.0)
put("pot_light", -6.2, 1.0, 0.0)
place("anthurium_botany_01", -6.2, 1.0, 0.46, 0.0, 1.2)

# --- Dados & IA: ilha de 4 + 2 mesas voltadas para o telão
n0 = len(SEATS)
for dx in (-0.8, 0.8):
    workstation(9.4 + dx, -2.3, 0.0, mon=4 + int(dx > 0), lamp=(dx < 0))
    workstation(9.4 + dx, -1.5, math.pi, mon=6 + int(dx > 0), lamp=(dx > 0))
for dy in (-0.8, 0.8):
    workstation(12.0, -1.2 + dy, -math.pi / 2, mon=8 + int(dy > 0), lamp=True)
put("videowall", 13.42, -1.2, 0.9, math.pi / 2)
seat_person(SEATS[n0 + 0])
seat_person(SEATS[n0 + 3], alt=True)
seat_person(SEATS[n0 + 4])
put("pot_light", 7.8, -4.3, 0.0)
place("anthurium_botany_01", 7.8, -4.3, 0.46, 1.0, 1.2)

# --- lounge do átrio (denso, como no alvo)
LX, LY = -2.9, -6.2
bm = bmesh.new()
add_box(bm, -2.5, -1.8, 0.0, 2.5, 1.8, 0.010, 1)
add_box(bm, -2.32, -1.62, 0.0, 2.32, 1.62, 0.016, 0)
rug = mk("rug", bm, [M["rug"], M["rug_border"]], "furn")
rug.location = (LX + 0.9, LY - 0.7, 0)
rug.rotation_euler = (0, 0, math.radians(8))
sofa = make_sofa(LX, LY, 0.016, math.radians(14))
put("coffee", LX + 1.15, LY - 1.45, 0.012)
bm = bmesh.new()
bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=0.13, matrix=Matrix.Translation((0, 0, 0)))
glob = mk("globe_lamp", bm, [M["globe"]], "furn", smooth=True)
glob.location = (LX + 1.25, LY - 1.4, 0.412 + 0.03 + 0.13)
box_obj("globe_base", LX + 1.25 - 0.06, LY - 1.4 - 0.06, 0.412, LX + 1.25 + 0.06, LY - 1.4 + 0.06, 0.442, M["steel"])
point_light("L_globe", (LX + 1.25, LY - 1.4, 0.57), 30.0, 0.12, (1.0, 0.62, 0.32))
place("modern_arm_chair_01", LX + 2.85, LY - 1.15, 0.012, math.radians(-110))
put("floorlamp", LX - 1.9, LY + 0.6, 0.0)
point_light("L_floorlamp", (LX - 1.9, LY + 0.6, 1.45), 45.0, 0.15, K2700)
put("pot", LX + 2.6, LY + 0.9, 0.0)
place("potted_plant_02", LX + 2.6, LY + 0.9, 0.55, 0.5, 1.2)

# --- primeiro plano: plantas grandes enquadrando (como no alvo)
put("pot_big", -7.4, -11.0, 0.0)
place("pachira_aquatica_01", -7.4, -11.0, 0.85, 0.4, 1.0)
put("pot_big", 4.7, -10.7, 0.0)
place("calathea_orbifolia_01", 4.7, -10.7, 0.85, 1.2, 2.3)
put("pot", -6.0, -9.4, 0.0)
place("potted_plant_01", -6.0, -9.4, 0.55, 0.3, 1.25)
put("pot", 5.0, -6.6, 0.0)
place("pachira_aquatica_01", 5.0, -6.6, 0.55, 2.0, 0.7)
put("pot_light", 3.4, -3.6, 0.0)
place("potted_plant_02", 3.4, -3.6, 0.46, 1.2, 1.1)

# --- frente do átrio: segundo estar (poltronas) e floreiras ao longo da fachada da frente
place("modern_arm_chair_01", 8.0, -8.3, 0.0, math.radians(-30))
place("modern_arm_chair_01", 9.8, -9.2, 0.0, math.radians(20))
put("coffee", 9.0, -7.6, 0.0)
put("pot", 11.0, -7.6, 0.0)
place("potted_plant_01", 11.0, -7.6, 0.55, 0.2, 1.2)
bm = bmesh.new()
for (ax_, bx_) in ((-12.6, -4.0), (3.5, 12.6)):
    add_box(bm, ax_, Y0 + 0.2, 0.0, bx_, Y0 + 0.9, 0.55)
pb = mk("front_planters", bm, [M["oak"]], "furn")
bevel(pb, 0.01, 2, smooth=False)
for k, x in enumerate(list(np.arange(-12.0, -4.0, 1.1)) + list(np.arange(4.0, 12.6, 1.1))):
    place(("shrub_02", "fern_02", "anthurium_botany_01")[k % 3], x, Y0 + 0.55, 0.5, k * 1.3, (0.6, 0.8, 1.1)[k % 3])

# --- frente esquerda: canto de leitura (poltronas, mesa lateral, luminária, tapete e plantas)
bm = bmesh.new()
add_box(bm, -1.7, -1.3, 0.0, 1.7, 1.3, 0.012, 1)
add_box(bm, -1.55, -1.15, 0.0, 1.55, 1.15, 0.016, 0)
_r2 = mk("rug_front", bm, [M["rug"], M["rug_border"]], "furn")
_r2.location = (-9.6, -9.4, 0.0)
place("modern_arm_chair_01", -10.5, -9.6, 0.016, math.radians(-75))
place("modern_arm_chair_01", -8.7, -9.9, 0.016, math.radians(80))
put("coffee", -9.6, -8.7, 0.016)
put("floorlamp", -11.0, -8.4, 0.0)
point_light("L_floorlamp2", (-11.0, -8.4, 1.45), 40.0, 0.15, K2700)
for (x, y, mid, sc_) in ((-12.6, -10.6, "pachira_aquatica_01", 0.9), (-6.8, -8.2, "potted_plant_01", 1.2), (12.4, -10.6, "pachira_aquatica_01", 0.9)):
    put("pot_big", x, y, 0.0)
    place(mid, x, y, 0.85, 0.7, sc_)

# --- canteiro: árvore + forração densa
def build_tree(name, x, y, z0, height=4.2, crown=1.9, leaves=9000, seed=3, mats=("leaf", "leaf2"), coll="furn", leaf_size=(0.06, 0.1),
               fill=1.0, up=0.35, spread_rng=(0.45, 0.8), cluster=(0.18, 0.3), crown_z=0.22, trunk=0.38):
    """Árvore por código: tronco que se divide, galhos em 3 níveis e folhas em tufos nas pontas."""
    rng = np.random.default_rng(seed)
    bm_w, bm_l = bmesh.new(), bmesh.new()

    def limb(p0, p1, r0, r1, seg=8):
        d = (Vector(p1) - Vector(p0))
        L = d.length
        q = d.to_track_quat("Z", "Y")
        ring0 = [bm_w.verts.new(Vector(p0) + q @ Vector((r0 * math.cos(2 * math.pi * i / seg), r0 * math.sin(2 * math.pi * i / seg), 0))) for i in range(seg)]
        ring1 = [bm_w.verts.new(Vector(p0) + q @ Vector((r1 * math.cos(2 * math.pi * i / seg), r1 * math.sin(2 * math.pi * i / seg), L))) for i in range(seg)]
        for i in range(seg):
            j = (i + 1) % seg
            bm_w.faces.new([ring0[i], ring0[j], ring1[j], ring1[i]])

    tips = []

    def grow(p, d, L, r, depth):
        d = d.normalized()
        end = p + d * L
        mid = p + d * (L * 0.5) + Vector((rng.normal(0, 0.06), rng.normal(0, 0.06), 0))
        limb(p, mid, r, r * 0.85)
        limb(mid, end, r * 0.85, r * 0.7)
        if depth == 0:
            tips.append(end)
            return
        nb = 2 if depth > 1 else int(rng.integers(2, 4))
        for k in range(nb):
            ang = 2 * math.pi * (k / nb) + rng.uniform(-0.6, 0.6)
            spread = rng.uniform(*spread_rng)
            nd = (d * (1 - spread) + Vector((math.cos(ang), math.sin(ang), 0)) * spread + Vector((0, 0, up))).normalized()
            grow(end, nd, L * rng.uniform(0.6, 0.78), r * 0.62, depth - 1)
        if depth <= 1:
            tips.append(end)

    base = Vector((x, y, z0 - 0.05))
    trunk_top = base + Vector((rng.normal(0, 0.08), rng.normal(0, 0.08), height * trunk))
    limb(base, trunk_top, 0.035 * height, 0.026 * height, 12)
    for k in range(3):
        ang = 2 * math.pi * k / 3 + rng.uniform(-0.4, 0.4)
        d = Vector((math.cos(ang) * 0.55, math.sin(ang) * 0.55, 1.0))
        grow(trunk_top, d, height * 0.26, 0.02 * height, 3)
    # copa densa: além das pontas dos galhos, tufos distribuídos num elipsoide irregular
    top_z = max(t.z for t in tips)
    cc = Vector((x, y, top_z - crown * 0.32))
    for _ in range(int(len(tips) * fill)):
        v = Vector(rng.normal(size=3))
        v.normalize()
        tips.append(cc + Vector((v.x * crown * 0.42, v.y * crown * 0.42, v.z * crown * crown_z)) * 1.0
                    + Vector((rng.normal(0, crown * 0.06), rng.normal(0, crown * 0.06), rng.normal(0, crown * 0.05))))
    per = max(30, leaves // max(1, len(tips)))
    for c in tips:
        rr = crown * rng.uniform(*cluster)
        for _ in range(per):
            v = Vector(rng.normal(size=3))
            v.normalize()
            p = c + Vector((v.x, v.y, v.z * 0.7)) * rr * rng.uniform(0.2, 1.0) + Vector((0, 0, rr * 0.25))
            nrm = (v + Vector(rng.normal(scale=0.6, size=3))).normalized()
            t1 = nrm.orthogonal().normalized()
            t2 = nrm.cross(t1)
            s = rng.uniform(*leaf_size)
            a_, b_, c_, d_ = p - t1 * s, p + t2 * s * 0.4, p + t1 * s, p - t2 * s * 0.4
            f = bm_l.faces.new([bm_l.verts.new(a_), bm_l.verts.new(b_), bm_l.verts.new(c_), bm_l.verts.new(d_)])
            f.material_index = 0 if rng.random() < 0.55 else 1
    w = mk(name + "_wood", bm_w, [M["bark"]], coll, smooth=True)
    lv = mk(name + "_leaves", bm_l, [M[mats[0]], M[mats[1]]], coll)
    return w, lv


build_tree("tree", PCX, PCY, 0.5, 4.0, 4.6, 8000 if DRAFT else 26000, 4, leaf_size=(0.05, 0.09), fill=0.25, up=0.12,
           spread_rng=(0.6, 0.95), cluster=(0.12, 0.2))
for k in range(14):
    a = 2 * math.pi * k / 14 + 0.2
    r = 1.45 if k % 2 == 0 else 0.95
    mid = ("shrub_02", "fern_02", "anthurium_botany_01")[k % 3]
    place(mid, PCX + r * math.cos(a), PCY + r * math.sin(a), 0.5, a, (0.9, 0.7, 1.0)[k % 3])

# --- sob o mezanino (fundo): bancada coletiva com pessoas
put("meeting_table", -2.4, 7.0, 0.0, 0.0)
for k, x in enumerate((-4.0, -2.4, -0.8)):
    put("chair", x, 6.2, 0.0, math.pi + 0.1 * k)
    put("chair", x, 7.8, 0.0, 0.05 * k)
person("fig_sit2", -4.0, 6.2, 0.0, 0.0)
for px_ in (-3.6, -1.2):
    bm = bmesh.new()
    add_cyl(bm, px_, 7.0, 2.25, 2.55, 0.32, 48, 0, r_top=0.22)
    add_cyl(bm, px_, 7.0, 2.55, UNDER, 0.004, 6, 0)
    mk("table_pendant", bm, [M["matteblack"]], "furn")
    bm = bmesh.new()
    add_cyl(bm, px_, 7.0, 2.245, 2.25, 0.3, 48, 0)
    mk("table_pendant_dif", bm, [M["globe"]], "led")
    spot(f"S_tpend_{px_}", (px_, 7.0, 2.2), (px_, 7.0, 0.0), 260.0, 70, 0.8, K2700, 0.15)
spot("S_column", (X0 + 0.6, -9.0, 0.05), (X0 + 0.6, -7.2, 6.0), 300.0, 20, 0.6, K2700, 0.03)
person("fig_sit", -0.8, 7.8, 0.0, math.pi, alt=True)
person("fig_stand", 2.6, 6.2, 0.0, math.radians(200))
put("pot", 3.4, 8.6, 0.0)
place("potted_plant_01", 3.4, 8.6, 0.55, 0.0, 1.2)

# --- átrio: pessoas
person("fig_walk", 0.6, -5.2, 0.0, math.radians(170), alt=True)
person("fig_tablet", 3.6, -7.6, 0.0, math.radians(120))
person("fig_stand", 4.3, -7.2, 0.0, math.radians(-70), alt=True)

# --- mezanino: Direção (mesa, cadeiras, pessoas)
for x in (-1.6, -0.5, 0.6, 1.7):
    put("chair", x, 3.25, ML, math.pi)
    put("chair", x, 5.55, ML, 0.0)
person("fig_sit", -0.5, 3.25, ML, 0.0)
person("fig_sit2", 1.7, 5.55, ML, math.pi, alt=True)
person("fig_sit2", -1.6, 5.55, ML, math.pi)
person("fig_stand", 3.0, 7.6, ML, math.radians(200))
put("pot", DX0 + 0.9, DY0 + 1.0, ML)
place("potted_plant_02", DX0 + 0.9, DY0 + 1.0, ML + 0.55, 0.0, 1.1)
put("pot", DX1 - 0.7, DY1 - 0.8, ML)
place("pachira_aquatica_01", DX1 - 0.7, DY1 - 0.8, ML + 0.55, 0.0, 0.9)

# --- mezanino esquerdo: estar (sofá, poltronas, luminária) + plantas no guarda-corpo
make_sofa(-10.0, -2.2, ML, math.radians(180 + 90))
place("modern_arm_chair_01", -8.2, -4.6, ML, math.radians(200))
place("modern_arm_chair_01", -6.9, -3.0, ML, math.radians(250))
put("coffee", -8.6, -2.6, ML)
put("floorlamp", -10.6, -4.8, ML)
point_light("L_mezz_lamp", (-10.6, -4.8, ML + 1.45), 40.0, 0.15, (1.0, 0.6, 0.3))
for (x, y, mid, s) in ((-11.8, 0.8, "potted_plant_02", 1.2), (-13.0, 2.0, "pachira_aquatica_01", 0.9)):
    put("pot", x, y, ML)
    place(mid, x, y, ML + 0.55, 0.5, s)
for i, x in enumerate((-12.6, -10.9, -9.2)):
    workstation(x, 6.4, 0.0, ML, mon=i + 3, lamp=True)
# floreiras ao longo do guarda-corpo (lado de dentro) com plantas variadas
def build_planter_box(bm_):
    add_box(bm_, -1.0, -0.22, 0.0, 1.0, 0.22, 0.5, 0)
    add_box(bm_, -0.96, -0.18, 0.4, 0.96, 0.18, 0.46, 1)
    return [M["oak"], M["soil"]]


proto("planter_box", build_planter_box, 0.01, 2, 0)
for k, (x, y, rz) in enumerate([(-13.0, -5.95, 0.0), (-10.8, -5.95, 0.0), (-8.6, -5.95, 0.0), (-5.25, -3.7, math.pi / 2),
                                (-5.25, -1.5, math.pi / 2), (9.4, -5.05, 0.0), (11.6, -5.05, 0.0), (6.85, -2.4, math.pi / 2)]):
    put("planter_box", x, y, ML, rz)
    for j, d in enumerate((-0.6, 0.0, 0.6)):
        px_, py_ = (x + d, y) if rz == 0.0 else (x, y + d)
        mid, sc_ = (("fern_02", 0.8), ("shrub_02", 0.42), ("anthurium_botany_01", 1.1))[(k + j) % 3]
        place(mid, px_, py_, ML + 0.45, k + j * 1.7, sc_)
# mesas de trabalho acesas na ala direita do mezanino
for i, x in enumerate((9.0, 10.6, 12.2)):
    workstation(x, 1.2, math.pi, ML, mon=7 + i, lamp=True)
seat_person(SEATS[-1])
seat_person(SEATS[-3], alt=True)
# ripado de madeira nas paredes do andar de cima (lateral esquerda e fundo atrás da Direção) e no térreo da frente
bm = bmesh.new()
slats(bm, X0 + 0.03, 9.8, X0 + 0.03, -12.3, ML, H_CEIL - 0.8, mi=0, back_mi=1)
slats(bm, X0 + 0.03, -7.4, X0 + 0.03, -12.3, 0.0, ML - 0.2, mi=0, back_mi=1)
slats(bm, 1.0, Y1 - 0.03, -3.4, Y1 - 0.03, ML, H_CEIL - 0.8, mi=0, back_mi=1)
mk("upper_slatwalls", bm, [M["walnut"], M["matteblack"]])
for k, yy in enumerate(np.arange(-11.0, 9.5, 3.4)):
    spot(f"S_lwall_{k}", (X0 + 0.7, yy, H_CEIL - 0.85), (X0 + 0.05, yy, ML + 0.6), 260.0, 45, 0.9, K2700, 0.03)
for k, xx in enumerate((-2.4, -0.2)):
    spot(f"S_bwall_{k}", (xx, Y1 - 0.7, H_CEIL - 0.85), (xx, Y1 - 0.05, ML + 0.6), 220.0, 45, 0.9, K2700, 0.03)
seat_person(SEATS[-2], alt=True)
# mezanino direito: estar junto à chegada da escada
make_sofa(11.8, 6.5, ML, math.radians(0))
place("modern_arm_chair_01", 9.6, 5.0, ML, math.radians(-60))
put("coffee", 11.3, 5.0, ML)
for (x, y, mid, s) in ((13.2, -4.6, "potted_plant_02", 1.2), (7.3, -4.4, "potted_plant_01", 1.1), (13.0, 1.5, "pachira_aquatica_01", 0.9),
                       (7.2, 3.0, "potted_plant_02", 1.1)):
    put("pot", x, y, ML)
    place(mid, x, y, ML + 0.55, 0.7, s)
person("fig_stand", 9.0, -1.0, ML, math.radians(100), alt=True)

# ================================================================ texto: logotipo, placas e totem
FONT = None
for fp in ("/usr/share/fonts/truetype/crosextra/Carlito-Regular.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
    if os.path.exists(fp):
        FONT = bpy.data.fonts.load(fp, check_existing=True)
        break
FONT_B = None
for fp in ("/usr/share/fonts/truetype/crosextra/Carlito-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
    if os.path.exists(fp):
        FONT_B = bpy.data.fonts.load(fp, check_existing=True)
        break


def text_obj(body_, x, y, z, size, rot_z=0.0, mat=None, align="LEFT", name="txt", bold=False, extrude=0.0):
    cu = bpy.data.curves.new(name, "FONT")
    cu.body = body_
    cu.size = size
    cu.align_x = align
    cu.extrude = extrude
    if FONT:
        cu.font = FONT_B if (bold and FONT_B) else FONT
    o = bpy.data.objects.new(name, cu)
    o.location = (x, y, z)
    o.rotation_euler = (math.pi / 2, 0, rot_z)
    o.data.materials.append(mat or M["signtxt"])
    COLL["text"].objects.link(o)
    return o


# logotipo na parede de concreto do fundo, no andar de cima (com o ícone de camadas)
LOGO_X, LOGO_Z = -12.6, 6.0
text_obj("AI Office", LOGO_X + 1.2, Y1 - 0.02, LOGO_Z - 0.3, 0.78, 0.0, M["logo"], "LEFT", "txt_logo", extrude=0.01)
bm = bmesh.new()
for k in range(3):
    cz = LOGO_Z + 0.45 - k * 0.32
    rh = [(LOGO_X, cz + 0.32), (LOGO_X + 0.62, cz), (LOGO_X, cz - 0.32), (LOGO_X - 0.62, cz)]
    for i in range(4):
        (ax_, az_), (bx_, bz_) = rh[i], rh[(i + 1) % 4]
        L = math.hypot(bx_ - ax_, bz_ - az_)
        nx_, nz_ = -(bz_ - az_) / L * 0.03, (bx_ - ax_) / L * 0.03
        vs = [bm.verts.new((ax_ - nx_, Y1 - 0.03, az_ - nz_)), bm.verts.new((bx_ - nx_, Y1 - 0.03, bz_ - nz_)),
              bm.verts.new((bx_ + nx_, Y1 - 0.03, bz_ + nz_)), bm.verts.new((ax_ + nx_, Y1 - 0.03, az_ + nz_))]
        bm.faces.new(vs)
mk("logo_icon", bm, [M["logo"]], "text")
area_light("L_logo_glow", (LOGO_X + 4.5, Y1 - 0.4, LOGO_Z), 7.0, 1.4, 60.0, (1.0, 0.85, 0.7), (math.radians(-90), 0, 0))


def sign(label, sub, x, y, z, rz, w=2.6):
    """Placa escura com texto claro (fica junto ao vidro, do lado de fora)."""
    bm_ = bmesh.new()
    add_box(bm_, -w / 2, -0.02, -0.34, w / 2, 0.0, 0.34)
    sp = mk("sign_" + label[:6], bm_, [M["totem"]], "text")
    sp.location = (x, y, z)
    sp.rotation_euler = (0, 0, rz)
    fx, fy = math.sin(rz) * 0.025, -math.cos(rz) * 0.025
    ox, oy = math.cos(rz), math.sin(rz)
    text_obj(label, x + fx - ox * (w / 2 - 0.25), y + fy - oy * (w / 2 - 0.25), z - (0.02 if sub else 0.09), 0.24, rz, M["signtxt"], "LEFT", "txt_" + label[:6], bold=True)
    if sub:
        text_obj(sub, x + fx - ox * (w / 2 - 0.25), y + fy - oy * (w / 2 - 0.25), z - 0.24, 0.13, rz, M["signtxt"], "LEFT", "txts_" + label[:6])


sign("Automação & Tecnologia", "", -9.3, -6.05, 2.75, 0.0, 3.4)
sign("Dados & IA", "", 9.9, -5.15, 2.75, 0.0, 2.0)
sign("Direção", "Fundadores · Chief of Staff", -0.6, DY0 - 0.05, ML + 2.65, 0.0, 2.8)
# totem "Departamentos"
TF = TOTEM[1] - 0.085
text_obj("Departamentos", TOTEM[0] - 0.5, TF, 1.92, 0.12, 0.0, M["signtxt"], "LEFT", "txt_totem", bold=True)
bm = bmesh.new()
add_box(bm, TOTEM[0] - 0.5, TF - 0.002, 1.84, TOTEM[0] + 0.5, TF, 1.845)
for k, wname in enumerate(["Direção", "Gestão & Operações", "Automação & Tecnologia", "Estratégia & Inteligência", "Dados & IA", "Marketing & Growth"]):
    zz = 1.66 - k * 0.2
    text_obj(wname, TOTEM[0] - 0.38, TF, zz, 0.075, 0.0, M["signtxt"], "LEFT", f"txt_totem_{k}")
    add_box(bm, TOTEM[0] - 0.5, TF - 0.002, zz - 0.006, TOTEM[0] - 0.44, TF, zz + 0.054)
    add_box(bm, TOTEM[0] + 0.42, TF - 0.002, zz + 0.0, TOTEM[0] + 0.45, TF, zz + 0.05)
mk("totem_marks", bm, [M["signtxt"]], "text")

# ================================================================ EXTERIOR: jardim noturno com árvores e luz de paisagismo (sem foto)
log("exterior")
bm = bmesh.new()
bm.faces.new([bm.verts.new(v) for v in [(-90, -90, -0.03), (90, -90, -0.03), (90, 90, -0.03), (-90, 90, -0.03)]])
mk("ext_grass", bm, [M["grass"]], "ext")
bm = bmesh.new()
add_box(bm, X0 - 3.0, Y0 - 3.0, -0.04, X1 + 3.0, Y1 + 3.0, -0.012)          # calçada de concreto ao redor do prédio
mk("ext_paving", bm, [M["paving"]], "ext")
bm = bmesh.new()                                                           # caminho até o pátio dos fundos
add_box(bm, 4.0, Y1 + 3.0, -0.04, 6.0, Y1 + 22.0, -0.012)
add_box(bm, X1 + 3.0, -2.0, -0.04, X1 + 22.0, 0.0, -0.012)
mk("ext_paths", bm, [M["paving"]], "ext")
bm = bmesh.new()                                                           # sebes baixas
for (ax_, ay_, bx_, by_) in ((X0 - 3.6, Y1 + 3.6, 3.4, Y1 + 4.4), (6.6, Y1 + 3.6, X1 + 3.6, Y1 + 4.4),
                             (X1 + 3.6, -12.0, X1 + 4.4, -2.6), (X1 + 3.6, 0.6, X1 + 4.4, Y1 + 4.4),
                             (X0 - 4.4, Y0 - 3.6, X0 - 3.6, Y1 + 4.4), (X0 - 3.6, Y0 - 4.4, X1 + 4.4, Y0 - 3.6)):
    add_box(bm, ax_, ay_, 0.0, bx_, by_, 0.75)
hedge = mk("ext_hedges", bm, [M["hedge"]], "ext")
bevel(hedge, 0.12, 3)
EXT_TREES = [(18.0, -6.0, 6.5, 3.6), (18.5, 6.0, 7.0, 3.8), (6.0, 14.5, 6.0, 3.4), (-9.0, 17.5, 6.5, 3.6), (-2.0, 19.0, 7.5, 4.2), (9.5, 16.5, 6.0, 3.4), (16.0, 21.0, 8.0, 4.4),
             (21.0, 12.0, 7.0, 3.8), (22.0, 3.5, 6.0, 3.4), (21.5, -6.5, 7.5, 4.0), (19.5, 15.5, 5.5, 3.2),
             (2.5, 24.0, 8.5, 4.6), (-15.0, 22.0, 7.0, 4.0), (-20.0, 6.0, 7.0, 3.8), (-20.0, -10.0, 6.5, 3.6),
             (26.0, -16.0, 7.0, 3.8), (0.0, -24.0, 7.0, 3.8), (-12.0, -24.5, 6.5, 3.5), (12.0, -24.0, 6.5, 3.5),
             (28.0, 24.0, 8.0, 4.4), (-26.0, 26.0, 8.0, 4.4)]
for k, (tx, ty, th, cr) in enumerate(EXT_TREES):
    build_tree(f"ext_tree_{k}", tx, ty, 0.0, th, cr, 8000 if DRAFT else 50000, 20 + k, ("leaf_ext", "leaf"), "ext", (0.11, 0.19),
               fill=0.9, cluster=(0.2, 0.32), up=0.6, spread_rng=(0.3, 0.6), crown_z=0.5, trunk=0.28)
    if k < 12:
        for j in range(2):
            a = 2 * math.pi * j / 2 + k
            spot(f"S_ext_up_{k}_{j}", (tx + 0.8 * math.cos(a), ty + 0.8 * math.sin(a), 0.1), (tx, ty, th * 0.7), 1600.0, 50, 0.8, K2700, 0.05)
bm = bmesh.new()
BOLL = [(5.0 + dx, Y1 + 6 + i * 3.2) for i in range(5) for dx in (-1.3, 1.3)] + \
       [(X1 + 6 + i * 3.2, -1.0 + dy) for i in range(5) for dy in (-1.3, 1.3)]
for k, (bx_, by_) in enumerate(BOLL):
    add_cyl(bm, bx_, by_, 0.0, 0.7, 0.07, 16)
    point_light(f"L_boll_{k}", (bx_, by_, 0.6), 6.0, 0.05, K2700)
for (bx_, by_) in [(x, Y1 + 2.2) for x in np.arange(-12.0, 14.0, 4.0)] + [(X1 + 2.2, y) for y in np.arange(-14.0, 10.0, 4.0)] + \
                  [(X0 - 2.2, y) for y in np.arange(-14.0, 10.0, 4.0)] + [(x, Y0 - 2.2) for x in np.arange(-12.0, 14.0, 4.0)]:
    add_cyl(bm, bx_, by_, 0.0, 0.7, 0.07, 16)
    point_light(f"L_bollp_{bx_:.0f}_{by_:.0f}", (bx_, by_, 0.6), 8.0, 0.05, K2700)
    BOLL.append((bx_, by_))
mk("ext_bollards", bm, [M["matteblack"]], "ext")
for k, (gx, gy) in enumerate([(-6.0, 15.5), (10.0, 14.0), (19.0, 8.0), (19.0, -4.0), (-19.0, 0.0), (0.0, -18.5), (-18.0, 14.0), (18.0, -15.0)]):
    spot(f"S_lawn_{k}", (gx, gy, 5.0), (gx, gy, 0.0), 900.0, 70, 0.9, K3000, 0.3)
moon = bpy.data.lights.new("moon", "SUN")
moon.energy = 0.7
moon.color = (0.55, 0.68, 1.0)
moon.angle = math.radians(1.0)
mo = bpy.data.objects.new("moon", moon)
mo.rotation_euler = (math.radians(50), 0, math.radians(-30))
COLL["lights"].objects.link(mo)
bm = bmesh.new()
for (bx_, by_) in BOLL:
    add_cyl(bm, bx_, by_, 0.55, 0.62, 0.071, 16)
mk("ext_bollard_lamps", bm, [M["bollard"]], "ext")
# céu noturno discreto (gradiente escuro, sem foto) + linha de árvores distante
world = bpy.data.worlds.new("W")
SCN.world = world
try:
    world.use_nodes = True
except Exception:
    pass
wn = world.node_tree
wn.nodes.clear()
tc = wn.nodes.new("ShaderNodeTexCoord")
sep = wn.nodes.new("ShaderNodeSeparateXYZ")
wn.links.new(tc.outputs["Generated"], sep.inputs[0])
ramp = wn.nodes.new("ShaderNodeValToRGB")
ramp.color_ramp.elements[0].position = 0.0
ramp.color_ramp.elements[0].color = (0.010, 0.012, 0.020, 1)
ramp.color_ramp.elements[1].position = 0.35
ramp.color_ramp.elements[1].color = (0.0025, 0.0035, 0.008, 1)
wn.links.new(sep.outputs["Z"], ramp.inputs[0])
bg = wn.nodes.new("ShaderNodeBackground")
bg.inputs["Strength"].default_value = 1.0
wo = wn.nodes.new("ShaderNodeOutputWorld")
wn.links.new(ramp.outputs[0], bg.inputs[0])
wn.links.new(bg.outputs[0], wo.inputs[0])
bm = bmesh.new()                                                            # massa de árvores distante (silhueta)
rngf = np.random.default_rng(9)
for k in range(140):
    a = 2 * math.pi * k / 140
    r = rngf.uniform(48, 60)
    cx, cy = r * math.cos(a), r * math.sin(a)
    h = rngf.uniform(6, 13)
    add_cyl(bm, cx, cy, 0.0, h, rngf.uniform(2.5, 4.5), 10, 0, r_top=rngf.uniform(0.8, 2.0))
far = mk("ext_far_trees", bm, [flat("M_far_trees", srgb2lin((9, 13, 8)), 0.9)], "ext")

# focos do forro sobre as alas do mezanino (estar e mesas acesos, como no alvo)
for k, (tx, ty) in enumerate([(-10.0, -2.5), (-8.0, -4.6), (-11.0, 6.4), (11.5, 5.5), (10.0, -2.0), (12.0, 1.0), (-12.5, 1.5)]):
    spot(f"S_mezz_{k}", (tx, ty, H_CEIL - 0.75), (tx, ty, ML), 420.0, 40, 0.8, K3000, 0.05)

# brilho (bloom) suave na composição, como em fotografia noturna
SCN.render.use_compositing = True
try:
    SCN.render.compositor_device = "CPU"
except Exception:
    pass
_ng = bpy.data.node_groups.new("comp", "CompositorNodeTree")
SCN.compositing_node_group = _ng
_rl = _ng.nodes.new("CompositorNodeRLayers")
_gl = _ng.nodes.new("CompositorNodeGlare")
_gl.inputs["Type"].default_value = "Bloom"
_gl.inputs["Quality"].default_value = "High"
_gl.inputs["Threshold"].default_value = 1.5
_gl.inputs["Strength"].default_value = 0.12
_gl.inputs["Size"].default_value = 0.5
_ng.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
_go = _ng.nodes.new("NodeGroupOutput")
_ng.links.new(_rl.outputs["Image"], _gl.inputs["Image"])
_ng.links.new(_gl.outputs[0], _go.inputs[0])

# ================================================================ atmosfera "blue hour" (T-0023)
# Só roda com --mood bluehour; com --mood night (padrão) a cena acima fica exatamente como na r2.
# Ideia: fim de tarde com o sol logo abaixo do horizonte. A luz natural azul entra pelas fachadas
# de vidro e ilumina teto, mezanino e fundo das salas; a luz quente interna (2700-3300 K) vira
# acento. Cores de luz passam a ser de corpo negro de verdade, e o balanço de branco da câmera
# (~4300 K) deixa o quente dourado (não laranja) e o azul frio.
BH = {
    "wb": 4500.0,             # balanço de branco da câmera (K)
    "sun_elev": -3.0,         # graus (sol abaixo do horizonte)
    "sun_rot": 30.0,          # graus (+ gira de +Y para +X): brilho pêssego no fundo/direita
    "sky": 4.0,               # intensidade do céu procedural
    "win_k": 10000.0,          # temperatura da luz das janelas (K)
    "win": 800.0,             # potência dos painéis de janela (W por 40 m²)
    "win_up": 0.5,            # fator do painel do andar de cima (é o que mais lava o forro)
    "up_k": 4800.0,           # luz rebatida no forro (K)
    "up": 10.0,              # potência de cada uplight do forro (W)
    "warm": 1.15,              # escala geral das luzes quentes internas
    "fill": 0.0,               # preenchimentos dourados sobre o átrio (achatavam o centro: v2 quase sem eles)
    "fill_low": 1.6,          # preenchimentos sob a laje (fundo das alas e lado esquerdo da sala legíveis)
    "pool": 5.0,              # poças de luz quente no piso do átrio (profundidade e contraste)
    "cove": 0.55,             # sanca sob a borda da laje (lavava o piso do átrio por igual)
    "mezz": 2.4,              # focos sobre as alas do mezanino
    "back": 1400.0,           # preenchimento quente do fundo sob a laje (W por painel)
    "under": 2.2,             # downlights e ripado sob o mezanino
    "ext": 0.3,               # escala dos uplights e focos do jardim
    "led": 0.55,              # brilho dos LEDs aparentes (mais baixo: ficam dourados, não brancos)
    "dir": 4.0,               # reforço dos acentos da Direção: pendente, estante, ripado ("joia" dourada)
    "dir_k": 2500.0,          # temperatura da Direção (mais dourada que o resto)
    "dir_fill": 0.4,          # luz geral da Direção (mais baixa: o vidro não fica branco/lavado)
    "floor_rough": (0.035, 0.07),   # piso mais polido (reflexos mais fortes); r2: 0,07-0,12
}
BH_EXPO = {"ref": 0.95, "over": 2.3, "room": 0.3, "dir": 0.9, "walk": 0.75}
# ajustes só de câmera (a luz da cena é a mesma): balanço de branco e quanto do céu aparece na visão geral
BH_CAM = {"over": {"wb": 4800.0, "sky": 0.5}}
# plantas sem função (fileiras da frente, floreiras do guarda-corpo, vasos soltos): saem no blue hour.
# Ficam a árvore central com o canteiro, o estar, os vasos grandes dos cantos e poucas plantas de propósito.
BH_PLANT_IDS = {"shrub_02", "fern_02", "anthurium_botany_01", "potted_plant_01", "potted_plant_02",
                "pachira_aquatica_01", "calathea_orbifolia_01", "pot", "pot_big", "pot_light"}
BH_PLANT_DROP_XY = [(-6.2, 1.0), (7.8, -4.3), (-6.0, -9.4), (5.0, -6.6), (3.4, -3.6), (-6.8, -8.2), (3.4, 8.6),
                    (DX0 + 0.9, DY0 + 1.0), (-11.8, 0.8),
                    (DX1 - 0.7, DY1 - 0.8)]   # E5a: pachira do canto da Direção (vaso atrás do vidro curvo, planta "flutuando")
# temperatura de cada emissor aparente (K); o resto é classificado pela cor original
BH_EMIT_K = {"E_led_warm": 2850, "E_led_soft": 3000, "E_led_hot": 2700, "E_linear": 3000, "E_globe": 2900,
             "E_logo": 4800, "E_signtxt": 5200, "E_bollard": 2700, "E_pendant": 2500, "E_lampshade": 2700}
BH_EMIT_X = {"E_pendant": 2.2}            # emissores reforçados (pendente da Direção)
BH_BG = []
# Luz FINAL do projeto (T-0027): base = parâmetros da blue hour v1 (commit 23c3721) + o melhor da v2, em dose menor.
# O que vem da v1: janelas 1100 W, uplights do forro 25 W, preenchimentos dourados do átrio a 35%, sanca quase
# inteira, exposições e a visão geral em corte com o céu entrando (sem a troca de balanço de branco/céu da v2).
# O que vem da v2: piso mais polido, poças quentes no átrio, Direção "joia" dourada, lado esquerdo legível, menos plantas.
BH_FINAL = {
    "win": 1100.0, "up": 25.0, "fill": 0.35,           # v1
    "cove": 0.85,             # sanca: v1 1,0 · v2 0,55
    "pool": 3.2,              # poças de luz quente no piso do átrio: v1 1 · v2 5
    "fill_low": 1.0,          # preenchimentos sob a laje: v1 0,35 · v2 1,6
    "mezz": 1.7,              # focos do mezanino: v1 1 · v2 2,4
    "under": 1.6,             # downlights e ripado sob o mezanino: v1 1 · v2 2,2
    "back": 900.0,            # preenchimento quente no fundo sob a laje: v1 0 · v2 1400 W
    "dir": 4.0, "dir_k": 2500.0, "dir_fill": 0.55,      # Direção: acentos da v2, luz geral um pouco acima da v2
    "floor_rough": (0.035, 0.07),                       # piso da v2
}
BH_EXPO_FINAL = {"ref": 0.95, "over": 1.5, "room": 0.25, "dir": 0.9, "walk": 0.75, "pilot": 0.35, "furn_a": 0.8,
                 "furn_b": 0.6}
SKY_VEIL = 0.3                # visão geral: fração do céu barrada por um véu invisível sobre o corte (tira o lilás forte)
if FINAL:
    BH.update(BH_FINAL)
    BH_EXPO = BH_EXPO_FINAL
    BH_CAM = {}


def _lum(c):
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _kelvin_of(c):
    """Classifica uma cor de luz 'já balanceada' da r2 numa temperatura de corpo negro."""
    g = c[1] / max(c[0], 1e-6)
    return 2700 if g < 0.55 else 2850 if g < 0.62 else 3000 if g < 0.70 else 4000


def apply_bluehour():
    log("atmosfera: blue hour")
    vs = SCN.view_settings
    vs.use_white_balance = True
    vs.white_balance_temperature = BH["wb"]
    # luzes existentes: corpo negro + nova hierarquia (o quente é acento, não a luz toda)
    for ob in [o for o in bpy.data.objects if o.type == "LIGHT"]:
        ld, nm = ob.data, ob.name
        if nm == "moon":
            ld.energy = 0.0                                   # sem lua: o céu ilumina o exterior
            continue
        old = tuple(ld.color)
        k = _kelvin_of(old)
        scale = BH["warm"]
        if nm.startswith("L_fill_low_"):
            scale = BH["fill_low"] if ob.location.z < ML else BH["fill"]     # só os de baixo da laje
        elif nm.startswith("S_mezz_"):
            scale = BH["warm"] * BH["mezz"]
        elif nm.startswith("L_fill_"):
            scale = BH["fill"]
        elif nm.startswith(("L_cove_", "S_tree_up_")):
            scale = BH["warm"] * BH["cove"]
        elif nm.startswith("S_pool_"):
            scale = BH["warm"] * BH["pool"]
        elif nm.startswith(("S_dl_", "S_slat_")):
            scale = BH["warm"] * BH["under"]
        elif nm.startswith(("S_ext_up_", "S_lawn_")):
            scale = BH["ext"]
        elif nm.startswith(("L_boll", "L_bollp")):
            scale = 0.6
        elif nm.startswith(("L_dir_fill", "L_dir_front")):
            scale = BH["warm"] * BH["dir_fill"]
            k = BH["dir_k"]
        elif nm.startswith(("L_pendant", "L_dir_", "S_dir_wall_", "L_shelf_")):
            scale = BH["warm"] * BH["dir"]                    # Direção continua como destaque
            k = BH["dir_k"]
        ld.color = (1.0, 1.0, 1.0)
        ld.use_temperature = True
        ld.temperature = k
        ld.energy *= scale * _lum(old)
    # emissores aparentes (LEDs, difusores, globo, letreiros)
    for m in bpy.data.materials:
        if not m.name.startswith("E_") or not m.node_tree:
            continue
        em = next((n for n in m.node_tree.nodes if n.type == "EMISSION"), None)
        if em is None:
            continue
        old = tuple(em.inputs["Color"].default_value)[:3]
        bb = m.node_tree.nodes.new("ShaderNodeBlackbody")
        bb.inputs["Temperature"].default_value = BH_EMIT_K.get(m.name, _kelvin_of(old))
        m.node_tree.links.new(bb.outputs[0], em.inputs["Color"])
        em.inputs["Strength"].default_value *= _lum(old) * (BH["led"] if m.name.startswith(("E_led", "E_linear")) else 1.0) \
            * BH_EMIT_X.get(m.name, 1.0)
    # piso mais polido: rugosidade do porcelanato (o nó que mapeia o ruído para 0,07-0,12)
    for n in M["floor"].node_tree.nodes:
        if n.type == "MAP_RANGE" and abs(n.inputs["To Min"].default_value - 0.07) < 1e-6:
            n.inputs["To Min"].default_value, n.inputs["To Max"].default_value = BH["floor_rough"]
    # plantas: menos e com propósito (arquitetura, mobiliário e pessoas são os protagonistas)
    drop = []
    for o in COLL["furn"].objects:
        base = o.name.split(".")[0]
        x, y, z = o.location
        if base in ("front_planters", "planter_box"):
            drop.append(o)
        elif base in BH_PLANT_IDS and (abs(y - (Y0 + 0.55)) < 0.05 and abs(z - 0.5) < 0.01         # fileira da frente
                                       or abs(z - (ML + 0.45)) < 0.01                             # floreiras do guarda-corpo
                                       or any(abs(x - dx) < 0.05 and abs(y - dy) < 0.05 for dx, dy in BH_PLANT_DROP_XY)):
            drop.append(o)
    log(f"  plantas removidas: {len(drop)}")
    for o in drop:
        bpy.data.objects.remove(o, do_unlink=True)
    # céu procedural de crepúsculo (sem foto): azul profundo em cima, pêssego no horizonte
    wn_ = SCN.world.node_tree
    wn_.nodes.clear()
    sky = wn_.nodes.new("ShaderNodeTexSky")
    sky.sky_type = "MULTIPLE_SCATTERING"
    sky.sun_disc = False
    sky.sun_elevation = math.radians(BH["sun_elev"])
    sky.sun_rotation = math.radians(BH["sun_rot"])
    bg_ = wn_.nodes.new("ShaderNodeBackground")
    bg_.inputs["Strength"].default_value = BH["sky"]
    BH_BG.append(bg_)
    wo_ = wn_.nodes.new("ShaderNodeOutputWorld")
    wn_.links.new(sky.outputs[0], bg_.inputs[0])
    wn_.links.new(bg_.outputs[0], wo_.inputs[0])
    bpy.data.objects["ext_far_trees"].data.materials[0].node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = \
        (*srgb2lin((22, 30, 26)), 1)                         # silhueta distante legível no crepúsculo

    # luz natural pelas fachadas de vidro: painéis de área logo atrás do vidro, voltados para dentro
    def window(name, loc, sx, sy, rot, f):
        ob = area_light(name, loc, sx, sy, BH["win"] * f * sx * sy / 40.0, (1.0, 1.0, 1.0), rot, math.radians(100))
        ob.data.use_temperature = True
        ob.data.temperature = BH["win_k"]
        return ob

    for zc, hz, f in ((UNDER / 2, UNDER - 0.2, 1.0), ((ML + H_CEIL) / 2, H_CEIL - ML - 0.3, BH["win_up"])):
        window(f"L_win_back_{zc:.1f}", ((1.0 + X1) / 2, Y1 - 0.15, zc), X1 - 1.4, hz, (math.radians(-90), 0, 0), f)
        window(f"L_win_side_{zc:.1f}", (X1 - 0.15, (-9.0 + Y1) / 2, zc), hz, Y1 + 9.0 - 0.4, (0, math.radians(90), 0), f)
    # fundo sob a laje (atrás da sala de Automação): luz indireta quente, para não virar um buraco escuro
    for k, fx in enumerate((-10.5, -5.0)):
        ob = area_light(f"L_bh_back_{k}", (fx, 6.0, UNDER - 0.05), 5.0, 6.0, BH["back"], (1.0, 1.0, 1.0), spread=math.radians(150))
        ob.data.use_temperature = True
        ob.data.temperature = 3000
    # forro: luz rebatida suave (uplights invisíveis), para vigas e forro aparecerem
    for x in (-9.0, -3.0, 3.0, 9.0):
        for y in (-9.0, -3.5, 2.0, 7.0):
            ob = area_light(f"L_up_{x:.0f}_{y:.0f}", (x, y, H_CEIL - 1.2), 4.0, 4.0, BH["up"], (1.0, 1.0, 1.0),
                            (math.pi, 0, 0), math.radians(160))
            ob.data.use_temperature = True
            ob.data.temperature = BH["up_k"]


if MOOD in ("bluehour", "final"):
    apply_bluehour()
VEIL = None
if FINAL:
    # véu sobre o corte da visão geral: não aparece para a câmera nem nos reflexos; só barra parte do céu
    _vm = new_mat("M_sky_veil")
    _vn = _vm.node_tree
    _vp = principled(_vm)
    _vp.inputs["Base Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    _vp.inputs["Roughness"].default_value = 1.0
    _vp.inputs["Alpha"].default_value = SKY_VEIL
    VEIL = box_obj("sky_veil", X0 - 1.0, Y0 - 1.0, H_CEIL + 0.4, X1 + 1.0, Y1 + 1.0, H_CEIL + 0.41, _vm, "misc")
    VEIL.visible_camera = VEIL.visible_glossy = VEIL.visible_transmission = False


# ================================================================ câmeras e render
def camera(name, loc, target, vfov_deg=50.0, lens_shift_y=0.0):
    cd = bpy.data.cameras.new(name)
    cd.sensor_fit = "VERTICAL"
    cd.angle_y = math.radians(vfov_deg)
    cd.clip_start = 0.05
    cd.clip_end = 400
    cd.shift_y = lens_shift_y
    co = bpy.data.objects.new(name, cd)
    co.location = loc
    COLL["misc"].objects.link(co)
    co.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    return co


CAMS = {
    # chave: (câmera, arquivo, corte sem forro, exposição base)
    "ref": (camera("ref", (0.0, -16.6, 5.0), (1.0, 2.0, 5.0), 46.0, -0.21), "alvo-angulo.png", False, 1.2),
    "over": (camera("over", (-8.0, -37.0, 29.0), (0.5, -1.0, 0.0), 42.0), "visao-geral.png", True, 1.7),
    "room": (camera("room", (-13.2, -4.1, 1.62), (-6.4, -0.6, 1.05), 56.0), "sala.png", False, -0.05),
    "dir": (camera("dir", (0.6, -4.0, 6.0), (0.2, 7.0, 5.4), 50.0), "debug-direcao.png", False, 1.0),
    "walk": (camera("walk", (-1.6, -11.4, 1.65), (4.6, 0.6, 2.2), 58.0), "andar.png", False, 0.9),
    # T-0027: piloto de funcionários e close dos móveis (furn_a + furn_b viram moveis-close.png)
    "pilot": (camera("pilot", (-13.3, -4.55, 1.62), (-8.9, -2.25, 1.0), 40.0), "piloto-close.png", False, 0.25),
    "furn_a": (camera("furn_a", (-11.85, -4.45, 1.0), (-12.75, -3.3, 0.5), 52.0), "moveis-a.png", False, 0.25),
    "furn_b": (camera("furn_b", (-5.1, -8.9, 1.15), (-2.8, -6.2, 0.45), 44.0), "moveis-b.png", False, 0.75),
}


def render(key, w, samples):
    cam, fname, cutaway, expo = CAMS[key]
    if MOOD in ("bluehour", "final"):
        expo = BH_EXPO[key]
    fname = args.prefix + fname
    SCN.view_settings.exposure = expo + args.exposure
    SCN.camera = cam
    SCN.render.resolution_x, SCN.render.resolution_y, SCN.render.resolution_percentage = w, round(w * 9 / 16), 100
    if key.startswith("furn_"):              # os dois closes de móveis viram uma imagem 16:9 lado a lado
        SCN.render.resolution_x = w // 2
    SCN.cycles.samples = samples
    SCN.cycles.use_denoising = True
    SCN.cycles.denoiser = "OPENIMAGEDENOISE"
    SCN.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    SCN.cycles.denoising_prefilter = "ACCURATE"
    COLL["ceil"].hide_render = cutaway
    COLL["front"].hide_render = cutaway or key == "ref"
    if MOOD == "bluehour":
        # Parede da frente (alvo e visão geral) e forro (visão geral) somem só para a câmera, mas continuam
        # barrando o céu: a luz do interior é a mesma nas 4 câmeras (sem o céu "inundando" o corte).
        COLL["ceil"].hide_render = COLL["front"].hide_render = False
        for o in COLL["front"].objects:
            o.visible_camera = o.visible_glossy = o.visible_transmission = key not in ("ref", "over")
        for o in COLL["ceil"].objects:
            o.visible_camera = key != "over"
        cam_adj = BH_CAM.get(key, {})
        SCN.view_settings.white_balance_temperature = cam_adj.get("wb", BH["wb"])
        BH_BG[0].inputs["Strength"].default_value = BH["sky"] * cam_adj.get("sky", 1.0)
    elif FINAL:
        # luz da v1: visão geral em corte (forro e fachada da frente fora do render), céu entrando, com o véu
        if key == "ref":
            COLL["front"].hide_render = False
        for o in COLL["front"].objects:
            o.visible_camera = o.visible_glossy = o.visible_transmission = key != "ref"
        VEIL.hide_render = key != "over"
    SCN.render.image_settings.file_format = "PNG"
    SCN.render.filepath = os.path.join(OUT, fname)
    t = time.time()
    bpy.ops.render.render(write_still=True)
    log(f"render {fname} {w}px {samples}spp em {time.time() - t:.0f}s")


for _k, _o in LIB.items():
    log(f"  modelo {_k}: altura {max(v.co.z for v in _o.data.vertices):.2f} m")
log(f"cena pronta: {len(bpy.data.objects)} objetos, {len([o for o in bpy.data.objects if o.type == 'LIGHT'])} luzes")
if args.save_blend:
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(args.save_blend))
for key in [k.strip() for k in args.cams.split(",") if k.strip()]:
    render(key, args.width, args.samples)
log("fim")
