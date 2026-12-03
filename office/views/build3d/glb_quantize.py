"""Reduz o GLB sem decoders: quantiza atributos (KHR_mesh_quantization, lido nativamente pelo GLTFLoader do three.js).

  NORMAL      float x3 -> int8 normalizado (4 bytes com preenchimento, era 12)
  COLOR_0     float    -> uint16 normalizado (a página multiplica pela escala do data.json)
  TEXCOORD_n  float x2 -> uint16 normalizado quando o UV está todo em 0..1 (UV do lightmap, telas, folhas)
  POSITION    float x3 -> int16 normalizado (8 bytes, era 12) nas malhas com até 48 m de extensão (passo <= 0,73 mm):
              a escala é UNIFORME (as normais continuam certas) e vai na matriz do nó (folha), como manda a extensão.
Índices ficam como estão. Nada de Draco/meshopt/KTX2 (bloqueados pelo CSP do Artifact).

Uso: python3 glb_quantize.py entrada.glb saida.glb
"""
import json
import struct
import sys

import numpy as np

CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def read_glb(path):
    b = open(path, "rb").read()
    assert b[:4] == b"glTF"
    jl = struct.unpack("<I", b[12:16])[0]
    j = json.loads(b[20:20 + jl])
    off = 20 + jl
    bl = struct.unpack("<I", b[off:off + 4])[0]
    return j, bytes(b[off + 8:off + 8 + bl])


def accessor_array(j, binb, ai):
    a = j["accessors"][ai]
    bv = j["bufferViews"][a["bufferView"]]
    n, comps, dt = a["count"], NC[a["type"]], CT[a["componentType"]]
    item = np.dtype(dt).itemsize * comps
    stride = bv.get("byteStride", item)
    start = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    raw = np.frombuffer(binb[start:start + stride * (n - 1) + item], dtype=np.uint8)
    rows = np.lib.stride_tricks.as_strided(raw, shape=(n, item), strides=(stride, 1))
    return np.ascontiguousarray(rows).view(dt).reshape(n, comps)


def _trs(n):
    if "matrix" in n:
        return np.array(n["matrix"], np.float64).reshape(4, 4).T
    t = n.get("translation", [0, 0, 0])
    x, y, z, w = n.get("rotation", [0, 0, 0, 1])
    sc = n.get("scale", [1, 1, 1])
    R = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    M = np.eye(4)
    M[:3, :3] = R * np.array(sc)[None, :]
    M[:3, 3] = t
    return M


def quantize_positions(j, binb, max_extent=48.0):
    """Escolhe as malhas cuja POSITION pode virar int16 e ajusta a matriz dos nós (folhas) que as usam.
    Devolve {accessor: (centro, meia-extensão)}."""
    users = {}
    for ni, n in enumerate(j.get("nodes", [])):
        if "mesh" in n:
            users.setdefault(n["mesh"], []).append(ni)
    acc_meshes = {}
    for mi, m in enumerate(j["meshes"]):
        for p in m["primitives"]:
            for ai in list(p["attributes"].values()) + ([p["indices"]] if "indices" in p else []):
                acc_meshes.setdefault(ai, set()).add(mi)
    out = {}
    for mi, m in enumerate(j["meshes"]):
        nodes = users.get(mi, [])
        if not nodes or any(j["nodes"][ni].get("children") or "skin" in j["nodes"][ni] for ni in nodes):
            continue
        if any("targets" in p or "POSITION" not in p["attributes"] for p in m["primitives"]):
            continue
        accs = [p["attributes"]["POSITION"] for p in m["primitives"]]
        if any(j["accessors"][ai]["componentType"] != 5126 or len(acc_meshes[ai]) > 1 for ai in accs):
            continue
        pts = np.concatenate([accessor_array(j, binb, ai) for ai in accs]).astype(np.float64)
        lo, hi = pts.min(0), pts.max(0)
        half = float((hi - lo).max()) / 2.0
        if half <= 1e-6 or half * 2 > max_extent:
            continue
        c = (lo + hi) / 2.0
        D = np.eye(4)
        D[:3, :3] *= half
        D[:3, 3] = c
        for ni in nodes:
            n = j["nodes"][ni]
            M = _trs(n) @ D
            for k in ("translation", "rotation", "scale"):
                n.pop(k, None)
            n["matrix"] = [float(v) for v in M.T.reshape(-1)]
        for ai in accs:
            out[ai] = (c.astype(np.float32), np.float32(half))
    return out


def main(src, dst):
    j, binb = read_glb(src)
    views, chunks = [], []
    pos = 0

    def add_view(data, stride=None, target=None):
        nonlocal pos
        pad = (-pos) % 4
        if pad:
            chunks.append(b"\0" * pad)
            pos += pad
        v = {"buffer": 0, "byteOffset": pos, "byteLength": len(data)}
        if stride:
            v["byteStride"] = stride
        if target:
            v["target"] = target
        chunks.append(data)
        pos += len(data)
        views.append(v)
        return len(views) - 1

    pos_q = quantize_positions(j, binb)
    role = {}
    for m in j["meshes"]:
        for p in m["primitives"]:
            for k, ai in p["attributes"].items():
                role.setdefault(ai, k)
    used_q, saved, nq = False, 0, 0
    for ai, a in enumerate(j["accessors"]):
        if "bufferView" not in a:
            continue
        r = role.get(ai, "")
        arr = accessor_array(j, binb, ai)
        target = j["bufferViews"][a["bufferView"]].get("target")
        a.pop("byteOffset", None)
        q = None
        if ai in pos_q:
            c, half = pos_q[ai]
            q = np.zeros((len(arr), 4), np.int16)
            q[:, :3] = np.clip(np.round((arr - c) / half * 32767.0), -32767, 32767)
            a.update(componentType=5122, normalized=True, min=[int(v) for v in q[:, :3].min(0)], max=[int(v) for v in q[:, :3].max(0)])
            stride = 8
            used_q = True
        elif r == "NORMAL" and a["componentType"] == 5126:
            q = np.zeros((len(arr), 4), np.int8)
            q[:, :3] = np.clip(np.round(arr * 127.0), -127, 127)
            a.update(componentType=5120, normalized=True)
            stride = 4
            used_q = True
        elif r.startswith("COLOR_") and a["componentType"] == 5126:
            c = arr if arr.shape[1] == 4 else np.concatenate([arr, np.ones((len(arr), 1), np.float32)], 1)
            q = np.clip(np.round(c * 65535.0), 0, 65535).astype(np.uint16)
            a.update(componentType=5123, normalized=True, type="VEC4")
            stride = 8
        elif r.startswith("TEXCOORD_") and a["componentType"] == 5126 and arr.size and arr.min() >= 0.0 and arr.max() <= 1.0:
            q = np.clip(np.round(arr * 65535.0), 0, 65535).astype(np.uint16)
            a.update(componentType=5123, normalized=True)
            stride = 4
        if q is None:
            a["bufferView"] = add_view(arr.tobytes(), None, target)
        else:
            a["bufferView"] = add_view(q.tobytes(), stride, target)
            saved += arr.nbytes - q.nbytes
            nq += 1
    for im in j.get("images", []):                    # texturas embutidas (modelos da Poly Haven)
        if "bufferView" in im:
            bv = j["bufferViews"][im["bufferView"]]
            s = bv.get("byteOffset", 0)
            im["bufferView"] = add_view(binb[s:s + bv["byteLength"]])
    j["bufferViews"] = views
    blob = b"".join(chunks)
    blob += b"\0" * ((-len(blob)) % 4)
    j["buffers"] = [{"byteLength": len(blob)}]
    if used_q:
        for key in ("extensionsUsed", "extensionsRequired"):
            j.setdefault(key, [])
            if "KHR_mesh_quantization" not in j[key]:
                j[key].append("KHR_mesh_quantization")
    js = json.dumps(j, separators=(",", ":")).encode()
    js += b" " * ((-len(js)) % 4)
    out = b"glTF" + struct.pack("<II", 2, 12 + 8 + len(js) + 8 + len(blob))
    out += struct.pack("<I", len(js)) + b"JSON" + js + struct.pack("<I", len(blob)) + b"BIN\0" + blob
    open(dst, "wb").write(out)
    print(f"{src}: {len(binb) / 1e6:.2f} MB -> {dst}: {len(out) / 1e6:.2f} MB ({nq} atributos quantizados, -{saved / 1e6:.2f} MB)")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
