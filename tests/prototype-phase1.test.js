// Protótipo 3D da Fase 1 (T-0020): confere os arquivos publicados ao lado da página.
// Não abre navegador nem Blender: valida tamanho, formato do GLB, 2º UV dos lightmaps,
// referências entre página, JSON e arquivos, e que as pessoas existem no registro.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const DIR = path.join(ROOT, 'office/views/prototype');
const MB = 1024 * 1024;
const has = fs.existsSync(path.join(DIR, 'phase1.glb'));

function readGlbJson(file) {
  const buf = fs.readFileSync(file);
  assert.equal(buf.toString('utf8', 0, 4), 'glTF', 'cabeçalho glTF');
  assert.equal(buf.readUInt32LE(4), 2, 'glTF 2.0');
  const len = buf.readUInt32LE(12);
  assert.equal(buf.toString('utf8', 16, 20), 'JSON');
  return JSON.parse(buf.toString('utf8', 20, 20 + len));
}

test('fase 1: todo arquivo publicado cabe no limite de 15 MB e o GLB na meta de 12 MB', { skip: !has }, () => {
  for (const f of fs.readdirSync(DIR)) {
    const size = fs.statSync(path.join(DIR, f)).size;
    assert.ok(size <= 15 * MB, `${f} tem ${(size / MB).toFixed(1)} MB`);
  }
  assert.ok(fs.statSync(path.join(DIR, 'phase1.glb')).size <= 12 * MB, 'GLB acima da meta de 12 MB');
});

test('fase 1: GLB sem decoders bloqueados pelo CSP e com 2º UV nos lightmaps', { skip: !has }, () => {
  const j = readGlbJson(path.join(DIR, 'phase1.glb'));
  const used = j.extensionsUsed || [];
  for (const bad of ['KHR_draco_mesh_compression', 'KHR_texture_basisu', 'EXT_meshopt_compression']) {
    assert.ok(!used.includes(bad), `extensão proibida: ${bad}`);
  }
  const data = JSON.parse(fs.readFileSync(path.join(DIR, 'phase1.json'), 'utf8'));
  const lmNodes = j.nodes.filter((n) => n.extras && n.extras.lightmap);
  assert.ok(lmNodes.length >= 4, 'piso, arquitetura, forro e mobiliário com lightmap');
  for (const n of lmNodes) {
    assert.ok(fs.existsSync(path.join(DIR, n.extras.lightmap)), `lightmap ausente: ${n.extras.lightmap}`);
    assert.ok(data.lightmaps[n.name], `phase1.json sem o lightmap de ${n.name}`);
    for (const p of j.meshes[n.mesh].primitives) {
      assert.ok('TEXCOORD_1' in p.attributes, `${n.name} sem TEXCOORD_1 (uv1)`);
    }
  }
  const names = new Set(j.nodes.map((n) => n.name));
  for (const want of ['LM_floor', 'LM_arch', 'LM_ceiling', 'LM_props', 'room_automacao_glass', 'room_ia-dados_glass', 'room_direcao_glass', 'stair_glass', 'mezz_rail_glass', 'LED_stair', 'tree_leaves']) {
    assert.ok(names.has(want), `falta o objeto ${want}`);
  }
  const ceiling = j.nodes.filter((n) => n.extras && n.extras.layer === 'ceiling');
  assert.ok(ceiling.some((n) => n.name === 'LM_ceiling'), 'forro precisa estar na camada separada');
});

test('fase 1: página, JSON e arquivos se referenciam corretamente', { skip: !has }, () => {
  const html = fs.readFileSync(path.join(DIR, 'phase1.html'), 'utf8');
  const data = JSON.parse(fs.readFileSync(path.join(DIR, 'phase1.json'), 'utf8'));
  assert.match(html, /three@0\.160\.0\/build\/three\.module\.js/);
  assert.doesNotMatch(html, /draco|ktx2|basis/i);
  assert.doesNotMatch(html, /versions\//);
  for (const f of ['phase1.glb', 'phase1.json', 'bg.jpg']) assert.ok(html.includes(`'${f}'`), `página não carrega ${f}`);
  for (const p of data.probes) assert.ok(fs.existsSync(path.join(DIR, p.file)), `sonda ausente: ${p.file}`);
  for (const v of ['overview', 'closeup', 'walk', 'reference']) assert.ok(data.cameras[v], `câmera ${v}`);
  assert.deepEqual(data.rooms.map((r) => r.id).sort(), ['automacao', 'direcao', 'ia-dados']);
  assert.ok(data.meta.ml > 3 && data.meta.ceil >= 7, 'mezanino e pé-direito alto');
});

test('fase 1: pessoas da página existem no registro e cabem nas mesas (pessoas + 1 sobra)', { skip: !has }, () => {
  const html = fs.readFileSync(path.join(DIR, 'phase1.html'), 'utf8');
  const data = JSON.parse(fs.readFileSync(path.join(DIR, 'phase1.json'), 'utf8'));
  const reg = JSON.parse(fs.readFileSync(path.join(ROOT, 'office/registry/agents.json'), 'utf8'));
  const agents = Array.isArray(reg) ? reg : reg.agents;
  const ids = new Set(agents.map((a) => a.id));
  const block = html.slice(html.indexOf('const PEOPLE = {'), html.indexOf('const ROOM_TEXT'));
  const rooms = {};
  let cur = null;
  for (const line of block.split('\n')) {
    const r = line.match(/^\s+'?([a-z-]+)'?: \[/);
    if (r) cur = r[1];
    for (const m of line.matchAll(/\['([a-z0-9-]+)', '/g)) (rooms[cur] ||= []).push(m[1]);
  }
  assert.deepEqual(Object.keys(rooms).sort(), ['automacao', 'direcao', 'ia-dados']);
  for (const [room, list] of Object.entries(rooms)) {
    for (const id of list) assert.ok(ids.has(id), `${id} não está no registro`);
    const seats = data.seats.filter((s) => s.room === room).length;
    if (room !== 'direcao') assert.equal(seats, list.length + 1, `${room}: ${seats} mesas para ${list.length} pessoas`);
    else assert.ok(seats >= list.length);
  }
});
