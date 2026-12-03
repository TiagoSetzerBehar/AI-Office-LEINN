"""Funcionários Rocketbox (Microsoft, MIT) para o look-dev no Blender (T-0027, piloto da E2).

Importa um avatar FBX do Rocketbox, monta materiais Principled (cor, normal e especular; pele com leve SSS;
cabelo e cílios com a máscara de opacidade), posa o esqueleto com um quadro de uma animação do próprio
Rocketbox e "congela" a pose numa malha estática (o Cycles não precisa do esqueleto).

Nada é baixado aqui: os arquivos vêm de um clone local de https://github.com/microsoft/Microsoft-Rocketbox
(`--rocketbox <pasta>`). Licença e origem: vendor/rocketbox/README.md.

Uso (dentro de um script bpy):
    import rocketbox_people as rbp
    ob = rbp.make_person(RB, "Professions/Business_Male_02", "m_gestic_talk_neutral_01", 120, cache, coll,
                         recolor=None, name="rb_navy")
"""
import hashlib
import json
import math
import os

import bpy  # noqa: I001  (bpy antes do bmesh: o bmesh só existe depois que o bpy é carregado)
import bmesh
import numpy as np
from mathutils import Matrix, Quaternion, Vector

ANIM_DIR = "Assets/Animations/all_animations_max_motextr_static"


def log(*a):
    print("[rocketbox]", *a, flush=True)


# ---------------------------------------------------------------- texturas
def _img(path, noncolor=False):
    im = bpy.data.images.load(path, check_existing=True)
    if noncolor:
        im.colorspace_settings.name = "Non-Color"
    return im


def _hsv_mask(rgb, hue_c, hue_w, sat_min, val_min=0.05, sat_max=None, val_max=None):
    """Máscara suave de uma região de cor (0..1), em numpy (rgb em 0..1, sRGB).
    hue_c=None ignora o matiz (ex.: camisa branca: pouca saturação e valor alto); sat_max/val_max limitam por cima
    (ex.: separar o tweed da pele das mãos, que tem o mesmo matiz e mais saturação)."""
    mx = rgb.max(-1)
    mn = rgb.min(-1)
    d = mx - mn + 1e-6
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    h = np.where(mx == r, ((g - b) / d) % 6, np.where(mx == g, (b - r) / d + 2, (r - g) / d + 4)) / 6.0
    s = d / (mx + 1e-6)
    m = np.ones_like(mx) if hue_c is None else np.clip(1.0 - np.abs(((h - hue_c) + 0.5) % 1.0 - 0.5) / hue_w, 0, 1)
    if sat_min > 0:
        m = m * np.clip((s - sat_min) / 0.12, 0, 1)
    if sat_max is not None:
        m = m * np.clip((sat_max - s) / 0.06, 0, 1)
    if val_max is not None:
        m = m * np.clip((val_max - mx) / 0.08, 0, 1)
    m = m * (np.clip((mx - val_min) / 0.08, 0, 1) if val_min > 0.05 else (mx > val_min))
    return m


def rules_tag(rules):
    """Hash curto das regras de cor: entra no nome do cache da textura recolorida (regras novas = arquivo novo)."""
    return hashlib.sha1(json.dumps(rules, sort_keys=True).encode()).hexdigest()[:8]


def recolor_texture(src, dst, rules):
    """Recolore regiões de uma textura de roupa por matiz e grava PNG em `dst` (fora do repositório).

    rules: lista de dicionários {"hue": centro 0..1 (ou None), "width": meia-largura, "sat_min": s, "to": (r, g, b) sRGB 0..1,
    opcionais "sat_max", "val_min", "val_max" (recorte mais fino)}. A luminância original vira o sombreado do tecido novo (dobras e costuras continuam).
    """
    if os.path.exists(dst):
        return dst
    im = bpy.data.images.load(src, check_existing=False)
    w, h = im.size
    px = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
    rgb = px[..., :3].copy()
    lum = rgb @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    for r in rules:
        m = _hsv_mask(rgb, r.get("hue"), r.get("width", 1.0), r.get("sat_min", 0.0), r.get("val_min", 0.05),
                      r.get("sat_max"), r.get("val_max"))[..., None]
        ref = float(np.sum(lum * m[..., 0]) / max(np.sum(m), 1.0))         # luminância média da região
        shade = (lum / max(ref, 1e-3))[..., None]
        target = np.array(r["to"], dtype=np.float32)[None, None, :] * np.clip(shade, 0.35, 1.6) ** r.get("gamma", 0.8)
        rgb = rgb * (1 - m) + np.clip(target, 0, 1) * m
    px[..., :3] = rgb
    out = bpy.data.images.new(os.path.basename(dst), w, h, alpha=True)
    out.pixels.foreach_set(px.ravel())
    out.filepath_raw = dst
    out.file_format = "PNG"
    out.save()
    bpy.data.images.remove(out)
    bpy.data.images.remove(im)
    log("textura recolorida:", os.path.basename(dst))
    return dst


def _principled_from(name, color, normal, spec, sss=0.0, opacity=None, rough=(0.55, 0.9), spec_level=0.35):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bs = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bs.outputs[0], out.inputs[0])
    tc = nt.nodes.new("ShaderNodeTexImage")
    tc.image = _img(color)
    nt.links.new(tc.outputs["Color"], bs.inputs["Base Color"])
    if opacity:
        nt.links.new(tc.outputs["Alpha"], bs.inputs["Alpha"])
        tc.image.alpha_mode = "STRAIGHT"
    if normal:
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = _img(normal, True)
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.inputs["Strength"].default_value = 0.8
        nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs[0], bs.inputs["Normal"])
    if spec:
        ts = nt.nodes.new("ShaderNodeTexImage")
        ts.image = _img(spec, True)
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(ts.outputs["Color"], sep.inputs[0])
        # especular do Rocketbox (cinza): mais brilho = menos rugosidade e mais reflexo
        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = rough[1], rough[0]
        nt.links.new(sep.outputs[0], mr.inputs["Value"])
        nt.links.new(mr.outputs[0], bs.inputs["Roughness"])
        ms = nt.nodes.new("ShaderNodeMath")
        ms.operation = "MULTIPLY"
        ms.inputs[1].default_value = spec_level * 2.0
        nt.links.new(sep.outputs[0], ms.inputs[0])
        nt.links.new(ms.outputs[0], bs.inputs["Specular IOR Level"])
    else:
        bs.inputs["Roughness"].default_value = rough[1]
        bs.inputs["Specular IOR Level"].default_value = spec_level
    if sss > 0:
        bs.inputs["Subsurface Weight"].default_value = sss
        bs.inputs["Subsurface Radius"].default_value = (1.0, 0.35, 0.2)
        bs.inputs["Subsurface Scale"].default_value = 0.006
    return m


def _textures(av_dir):
    tdir = os.path.join(av_dir, "Textures")
    files = os.listdir(tdir)
    pref = sorted({f.split("_")[0] for f in files if f.endswith(".tga")})[0]

    def p(kind):
        f = os.path.join(tdir, f"{pref}_{kind}.tga")
        return f if os.path.exists(f) else None
    return pref, p


# ---------------------------------------------------------------- pose (retarget absoluto por nome de osso)
def _order(arm):
    out = []

    def walk(b):
        out.append(b)
        for c in b.children:
            walk(c)
    for b in arm.data.bones:
        if b.parent is None:
            walk(b)
    return out


def _import_fbx(path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=path)
    return [o for o in bpy.data.objects if o not in before]


ANIM_CACHE = {}


def _anim_matrices(rb_root, anim, frame):
    """Matrizes de cada osso (espaço do mundo) num quadro de uma animação do Rocketbox."""
    key = (anim, frame)
    if key in ANIM_CACHE:
        return ANIM_CACHE[key]
    new = _import_fbx(os.path.join(rb_root, ANIM_DIR, anim + ".max.fbx"))
    arm = next(o for o in new if o.type == "ARMATURE")
    scn = bpy.context.scene
    scn.frame_set(frame)
    bpy.context.view_layer.update()
    mats = {pb.name: arm.matrix_world @ pb.matrix for pb in arm.pose.bones}
    act = arm.animation_data.action if arm.animation_data else None
    for o in new:
        bpy.data.objects.remove(o, do_unlink=True)
    if act:
        bpy.data.actions.remove(act)
    ANIM_CACHE[key] = mats
    return mats


def pose_armature(arm, mats):
    """Cada osso do avatar recebe a orientação absoluta do osso da animação; os comprimentos continuam os do avatar."""
    inv = arm.matrix_world.inverted()
    rest = {b.name: b.matrix_local.copy() for b in arm.data.bones}
    W = {}
    for b in _order(arm):
        n = b.name
        S = inv @ mats[n] if n in mats else None
        if b.parent is None:
            loc = S.translation if S is not None else rest[n].translation
            rot = S.to_quaternion() if S is not None else rest[n].to_quaternion()
        else:
            off = rest[b.parent.name].inverted() @ rest[n]
            child = W[b.parent.name] @ off
            loc = child.translation
            rot = S.to_quaternion() if S is not None else child.to_quaternion()
        W[n] = Matrix.LocRotScale(loc, rot, None)
    for b in _order(arm):
        pb = arm.pose.bones[b.name]
        pb.matrix = W[b.name]
        bpy.context.view_layer.update()


# ---------------------------------------------------------------- avatar completo
def make_person(rb_root, avatar, anim, frame, coll, recolor=None, cache="", name=None, hide_parts=(), hair_cards=True):
    """Importa o avatar, posa no quadro `frame` da animação `anim` e devolve uma malha estática (pés no chão,
    olhando para +Y, origem sob o quadril). `recolor`: {"body": [regras]} para recolorir a roupa.
    hair_cards=False tira os cartões de cabelo com máscara de opacidade (em alguns avatares, como o Male_Adult_03,
    eles aparecem como listras escuras no alto da cabeça; o cabelo pintado na textura da cabeça basta)."""
    av_dir = os.path.join(rb_root, "Assets/Avatars", avatar)
    base = os.path.basename(avatar)
    new = _import_fbx(os.path.join(av_dir, "Export", base + ".fbx"))
    arm = next(o for o in new if o.type == "ARMATURE")
    meshes = [o for o in new if o.type == "MESH"]
    pref, tex = _textures(av_dir)
    body_col = tex("body_color")
    if recolor and recolor.get("body"):
        body_col = recolor_texture(body_col, os.path.join(cache, f"{base}_body_color_rc_{rules_tag(recolor['body'])}.png"),
                                   recolor["body"])
    head_col = tex("head_color")
    if recolor and recolor.get("head"):
        head_col = recolor_texture(head_col, os.path.join(cache, f"{base}_head_color_rc_{rules_tag(recolor['head'])}.png"),
                                   recolor["head"])
    mats = {
        "body": _principled_from(f"RB_{base}_body", body_col, tex("body_normal"), tex("body_specular"),
                                 rough=(0.5, 0.92), spec_level=0.3),
        "head": _principled_from(f"RB_{base}_head", head_col, tex("head_normal"), tex("head_specular"),
                                 sss=0.12, rough=(0.38, 0.62), spec_level=0.4),
    }
    if tex("opacity_color"):
        mats["opacity"] = _principled_from(f"RB_{base}_opacity", tex("opacity_color"), None, None, opacity=True,
                                           rough=(0.45, 0.55), spec_level=0.3)
    for o in meshes:
        for slot in o.material_slots:
            nm = slot.material.name if slot.material else ""
            for k in ("opacity", "head", "body"):
                if nm.endswith(k) or f"_{k}" in nm:
                    if k in mats:
                        slot.material = mats[k]
                    break
    pose_armature(arm, _anim_matrices(rb_root, anim, frame))
    pelvis = (arm.matrix_world @ arm.pose.bones["Bip01 Pelvis"].matrix).translation.copy()
    for pb in arm.pose.bones:
        if hide_parts and any(h in pb.name for h in hide_parts):
            pb.scale = (0.001, 0.001, 0.001)
    dg = bpy.context.evaluated_depsgraph_get()
    parts = []
    for o in meshes:
        ev = o.evaluated_get(dg)
        me = bpy.data.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=dg)
        me.transform(o.matrix_world)
        parts.append(me)
    # junta as partes numa malha só
    obs = []
    for me in parts:
        ob = bpy.data.objects.new(name or base, me)
        coll.objects.link(ob)
        obs.append(ob)
    for o in new:
        bpy.data.objects.remove(o, do_unlink=True)
    if len(obs) > 1:
        ctx = bpy.context
        for o in ctx.view_layer.objects:
            o.select_set(False)
        for o in obs:
            o.select_set(True)
        ctx.view_layer.objects.active = obs[0]
        bpy.ops.object.join()
    ob = obs[0]
    ob.name = name or base
    if not hair_cards and "opacity" in mats:
        idx = [i for i, m in enumerate(ob.data.materials) if m == mats["opacity"]]
        bm_ = bmesh.new()
        bm_.from_mesh(ob.data)
        bmesh.ops.delete(bm_, geom=[f for f in bm_.faces if f.material_index in idx], context="FACES")
        bm_.to_mesh(ob.data)
        bm_.free()
    # o Rocketbox olha para -Y: gira 180° para olhar para +Y; origem sob o quadril, no chão (z=0 = sola do sapato)
    me = ob.data
    rot = Matrix.Rotation(math.pi, 4, "Z")
    me.transform(rot)
    pelvis = rot @ pelvis
    co = np.empty(len(me.vertices) * 3, dtype=np.float32)
    me.vertices.foreach_get("co", co)
    zmin = float(co.reshape(-1, 3)[:, 2].min())
    me.transform(Matrix.Translation((-pelvis.x, -pelvis.y, -zmin)))
    ob["pelvis_z"] = pelvis.z - zmin
    for p in me.polygons:
        p.use_smooth = True
    log(f"{ob.name}: {base} + {anim}@{frame}, {len(me.polygons)} faces")
    return ob


# ================================================================ E3 (T-0028): GLB animado para o navegador
# Cada avatar-base vira um GLB com pele e esqueleto (80 ossos do Biped), texturas 1024 WebP e clipes em loop.
# A pose de cada quadro usa o mesmo retarget absoluto do piloto (a orientação de cada osso vem da animação,
# o comprimento dos ossos é o do avatar), mas calculado por matrizes (sem atualizar a cena a cada osso).
# Cada clipe é recentralizado (quadril médio na origem, em planta) e apoiado no chão (sola em z = 0), então a
# página só posiciona o avatar no centro da cadeira (sentado) ou no ponto em pé.

# clipe: (animação, quadro inicial, quadro final, passo, digitação procedural)
CLIPS = {
    "sit_type": ("m_sit_table_idle_neutral_01", 740, 900, 2, True),       # sentado digitando (mãos na mesa)
    "sit_idle": ("m_sit_table_breathe_01", 20, 380, 2, False),            # sentado parado (respira, olha a tela)
    "talk": ("m_gestic_talk_neutral_01", 20, 380, 2, False),              # falando em pé
    "listen": ("m_gestic_listen_neutral_01", 20, 380, 2, False),          # ouvindo em pé
    "idle": ("m_idle_neutral_01", 20, 350, 2, False),                     # ocioso em pé
}
LOOP_BLEND = 10          # quadros (amostrados) de fusão do fim para o começo: o loop não "pula"
FACE_PREFIX = ("Bip01 M", "Bip01 RE", "Bip01 LE", "Bip01 RM", "Bip01 LM", "Bip01 RC", "Bip01 LC", "Bip01 RU", "Bip01 LU",
               "Bip01 RI", "Bip01 LI", "Bip01 RO", "Bip01 LO")            # ossos do rosto: ficam no repouso
ANIM_WORLD = {}


def _anim_world(rb_root, anim, frames):
    """Matrizes de mundo de todos os ossos da animação, quadro a quadro (cache por animação)."""
    key = anim
    have = ANIM_WORLD.setdefault(key, {})
    need = [f for f in frames if f not in have]
    if need:
        new = _import_fbx(os.path.join(rb_root, ANIM_DIR, anim + ".max.fbx"))
        arm = next(o for o in new if o.type == "ARMATURE")
        scn = bpy.context.scene
        for f in need:
            scn.frame_set(f)
            bpy.context.view_layer.update()
            have[f] = {pb.name: arm.matrix_world @ pb.matrix for pb in arm.pose.bones}
        act = arm.animation_data.action if arm.animation_data else None
        for o in new:
            bpy.data.objects.remove(o, do_unlink=True)
        if act:
            bpy.data.actions.remove(act)
        scn.frame_set(0)
    return [have[f] for f in frames]


def _blend_mats(a, b, t):
    """Mistura duas poses (dicionários osso -> matriz): rotação por slerp, posição linear."""
    out = {}
    for n, ma in a.items():
        mb = b.get(n, ma)
        la, ra, _ = ma.decompose()
        lb, rb_, _ = mb.decompose()
        out[n] = Matrix.LocRotScale(la.lerp(lb, t), ra.slerp(rb_, t), None)
    return out


def _typing_delta(arm_inv3, S, t, phase):
    """Rotações extras (espaço da armadura) que fazem mãos e dedos "digitarem": pulso sobe e desce,
    cada dedo flexiona com fase própria. Eixo = perpendicular ao antebraço e à vertical."""
    up = (arm_inv3 @ Vector((0, 0, 1))).normalized()
    deltas = {}
    for side, ph0 in (("L", 0.0), ("R", math.pi)):
        fa, hd = S.get(f"Bip01 {side} Forearm"), S.get(f"Bip01 {side} Hand")
        if fa is None or hd is None:
            continue
        d = (hd.translation - fa.translation).normalized()
        ax = d.cross(up).normalized()
        w = 2 * math.pi * 1.7
        deltas[f"Bip01 {side} Hand"] = Quaternion(ax, math.radians(5.0) * math.sin(w * t + ph0 + phase))
        for k in range(1, 5):
            amp = math.radians(9.0 if k in (1, 2) else 6.0)
            q = Quaternion(ax, amp * max(0.0, math.sin(2 * math.pi * 3.1 * t + k * 1.9 + ph0 + phase)))
            deltas[f"Bip01 {side} Finger{k}"] = q
            deltas[f"Bip01 {side} Finger{k}1"] = Quaternion(ax, 0.6 * q.angle * (1 if q.axis.dot(ax) >= 0 else -1))
    return deltas


def _solve_pose(arm, order, rest, S_world, offset, typing=None):
    """Matrizes de pose (espaço da armadura) do avatar a partir das matrizes de mundo da animação."""
    inv = arm.matrix_world.inverted()
    inv3 = inv.to_3x3().normalized()
    S = {n: inv @ (Matrix.Translation(offset) @ m) for n, m in S_world.items()}
    deltas = _typing_delta(inv3, S, *typing) if typing else {}
    W, D = {}, {}
    for b in order:
        n = b.name
        Sn = S.get(n)
        dq = D[b.parent.name] if b.parent else Quaternion()
        if n in deltas:
            dq = deltas[n] @ dq
        D[n] = dq
        if b.parent is None:
            loc = Sn.translation if Sn is not None else rest[n].translation
            rot = Sn.to_quaternion() if Sn is not None else rest[n].to_quaternion()
        else:
            child = W[b.parent.name] @ (rest[b.parent.name].inverted() @ rest[n])
            loc = child.translation
            rot = Sn.to_quaternion() if Sn is not None else child.to_quaternion()
        W[n] = Matrix.LocRotScale(loc, dq @ rot, None)
    return W


def _basis_from_pose(order, rest, W):
    """pose (espaço da armadura) -> matrix_basis de cada osso (o que vai para os quadros-chave)."""
    out = {}
    for b in order:
        n = b.name
        if b.parent is None:
            out[n] = rest[n].inverted() @ W[n]
        else:
            p = b.parent.name
            out[n] = (rest[p].inverted() @ rest[n]).inverted() @ W[p].inverted() @ W[n]
    return out


def _apply_basis(arm, basis):
    for n, m in basis.items():
        pb = arm.pose.bones[n]
        pb.rotation_mode = "QUATERNION"
        loc, rot, _ = m.decompose()
        pb.location = loc
        pb.rotation_quaternion = rot


def _mesh_zmin(ob):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = ob.evaluated_get(dg)
    me = ev.to_mesh()
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    mw = np.array(ob.matrix_world)
    pts = co.reshape(-1, 3) @ mw[:3, :3].T + mw[:3, 3]
    ev.to_mesh_clear()
    return float(pts[:, 2].min())


def bake_clip(rb_root, arm, mesh_ob, clip, name):
    """Gera a ação `name` (quadros 0..N-1) no avatar e a deixa numa trilha NLA com o mesmo nome."""
    anim, f0, f1, step, typing = clip
    order = _order(arm)
    rest = {b.name: b.matrix_local.copy() for b in arm.data.bones}
    frames = list(range(f0 - LOOP_BLEND * step, f1 + 1, step))
    worlds = _anim_world(rb_root, anim, frames)
    k = LOOP_BLEND
    body = worlds[k:]
    n = len(body)
    # fecha o loop: os últimos k quadros se fundem com os k quadros que vêm antes do início
    for j in range(k):
        t = (j + 1) / k
        body[n - k + j] = _blend_mats(body[n - k + j], worlds[j + 1] if j + 1 < k else body[0], t)
    # recentraliza (quadril médio em planta) e apoia no chão (sola em z = 0) — com a pose do 1º quadro
    pel = [w["Bip01 Pelvis"].translation for w in body]
    cx, cy = sum(p.x for p in pel) / n, sum(p.y for p in pel) / n
    off = Vector((-cx, -cy, 0.0))
    _apply_basis(arm, _basis_from_pose(order, rest, _solve_pose(arm, order, rest, body[0], off)))
    bpy.context.view_layer.update()
    off.z = -_mesh_zmin(mesh_ob)
    act = bpy.data.actions.new(name)
    arm.animation_data_create()
    arm.animation_data.action = act
    keyed = [b.name for b in order if not b.name.startswith(FACE_PREFIX)]
    prev = {}
    fps = 30.0 / step
    for i, Sw in enumerate(body):
        typ = (i / fps, 0.0) if typing else None
        basis = _basis_from_pose(order, rest, _solve_pose(arm, order, rest, Sw, off, typ))
        for bn in keyed:
            pb = arm.pose.bones[bn]
            pb.rotation_mode = "QUATERNION"
            loc, rot, _ = basis[bn].decompose()
            if bn in prev and prev[bn].dot(rot) < 0:
                rot.negate()                                  # quaternions contínuos (sem giro de 360°)
            prev[bn] = rot
            pb.rotation_quaternion = rot
            pb.keyframe_insert("rotation_quaternion", frame=i)
            if b_is_root(arm, bn):
                pb.location = loc
                pb.keyframe_insert("location", frame=i)
    arm.animation_data.action = None
    tr = arm.animation_data.nla_tracks.new()
    tr.name = name
    st = tr.strips.new(name, 0, act)
    st.name = name
    for pb in arm.pose.bones:                               # volta ao repouso (o próximo clipe parte do zero)
        pb.location = (0, 0, 0)
        pb.rotation_quaternion = (1, 0, 0, 0)
    log(f"  clipe {name}: {anim} {f0}-{f1} passo {step}, {n} quadros ({n / fps:.1f} s), chão {off.z:+.3f} m")
    return n / fps


def b_is_root(arm, name):
    return arm.data.bones[name].parent is None


def _texture_1024(path, out_dir, tag, size=1024, noncolor=False):
    """Carrega a textura e reduz para `size` px (o exportador grava em WebP)."""
    im = bpy.data.images.load(path, check_existing=False)
    im.name = tag
    if noncolor:
        im.colorspace_settings.name = "Non-Color"
    if max(im.size) > size:
        im.scale(size, size)
    return im


def _gltf_material(name, color_img, normal_img=None, rough=0.7, alpha=False):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bs = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bs.outputs[0], out.inputs[0])
    tc = nt.nodes.new("ShaderNodeTexImage")
    tc.image = color_img
    nt.links.new(tc.outputs["Color"], bs.inputs["Base Color"])
    if alpha:
        nt.links.new(tc.outputs["Alpha"], bs.inputs["Alpha"])
    if normal_img:
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = normal_img
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs[0], bs.inputs["Normal"])
    bs.inputs["Roughness"].default_value = rough
    bs.inputs["Specular IOR Level"].default_value = 0.35
    return m


def export_avatar_glb(rb_root, avatar, out_path, cache, recolor=None, variants=None, hair_cards=True, lod_ratio=0.35,
                      tex_size=1024, clips=None):
    """GLB com pele e esqueleto de um avatar Rocketbox: malha completa + LOD (malha reduzida, mesmo esqueleto),
    texturas `tex_size` em WebP e os clipes de CLIPS em loop (trilhas NLA -> animações do glTF).
    `variants`: {"nome": regras} gera texturas extras da roupa (WebP ao lado do GLB) para variar a cor por agente.
    Devolve um dicionário com contagens e arquivos (vai para o manifesto da página)."""
    clips = clips or CLIPS
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scn = bpy.context.scene
    scn.render.fps = 15
    av_dir = os.path.join(rb_root, "Assets/Avatars", avatar)
    base = os.path.basename(avatar)
    new = _import_fbx(os.path.join(av_dir, "Export", base + ".fbx"))
    arm = next(o for o in new if o.type == "ARMATURE")
    meshes = [o for o in new if o.type == "MESH"]
    for o in new:
        if o.type not in ("MESH", "ARMATURE"):
            bpy.data.objects.remove(o, do_unlink=True)
    assert len(meshes) == 1, f"{base}: esperava 1 malha, achei {len(meshes)}"
    ob = meshes[0]
    ob.name = base
    _pref, tex = _textures(av_dir)
    body_src = tex("body_color")
    if recolor and recolor.get("body"):
        body_src = recolor_texture(body_src, os.path.join(cache, f"{base}_body_color_rc_{rules_tag(recolor['body'])}.png"),
                                   recolor["body"])
    imgs = {"body": _texture_1024(body_src, cache, f"{base}_body", tex_size),
            "body_n": _texture_1024(tex("body_normal"), cache, f"{base}_body_n", tex_size, True),
            "head": _texture_1024(tex("head_color"), cache, f"{base}_head", tex_size),
            "head_n": _texture_1024(tex("head_normal"), cache, f"{base}_head_n", tex_size, True)}
    mats = {"body": _gltf_material(f"{base}_body", imgs["body"], imgs["body_n"], 0.78),
            "head": _gltf_material(f"{base}_head", imgs["head"], imgs["head_n"], 0.55)}
    if tex("opacity_color") and hair_cards:
        imgs["opacity"] = _texture_1024(tex("opacity_color"), cache, f"{base}_opacity", 512)
        mats["opacity"] = _gltf_material(f"{base}_opacity", imgs["opacity"], None, 0.6, alpha=True)
    drop = []
    for i, slot in enumerate(ob.material_slots):
        nm = slot.material.name if slot.material else ""
        k = next((k for k in ("opacity", "head", "body") if nm.endswith(k)), "body")
        if k in mats:
            slot.material = mats[k]
        else:
            drop.append(i)
    if drop:                                                # cartões de cabelo desligados (ex.: Male_Adult_03)
        bm_ = bmesh.new()
        bm_.from_mesh(ob.data)
        bmesh.ops.delete(bm_, geom=[f for f in bm_.faces if f.material_index in drop], context="FACES")
        bm_.to_mesh(ob.data)
        bm_.free()
    for p in ob.data.polygons:
        p.use_smooth = True
    # LOD: cópia reduzida (Decimate preserva os grupos de vértices = pesos da pele), mesmo esqueleto
    lod = ob.copy()
    lod.data = ob.data.copy()
    lod.name = base + "_lod1"
    bpy.context.scene.collection.objects.link(lod)
    dec = lod.modifiers.new("dec", "DECIMATE")
    dec.ratio = lod_ratio
    lod.modifiers.move(len(lod.modifiers) - 1, 0)          # antes do modificador de esqueleto
    bpy.context.view_layer.objects.active = lod
    bpy.ops.object.modifier_apply(modifier="dec")
    # clipes
    secs = {}
    for name, clip in clips.items():
        secs[name] = round(bake_clip(rb_root, arm, ob, clip, name), 3)
    # o Rocketbox olha para -Y: gira 180° (no glTF a pessoa olha para -Z do three.js, como os protótipos)
    arm.rotation_euler.z += math.pi
    bpy.context.view_layer.update()
    # variantes de cor da roupa (texturas extras, aplicadas pela página)
    var_files = {}
    for vname, rules in (variants or {}).items():
        png = recolor_texture(tex("body_color"), os.path.join(cache, f"{base}_body_color_{vname}_{rules_tag(rules)}.png"), rules)
        var_files[vname] = png
    for o in bpy.context.view_layer.objects:
        o.select_set(o in (arm, ob, lod))
    bpy.context.view_layer.objects.active = arm
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    scn.render.fps = 15                                     # o importador de FBX troca para 30; os quadros-chave são a 15
    scn.render.fps_base = 1.0
    ob.data.name = base
    lod.data.name = base + "_lod1"
    bpy.ops.export_scene.gltf(
        filepath=out_path, export_format="GLB", use_selection=True, export_apply=False, export_extras=False,
        export_texcoords=True, export_normals=True, export_cameras=False, export_lights=False,
        export_image_format="WEBP", export_image_quality=82, export_yup=True, export_skins=True,
        export_animations=True, export_animation_mode="NLA_TRACKS", export_force_sampling=True,
        export_optimize_animation_size=True, export_def_bones=False, export_morph=False,
    )
    info = {"avatar": avatar, "file": os.path.basename(out_path), "faces": len(ob.data.polygons),
            "facesLod": len(lod.data.polygons), "bones": len(arm.data.bones), "clips": secs,
            "materials": sorted(mats), "bytes": os.path.getsize(out_path), "variants": var_files}
    log(f"{base}: GLB {info['bytes'] / 1e6:.2f} MB, {info['faces']} faces (LOD {info['facesLod']}), clipes {secs}")
    return info
