"""Manifesto de materiais para a página (mesma regra do export_phase1b.describe), usado por hq_build.py.

Executado com runpy.run_path(..., init_globals={"bpy", "np", "os", "CACHE", "G"}): expõe describe(m).
A cor de emissores com corpo negro (luz final) é avaliada no próprio Cycles (emit_rgb), como no export do trecho.
"""

FLOOR_ROUGH = tuple(G["BH"]["floor_rough"])  # noqa: F821 (vem de init_globals)
EMIT_EVAL = {}


def node_of(m, typ, pred=None):
    for n in m.node_tree.nodes:
        if n.type == typ and (pred is None or pred(n)):
            return n
    return None


def lin(c):
    return [round(float(v), 4) for v in c[:3]]


def emit_rgb(m):
    if m.name in EMIT_EVAL:
        return EMIT_EVAL[m.name]
    sc = bpy.data.scenes.new("emit_eval")  # noqa: F821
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
    me = bpy.data.meshes.new("emit_plane")  # noqa: F821
    me.from_pydata([(-2, -2, 0), (2, -2, 0), (2, 2, 0), (-2, 2, 0)], [], [(0, 1, 2, 3)])
    me.materials.append(m)
    p = bpy.data.objects.new("emit_plane", me)  # noqa: F821
    sc.collection.objects.link(p)
    cd = bpy.data.cameras.new("emit_cam")  # noqa: F821
    cd.type = "ORTHO"
    cd.ortho_scale = 1
    co = bpy.data.objects.new("emit_cam", cd)  # noqa: F821
    co.location = (0, 0, 3)
    sc.collection.objects.link(co)
    sc.camera = co
    sc.world = bpy.data.worlds.new("emit_w")  # noqa: F821
    path = os.path.join(CACHE, f"emit_{m.name}.exr")  # noqa: F821
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True, scene=sc.name)  # noqa: F821
    res = bpy.data.images.load(path)  # noqa: F821
    px = np.empty(8 * 8 * 4, np.float32)  # noqa: F821
    res.pixels.foreach_get(px)
    bpy.data.images.remove(res)  # noqa: F821
    bpy.data.scenes.remove(sc)  # noqa: F821
    bpy.data.objects.remove(p)  # noqa: F821
    bpy.data.objects.remove(co)  # noqa: F821
    rgb = [float(v) for v in px.reshape(8, 8, 4)[4, 4, :3]]
    EMIT_EVAL[m.name] = rgb
    return rgb


def describe(m):
    nodes = m.node_tree.nodes
    if m.name == "M_floor":
        return {"kind": "floor", "rough": list(FLOOR_ROUGH), "tile": 6.0}
    em = node_of(m, "EMISSION")
    if em and not node_of(m, "BSDF_PRINCIPLED"):
        if em.inputs["Color"].is_linked:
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
        return {"kind": "emit_tex", "src": bpy.path.abspath(texs[0].image.filepath), "strength": p.inputs["Emission Strength"].default_value}  # noqa: F821
    if texs:
        diff = [t for t in texs if "_diff_" in os.path.basename(t.image.filepath)][0]  # noqa: F821
        tid = os.path.basename(os.path.dirname(bpy.path.abspath(diff.image.filepath)))  # noqa: F821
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
