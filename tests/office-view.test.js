import { test, beforeEach, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { sandbox } from './helpers.js';
import { run } from '../src/cli.js';
import { createTask, moveTask, deliver } from '../src/lib/tasks.js';
import { addLesson } from '../src/lib/memory.js';
import { createGoal } from '../src/lib/goals.js';
import { loadDepartments } from '../src/lib/registry.js';
import {
  buildOfficeData, writeOffice, writeOfficeData, LEAN_PERSON, LEAN_TASK, renderOffice, roomOf, agentStatus, missionTopics, deskCount,
  STAGE_PERCENT, TEMPLATE, PLACEHOLDER, SPARE_DESKS, loadAgentRoles, leanOfficeData, SENSITIVE_TERMS, REDACTED_TITLE, SOCIETY_TERMS,
  scorecard, CARD_LESSONS,
} from '../src/tools/office-view.js';

const repo = path.resolve(import.meta.dirname, '..');
let sb;
beforeEach(() => {
  sb = sandbox();
  sb.write(TEMPLATE, fs.readFileSync(path.join(repo, TEMPLATE), 'utf8'));
});
afterEach(() => sb.cleanup());

const NOW = '2026-11-11T12:00:00.000Z';
const person = (data, id) => data.people.find((p) => p.id === id);

test('pessoa → sala: direção, diretor, sala da equipe pelo campo room e fallback', () => {
  const deps = loadDepartments();
  assert.equal(roomOf({ id: 'chief-of-staff', role: 'chief_of_staff' }, deps), 'direcao');
  assert.equal(roomOf({ id: 'founder', role: 'founder' }, deps), 'direcao');
  assert.equal(roomOf({ role: 'director', department: 'strategy' }, deps), 'strategy/diretor');
  assert.equal(roomOf({ role: 'specialist', department: 'automation', room: 'seguranca' }, deps), 'automation/seguranca');
  assert.equal(roomOf({ role: 'specialist', department: 'automation', room: 'nao-existe' }, deps), 'automation/produto');
  assert.equal(roomOf({ role: 'specialist', department: 'operations' }, deps), 'operations/equipe');
  assert.equal(roomOf({ role: 'specialist', department: 'nenhum' }, deps), null);
});

test('as 9 salas de Tecnologia + sala do diretor, e cada pessoa ativa está em exatamente uma sala', () => {
  const data = buildOfficeData({ now: NOW });
  const tech = data.rooms.filter((r) => r.department === 'automation');
  assert.equal(tech.length, 10);
  assert.ok(tech.some((r) => r.id === 'automation/diretor'));
  const seen = data.rooms.flatMap((r) => r.people);
  assert.equal(new Set(seen).size, seen.length);
  assert.deepEqual([...seen].sort(), data.people.map((p) => p.id).sort());
  assert.equal(person(data, 'code-reviewer').room, 'automation/qualidade');
  assert.equal(person(data, 'auto-dev').room, 'automation/produto'); // sem campo room
  assert.equal(person(data, 'ops-analyst').room, 'operations/equipe');
  assert.equal(person(data, 'ops-proposed'), undefined); // só agentes ativos
  assert.equal(person(data, 'director-planned'), undefined); // diretor planejado
  assert.equal(data.stats.rooms, data.rooms.length);
});

test('mesas proporcionais à equipe: uma por pessoa + uma sobra, sem limite fixo', () => {
  const team = (n) => ({ kind: 'team', people: Array.from({ length: n }, (_, i) => `p${i}`) });
  assert.equal(SPARE_DESKS, 1);
  assert.equal(deskCount(team(0)), 2);
  assert.equal(deskCount(team(2)), 3);
  assert.equal(deskCount(team(10)), 11);
  assert.equal(deskCount(team(160)), 161);
  assert.equal(deskCount({ kind: 'director', people: [] }), 1);
  assert.equal(deskCount({ kind: 'common', people: [] }), 0);
  const data = buildOfficeData({ now: NOW });
  for (const r of data.rooms) {
    assert.equal(r.desks, deskCount(r), r.id);
    if (r.kind === 'team' || r.kind === 'director') assert.ok(r.desks >= r.people.length, `${r.id}: toda pessoa tem mesa`);
    if (r.kind === 'team' && r.people.length) assert.ok(r.desks - r.people.length <= 2, `${r.id}: no máximo 2 sobras`);
  }
  assert.equal(data.stats.people, data.people.length);
  assert.equal(data.stats.desks, data.rooms.reduce((n, r) => n + r.desks, 0));
  assert.match(run(['office']), /pessoas no prédio .* mesas de trabalho/);
});

test('estado e percentual vêm da etapa da tarefa (sem inventar)', () => {
  assert.deepEqual(STAGE_PERCENT, { pending: 10, in_progress: 50, changes_requested: 40, review: 85, awaiting_approval: 92, done: 100 });
  assert.equal(agentStatus([]).state, 'idle');
  assert.equal(agentStatus([]).percent, null);
  assert.equal(agentStatus([{ id: 'T-0001', status: 'done' }]).state, 'idle');
  const s = agentStatus([
    { id: 'T-0001', status: 'pending', updated_at: '2026-01-02' },
    { id: 'T-0002', status: 'in_progress', updated_at: '2026-01-01' },
  ]);
  assert.equal(s.state, 'working');
  assert.equal(s.percent, 50);
  assert.equal(s.task.id, 'T-0002');
  assert.equal(s.open, 2);
  assert.equal(agentStatus([{ id: 'T-0003', status: 'changes_requested' }]).percent, 40);
  assert.equal(agentStatus([{ id: 'T-0004', status: 'awaiting_approval' }]).state, 'waiting');
  const b = agentStatus([{ id: 'T-0005', status: 'blocked' }]);
  assert.equal(b.state, 'blocked');
  assert.equal(b.percent, null);
});

test('buildOfficeData lê as tarefas reais via CLI/lib', () => {
  const t = createTask('alpha', { title: 'Montar painel', assignee: 'director-operations', createdBy: 'chief-of-staff' });
  createTask('alpha', { title: 'Revisar', assignee: 'director-strategy', createdBy: 'chief-of-staff' });
  moveTask('alpha', t.id, 'in_progress', 'director-operations');
  const data = buildOfficeData({ now: NOW });
  const ops = person(data, 'director-operations');
  assert.equal(ops.state, 'working');
  assert.equal(ops.percent, 50);
  assert.equal(ops.task.business, 'alpha');
  assert.equal(person(data, 'director-strategy').percent, 10);
  assert.equal(person(data, 'auto-dev').state, 'idle');
  assert.equal(data.stats.open_tasks, 2);
  assert.equal(data.stats.businesses, 2);
  assert.equal(data.generated_at, NOW);
});

test('negócio inativo não entra', () => {
  createTask('beta', { title: 'Tarefa do beta', assignee: 'director-strategy', createdBy: 'chief-of-staff' });
  const reg = path.join(sb.data, 'registry', 'businesses.json');
  fs.writeFileSync(reg, JSON.stringify({ businesses: [
    { id: 'alpha', name: 'Alpha', status: 'active' },
    { id: 'beta', name: 'Beta', status: 'paused' },
  ] }));
  const data = buildOfficeData({ now: NOW });
  assert.deepEqual(data.businesses.map((b) => b.id), ['alpha']);
  assert.equal(data.stats.open_tasks, 0);
  assert.equal(person(data, 'director-strategy').task, null);
  assert.ok(!JSON.stringify(data).includes('Tarefa do beta'));
});

test('missionTopics: até 4 tópicos curtos da missão', () => {
  assert.deepEqual(missionTopics('Organizar projetos, planejar atividades, acompanhar tarefas e prazos, documentar processos, outra coisa.'),
    ['Organizar projetos', 'Planejar atividades', 'Acompanhar tarefas e prazos', 'Documentar processos']);
  assert.deepEqual(missionTopics('a, b e c, e d.'), ['A', 'B e c', 'D']);
});

test('renderOffice: injeta os dados, escapa </script> e não deixa __DATA__ sobrando', () => {
  const html = renderOffice(`<script>const D = ${PLACEHOLDER};</script>`, { t: '</script><b>', x: '__DATA__ $& $1' });
  assert.ok(!html.includes(PLACEHOLDER));
  assert.ok(!html.includes('</script><b>'));
  const json = html.slice('<script>const D = '.length, -';</script>'.length);
  assert.deepEqual(JSON.parse(json), { t: '</script><b>', x: '__DATA__ $& $1' });
  assert.throws(() => renderOffice('sem marcador', {}), /exatamente um/);
});

test('writeOffice / CLI office --write gera o HTML com os dados', () => {
  createTask('alpha', { title: 'Tarefa visível', assignee: 'director-operations', createdBy: 'chief-of-staff' });
  const msg = run(['office', '--write']);
  assert.match(msg, /office\/views\/office\.html/);
  const html = fs.readFileSync(path.join(sb.root, 'office/views/office.html'), 'utf8');
  assert.ok(!html.includes(PLACEHOLDER));
  assert.ok(html.includes('Tarefa visível'));
  assert.ok(html.includes('"open_tasks":1'));
  assert.ok(html.startsWith('<title>'));
  assert.throws(() => writeOffice({ out: 'docs/x.html' }), /office\/views/);
  assert.throws(() => writeOffice({ out: '../fora.html' }), /office\/views/);
  assert.throws(() => run(['office', '--out']), /faltando valor/);
});

test('writeOfficeData / CLI office --data-out grava só os dados (trecho 3D da Fase 1)', () => {
  const t = createTask('alpha', { title: 'Tarefa do trecho', assignee: 'director-operations', createdBy: 'chief-of-staff' });
  const msg = run(['office', '--data-out', 'office/views/prototype/phase1b/agents.json']);
  assert.match(msg, /office\/views\/prototype\/phase1b\/agents\.json/);
  const data = JSON.parse(fs.readFileSync(path.join(sb.root, 'office/views/prototype/phase1b/agents.json'), 'utf8'));
  const p = data.people.find((x) => x.id === 'director-operations');
  assert.equal(p.task.title, 'Tarefa do trecho');
  assert.equal(p.task.parent, null);
  assert.equal(p.task.id, t.id);
  assert.ok(!fs.existsSync(path.join(sb.root, 'office/views/prototype/phase1b/agents.json.part')));
  // enxuto: só o que a página usa (nada de metas, negócios, estatísticas ou tarefas recentes);
  // E5b: os projetos ativos entram só com id, título e o nome do negócio (a sala Projetos mostra a lista)
  // T-0041: as metas abertas entram (totem), com id, negócio, título e progresso
  assert.deepEqual(Object.keys(data).sort(), ['brief', 'counts', 'departments', 'generated_at', 'goals', 'people', 'projects', 'rooms']);
  assert.deepEqual(Object.keys(data.counts).sort(), ['agents', 'businesses', 'departments', 'open_tasks', 'rooms'], 'só os 5 números do topo');
  for (const pr of data.projects) assert.deepEqual(Object.keys(pr).sort(), ['business', 'id', 'title']);
  for (const q of data.people) {
    // E5b: as últimas 4 tarefas voltam para a ficha (como na v3), só com id, título e status
    assert.ok(Array.isArray(q.recent) && q.recent.length <= 4, 'até 4 tarefas recentes');
    for (const t of q.recent) assert.deepEqual(Object.keys(t).sort(), ['id', 'status', 'title']);
    for (const k of Object.keys(q)) assert.ok([...LEAN_PERSON, 'task', 'recent', 'review', 'lessons'].includes(k), `campo a mais: ${k}`);
    if (q.task) for (const k of Object.keys(q.task)) assert.ok(LEAN_TASK.includes(k), `campo a mais na tarefa: ${k}`);
  }
  assert.ok(!JSON.stringify(data).includes('"goal"'));
  assert.throws(() => writeOfficeData({ out: 'docs/x.json' }), /office\/views/);
  assert.throws(() => writeOfficeData({ out: '../fora.json' }), /office\/views/);
  assert.throws(() => writeOfficeData({ out: 'office/views/x.html' }), /\.json/);
  assert.throws(() => run(['office', '--data-out']), /faltando valor/);
});

test('CLI office sem --write mostra resumo e --json devolve os dados', () => {
  assert.match(run(['office']), /agentes · 6 departamentos/);
  const data = JSON.parse(run(['office', '--json']));
  assert.ok(Array.isArray(data.people) && data.people.length > 0);
});

test('agent-roles.pt.json: cargo, função e exemplos entram no estado enxuto; arquivo inválido dá erro claro', () => {
  const file = path.join(sb.root, 'office/views/agent-roles.pt.json');
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, JSON.stringify({ roles: {
    'director-automation': { title: 'Diretor de Automação', about: 'Lidera a Tecnologia.', skills: ['Planejar', 7, '', 'Construir', 'a', 'b', 'c'] },
    'ops-analyst': { title: 'x'.repeat(200), about: { no: 1 } },
    ruim: null,
  } }));
  const roles = loadAgentRoles();
  assert.deepEqual(roles['director-automation'], { title: 'Diretor de Automação', about: 'Lidera a Tecnologia.', skills: ['Planejar', 'Construir', 'a', 'b', 'c'] });
  assert.equal(roles['ops-analyst'].title.length, 80);
  assert.equal(roles['ops-analyst'].about, null);
  assert.equal(roles.ruim, undefined);
  const lean = leanOfficeData(buildOfficeData({ now: '2026-11-14T12:00:00.000Z' }));
  const d = lean.people.find((p) => p.id === 'director-automation');
  assert.equal(d.title, 'Diretor de Automação');
  assert.deepEqual(d.skills, ['Planejar', 'Construir', 'a', 'b', 'c']);
  const o = lean.people.find((p) => p.id === 'ops-analyst');
  assert.equal(o.about, undefined, 'campo inválido não vai para o estado enxuto');
  assert.equal(lean.people.find((p) => p.id === 'founder').title, undefined, 'sem papel no arquivo: sem campo');
  fs.writeFileSync(file, '{ quebrado');
  assert.throws(() => loadAgentRoles(), /office\/views\/agent-roles\.pt\.json inválido/);
  fs.rmSync(file);
  assert.deepEqual(loadAgentRoles(), {}, 'sem arquivo: sem papéis (página mostra o cargo genérico)');
});

test('T-0032 revisão final: títulos sobre sociedade/investimento não saem nos dados publicados', () => {
  const data = {
    generated_at: 'x', departments: [], rooms: [], businesses: [{ id: 'b', name: 'B' }], stats: {},
    projects: [{ id: 'P1', title: 'Constituição da Empresa S.L. e entrada do investidor', business: 'b' }, { id: 'P2', title: 'Site novo', business: 'b' }],
    people: [{ id: 'a', title: 'Diretor', task: { id: 'T-1', title: 'acordo de sócios e aporte', status: 'in_progress' },
      recent: [{ id: 'T-2', title: 'Contrato de parceria', status: 'done' }, { id: 'T-3', title: 'Painel de vendas', status: 'done' }] }],
  };
  const lean = leanOfficeData(data);
  assert.equal(lean.projects[0].title, REDACTED_TITLE);
  assert.equal(lean.projects[1].title, 'Site novo');
  assert.equal(lean.people[0].task.title, REDACTED_TITLE);
  assert.equal(lean.people[0].recent[0].title, REDACTED_TITLE);
  assert.equal(lean.people[0].recent[1].title, 'Painel de vendas');
  assert.equal(lean.people[0].title, 'Diretor');
});

test('T-0032 revisão final: o agents.json versionado da sede não tem termo societário', () => {
  // T-0041: o catálogo de cargos (title/about/skills de agent-roles.pt.json) é texto fixo e genérico ("relatório para o
  // investidor", "revisão de contratos" são funções); a regra vale para tarefas, projetos, metas e lições
  const pub = JSON.parse(fs.readFileSync(path.join(repo, 'office/views/prototype/phase1b/agents.json'), 'utf8'));
  // fundador (2026-12-02): "how" (método, ferramentas e exemplos do livro de receitas) também é catálogo fixo das funções;
  // o resumo do negócio (brief) segue a regra da sociedade (o público do produto inclui "investidores")
  const { brief, ...rest0 } = pub;
  const dyn = { ...rest0, people: pub.people.map(({ title, about, skills, how, ...rest }) => rest) };
  const txt = JSON.stringify(dyn).toLowerCase().split(REDACTED_TITLE.toLowerCase()).join('');
  for (const w of SENSITIVE_TERMS) assert.ok(!txt.includes(w), `termo "${w}" no agents.json publicado`);
  const btxt = JSON.stringify(brief || {}).toLowerCase();
  for (const w of SOCIETY_TERMS) assert.ok(!btxt.includes(w), `termo da sociedade "${w}" no resumo do negócio`);
});

test('fundador (2026-12-02): cada agente sabe como trabalha (método, ferramentas, materiais, receitas)', async () => {
  const { methodOf, toolsText, recipesOf, materialsOf, originOf, splitFront } = await import('../src/lib/agent-how.js');
  assert.deepEqual(toolsText('Read, Glob, Write, WebSearch, WebFetch, Bash, Skill, Agent(director-x, y)'),
    ['Lê e procura nos arquivos da empresa', 'Escreve e edita documentos', 'Pesquisa na internet', 'Lê páginas da internet e cita a fonte',
      'Roda a CLI da empresa e scripts (testes, verificações)', 'Usa as skills da empresa (guias de trabalho prontos)', 'Passa trabalho para os diretores']);
  const body = ['## Role Definition', 'x', '## Core Capabilities', '* **MEDDPICC Qualification**: score', '1. **Win Planning** — plans',
    '## Competitive Positioning Strategy', '```markdown', '# Deal Assessment: [Account Name]', '# ADR-', '```', '## Communication Style'].join('\n');
  const m = methodOf(body);
  assert.deepEqual(m.method, ['MEDDPICC Qualification', 'Win Planning', 'Competitive Positioning Strategy'], 'sem títulos genéricos');
  assert.deepEqual(m.deliver, ['Deal Assessment']);
  const rec = '| Pedido | Quem | Como | Entrega |\n|---|---|---|---|\n| "Com quem fazer parceria?" | com-negocios | Lista (skill `market-research`) | Lista curta |\n| "Vale?" | diretor | Mercado | Sim/não |';
  assert.deepEqual(recipesOf(rec, 'com-negocios', false), [{ ask: 'Com quem fazer parceria?', how: 'Lista', deliver: 'Lista curta', skills: ['market-research'] }]);
  const dr = recipesOf(rec, 'director-x', true);
  assert.deepEqual(dr.map((r) => [r.who || null, r.ask]), [['com-negocios', 'Com quem fazer parceria?'], [null, 'Vale?']], 'o diretor vê as receitas da equipe, com quem faz');
  assert.deepEqual(materialsOf('Leia `CLAUDE.md`, `docs/MANUAL-DO-FUNDADOR.md`, `docs/receitas/commercial.md` e o `context.md`'),
    ['Regras da empresa (CLAUDE.md)', 'Manual do fundador', 'Livro de receitas do departamento', 'Contexto do negócio (context.md)']);
  assert.equal(originOf('<!-- origem: agency-agents/sales/sales-deal-strategist.md (MIT) -->'), 'agency-agents (sales-deal-strategist)');
  assert.equal(splitFront('---\nname: a\ntools: Read\n---\nCorpo').front.tools, 'Read');
  // dados reais do repositório: o estrategista de parcerias sabe o método dele
  const pub = JSON.parse(fs.readFileSync(path.join(repo, 'office/views/prototype/phase1b/agents.json'), 'utf8'));
  const cn = pub.people.find((p) => p.id === 'com-negocios');
  assert.ok(cn.how.method.includes('MEDDPICC Qualification'));
  assert.ok(cn.how.recipes.length >= 2 && cn.how.tools.includes('Pesquisa na internet'));
  assert.ok(pub.people.filter((p) => p.role !== 'founder').every((p) => p.how && (p.how.method.length || p.how.recipes.length)), 'todos os agentes têm método');
});

// ---------------------------------------------------------------- T-0041: boletim, lições e metas nos dados da sede
const toReview = (biz, t) => {
  deliver(biz, t.id, { agent: t.assignee, file: sb.write(`office/businesses/${biz}/deliverables/${t.id}-${Date.now()}.md`, 'x') });
  moveTask(biz, t.id, 'review', t.assignee);
};
const finish = (biz, t) => { moveTask(biz, t.id, 'in_progress', t.assignee); toReview(biz, t); moveTask(biz, t.id, 'done', 'chief-of-staff'); };

test('T-0041: boletim só com tarefa concluída (sem "0%" enganoso), por negócio e sem misturar negócios', () => {
  const a = createTask('alpha', { title: 'Plano A', assignee: 'director-operations', createdBy: 'chief-of-staff' });
  finish('alpha', a);
  const b = createTask('alpha', { title: 'Plano B', assignee: 'director-operations', createdBy: 'chief-of-staff' });
  moveTask('alpha', b.id, 'in_progress', 'director-operations');
  toReview('alpha', b);
  moveTask('alpha', b.id, 'changes_requested', 'chief-of-staff', '', { lesson: 'Faltou a fonte de cada número do plano.' });
  moveTask('alpha', b.id, 'in_progress', 'director-operations');
  moveTask('alpha', b.id, 'review', 'director-operations');
  moveTask('alpha', b.id, 'done', 'chief-of-staff');
  createTask('beta', { title: 'Só aberta', assignee: 'director-strategy', createdBy: 'chief-of-staff' });
  const data = buildOfficeData({ now: NOW });
  const ops = person(data, 'director-operations');
  assert.deepEqual(ops.review, [{ business: 'alpha', done: 2, first_time_percent: 50, avg_rounds: 0.5 }]);
  assert.equal(person(data, 'director-strategy').review, undefined, 'só tarefa aberta: sem boletim');
  assert.equal(person(data, 'founder').review, undefined);
  assert.equal(scorecard('director-operations', []), null);
  // a lição de erro do changes_requested aparece na ficha, do negócio certo
  assert.equal(ops.lessons.length, 1);
  assert.deepEqual({ ...ops.lessons[0], id: 'x' }, { business: 'alpha', id: 'x', type: 'erro', task: b.id, lesson: 'Faltou a fonte de cada número do plano.' });
  const lean = leanOfficeData(data);
  assert.deepEqual(person(lean, 'director-operations').review, ops.review);
  assert.equal(person(lean, 'director-strategy').review, undefined);
});

test('T-0041: lições na ficha: até 3 por negócio, erros primeiro; lição com termo societário não vai para o pacote', () => {
  const t = createTask('alpha', { title: 'X', assignee: 'director-automation', createdBy: 'chief-of-staff' });
  addLesson('alpha', { agent: 'director-automation', type: 'acerto', lesson: 'Rodada curta com teste para cada ponto deu certo.', task: t.id, by: 'chief-of-staff' });
  addLesson('alpha', { agent: 'director-automation', type: 'erro', lesson: 'Conferir todas as vistas antes de entregar.', by: 'chief-of-staff' });
  addLesson('alpha', { agent: 'director-automation', type: 'acerto', lesson: 'Capturas no celular junto com o computador.', by: 'chief-of-staff' });
  addLesson('alpha', { agent: 'director-automation', type: 'erro', lesson: 'Não citar o acordo de sócios em material aberto.', by: 'chief-of-staff' });
  const data = buildOfficeData({ now: NOW });
  const p = person(data, 'director-automation');
  assert.equal(p.lessons.length, CARD_LESSONS);
  assert.deepEqual(p.lessons.map((l) => l.type), ['erro', 'erro', 'acerto'], 'erros primeiro');
  const lean = person(leanOfficeData(data), 'director-automation');
  assert.ok(lean.lessons.every((l) => !/sócios/.test(l.lesson)), 'lição societária fora do pacote');
  assert.equal(lean.lessons.length, 2);
  assert.equal(person(data, 'director-strategy').lessons, undefined, 'sem lição: sem seção');
});

test('T-0041: metas abertas com progresso no pacote (título protegido; o porquê e as fechadas ficam de fora)', () => {
  const g1 = createGoal('alpha', { title: 'Lançar o MVP', why: 'validar o mercado', by: 'chief-of-staff' });
  createGoal('beta', { title: 'Entrada do investidor', by: 'chief-of-staff' });
  const a = createTask('alpha', { title: 'Loja', assignee: 'director-operations', createdBy: 'chief-of-staff', goal: g1.id });
  createTask('alpha', { title: 'Site', assignee: 'director-operations', createdBy: 'chief-of-staff', goal: g1.id });
  finish('alpha', a);
  const data = buildOfficeData({ now: NOW });
  const g = data.goals.find((x) => x.business === 'alpha');
  assert.deepEqual({ id: g.id, done: g.done, total: g.total, percent: g.percent }, { id: g1.id, done: 1, total: 2, percent: 50 });
  const lean = leanOfficeData(data);
  for (const x of lean.goals) assert.deepEqual(Object.keys(x).sort(), ['business', 'done', 'id', 'percent', 'title', 'total']);
  assert.equal(lean.goals.find((x) => x.business === 'beta').title, REDACTED_TITLE);
  assert.ok(!JSON.stringify(lean).includes('validar o mercado'), 'o porquê não vai para o pacote');
});
