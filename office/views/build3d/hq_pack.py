"""E5b (T-0032): empacota o que hq_build.py produziu para a página phase1b.html (sede completa, por zonas).

Python do sistema (numpy + Pillow), sem Blender. Mesma codificação do trecho (pack_phase1b.py):
  - lightmaps float (.npy) -> WebP 8 bits LogRGB (e = log2(1 + K·x) / log2(1 + K·XMAX), K = 32, XMAX = 64);
  - texturas PBR da Poly Haven com o MESMO nome do trecho (tex/<tid>_diff_s<sat>.webp...): o que já existe é
    reaproveitado (a página carrega uma vez só); o piso usa o porcelanato do trecho (tex/floor_*.webp);
  - telas novas (emit_tex) em tex/;
  - um GLB quantizado por zona (glb_quantize: KHR_mesh_quantization, sem Draco/meshopt/KTX2);
  - data.json da sede em <out>/data.json, com os caminhos relativos à pasta phase1b/.

Uso: python3 hq_pack.py --cache <rascunho do hq_build> --assets <assets Poly Haven> --phase1b office/views/prototype/phase1b
"""
import argparse
import json
import math
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import glb_quantize  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--cache", required=True)
ap.add_argument("--assets", required=True)
ap.add_argument("--phase1b", required=True, help="pasta phase1b/ da página (o resultado vai em phase1b/hq/)")
ap.add_argument("--tex", type=int, default=1024)
ap.add_argument("--lm-quality", type=int, default=92)
args = ap.parse_args()
CACHE, P1B = os.path.abspath(args.cache), os.path.abspath(args.phase1b)
OUT = os.path.join(P1B, "hq")
TEX = os.path.join(P1B, "tex")
os.makedirs(OUT, exist_ok=True)
os.makedirs(TEX, exist_ok=True)
K, XMAX = 32.0, 64.0
LOGN = math.log2(1 + K * XMAX)
RNG = np.random.default_rng(11)


def srgb_to_lin(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def lin_to_srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1 / 2.4) - 0.055)


def save(arr01, path, q=86):
    a = np.clip(np.round(arr01 * 255.0), 0, 255).astype(np.uint8)
    Image.fromarray(a, "RGB" if a.ndim == 3 else "L").save(path, "WEBP", quality=q, method=6)
    return os.path.basename(path)


def load(path, size=None, mode="RGB"):
    im = Image.open(path).convert(mode)
    if size and max(im.size) > size:
        im = im.resize((size, size * im.size[1] // im.size[0]), Image.LANCZOS)
    return np.asarray(im).astype(np.float32) / 255.0


def ph(tid, kind):
    d = os.path.join(args.assets, "textures", tid)
    for f in sorted(os.listdir(d)):
        if f"_{kind}_" in f:
            return os.path.join(d, f)
    return None


raw = json.load(open(os.path.join(CACHE, "data_raw.json")))
data = dict(raw)
lms = {}
for key, info in raw["lightmaps"].items():
    x = np.nan_to_num(np.maximum(np.load(os.path.join(CACHE, f"lm_{key}.npy")).astype(np.float32), 0.0))
    if key in ("hq_ext", "hq_pave"):
        # blue hour "azul e dourado, sem ficar escuro" (revisão final do CoS): a praça e a calçada sobem 2,2x (a luz do céu
        # do bake cobre bem só o entorno próximo; longe a praça ficava noite fechada)
        x = x * 0.45                                  # fundador (2026-11-15): "tinha gostado mais escuro" (era 2,2x, depois 1,7x)
        # revisão do CoS (olhar do fundador): a 2,2x com todo o azul do céu, a praça virou um "chão azul de jogo". Pedra
        # escura com reflexo azulado: só 10% da cor do céu fica (o lightmap é logarítmico: pouco azul codificado vira muito azul), o calor das floreiras e dos balizadores continua
        lum = (0.2126 * x[..., 0] + 0.7152 * x[..., 1] + 0.0722 * x[..., 2])[..., None]
        blue = (x[..., 2] > x[..., 0] * 1.08)[..., None]
        x = np.where(blue, lum + (x - lum) * 0.30, x)
    if key == "hq_arch":                              # só a fascia/floreiras: a praça agora é blue hour (azul de propósito)
        # luz de fora (céu de crepúsculo): tira 60% do azul só onde o azul domina (praça, calçada, fascia, floreiras);
        # o que é iluminado por dentro (quente) não muda. Na visão geral a praça e a borda do prédio liam como azul-marinho
        lum = (0.2126 * x[..., 0] + 0.7152 * x[..., 1] + 0.0722 * x[..., 2])[..., None]
        blue = (x[..., 2] > x[..., 0] * 1.08)[..., None]
        x = np.where(blue, lum + (x - lum) * 0.4, x)
    e = np.log2(1.0 + K * np.minimum(x, XMAX)) / LOGN
    e = e + (RNG.random(e.shape) - RNG.random(e.shape)) / 255.0
    f = save(e, os.path.join(OUT, f"lm_{key}.webp"), q=args.lm_quality)
    # R8 (celular): a mesma lightmap com metade da resolução
    fs = os.path.splitext(f)[0] + "_s.webp"
    Image.open(os.path.join(OUT, f)).resize((info["w"] // 2, info["h"] // 2), Image.LANCZOS).save(os.path.join(OUT, fs), "WEBP", quality=args.lm_quality, method=6)
    lms[key] = {"file": "hq/" + f, "fileS": "hq/" + fs, "w": info["w"], "h": info["h"], "zone": info["zone"], "enc": "logrgb", "k": K, "xmax": XMAX,
                "p50": round(float(np.median(x)), 4), "p99": round(float(np.percentile(x, 99)), 3)}
    print(f"lightmap {key}: {info['w']}x{info['h']} mediana {lms[key]['p50']} p99 {lms[key]['p99']}")
data["lightmaps"] = lms

# sebe das floreiras da praça: o verde quase preto lia como um bloco marrom na blue hour (revisão final do CoS)
if "M_hedge" in raw["materials"] and raw["materials"]["M_hedge"].get("kind") == "flat":
    raw["materials"]["M_hedge"]["color"] = [0.025, 0.05, 0.02]   # verde escuro (o verde claro lia como blocos de brinquedo de cima)
for name, m in raw["materials"].items():
    if m["kind"] == "floor":
        m.update({"map": "tex/floor_diff.webp", "roughMap": "tex/floor_rough.webp", "normalMap": "tex/floor_nor.webp", "size": m.get("tile", 6.0)})
        assert all(os.path.exists(os.path.join(P1B, m[k])) for k in ("map", "roughMap", "normalMap")), "piso do trecho ausente"
    elif m["kind"] == "pbr":
        tid, sat = m["tid"], m["sat"]
        kd = f"{tid}_diff_s{int(round(sat * 100))}.webp"
        if not os.path.exists(os.path.join(TEX, kd)):
            c = srgb_to_lin(load(ph(tid, "diff"), args.tex))
            if sat != 1.0:
                v = c.max(-1, keepdims=True)
                c = v - (v - c) * sat
            save(lin_to_srgb(c), os.path.join(TEX, kd))
        m["map"] = "tex/" + kd
        if "rough" in m and ph(tid, "rough"):
            kr = f"{tid}_rough.webp"
            if not os.path.exists(os.path.join(TEX, kr)):
                save(load(ph(tid, "rough"), args.tex, "L"), os.path.join(TEX, kr))
            m["roughMap"] = "tex/" + kr
        kn = f"{tid}_nor.webp"
        if not os.path.exists(os.path.join(TEX, kn)) and ph(tid, "nor_gl"):
            save(load(ph(tid, "nor_gl"), args.tex), os.path.join(TEX, kn), q=90)
        if os.path.exists(os.path.join(TEX, kn)):              # textura sem mapa de normais (granito da praça): só cor e rugosidade
            m["normalMap"] = "tex/" + kn
    elif m["kind"] == "emit_tex":
        src = m.pop("src")
        k = os.path.splitext(os.path.basename(src))[0] + ".webp"
        if not os.path.exists(os.path.join(TEX, k)) or k.startswith(("scr_hq_", "ui_hq_")):
            save(load(src), os.path.join(TEX, k), q=90)
        m["map"] = "tex/" + k
lut = os.path.join(P1B, "lut_agx.png")
assert os.path.exists(lut), "LUT do trecho ausente"
for z in data["zones"]:
    glb_quantize.main(os.path.join(CACHE, f"{z['id']}_raw.glb"), os.path.join(OUT, z["file"]))
    z["bytes"] = os.path.getsize(os.path.join(OUT, z["file"]))
    print(f"zona {z['id']}: {z['bytes'] / 1e6:.2f} MB")
# R8: as lightmaps do trecho (E3) também ganham a versão leve; a lista vai no data.json da sede (o do trecho não muda)
base = json.load(open(os.path.join(P1B, "data.json")))
data["liteLightmaps"] = {}
for key, info in base["lightmaps"].items():
    src = os.path.join(P1B, info["file"])
    fs = "hq/base_" + os.path.splitext(os.path.basename(info["file"]))[0] + "_s.webp"
    im = Image.open(src)
    im.resize((max(1, im.size[0] // 2), max(1, im.size[1] // 2)), Image.LANCZOS).save(os.path.join(P1B, fs), "WEBP", quality=args.lm_quality, method=6)
    data["liteLightmaps"][key] = fs
json.dump(data, open(os.path.join(OUT, "data.json"), "w"), ensure_ascii=False, separators=(",", ":"))
tot = sum(os.path.getsize(os.path.join(OUT, f)) for f in os.listdir(OUT))
print(f"sede: {tot / 1e6:.1f} MB em {OUT}")
