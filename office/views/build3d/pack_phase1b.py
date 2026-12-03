"""Correção da Fase 1, etapa 2 (T-0022): empacota o que export_phase1b.py produziu para a página phase1b.html.

Roda no Python do sistema (numpy + Pillow com WebP), sem Blender:
  - lightmaps em float (.npy) -> WebP 8 bits com codificação LogRGB (HDR, decodificada no shader, sem decoder de CDN):
        e = log2(1 + K*x) / log2(1 + K*XMAX)      x = (2^(e*log2(1 + K*XMAX)) - 1) / K
  - texturas PBR da Poly Haven (as mesmas do look-dev, sem clarear): cor (com a saturação do look-dev aplicada),
    rugosidade e normal (quando a Poly Haven não traz normal, ela é derivada do relevo da própria cor);
  - piso de porcelanato grafite: cor, rugosidade e normal num ladrilho de 6 m (mesma receita do look-dev);
  - telas, textura dos tufos de folhas e a LUT do tone mapping (AgX + look do Blender);
  - data.json final (o data_raw.json do export + arquivos e parâmetros de codificação).

Uso: python3 pack_phase1b.py --cache <rascunho do export> --assets <assets Poly Haven> --out <pasta da página>
"""
import argparse
import json
import math
import os
import shutil
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import glb_quantize  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--cache", required=True)
ap.add_argument("--assets", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--tex", type=int, default=1024, help="lado máximo das texturas PBR")
ap.add_argument("--lm-quality", type=int, default=92)
args = ap.parse_args()
CACHE, OUT = os.path.abspath(args.cache), os.path.abspath(args.out)
TEX = os.path.join(OUT, "tex")
os.makedirs(TEX, exist_ok=True)
K, XMAX = 32.0, 64.0
LOGN = math.log2(1 + K * XMAX)
RNG = np.random.default_rng(7)


def srgb_to_lin(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def lin_to_srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1 / 2.4) - 0.055)


def save(arr01, path, q=86, mode="RGB", lossless=False):
    a = np.clip(np.round(arr01 * 255.0), 0, 255).astype(np.uint8)
    im = Image.fromarray(a, mode if a.ndim == 3 else "L")
    im.save(path, "WEBP", quality=q, method=6, lossless=lossless)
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


def height_normal(h, strength):
    """Normal (convenção OpenGL) a partir de um mapa de altura que se repete nas bordas."""
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 0.5
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 0.5
    n = np.stack([-dx * strength, dy * strength, np.ones_like(h)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return n * 0.5 + 0.5


raw = json.load(open(os.path.join(CACHE, "data_raw.json")))
data = dict(raw)

# ---------------------------------------------------------------- lightmaps HDR
lms = {}
for key, info in raw["lightmaps"].items():
    x = np.load(os.path.join(CACHE, f"lm_{key}.npy")).astype(np.float32)
    x = np.nan_to_num(np.maximum(x, 0.0))
    e = np.log2(1.0 + K * np.minimum(x, XMAX)) / LOGN
    e = e + (RNG.random(e.shape) - RNG.random(e.shape)) / 255.0          # pontilhado triangular (sem faixas)
    f = save(e, os.path.join(OUT, f"lm_{key}.webp"), q=args.lm_quality)
    lms[key] = {"file": f, "w": info["w"], "h": info["h"], "enc": "logrgb", "k": K, "xmax": XMAX,
                "p50": round(float(np.median(x)), 4), "p99": round(float(np.percentile(x, 99)), 3)}
    print(f"lightmap {key}: {info['w']}x{info['h']} mediana {lms[key]['p50']} p99 {lms[key]['p99']} "
          f"-> {os.path.getsize(os.path.join(OUT, f)) / 1e6:.2f} MB")
data["lightmaps"] = lms

# ---------------------------------------------------------------- texturas dos materiais
made = {}
for name, m in raw["materials"].items():
    if m["kind"] == "pbr":
        tid, sat = m["tid"], m["sat"]
        kd = f"{tid}_diff_s{int(round(sat * 100))}"
        if kd not in made:
            c = srgb_to_lin(load(ph(tid, "diff"), args.tex))
            if sat != 1.0:
                v = c.max(-1, keepdims=True)
                c = v - (v - c) * sat
            made[kd] = save(lin_to_srgb(c), os.path.join(TEX, kd + ".webp"))
        m["map"] = "tex/" + made[kd]
        rp = ph(tid, "rough")
        if rp and "rough" in m:
            kr = f"{tid}_rough"
            if kr not in made:
                made[kr] = save(load(rp, args.tex, "L"), os.path.join(TEX, kr + ".webp"))
            m["roughMap"] = "tex/" + made[kr]
        kn = f"{tid}_nor"
        if kn not in made:
            npth = ph(tid, "nor_gl")
            if npth:
                made[kn] = save(load(npth, args.tex), os.path.join(TEX, kn + ".webp"), q=90)
            else:
                lum = load(ph(tid, "diff"), args.tex) @ np.array([0.2126, 0.7152, 0.0722], np.float32)
                made[kn] = save(height_normal(lum, 6.0), os.path.join(TEX, kn + ".webp"), q=90)
        m["normalMap"] = "tex/" + made[kn]
    elif m["kind"] == "emit_tex":
        k = os.path.splitext(os.path.basename(m["src"]))[0]
        if k not in made:
            made[k] = save(load(m["src"]), os.path.join(TEX, k + ".webp"), q=90)
        m["map"] = "tex/" + made[k]
        m.pop("src")
    elif m["kind"] == "leafcard":
        if "leafcard" not in made:
            im = Image.open(os.path.join(CACHE, "leafcard.png")).convert("RGBA")
            im.save(os.path.join(TEX, "leafcard.webp"), "WEBP", quality=88, method=6)
            made["leafcard"] = "leafcard.webp"
        m["map"] = "tex/leafcard.webp"

# ---------------------------------------------------------------- piso: porcelanato grafite em placas de 1,2 x 0,6 m (ladrilho de 6 m)
fm = raw["materials"]["M_floor"]
N, TILE = 2048, fm["tile"]
px = TILE / N
u = (np.arange(N) + 0.5) * px
U, V = np.meshgrid(u, u)                                   # U = x (m), V = y (m); linha 0 = y pequeno
row = np.floor(V / 0.6).astype(int)
off = np.where(row % 2 == 1, 0.6, 0.0)
col = np.floor((U + off) / 1.2).astype(int)
fu = (U + off) / 1.2 - col                                 # 0..1 dentro da placa
fv = V / 0.6 - row
du = np.minimum(fu, 1 - fu) * 1.2
dv = np.minimum(fv, 1 - fv) * 0.6
d = np.minimum(du, dv)
mortar = 0.0035
fac = np.clip(1.0 - (d - mortar * 0.5) / (mortar * 0.6), 0, 1)              # junta (1) -> placa (0), borda suave
nb_c, nb_r = int(round(TILE / 1.2)), int(round(TILE / 0.6))
rnd = RNG.random((nb_r, nb_c))
t = rnd[row % nb_r, col % nb_c]
c1 = srgb_to_lin(np.array([70, 66, 61]) / 255.0)
c2 = srgb_to_lin(np.array([64, 61, 57]) / 255.0)
cm = srgb_to_lin(np.array([46, 44, 41]) / 255.0)
brick = c1[None, None, :] * (1 - t[..., None]) + c2[None, None, :] * t[..., None]
gr = Image.open(ph("granite_tile", "diff")).convert("RGB").resize((N // 2, N // 2), Image.LANCZOS)
g = srgb_to_lin(np.asarray(gr).astype(np.float32) / 255.0) @ np.array([0.2126, 0.7152, 0.0722])
g = np.tile(g, (2, 2))                                     # 3 m por repetição -> 2 x 2 no ladrilho de 6 m
gmod = 0.75 + 0.5 * g / (2 * g.mean())
alb = brick * gmod[..., None]
alb = alb * (1 - fac[..., None]) + cm[None, None, :] * fac[..., None]
# ruído suave periódico (~1,4 m) para a rugosidade, como o Noise do look-dev
f = np.fft.fftfreq(N, d=px)
FX, FY = np.meshgrid(f, f)
spec = np.exp(-(FX ** 2 + FY ** 2) / (2 * 0.45 ** 2)) * (RNG.normal(size=(N, N)) + 1j * RNG.normal(size=(N, N)))
nz = np.real(np.fft.ifft2(spec))
nz = (nz - nz.mean()) / (nz.std() * 4.0) + 0.5               # ~0..1
rr = fm["rough"][0] + np.clip((nz - 0.3) / 0.4, 0, 1) * (fm["rough"][1] - fm["rough"][0])
rough = np.maximum(rr, fac * 0.55)
hgt = -fac * 0.002 / px                                       # junta rebaixada (em pixels)
nrm = height_normal(hgt, 0.3)
# a linha 0 do arquivo é o topo da imagem (v = 1 no Blender); o UV do piso é x, y em metros
fm["map"] = "tex/" + save(lin_to_srgb(alb[::-1]), os.path.join(TEX, "floor_diff.webp"), q=90)
fm["roughMap"] = "tex/" + save(rough[::-1], os.path.join(TEX, "floor_rough.webp"), q=92)
fm["normalMap"] = "tex/" + save(nrm[::-1] * [1, -1, 1] + [0, 1, 0], os.path.join(TEX, "floor_nor.webp"), q=92)
fm["size"] = TILE
print("piso: rugosidade média %.3f, albedo médio (linear) %.3f" % (float(rough.mean()), float(alb.mean())))

# ---------------------------------------------------------------- LUT do tone mapping
lut = Image.open(os.path.join(CACHE, "agx_lut16.png"))
lut = lut.convert("RGB")
lut.save(os.path.join(OUT, "lut_agx.png"))
la = np.asarray(lut).astype(np.float32) / 255.0
n = la.shape[0]
lo, hi = -12.47393, 12.5260688117
c18 = (math.log2(0.18) - lo) / (hi - lo) * (n - 1)
i = int(round(c18))
print(f"LUT {lut.size}: cinza 18% -> {la[n - 1 - i, i * n + i]} (sRGB de saída)")
data["lut"] = {"file": "lut_agx.png", "n": n, "lo": lo, "hi": hi}

json.dump(data, open(os.path.join(OUT, "data.json"), "w"), ensure_ascii=False, separators=(",", ":"))
glb_quantize.main(os.path.join(CACHE, "scene_raw.glb"), os.path.join(OUT, "scene.glb"))
pano = os.path.join(CACHE, "atrio360.jpg")
if os.path.exists(pano):
    shutil.copy(pano, os.path.join(OUT, "atrio360.jpg"))
tot = 0
for root, _d, files in os.walk(OUT):
    for fn in files:
        s = os.path.getsize(os.path.join(root, fn))
        tot += s
        if s > 1.5e6:
            print(f"  {os.path.relpath(os.path.join(root, fn), OUT)}: {s / 1e6:.2f} MB")
print(f"total: {tot / 1e6:.1f} MB em {OUT}")
