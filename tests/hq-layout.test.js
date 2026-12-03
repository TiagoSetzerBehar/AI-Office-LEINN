import { test, beforeEach, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { sandbox } from './helpers.js';
import { buildOfficeData } from '../src/tools/office-view.js';
import { computeLayout, checkLayout, CORE, P, main, roomWidth, area, contains, layoutCommand } from '../src/tools/hq-layout.js';
import { run } from '../src/cli.js';
import { renderPlanSVG } from '../src/tools/hq/plan-svg.js';

let sb;
beforeEach(() => {
  sb = sandbox();
});
afterEach(() => sb.cleanup());

const NOW = '2026-11-14T12:00:00.000Z';
const roomOfLayout = (L, id) => L.rooms.find((r) => r.id === id);
const clone = (o) => JSON.parse(JSON.stringify(o));
function addDepartment(dep) {
  const file = path.join(sb.data, 'registry', 'departments.json');
  const reg = JSON.parse(fs.readFileSync(file, 'utf8'));
  reg.departments.push(dep);
  fs.writeFileSync(file, JSON.stringify(reg));
}

test('planta do registro: todas as salas uma vez, 6 zonas, nada sobreposto, mesas iguais aos dados', () => {
  const data = buildOfficeData({ now: NOW });
  const L = computeLayout(data);
  const check = checkLayout(L, data);
  assert.deepEqual(check.errors, []);
  assert.equal(L.rooms.length, data.rooms.length);
  assert.equal(L.zones.length, data.departments.length);
  assert.deepEqual(L.zones.map((z) => z.department), data.departments.map((d) => d.id));
  for (const z of L.zones) assert.ok(z.sign && z.sign.text === z.name, `placa da zona ${z.id}`);
  assert.equal(L.building.desks_now, data.stats.desks);
  for (const r of L.rooms) {
    const src = data.rooms.find((x) => x.id === r.id);
    assert.equal(r.desks, src.desks, r.id);
    assert.equal(r.people, src.people.length, r.id);
    assert.ok(r.w > 0 && r.d > 0 && ['terreo', 'mezanino'].includes(r.floor));
  }
});

test('coração preservado: Direção no mezanino e salas de vidro do trecho nas medidas originais', () => {
  const data = buildOfficeData({ now: NOW });
  const L = computeLayout(data);
  assert.deepEqual(L.core.rect, CORE.rect);
  const dir = roomOfLayout(L, 'direcao');
  assert.equal(dir.floor, 'mezanino');
  assert.deepEqual(dir.rect, CORE.direcao);
  assert.ok(L.core.features.some((f) => f.kind === 'tree'));
  assert.ok(L.core.features.some((f) => f.kind === 'stair'));
  assert.ok(L.core.features.some((f) => f.kind === 'totem'));
  // proposta A: a sala "Dados & IA" do trecho é a sala IA & Dados da Tecnologia, mantendo o nome
  const ia = roomOfLayout(L, 'automation/ia-dados');
  assert.equal(ia.in_core, true);
  assert.equal(ia.aka, 'Dados & IA');
  assert.deepEqual(ia.rect, CORE.slots.east.rect);
  assert.equal(roomOfLayout(L, 'automation/desenvolvimento').core_slot, 'west');
  // totem gerado do registro: Direção, todos os departamentos, áreas comuns, diretório
  assert.deepEqual(L.totem.entries.map((e) => e.label), ['Direção', ...data.departments.map((d) => d.name), 'Áreas comuns', 'Pessoas e salas']);
  assert.ok(!L.totem.entries.some((e) => e.label === 'Dados & IA'));
});

test('Tecnologia é a maior ala; departamentos "em breve" com luz baixa e selo', () => {
  const data = buildOfficeData({ now: NOW });
  const L = computeLayout(data);
  const tech = L.zones.find((z) => z.department === 'automation');
  assert.equal(tech.rooms.length + tech.core_rooms.length, 10);
  assert.ok(tech.sign.hero);
  const zoneArea = (z) => L.rooms.filter((r) => r.department === z.department).reduce((s, r) => s + r.area, 0);
  for (const z of L.zones) if (z !== tech) assert.ok(zoneArea(tech) > zoneArea(z));
  for (const d of data.departments.filter((dd) => dd.status !== 'active')) {
    const z = L.zones.find((zz) => zz.department === d.id);
    assert.equal(z.light, 'baixa');
    assert.equal(z.badge, 'em breve');
    for (const r of L.rooms.filter((rr) => rr.department === d.id)) assert.equal(r.light, 'baixa');
  }
  for (const id of ['comum/reunioes', 'comum/criacao', 'comum/projetos', 'comum/lounge']) assert.ok(roomOfLayout(L, id));
  assert.ok(L.expansion.some((e) => !e.inside), 'terreno de expansão fora do prédio');
  assert.ok(L.expansion.filter((e) => e.inside).length >= 4);
  assert.ok(L.circulation.some((c) => c.kind === 'alameda'));
});

test('determinística: mesma entrada, mesma planta (sem data nem aleatoriedade)', () => {
  const a = computeLayout(buildOfficeData({ now: NOW }));
  const b = computeLayout(buildOfficeData({ now: '2030-01-01T00:00:00.000Z' }));
  assert.equal(JSON.stringify(a), JSON.stringify(b));
});

test('crescimento: um 7º departamento no registro ganha zona própria sem mudar o código', () => {
  const before = computeLayout(buildOfficeData({ now: NOW }));
  addDepartment({ id: 'juridico', name: 'Jurídico & Compliance', status: 'planned', director: 'director-juridico', mission: 'Contratos, riscos e conformidade.' });
  const data = buildOfficeData({ now: NOW });
  assert.equal(data.departments.length, 7);
  const L = computeLayout(data);
  assert.deepEqual(checkLayout(L, data).errors, []);
  const z = L.zones.find((zz) => zz.department === 'juridico');
  assert.ok(z, 'zona do 7º departamento');
  assert.deepEqual(z.rooms.sort(), ['juridico/diretor', 'juridico/equipe']);
  assert.equal(z.badge, 'em breve');
  assert.ok(z.color && !Object.values(L.zones.filter((zz) => zz !== z).map((zz) => zz.color)).includes(z.color));
  assert.ok(L.building.rect.y1 > before.building.rect.y1, 'o prédio cresce para o norte');
  assert.deepEqual(L.core.rect, before.core.rect, 'o coração não muda');
});

test('crescimento: sala com mais mesas cresce dentro da zona e, sem reserva, a zona e o prédio crescem', () => {
  const data = buildOfficeData({ now: NOW });
  const base = computeLayout(data);
  // 8 mesas na Equipe de Operações: a sala passa da largura mínima e ocupa parte da reserva da zona
  const d1 = clone(data);
  d1.rooms.find((r) => r.id === 'operations/equipe').desks = 8;
  const L1 = computeLayout(d1);
  assert.deepEqual(checkLayout(L1, d1).errors, []);
  assert.ok(roomOfLayout(L1, 'operations/equipe').w > roomOfLayout(base, 'operations/equipe').w);
  assert.equal(L1.building.width, base.building.width);
  const z1 = L1.zones.find((z) => z.department === 'operations');
  assert.ok(contains(z1.rect, roomOfLayout(L1, 'operations/equipe').rect));
  assert.ok(area(z1.reserve) < area(base.zones.find((z) => z.department === 'operations').reserve));
  // 30 mesas: a zona (e o prédio) crescem
  const d2 = clone(data);
  d2.rooms.find((r) => r.id === 'operations/equipe').desks = 30;
  const L2 = computeLayout(d2);
  assert.deepEqual(checkLayout(L2, d2).errors, []);
  assert.ok(L2.building.width > base.building.width);
  assert.equal(roomOfLayout(L2, 'operations/equipe').w, roomWidth({ id: 'operations/equipe', kind: 'team', desks: 30 }, P.deptDepth));
  // Revisão de Código com 60 mesas: a ala cresce, nada se sobrepõe
  const d3 = clone(data);
  d3.rooms.find((r) => r.id === 'automation/revisao').desks = 60;
  const L3 = computeLayout(d3);
  assert.deepEqual(checkLayout(L3, d3).errors, []);
  assert.ok(area(roomOfLayout(L3, 'automation/revisao').rect) >= 60 * P.areaPerDesk);
});

test('sala do coração que não comporta mais mesas vai para a ala, com aviso; alternativa B sem âncoras', () => {
  const data = buildOfficeData({ now: NOW });
  const d = clone(data);
  d.rooms.find((r) => r.id === 'automation/ia-dados').desks = CORE.slots.east.capacity + 1;
  const L = computeLayout(d);
  assert.deepEqual(checkLayout(L, d).errors, []);
  assert.equal(roomOfLayout(L, 'automation/ia-dados').in_core, false);
  assert.equal(L.warnings.length, 1);
  assert.deepEqual(L.core.free_rooms.map((f) => f.slot), ['east']);
  const B = computeLayout(data, { anchors: {} });
  assert.deepEqual(checkLayout(B, data).errors, []);
  assert.equal(B.rooms.filter((r) => r.department === 'automation' && !r.in_core).length, 10);
  assert.equal(B.core.free_rooms.length, 2);
});

test('entrada própria: --json, --out e --svg dentro do repositório; caminho fora é recusado', async () => {
  const json = JSON.parse(await main(['--json']));
  assert.equal(json.rooms.length, 25);
  const text = await main(['--out', 'office/views/layout-test.json', '--svg', 'office/views/planta-test.svg']);
  assert.match(text, /Sede: .* m × .* m/);
  const saved = JSON.parse(fs.readFileSync(path.join(sb.root, 'office/views/layout-test.json'), 'utf8'));
  assert.deepEqual(saved, json);
  const svg = fs.readFileSync(path.join(sb.root, 'office/views/planta-test.svg'), 'utf8');
  assert.ok(svg.startsWith('<svg'));
  await assert.rejects(main(['--out', '../fora.json']), /dentro do repositório/);
  await assert.rejects(main(['--out', 'office/views/x.txt']), /\.json/);
});

test('saída só em office/views/ ou deliverables/: registro, tarefas e .git são recusados', () => {
  for (const bad of ['office/registry/zz.json', 'office/businesses/alpha/tasks/zz.json', '.git/zz.json', 'src/zz.json',
    'docs/zz.json', 'office/businesses/alpha/zz.json', 'office/views/../registry/zz.json', 'zz.json']) {
    assert.throws(() => layoutCommand({ out: bad }), /só pode gravar em office\/views\/ ou office\/businesses/, bad);
    assert.equal(fs.existsSync(path.join(sb.root, bad)), false, bad);
  }
  assert.throws(() => layoutCommand({ out: 'office/views/registry/zz.json' }), /só pode gravar/);
  const text = layoutCommand({ out: 'office/businesses/alpha/deliverables/T-0001/layout.json', svg: 'office/views/sub/planta.svg' });
  assert.match(text, /planta gravada em office\/businesses\/alpha\/deliverables\/T-0001\/layout.json/);
  assert.match(text, /desenho gravado em office\/views\/sub\/planta.svg/);
  assert.ok(fs.existsSync(path.join(sb.root, 'office/views/sub/planta.svg')));
  assert.equal(fs.existsSync(path.join(sb.root, 'office/views/sub/planta.svg.part')), false);
});

test('os dois caminhos são validados antes de gravar; a mensagem cita a opção certa', () => {
  assert.throws(() => layoutCommand({ out: 'office/views/ok.json', svg: '../x.svg' }), /^OfficeError: --svg precisa ficar dentro do repositório/);
  assert.equal(fs.existsSync(path.join(sb.root, 'office/views/ok.json')), false, '--out não pode ser gravado se o --svg é inválido');
  assert.throws(() => layoutCommand({ out: 'office/views/ok.json', svg: 'office/views/x.png' }), /--svg: o arquivo precisa terminar em \.svg/);
  assert.throws(() => layoutCommand({ out: 'office/views/x.txt' }), /--out: o arquivo precisa terminar em \.json/);
  assert.equal(fs.existsSync(path.join(sb.root, 'office/views/ok.json')), false);
});

test('link simbólico dentro do repositório apontando para fora é recusado (realpath da pasta pai)', (t) => {
  const outside = fs.mkdtempSync(path.join(path.dirname(sb.root), 'fora-'));
  t.after(() => fs.rmSync(outside, { recursive: true, force: true }));
  fs.mkdirSync(path.join(sb.root, 'office/views'), { recursive: true });
  try { fs.symlinkSync(outside, path.join(sb.root, 'office/views/link')); } catch { t.skip('sem suporte a symlink'); return; }
  assert.throws(() => layoutCommand({ out: 'office/views/link/x.json' }), /dentro do repositório/);
  assert.deepEqual(fs.readdirSync(outside), []);
  // link para outra pasta proibida do próprio repositório também não passa
  fs.symlinkSync(path.join(sb.data, 'registry'), path.join(sb.root, 'office/views/reg'));
  assert.throws(() => layoutCommand({ out: 'office/views/reg/agents2.json' }), /só pode gravar/);
});

test('um .part antigo (link para fora) não é seguido ao gravar', (t) => {
  const outside = fs.mkdtempSync(path.join(path.dirname(sb.root), 'fora-part-'));
  t.after(() => fs.rmSync(outside, { recursive: true, force: true }));
  const victim = path.join(outside, 'alvo.txt');
  fs.writeFileSync(victim, 'original');
  fs.mkdirSync(path.join(sb.root, 'office/views'), { recursive: true });
  try { fs.symlinkSync(victim, path.join(sb.root, 'office/views/p.json.part')); } catch { t.skip('sem suporte a symlink'); return; }
  layoutCommand({ out: 'office/views/p.json' });
  assert.equal(fs.readFileSync(victim, 'utf8'), 'original');
  assert.ok(JSON.parse(fs.readFileSync(path.join(sb.root, 'office/views/p.json'), 'utf8')).rooms.length > 0);
});

test('CLI: office layout [--json] [--out] [--svg]', () => {
  assert.match(run(['office', 'layout']), /Sede: .* m × .* m/);
  const j = JSON.parse(run(['office', 'layout', '--json']));
  assert.equal(j.rooms.length, 25);
  assert.match(run(['office', 'layout', '--out', 'office/views/cli.json']), /planta gravada em office\/views\/cli.json/);
  assert.deepEqual(JSON.parse(fs.readFileSync(path.join(sb.root, 'office/views/cli.json'), 'utf8')), j);
  assert.throws(() => run(['office', 'layout', '--out', 'office/registry/agents.json']), /só pode gravar/);
  assert.throws(() => run(['office', 'layout', '--svg']), /faltando valor para --svg/);
  assert.throws(() => run(['office', 'planta']), /subcomando desconhecido/);
});

test('desenho: nomes com < > " & saem escapados (nenhuma tag crua)', () => {
  addDepartment({ id: 'teste', name: '<b>"Teste" & cia</b><script>x</script>', status: 'planned', director: 'director-teste', mission: '<i>m</i>' });
  const L = computeLayout(buildOfficeData({ now: NOW }));
  const svg = renderPlanSVG(L);
  assert.ok(!svg.includes('<b>') && !svg.includes('<script>') && !svg.includes('<i>'), 'tag crua no SVG');
  assert.ok(svg.includes('&lt;b&gt;&quot;Teste&quot; &amp; cia&lt;/b&gt;') || svg.includes('&lt;b&gt;&quot;Teste&quot;'), 'nome escapado');
});

test('desenho: cada sala aparece com o nome e as zonas com a placa', () => {
  const L = computeLayout(buildOfficeData({ now: NOW }));
  const svg = renderPlanSVG(L);
  for (const z of L.zones) assert.ok(svg.includes(z.name.replace(/&/g, '&amp;')), z.name);
  for (const r of L.rooms.filter((rr) => rr.kind !== 'director' && rr.kind !== 'board')) {
    const first = r.name.split(' ')[0].replace(/&/g, '&amp;');
    assert.ok(svg.includes(first), r.name);
  }
  assert.ok(svg.includes('CORAÇÃO'));
  assert.ok(svg.includes('DIREÇÃO'));
});
