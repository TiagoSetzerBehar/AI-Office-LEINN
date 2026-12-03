"""Volumetria da sede completa (E4, tarefa ai-office/T-0029): lê o layout.json gerado por src/tools/hq-layout.js
e renderiza uma vista de cima, barata (Cycles em CPU, poucas amostras + OIDN). Material neutro e luz de blue hour,
só para entender o tamanho e a organização. Não faz parte do pipeline do trecho (build_phase1b.py).

Uso (Python com o módulo bpy):
  node src/tools/hq-layout.js --out office/views/prototype/phase1b/hq/layout.json
  $PY office/views/build3d/hq_massing.py --layout office/views/prototype/phase1b/hq/layout.json \
      --out office/businesses/<id>/deliverables/T-0029/visao-geral.png --width 1600 --samples 48
"""
import argparse
import json
import math
import os
import sys
import time

import bpy  # noqa: I001  (bpy precisa vir antes de bmesh/mathutils)
import bmesh
from mathutils import Vector

ap = argparse.ArgumentParser()
ap.add_argument("--layout", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--width", type=int, default=1600)
ap.add_argument("--height", type=int, default=0, help="padrão: largura × 0,62")
ap.add_argument("--samples", type=int, default=48)
ap.add_argument("--cam", default="over", choices=["over", "top"])
args = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])

T0 = time.time()
L = json.load(open(args.layout, encoding="utf-8"))
P = L["params"]
H = P["heights"]
WALL_H = H["partitions"]      # divisórias das salas
SLAB = H["wingSlab"]          # altura da fachada das alas
ATRIUM = H["atrium"]

# ---------------------------------------------------------------- cena limpa
bpy.ops.wm.read_factory_settings(use_empty=True)
SCN = bpy.context.scene
SCN.render.engine = "CYCLES"
SCN.cycles.device = "CPU"
SCN.cycles.samples = args.samples
SCN.cycles.use_denoising = True
try:
    SCN.cycles.denoiser = "OPENIMAGEDENOISE"
except TypeError:
    pass
SCN.cycles.max_bounces = 4
SCN.render.resolution_x = args.width
SCN.render.resolution_y = args.height or int(args.width * 0.62)
SCN.render.film_transparent = False
SCN.view_settings.view_transform = "AgX"
SCN.view_settings.exposure = -0.3
for look in ("AgX - Medium High Contrast", "Medium High Contrast"):
    try:
        SCN.view_settings.look = look
        break
    except TypeError:
        continue


def srgb(h):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(((v + 0.055) / 1.055) ** 2.4 if v > 0.04045 else v / 12.92 for v in c) + (1.0,)


def mix(a, b, t):
    return tuple(a[i] * (1 - t) + b[i] * t for i in range(3)) + (1.0,)


MATS = {}


def mat(name, color, rough=0.6, alpha=1.0, emit=None, strength=0.0, transmission=0.0):
    key = (name, tuple(round(c, 3) for c in color), alpha, emit, strength)
    if key in MATS:
        return MATS[key]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = color
    b.inputs["Roughness"].default_value = rough
    if transmission:
        b.inputs["Transmission Weight"].default_value = transmission
        b.inputs["IOR"].default_value = 1.45
    if alpha < 1:
        b.inputs["Alpha"].default_value = alpha
    if emit:
        b.inputs["Emission Color"].default_value = emit
        b.inputs["Emission Strength"].default_value = strength
    MATS[key] = m
    return m


NEUTRAL = (0.6, 0.59, 0.57, 1.0)
M_WALL = mat("parede", NEUTRAL, 0.7)
M_FACADE = mat("fachada", (0.36, 0.37, 0.40, 1.0), 0.5)
M_GLASS = mat("vidro", (0.85, 0.9, 0.95, 1.0), 0.02, alpha=0.18, transmission=0.0)
M_FLOOR = mat("piso", (0.62, 0.61, 0.6, 1.0), 0.35)
M_CIRC = mat("circulacao", (0.70, 0.66, 0.6, 1.0), 0.3)
M_SUPPORT = mat("apoio", (0.45, 0.46, 0.48, 1.0), 0.7)
M_EXP = mat("expansao", (0.30, 0.31, 0.33, 1.0), 0.8)
M_EXP_LINE = mat("expansao_borda", (0.9, 0.9, 0.9, 1.0), 0.6, emit=(1.0, 0.95, 0.85, 1.0), strength=0.6)
M_GROUND = mat("jardim", (0.035, 0.05, 0.045, 1.0), 0.9)
M_TERRAIN = mat("terreno", (0.11, 0.12, 0.13, 1.0), 0.9)
M_DESK = mat("mesa", (0.32, 0.22, 0.15, 1.0), 0.45)
M_TREE = mat("copa", (0.12, 0.3, 0.12, 1.0), 0.8)
M_TRUNK = mat("tronco", (0.2, 0.13, 0.08, 1.0), 0.8)
M_STAIR = mat("escada", (0.45, 0.3, 0.18, 1.0), 0.5)
M_PLATE = mat("placa", (0.03, 0.035, 0.045, 1.0), 0.4)
M_TEXT = mat("texto", (1, 1, 1, 1), 0.5, emit=(1, 0.97, 0.92, 1), strength=3.0)


def box(name, x0, y0, z0, x1, y1, z1, m):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x = x0 + (v.co.x + 0.5) * (x1 - x0)
        v.co.y = y0 + (v.co.y + 0.5) * (y1 - y0)
        v.co.z = z0 + (v.co.z + 0.5) * (z1 - z0)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    ob.data.materials.append(m)
    SCN.collection.objects.link(ob)
    return ob


def floor(name, r, z, m, t=0.02):
    return box(name, r["x0"], r["y0"], z, r["x1"], r["y1"], z + t, m)


def walls(name, r, h, m, t=0.12, z0=0.0, skip=()):
    x0, y0, x1, y1 = r["x0"], r["y0"], r["x1"], r["y1"]
    if "s" not in skip:
        box(f"{name}_s", x0, y0, z0, x1, y0 + t, z0 + h, m)
    if "n" not in skip:
        box(f"{name}_n", x0, y1 - t, z0, x1, y1, z0 + h, m)
    if "w" not in skip:
        box(f"{name}_w", x0, y0, z0, x0 + t, y1, z0 + h, m)
    if "e" not in skip:
        box(f"{name}_e", x1 - t, y0, z0, x1, y1, z0 + h, m)


def area_light(name, x, y, z, sx, sy, power, kelvin=3300):
    ld = bpy.data.lights.new(name, "AREA")
    ld.shape = "RECTANGLE"
    ld.size = max(0.5, sx)
    ld.size_y = max(0.5, sy)
    ld.energy = power
    try:
        ld.use_temperature = True
        ld.temperature = kelvin
    except AttributeError:
        ld.color = (1.0, 0.72, 0.45) if kelvin < 3600 else (1.0, 0.9, 0.8)
    ob = bpy.data.objects.new(name, ld)
    ob.location = (x, y, z)
    SCN.collection.objects.link(ob)


def label(text, x, y, z, size, m=M_TEXT, maxw=None):
    cu = bpy.data.curves.new(f"txt_{text[:12]}", "FONT")
    cu.body = text
    cu.size = size
    cu.align_x = "CENTER"
    cu.align_y = "CENTER"
    cu.extrude = 0.02
    ob = bpy.data.objects.new(f"txt_{text[:12]}", cu)
    ob.data.materials.append(m)
    ob.location = (x, y, z)
    SCN.collection.objects.link(ob)
    bpy.context.view_layer.update()
    if maxw and ob.dimensions.x > maxw:
        k = maxw / ob.dimensions.x
        cu.size = size = size * k
        bpy.context.view_layer.update()
    w, h = ob.dimensions.x + size * 0.9, ob.dimensions.y + size * 0.7
    box(f"placa_{text[:12]}", x - w / 2, y - h / 2, z - 0.12, x + w / 2, y + h / 2, z - 0.02, M_PLATE)
    return ob


def desks_in(r, n):
    """Mesas como blocos (1,6 × 0,8 m) em fileiras, só para dar escala."""
    if n <= 0:
        return
    x0, y0, x1, y1 = r["x0"] + 1.2, r["y0"] + 1.4, r["x1"] - 1.2, r["y1"] - 1.4
    cols = max(1, int((x1 - x0) // 2.2))
    rows = max(1, math.ceil(n / cols))
    dy = (y1 - y0) / rows
    k = 0
    for j in range(rows):
        for i in range(cols):
            if k >= n:
                return
            cx = x0 + (i + 0.5) * (x1 - x0) / cols
            cy = y0 + (j + 0.5) * dy
            box(f"desk_{k}", cx - 0.8, cy - 0.4, 0.0, cx + 0.8, cy + 0.4, 0.75, M_DESK)
            k += 1


B = L["building"]["rect"]
CORE = L["core"]["rect"]

# ---------------------------------------------------------------- terreno, laje, fachadas
box("jardim", B["x0"] - 400, B["y0"] - 400, -0.4, B["x1"] + 400, B["y1"] + 400, -0.2, M_GROUND)
floor("laje", B, -0.2, M_FLOOR, 0.2)
for e in L["expansion"]:
    if not e["inside"]:
        floor(e["id"], e["rect"], -0.19, M_TERRAIN, 0.05)
        walls(f"{e['id']}_borda", e["rect"], 0.12, M_EXP_LINE, t=0.25, z0=-0.15)
# fachadas: concreto nas laterais e no fundo, vidro no lado da câmera (sul)
t = 0.35
box("fach_n", B["x0"], B["y1"] - t, 0, B["x1"], B["y1"], SLAB, M_FACADE)
box("fach_w", B["x0"], B["y0"], 0, B["x0"] + t, B["y1"], SLAB, M_FACADE)
box("fach_e", B["x1"] - t, B["y0"], 0, B["x1"], B["y1"], SLAB, M_FACADE)
box("fach_s", B["x0"], B["y0"], 0, B["x1"], B["y0"] + 0.08, SLAB, M_GLASS)
# platibanda fina para marcar o contorno
walls("platibanda", B, 0.25, M_FACADE, t=0.6, z0=SLAB)

# ---------------------------------------------------------------- circulação, apoio, expansão
for c in L["circulation"]:
    floor(c["id"], c["rect"], 0.0, M_CIRC, 0.015)
    r = c["rect"]
    w, d = r["x1"] - r["x0"], r["y1"] - r["y0"]
    # luz baixa nos corredores (a vista geral noturna tem corredores mais escuros que as salas)
    n = max(1, int(max(w, d) // 14))
    for k in range(n):
        if w >= d:
            x = r["x0"] + (k + 0.5) * w / n
            area_light(f"L_{c['id']}_{k}", x, (r["y0"] + r["y1"]) / 2, 3.6, w / n * 0.6, d * 0.5, 14 * d, 3000)
        else:
            y = r["y0"] + (k + 0.5) * d / n
            area_light(f"L_{c['id']}_{k}", (r["x0"] + r["x1"]) / 2, y, 3.6, w * 0.5, d / n * 0.6, 14 * w, 3000)
for s in L["support"]:
    box(s["id"], s["rect"]["x0"] + 0.1, s["rect"]["y0"] + 0.1, 0, s["rect"]["x1"] - 0.1, s["rect"]["y1"] - 0.1, WALL_H, M_SUPPORT)
for e in L["expansion"]:
    if e["inside"]:
        floor(e["id"], e["rect"], 0.0, M_EXP, 0.02)
        walls(f"{e['id']}_borda", e["rect"], 0.08, M_EXP_LINE, t=0.15, z0=0.02)

# ---------------------------------------------------------------- salas
for rm in L["rooms"]:
    r = rm["rect"]
    z0 = H["mezzanine"] if rm["floor"] == "mezanino" else 0.0
    base = srgb(rm["color"])
    planned = rm["status"] != "active"
    tint = mix(NEUTRAL, base, 0.55 if planned else 0.85)
    floor(f"piso_{rm['id']}", r, z0 + 0.02, mat(f"piso_{rm['id']}", tint, 0.4), 0.02)
    walls(f"div_{rm['id']}", r, WALL_H, M_GLASS if rm["in_core"] else M_WALL, t=0.1 if rm["in_core"] else 0.12, z0=z0)
    desks_in(r, rm["desks"])
    w, d = r["x1"] - r["x0"], r["y1"] - r["y0"]
    power = w * d * (1.6 if planned else 5.5)
    area_light(f"L_{rm['id']}", (r["x0"] + r["x1"]) / 2, (r["y0"] + r["y1"]) / 2, z0 + WALL_H - 0.1, w * 0.7, d * 0.7, power, 3300)

# ---------------------------------------------------------------- coração (trecho atual, simplificado)
C = L["core"]
floor("piso_coracao", CORE, 0.0, mat("piso_coracao", (0.66, 0.63, 0.58, 1.0), 0.15), 0.02)
box("vidro_coracao_s", CORE["x0"], CORE["y0"], 0, CORE["x1"], CORE["y0"] + 0.06, ATRIUM, M_GLASS)
box("vidro_coracao_n", CORE["x0"], CORE["y1"] - 0.06, 0, CORE["x1"], CORE["y1"], ATRIUM, M_GLASS)
box("parede_coracao_w", CORE["x0"], CORE["y0"], 0, CORE["x0"] + 0.25, CORE["y1"], ATRIUM, M_FACADE)
box("vidro_coracao_e", CORE["x1"] - 0.06, CORE["y0"], 0, CORE["x1"], CORE["y1"], ATRIUM, M_GLASS)
# laje do mezanino (polígono do trecho)
poly = C["mezzanine"]["polygon"]
me = bpy.data.meshes.new("mezanino")
bm = bmesh.new()
top = [bm.verts.new((x, y, H["mezzanine"])) for x, y in poly]
bot = [bm.verts.new((x, y, H["mezzanine"] - 0.55)) for x, y in poly]
bm.faces.new(top)
bm.faces.new(list(reversed(bot)))
n = len(poly)
for i in range(n):
    j = (i + 1) % n
    bm.faces.new([bot[i], bot[j], top[j], top[i]])
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
bm.to_mesh(me)
bm.free()
ob = bpy.data.objects.new("mezanino", me)
ob.data.materials.append(mat("laje", (0.7, 0.68, 0.66, 1.0), 0.4))
SCN.collection.objects.link(ob)
for f in C["features"]:
    if f["kind"] == "tree":
        bpy.ops.mesh.primitive_cylinder_add(radius=f["r"], depth=0.6, location=(f["x"], f["y"], 0.3))
        bpy.context.object.data.materials.append(mat("canteiro", (0.25, 0.18, 0.12, 1.0), 0.6))
        bpy.ops.mesh.primitive_cylinder_add(radius=0.18, depth=3.2, location=(f["x"], f["y"], 2.0))
        bpy.context.object.data.materials.append(M_TRUNK)
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3, radius=2.3, location=(f["x"], f["y"], 4.4))
        bpy.context.object.scale = (1.0, 1.0, 0.7)
        bpy.context.object.data.materials.append(M_TREE)
        area_light("L_arvore", f["x"], f["y"], 7.8, 3.0, 3.0, 500, 3000)
    elif f["kind"] == "stair":
        (ax, ay), (bx, by), (cx, cy), (dx, dy) = f["polygon"]
        me = bpy.data.meshes.new("escada")
        bm = bmesh.new()
        v = [bm.verts.new((ax, ay, H["mezzanine"])), bm.verts.new((bx, by, H["mezzanine"])), bm.verts.new((cx, cy, 0.05)), bm.verts.new((dx, dy, 0.05))]
        bm.faces.new(v)
        bmesh.ops.solidify(bm, geom=bm.faces[:], thickness=0.3)
        bm.to_mesh(me)
        bm.free()
        ob = bpy.data.objects.new("escada", me)
        ob.data.materials.append(M_STAIR)
        SCN.collection.objects.link(ob)
    elif f["kind"] == "lounge" and "rect" in f:
        floor("tapete_lounge", f["rect"], 0.03, mat("tapete", (0.55, 0.45, 0.35, 1.0), 0.9), 0.03)
    elif f["kind"] == "totem":
        box("totem", f["x"] - 0.5, f["y"] - 0.1, 0, f["x"] + 0.5, f["y"] + 0.1, 2.0, mat("totem", (0.08, 0.08, 0.09, 1.0), 0.3))
area_light("L_atrio", -0.4, -4.0, ATRIUM - 0.2, 10, 8, 1300, 3300)
area_light("L_mezz_dir", 0.3, 5.6, H["mezzanine"] + 3.0, 6, 4, 900, 3000)

# ---------------------------------------------------------------- placas (nomes das zonas, deitados e legíveis de cima)
for z in L["zones"]:
    s = z["sign"]
    big = bool(s.get("hero"))
    txt = z["name"] + (" · em breve" if z.get("badge") else "")
    if big:
        label(txt, 0.0, s["y"], WALL_H + 0.8, 3.0)
    else:
        zr = z["rect"]
        label(txt, (zr["x0"] + zr["x1"]) / 2, (zr["y0"] + zr["y1"]) / 2, WALL_H + 0.6, 1.5, maxw=(zr["x1"] - zr["x0"]) - 2.0)
label("CORAÇÃO (trecho atual)", (CORE["x0"] + CORE["x1"]) / 2, CORE["y0"] + 1.8, 0.3, 1.8)
label("Direção", 0.35, 5.65, H["mezzanine"] + WALL_H + 0.5, 1.4)
for rm in L["rooms"]:
    if rm["kind"] == "common":
        r = rm["rect"]
        label(rm["name"], (r["x0"] + r["x1"]) / 2, (r["y0"] + r["y1"]) / 2, WALL_H + 0.6, 1.2, maxw=(r["x1"] - r["x0"]) - 1.0)

# ---------------------------------------------------------------- mundo (blue hour) e luar frio
world = bpy.data.worlds.new("blue_hour")
SCN.world = world
world.use_nodes = True
bg = world.node_tree.nodes["Background"]
bg.inputs["Color"].default_value = (0.035, 0.06, 0.14, 1.0)
bg.inputs["Strength"].default_value = 1.6
sun = bpy.data.lights.new("lua", "SUN")
sun.energy = 0.35
sun.color = (0.55, 0.68, 1.0)
so = bpy.data.objects.new("lua", sun)
so.rotation_euler = (math.radians(50), 0, math.radians(30))
SCN.collection.objects.link(so)

# ---------------------------------------------------------------- câmera
cx, cy = (B["x0"] + B["x1"]) / 2, (B["y0"] + B["y1"]) / 2 + 4
cam = bpy.data.cameras.new("cam")
co = bpy.data.objects.new("cam", cam)
SCN.collection.objects.link(co)
SCN.camera = co
span = max(B["x1"] - B["x0"], B["y1"] - B["y0"])
if args.cam == "top":
    cam.type = "ORTHO"
    cam.ortho_scale = span * 1.35
    co.location = (cx, cy, 150)
    co.rotation_euler = (0, 0, 0)
else:
    cam.lens = 28
    co.location = (cx + 10, cy - span * 1.0, span * 1.0)
    d = Vector((cx, cy - 2, 0)) - co.location
    co.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()

print(f"[{time.time() - T0:6.1f}s] cena pronta: {len(SCN.objects)} objetos; render {SCN.render.resolution_x}x{SCN.render.resolution_y}, {args.samples} amostras", flush=True)
SCN.render.filepath = os.path.abspath(args.out)
bpy.ops.render.render(write_still=True)
print(f"[{time.time() - T0:6.1f}s] gravado {args.out}", flush=True)
