"""Folhas de comparação: render Cycles × capturas reais da página no navegador.

Etapa 2 (T-0022): alvo, Cycles r2 e app.
    python3 compare_phase1b.py --shots <app-*.png e 360-atrio.png> --r2 <renders r2> --alvo <alvo v2> --out <entregas>
E3 (T-0028): Cycles da luz final (deliverables/T-0027/luz-*.png) × app, nos 4 ângulos.
    python3 compare_phase1b.py --e3 --shots <app-*.png> --cycles office/businesses/<id>/deliverables/T-0027 --out <entregas>
"""
import argparse
import os

from PIL import Image, ImageDraw, ImageFont

ap = argparse.ArgumentParser()
ap.add_argument("--shots", required=True)
ap.add_argument("--r2", default="")
ap.add_argument("--alvo", default="")
ap.add_argument("--e3", action="store_true", help="luz final (T-0027) × app (T-0028), 4 ângulos")
ap.add_argument("--cycles", default="", help="pasta com luz-*.png (Cycles, luz final)")
ap.add_argument("--out", required=True)
ap.add_argument("--w", type=int, default=960)
args = ap.parse_args()
W, H, BAR = args.w, args.w * 9 // 16, 44
FONT = None
for fp in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/crosextra/Carlito-Bold.ttf"):
    if os.path.exists(fp):
        FONT = ImageFont.truetype(fp, 22)
        break


def fit(path):
    im = Image.open(path).convert("RGB")
    s = max(W / im.width, H / im.height)                 # preenche 16:9 (o alvo tem a interface por cima)
    im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    x, y = (im.width - W) // 2, (im.height - H) // 2
    return im.crop((x, y, x + W, y + H))


def sheet(name, panels):
    out = Image.new("RGB", (W * len(panels) + 8 * (len(panels) - 1), H + BAR), (14, 14, 16))
    d = ImageDraw.Draw(out)
    for i, (label, path) in enumerate(panels):
        x = i * (W + 8)
        out.paste(fit(path), (x, BAR))
        d.text((x + 14, 10), label, fill=(242, 238, 232), font=FONT)
    p = os.path.join(args.out, name)
    out.save(p, optimize=True)
    print(p, out.size)


S, R = args.shots, args.r2
if args.e3:
    for key, label in (("alvo-angulo", "ângulo do alvo"), ("visao-geral", "visão geral"), ("sala", "Automação & Tecnologia"),
                       ("andar", "modo Andar")):
        sheet(f"compare-{key}.png", [(f"Cycles T-0027, luz final ({label})", f"{args.cycles}/luz-{key}.png"),
                                     (f"App no navegador, three.js ({label})", f"{S}/app-{key}.png")])
    raise SystemExit(0)
sheet("compare-alvo.png", [("Alvo v2 (direção de arte)", args.alvo), ("Cycles r2 (look-dev aprovado)", f"{R}/alvo-angulo.png"),
                           ("App no navegador (three.js, ao vivo)", f"{S}/app-alvo-angulo.png")])
sheet("compare-andar.png", [("Cycles r2 (modo Andar)", f"{R}/andar.png"), ("App no navegador (modo Andar)", f"{S}/app-andar.png"),
                            ("360° Cycles no visualizador", f"{S}/360-atrio.png")])
sheet("compare-visao-geral.png", [("Cycles r2 (visão geral)", f"{R}/visao-geral.png"), ("App no navegador (visão geral)", f"{S}/app-visao-geral.png")])
sheet("compare-sala.png", [("Cycles r2 (Automação & Tecnologia)", f"{R}/sala.png"), ("App no navegador (dentro da sala)", f"{S}/app-sala.png")])
