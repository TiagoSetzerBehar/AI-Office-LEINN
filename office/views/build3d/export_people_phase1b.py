"""E3 (T-0028): funcionários Rocketbox animados para o navegador (phase1b.html).

Gera, para cada avatar-base, um GLB com pele e esqueleto, LOD, texturas 1024 WebP e 5 clipes em loop
(sentado digitando, sentado parado, falando, ouvindo, ocioso em pé) — ver rocketbox_people.export_avatar_glb.
Também grava as variantes de cor da roupa (WebP) e `people.json` (manifesto lido pela página).

Só homens, roupa profissional (decisão do fundador). Os arquivos brutos (FBX/TGA) ficam no clone, fora do
repositório; o que vai para o repositório são os GLB/WebP convertidos (MIT, listados em vendor/rocketbox/README.md).

Uso (Python com bpy):
    python export_people_phase1b.py --rocketbox <clone> --cache <rascunho> --out office/views/prototype/phase1b/people \
        [--only Business_Male_02]
"""
import argparse
import json
import os
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rocketbox_people as rbp  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--rocketbox", required=True)
ap.add_argument("--cache", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--only", default="")
ap.add_argument("--lod", type=float, default=0.35)
args = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])

SHIRT_BLUE = (0.78, 0.84, 0.92)
SHIRT_WHITE = (0.93, 0.93, 0.92)
SAND = (0.68, 0.60, 0.46)                 # blazer areia (sobre o tweed: o desenho do tecido continua)
# recortes por região de cor (rocketbox_people._hsv_mask)
SHIRT_05 = {"hue": 0.79, "width": 0.07, "sat_min": 0.2}                                     # camisa roxa do Business_Male_05
SHIRT_A03 = {"hue": 0.975, "width": 0.035, "sat_min": 0.35}                                 # camisa bordô do Male_Adult_03
TWEED_A03 = {"hue": 0.10, "width": 0.06, "sat_min": 0.06, "sat_max": 0.33, "val_min": 0.15, "val_max": 0.5}   # sem pegar a pele
WHITE_06 = {"hue": None, "sat_max": 0.12, "val_min": 0.45}                                  # camisa branca do Business_Male_06
TIE_01 = {"hue": 0.995, "width": 0.06, "sat_min": 0.5}                                      # gravata vermelha do Business_Male_01 (a pele fica de fora: matiz ≥ 0,045, saturação < 0,5)
TIE_DARK = (0.075, 0.085, 0.12)                                                             # gravata grafite-azulada (seda escura)


def rule(mask, to):
    return {**mask, "to": to}


# avatar-base -> recoloração padrão (a do piloto), variantes de cor da roupa e se é terno escuro
# (a página usa "dark" para limitar o terno escuro a ~40% por sala)
CAST = {
    # E5a (T-0031): visual próprio do fundador, "executivo elegante" (sem copiar personagem nem ator): o único avatar de
    # cabelo escuro que ninguém mais usa, terno preto, camisa branca e gravata escura. "founder": a página reserva este
    # avatar só para o fundador (fica fora do catálogo de roupas dos funcionários).
    "Professions/Business_Male_01": {"label": "terno preto impecável, camisa branca, gravata grafite", "dark": True, "founder": True,
                                     "recolor": {"body": [rule(TIE_01, TIE_DARK), rule(TIE_01, TIE_DARK), rule(WHITE_06, SHIRT_WHITE)]},   # 2 passadas: borda da gravata sem vermelho
                                     "variants": {}},
    "Professions/Business_Male_02": {"label": "terno azul-marinho com gravata", "dark": True, "recolor": None, "variants": {}},
    "Professions/Business_Male_03": {"label": "terno preto com gravata", "dark": True, "recolor": None, "variants": {}},
    "Professions/Business_Male_05": {"label": "terno grafite xadrez, camisa branca", "dark": True,
                                     "vlabels": {"azul": "terno grafite xadrez, camisa azul-clara"},
                                     "recolor": {"body": [rule(SHIRT_05, SHIRT_WHITE)]},
                                     "variants": {"azul": [rule(SHIRT_05, SHIRT_BLUE)]}},
    "Professions/Business_Male_06": {"label": "camisa social branca, sem paletó", "dark": False, "recolor": None,
                                     "vlabels": {"azul": "camisa social azul-clara, sem paletó"},
                                     "variants": {"azul": [rule(WHITE_06, SHIRT_BLUE)]}},
    "Adults/Male_Adult_03": {"label": "blazer de tweed, camisa azul-clara", "dark": False, "hair_cards": False,
                             "vlabels": {"branca": "blazer de tweed, camisa branca", "areia": "blazer areia, camisa azul-clara",
                                         "areia_branca": "blazer areia, camisa branca"},
                             "recolor": {"body": [rule(SHIRT_A03, SHIRT_BLUE)]},
                             "variants": {"branca": [rule(SHIRT_A03, SHIRT_WHITE)],
                                          "areia": [rule(TWEED_A03, SAND), rule(SHIRT_A03, SHIRT_BLUE)],
                                          "areia_branca": [rule(TWEED_A03, SAND), rule(SHIRT_A03, SHIRT_WHITE)]}},
}

OUT = os.path.abspath(args.out)
CACHE = os.path.abspath(args.cache)
os.makedirs(OUT, exist_ok=True)
os.makedirs(CACHE, exist_ok=True)
man_path = os.path.join(OUT, "people.json")
manifest = json.load(open(man_path)) if os.path.exists(man_path) else {"avatars": {}}
for av, spec in CAST.items():
    base = os.path.basename(av)
    if args.only and base not in args.only.split(","):
        continue
    info = rbp.export_avatar_glb(args.rocketbox, av, os.path.join(OUT, base + ".glb"), CACHE, recolor=spec["recolor"],
                                 variants=spec["variants"], hair_cards=spec.get("hair_cards", True), lod_ratio=args.lod)
    variants = {}
    for vname, png in info.pop("variants").items():
        fn = f"{base}_{vname}.webp"
        im = bpy.data.images.load(png, check_existing=False)
        im.scale(1024, 1024)
        im.filepath_raw = os.path.join(OUT, fn)
        im.file_format = "WEBP"
        bpy.context.scene.render.image_settings.quality = 82
        im.save(quality=82) if "quality" in im.save.__doc__ else im.save()
        bpy.data.images.remove(im)
        variants[vname] = fn
    info["variants"] = variants
    info["label"] = spec["label"]
    info["dark"] = spec["dark"]
    info["variantLabels"] = spec.get("vlabels", {})
    if spec.get("founder"):
        info["founder"] = True
    manifest["avatars"][base] = info
manifest["clips"] = {k: {"anim": v[0], "frames": [v[1], v[2]], "step": v[3], "typing": v[4]} for k, v in rbp.CLIPS.items()}
manifest["source"] = "Microsoft Rocketbox (MIT), ver vendor/rocketbox/README.md"
tmp = man_path + ".part"
with open(tmp, "w") as f:
    json.dump(manifest, f, ensure_ascii=False, indent=1)
os.replace(tmp, man_path)
print("people.json:", sorted(manifest["avatars"]))
