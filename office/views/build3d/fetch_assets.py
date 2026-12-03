"""Baixa os assets CC0 da Poly Haven usados na Fase 1 (T-0020).

Uso:  python3 fetch_assets.py <pasta_de_assets>
A pasta de assets fica FORA do repositório (rascunho). Só usa a API pública
(api.polyhaven.com) e o servidor de arquivos (dl.polyhaven.org). Licença: CC0.
Grava <pasta>/manifest.json com origem, licença e arquivos de cada asset.

Segurança (revisão de código T-0021, resolvida no T-0028): todo caminho vindo da API é conferido para ficar
dentro da pasta de destino (sem "..", sem caminho absoluto); quando a API publica o md5 do arquivo, ele é
conferido depois do download; o manifest é gravado de forma atômica (arquivo temporário + rename).
"""
import hashlib
import json
import os
import sys
import tempfile
import urllib.request

UA = {"User-Agent": "office-build/1.0"}
API = "https://api.polyhaven.com"

MODELS = [
    "sofa_02", "modern_arm_chair_01", "mid_century_lounge_chair", "coffee_table_round_01",
    "side_table_01", "potted_plant_01", "potted_plant_02", "potted_plant_04", "fern_02",
    "shrub_04", "dining_chair_02", "ceramic_vase_01", "classic_laptop", "desk_lamp_arm_01",
    "modern_ceiling_lamp_01",
]
# textura -> (resolução, mapas)
TEXTURES = {
    "large_floor_tiles_02": ("2k", ["Diffuse", "Rough", "nor_gl"]),
    "oak_veneer_01": ("1k", ["Diffuse", "Rough"]),
    "natural_walnut_veneer": ("1k", ["Diffuse", "Rough"]),
    "black_oak_veneer": ("1k", ["Diffuse", "Rough"]),
    "rough_linen": ("1k", ["Diffuse"]),
    "white_plaster_02": ("1k", ["Diffuse"]),
    "concrete_tile_facade": ("1k", ["Diffuse", "Rough"]),
}
HDRIS = {"shanghai_bund": "2k"}


def get_json(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return json.load(r)


def safe_join(base, rel):
    """Junta `rel` (vindo da API) a `base` e garante que o resultado fica dentro de `base`."""
    rel = str(rel).replace("\\", "/")
    parts = rel.split("/")
    if not rel or os.path.isabs(rel) or rel.startswith("/") or ".." in parts or (len(rel) > 1 and rel[1] == ":"):
        raise ValueError(f"caminho recusado (fora da pasta de destino): {rel!r}")
    base_abs = os.path.realpath(base)
    dest = os.path.realpath(os.path.join(base_abs, *parts))
    if os.path.commonpath([base_abs, dest]) != base_abs:
        raise ValueError(f"caminho recusado (fora da pasta de destino): {rel!r}")
    return dest


def _md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url, dest, md5=None):
    """Baixa `url` para `dest` (escrita atômica). Com `md5` (publicado pela API), confere o arquivo."""
    if os.path.exists(dest) and os.path.getsize(dest) > 0 and (not md5 or _md5(dest) == md5):
        return
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300) as r:
        data = r.read()
    if md5 and hashlib.md5(data).hexdigest() != md5:
        raise ValueError(f"md5 não confere: {url}")
    with open(dest + ".part", "wb") as f:
        f.write(data)
    os.replace(dest + ".part", dest)


def write_manifest(path, manifest):
    """Grava o manifest de forma atômica (um arquivo pela metade nunca substitui o anterior)."""
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".manifest-", suffix=".json")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(manifest, f, indent=2)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def fetch_model(root, mid, res="1k"):
    """Modelo glTF da Poly Haven: arquivo principal + os arquivos incluídos (texturas), todos dentro da pasta."""
    g = get_json(f"{API}/files/{mid}")["gltf"][res]["gltf"]
    base = os.path.join(root, "models", mid)
    main_file = safe_join(base, os.path.basename(g["url"]))
    download(g["url"], main_file, g.get("md5"))
    for rel, inc in g.get("include", {}).items():
        download(inc["url"], safe_join(base, rel), inc.get("md5"))
    return {"type": "model", "res": res, "url": f"https://polyhaven.com/a/{mid}",
            "file": os.path.relpath(main_file, os.path.realpath(root))}


def fetch_map(root, tid, entry):
    """Um mapa de textura (entrada da API com url e md5) dentro de <root>/textures/<tid>/."""
    dest = safe_join(os.path.join(root, "textures", tid), os.path.basename(entry["url"]))
    download(entry["url"], dest, entry.get("md5"))
    return os.path.relpath(dest, os.path.realpath(root))


def main(root):
    manifest = {"source": "https://polyhaven.com", "license": "CC0 1.0", "assets": {}}
    for mid in MODELS:
        manifest["assets"][mid] = fetch_model(root, mid)
        print("modelo", mid)
    for tid, (res, maps) in TEXTURES.items():
        files = get_json(f"{API}/files/{tid}")
        out = {m: fetch_map(root, tid, files[m][res]["jpg"]) for m in maps}
        manifest["assets"][tid] = {"type": "texture", "res": res, "url": f"https://polyhaven.com/a/{tid}", "maps": out}
        print("textura", tid)
    for hid, res in HDRIS.items():
        e = get_json(f"{API}/files/{hid}")["hdri"][res]["hdr"]
        dest = safe_join(os.path.join(root, "hdri"), os.path.basename(e["url"]))
        download(e["url"], dest, e.get("md5"))
        manifest["assets"][hid] = {"type": "hdri", "res": res, "url": f"https://polyhaven.com/a/{hid}",
                                    "file": os.path.relpath(dest, os.path.realpath(root))}
        print("hdri", hid)
    write_manifest(os.path.join(root, "manifest.json"), manifest)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("uso: python3 fetch_assets.py <pasta_de_assets>")
    os.makedirs(sys.argv[1], exist_ok=True)
    main(os.path.abspath(sys.argv[1]))
