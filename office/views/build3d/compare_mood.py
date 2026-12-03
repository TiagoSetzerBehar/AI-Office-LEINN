"""Folhas de comparação de atmosfera (T-0023), lado a lado, por ângulo.
Na folha do ângulo do alvo entra também a imagem-alvo como terceira coluna.

Padrão (rodada 0): "Atual (noite)" x "Blue hour", com night-*.png e bluehour-*.png na mesma pasta.
    python3 compare_mood.py --dir <entregas> --alvo <alvo v2>
Rodada 1: "Blue hour v1" x "Blue hour v2" (pastas diferentes, mesmo prefixo):
    python3 compare_mood.py --dir <entregas>/r2 --alvo <alvo v2> \
        --a-dir <entregas> --a-prefix bluehour- --a-label "Blue hour v1" \
        --b-prefix bluehour- --b-label "Blue hour v2"
Grava compare-alvo.png, compare-visao-geral.png, compare-sala.png e compare-andar.png em --dir.
"""
import argparse
import os

from PIL import Image, ImageDraw, ImageFont

ap = argparse.ArgumentParser()
ap.add_argument("--dir", required=True, help="pasta de saída (e, por padrão, das duas colunas)")
ap.add_argument("--alvo", required=True)
ap.add_argument("--w", type=int, default=960)
ap.add_argument("--a-dir", default=None)
ap.add_argument("--a-prefix", default="night-")
ap.add_argument("--a-label", default="Atual (noite)")
ap.add_argument("--b-dir", default=None)
ap.add_argument("--b-prefix", default="bluehour-")
ap.add_argument("--b-label", default="Blue hour")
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
    p = os.path.join(args.dir, name)
    out.save(p, optimize=True)
    print(p, out.size)


A, B = args.a_dir or args.dir, args.b_dir or args.dir
for ang, fname, extra in (("alvo", "alvo-angulo", True), ("visao-geral", "visao-geral", False),
                          ("sala", "sala", False), ("andar", "andar", False)):
    panels = [(args.a_label, f"{A}/{args.a_prefix}{fname}.png"), (args.b_label, f"{B}/{args.b_prefix}{fname}.png")]
    if extra:
        panels.append(("Alvo v2 (referência)", args.alvo))
    sheet(f"compare-{ang}.png", panels)
