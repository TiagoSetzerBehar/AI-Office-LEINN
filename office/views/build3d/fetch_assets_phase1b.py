"""Baixa os assets CC0 extras da Poly Haven usados na correção da Fase 1 (T-0021).

Uso:  python3 fetch_assets_phase1b.py <pasta_de_assets>
Complementa a pasta de fetch_assets.py (mesma origem, mesma licença CC0) e acrescenta
as entradas ao manifest.json existente. Só usa a API pública (api.polyhaven.com) e o
servidor de arquivos (dl.polyhaven.org). Nada é gravado no repositório.
Caminhos conferidos (dentro da pasta), md5 conferido e manifest atômico: ver fetch_assets.py.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fetch_assets import API, fetch_map, fetch_model, get_json, write_manifest  # noqa: E402

MODELS = [
    "pachira_aquatica_01", "calathea_orbifolia_01", "anthurium_botany_01", "shrub_02",
    "book_encyclopedia_set_01", "ceramic_vase_02", "ceramic_vase_03",
]
# textura -> (resolução, mapas)  — PBR completo (cor + rugosidade + normal)
TEXTURES = {
    "large_floor_tiles_02": ("2k", ["Diffuse", "Rough", "nor_gl"]),
    "concrete_wall_008": ("2k", ["Diffuse", "Rough", "nor_gl"]),
    "brushed_concrete": ("1k", ["Diffuse", "Rough", "nor_gl"]),
    "fabric_leather_02": ("1k", ["Diffuse", "Rough", "nor_gl"]),
    "wool_boucle": ("1k", ["Diffuse", "nor_gl", "Rough"]),
    "oak_veneer_01": ("1k", ["Diffuse", "Rough", "nor_gl"]),
    "natural_walnut_veneer": ("1k", ["Diffuse", "Rough", "nor_gl"]),
    "black_oak_veneer": ("1k", ["Diffuse", "Rough", "nor_gl"]),
    "granite_tile": ("2k", ["Diffuse", "Rough"]),             # variação sutil do piso (rodada 2)
}


def main(root):
    mpath = os.path.join(root, "manifest.json")
    manifest = json.load(open(mpath)) if os.path.exists(mpath) else {
        "source": "https://polyhaven.com", "license": "CC0 1.0", "assets": {}}
    for mid in MODELS:
        manifest["assets"][mid] = fetch_model(root, mid)
        print("modelo", mid)
    for tid, (res, maps) in TEXTURES.items():
        files = get_json(f"{API}/files/{tid}")
        out = {}
        for m in maps:
            if m not in files or res not in files[m]:
                print("  (sem mapa)", tid, m)
                continue
            out[m] = fetch_map(root, tid, files[m][res]["jpg"])
        manifest["assets"][tid] = {"type": "texture", "res": res, "url": f"https://polyhaven.com/a/{tid}", "maps": out}
        print("textura", tid, sorted(out))
    write_manifest(mpath, manifest)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("uso: python3 fetch_assets_phase1b.py <pasta_de_assets>")
    os.makedirs(sys.argv[1], exist_ok=True)
    main(os.path.abspath(sys.argv[1]))
