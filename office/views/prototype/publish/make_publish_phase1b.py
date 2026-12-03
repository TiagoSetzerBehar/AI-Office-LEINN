"""Empacota a etapa 2 da Fase 1 (phase1b.html + atrio360.html) para o Artifact.

O Artifact não serve .glb e limita cada arquivo a 15 MB. Aqui:
  - o GLB vira base64 dentro de scene-glb.json (a página lê com GLTFLoader.parse; PACKED = true);
  - tudo fica numa pasta só (texturas tex/x.webp -> tex_x.webp, com o data.json reescrito);
  - as páginas passam a ler os arquivos da própria pasta (ASSET = '');
  - E3 (T-0028): os funcionários (people/*.glb) também viram base64 em people_<nome>-glb.json, as variantes de
    roupa e o people.json ficam com o prefixo people_ (PEOPLE_DIR = 'people_'); vai junto a licença MIT do
    Rocketbox (LICENSE-rocketbox.txt) e o agents.json, filtrado de novo aqui: só generated_at, departments, rooms
    e people (cada pessoa com a própria tarefa atual). T-0041: vão também o boletim e as lições ativas de cada pessoa e as
    metas abertas (título protegido, sem o "porquê").
Nada é publicado aqui: o script só monta a pasta. Quem publica é o Chief of Staff, depois da revisão de código.

Uso: python3 make_publish_phase1b.py <office/views/prototype> <pasta_de_saida>
"""
import base64
import json
import os
import pathlib
import shutil
import sys

LIMIT = 15 * 1024 * 1024
src = pathlib.Path(sys.argv[1])
out = pathlib.Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
assets = src / "phase1b"

data = json.loads((assets / "data.json").read_text())
for m in data["materials"].values():
    for k in ("map", "roughMap", "normalMap"):
        if k in m and m[k].startswith("tex/"):
            name = "tex_" + m[k][4:]
            shutil.copy(assets / m[k], out / name)
            m[k] = name
for lm in data["lightmaps"].values():
    shutil.copy(assets / lm["file"], out / lm["file"])
shutil.copy(assets / data["lut"]["file"], out / data["lut"]["file"])
shutil.copy(assets / "atrio360.jpg", out / "atrio360.jpg")
(out / "data.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
PERSON = ("id", "name", "role", "department", "room", "state", "percent", "open", "title", "about", "skills", "decisions",
          "review", "lessons", "how")      # T-0041 (+ "how": método, ferramentas e materiais da definição do agente): boletim e lições ativas da ficha (já enxutos e filtrados pela CLI)
TASK = ("id", "title", "status", "percent", "parent")


def pick(o, keys):
    return {k: o[k] for k in keys if k in o}


COUNTS = ("agents", "departments", "rooms", "businesses", "open_tasks")


# mesma regra de SENSITIVE_TERMS em src/tools/office-view.js: o pacote é público
SENSITIVE = ("s.l.", "sócio", "socio", "sociedade", "societ", "investid", "investim", "aporte", "equity", "valuation",
             "capital social", "cotas", "constitui", "contrato", "acordo de")
REDACTED = "Assunto confidencial"
# mesma regra de SOCIETY_TERMS (src/tools/office-view.js) para o resumo do negócio: "investidores" ali é público do produto
SOCIETY = ("s.l.", "sócio", "socio", "sociedade", "societ", "aporte", "equity", "valuation", "capital social", "cotas",
           "constitui", "contrato", "acordo de", "€", "eur ", "euros")


def safe(o):
    if "title" in o and any(w in str(o["title"]).lower() for w in SENSITIVE):
        o = {**o, "title": REDACTED}
    return o


def lean(office):
    """Só o que a página usa (mesma regra de leanOfficeData em src/tools/office-view.js)."""
    return {"generated_at": office["generated_at"],
            "departments": [pick(d, ("id", "name", "status", "mission", "topics")) for d in office["departments"]],
            "rooms": [pick(r, ("id", "name", "kind", "department")) for r in office["rooms"]],
            "people": [{**pick(p, PERSON), "task": safe(pick(p["task"], TASK)) if p.get("task") else None,
                        "recent": [safe(pick(t, ("id", "title", "status"))) for t in p.get("recent", [])]} for p in office["people"]],
            "projects": [safe(pick(p, ("id", "title", "business"))) for p in office.get("projects", [])],
            # T-0041: metas abertas com o progresso (totem)
            "goals": [safe(pick(g, ("id", "business", "title", "done", "total", "percent"))) for g in office.get("goals", [])],
            "counts": pick(office.get("counts", {}), COUNTS),
            # o que é cada negócio (só produto; a CLI já tirou as linhas da sociedade), para a conversa dos agentes
            "brief": {k: [x for x in v if not any(w in x.lower() for w in SOCIETY)] for k, v in office.get("brief", {}).items()}}


_lean = lean(json.loads((assets / "agents.json").read_text()))
_agents = json.dumps(_lean, ensure_ascii=False, separators=(",", ":"))
# T-0041: o catálogo de cargos (title, about, skills de agent-roles.pt.json) é texto fixo e genérico ("relatório para o
# investidor", "revisão de contratos" são funções, não fatos da empresa); a regra vale para o que vem das tarefas, projetos,
# metas e lições
_dyn = {**{k: v for k, v in _lean.items() if k != "brief"}, "people": [{k: v for k, v in p.items() if k not in ("title", "about", "skills", "how")} for p in _lean["people"]]}
_blow = json.dumps(_lean.get("brief", {}), ensure_ascii=False).lower()
assert not any(w in _blow for w in SOCIETY), "resumo do negócio com termo da sociedade"
_low = json.dumps(_dyn, ensure_ascii=False).lower().replace(REDACTED.lower(), "")
assert not any(w in _low for w in SENSITIVE), "agents.json do pacote com termo societário: " + str([w for w in SENSITIVE if w in _low])
(out / "agents.json").write_text(_agents)
lic = src.resolve().parents[2] / "vendor" / "rocketbox" / "LICENSE"          # MIT: o aviso vai junto das cópias convertidas
shutil.copy(lic, out / "LICENSE-rocketbox.txt")
people = assets / "people"
pidx = json.loads((people / "people.json").read_text())
for av in pidx["avatars"].values():
    glb = people / av["file"]
    (out / ("people_" + av["file"].replace(".glb", "-glb.json"))).write_text(json.dumps({"b64": base64.b64encode(glb.read_bytes()).decode()}))
    for f in av.get("variants", {}).values():
        shutil.copy(people / f, out / ("people_" + f))
shutil.copy(people / "people.json", out / "people_people.json")
if (assets / "plants.glb").exists():                     # R2 da E5a: plantas num GLB próprio
    (out / "plants-glb.json").write_text(json.dumps({"b64": base64.b64encode((assets / "plants.glb").read_bytes()).decode()}))
if (assets / "plants-far.glb").exists():                 # revisão final: versão leve das plantas de vaso (plant_check)
    (out / "plants-far-glb.json").write_text(json.dumps({"b64": base64.b64encode((assets / "plants-far.glb").read_bytes()).decode()}))
(out / "scene-glb.json").write_text(json.dumps({"b64": base64.b64encode((assets / "scene.glb").read_bytes()).decode()}))

# E5b (T-0032): a sede em zonas (phase1b/hq/): data.json, um GLB por zona (base64) e os lightmaps, com o prefixo hq_;
# as texturas novas das zonas (telas) entram como tex_<nome>, como as do trecho
hq = assets / "hq"
if (hq / "data.json").exists():
    hqd = json.loads((hq / "data.json").read_text())
    for m in hqd["materials"].values():
        for k in ("map", "roughMap", "normalMap"):
            if k in m and m[k].startswith("tex/"):
                name = "tex_" + m[k][4:]
                if not (out / name).exists():
                    shutil.copy(assets / m[k], out / name)
                m[k] = name
    for lm in hqd["lightmaps"].values():
        name = "hq_" + os.path.basename(lm["file"])
        shutil.copy(assets / lm["file"], out / name)
        lm["file"] = name
        if lm.get("fileS"):                                   # R8: versão leve (celular)
            name = "hq_" + os.path.basename(lm["fileS"])
            shutil.copy(assets / lm["fileS"], out / name)
            lm["fileS"] = name
    for k, f in list(hqd.get("liteLightmaps", {}).items()):
        name = "hq_" + os.path.basename(f)
        shutil.copy(assets / f, out / name)
        hqd["liteLightmaps"][k] = name
    for z in hqd["zones"]:
        (out / ("hq_" + z["file"].replace(".glb", "-glb.json"))).write_text(
            json.dumps({"b64": base64.b64encode((hq / z["file"]).read_bytes()).decode()}))
    (out / "hq_data.json").write_text(json.dumps(hqd, ensure_ascii=False, separators=(",", ":")))

html = (src / "phase1b.html").read_text()
for old, new in (("const ASSET = 'phase1b/';", "const ASSET = '';"), ("const PACKED = false;", "const PACKED = true;"),
                 ("const PEOPLE_DIR = 'people/';", "const PEOPLE_DIR = 'people_';"),
                 ("fetch(ASSET + 'people/people.json')", "fetch(ASSET + 'people_people.json')"),
                 ("const HQ_DIR = 'hq/';", "const HQ_DIR = 'hq_';")):
    assert old in html, f"a página mudou: {old}"
    html = html.replace(old, new)
(out / "phase1b.html").write_text(html)
pano = (src / "atrio360.html").read_text()
assert "const ASSET = 'phase1b/';" in pano
(out / "atrio360.html").write_text(pano.replace("const ASSET = 'phase1b/';", "const ASSET = '';"))

total, worst = 0, ("", 0)
for f in sorted(out.iterdir()):
    s = f.stat().st_size
    total += s
    worst = max(worst, (f.name, s), key=lambda t: t[1])
    assert s <= LIMIT, f"{f.name} passa de 15 MB ({s / 1e6:.1f} MB)"
print(f"{len(list(out.iterdir()))} arquivos, {total / 1e6:.1f} MB no total; maior: {worst[0]} ({worst[1] / 1e6:.2f} MB)")
