"""Empacota o protótipo para o Artifact (que não serve .glb nem .hdr).
O conteúdo não muda: o GLB e as sondas HDR viram base64 dentro de arquivos .json,
e a página é copiada com o carregamento ajustado (GLTFLoader.parse / RGBELoader.parse)."""
import base64, json, pathlib, shutil, sys
src = pathlib.Path(sys.argv[1]); out = pathlib.Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
data = json.loads((src / 'phase1.json').read_text())
(out / 'phase1-glb.json').write_text(json.dumps({'b64': base64.b64encode((src / 'phase1.glb').read_bytes()).decode()}))
probes = {p['file']: base64.b64encode((src / p['file']).read_bytes()).decode() for p in data['probes']}
(out / 'probes.json').write_text(json.dumps(probes))
for f in ['phase1.json', 'bg.jpg', *{l['file'] for l in data['lightmaps'].values()}]:
    shutil.copy(src / f, out / f)
html = (src / 'phase1.html').read_text()
old_glb = "new Promise((res, rej) => new GLTFLoader(manager).load('phase1.glb', res, undefined, rej)),"
new_glb = "fetch('phase1-glb.json').then((r) => r.json()).then((j) => new Promise((res, rej) => new GLTFLoader(manager).parse(b64buf(j.b64), '', res, rej))),"
old_hdr = "function loadHDR(url) { return new Promise((res, rej) => rgbe.load(url, res, undefined, rej)); }"
new_hdr = ("function b64buf(s) { const b = atob(s); const u = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return u.buffer; }\n"
           "const probesB64 = await (await fetch('probes.json')).json();\n"
           "function loadHDR(url) { const d = rgbe.parse(b64buf(probesB64[url])); const t = new THREE.DataTexture(d.data, d.width, d.height, THREE.RGBAFormat, d.type); "
           "t.colorSpace = THREE.LinearSRGBColorSpace; t.minFilter = t.magFilter = THREE.LinearFilter; t.generateMipmaps = false; t.flipY = true; t.needsUpdate = true; return Promise.resolve(t); }")
assert old_glb in html and old_hdr in html, 'carregamento mudou'
html = html.replace(old_hdr, new_hdr).replace(old_glb, new_glb)
(out / 'phase1.html').write_text(html)
for f in sorted(out.iterdir()): print(f.name, f.stat().st_size)
