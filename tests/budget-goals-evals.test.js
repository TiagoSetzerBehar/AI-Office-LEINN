// T-0037: limite de uso por missão, metas e avaliação dos agentes.
import { test, beforeEach, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { sandbox } from './helpers.js';
import * as T from '../src/lib/tasks.js';
import * as G from '../src/lib/goals.js';
import * as E from '../src/lib/evals.js';
import { agentMetrics, agentReview } from '../src/lib/review.js';
import { verifyBusiness } from '../src/lib/verify.js';
import { statusReport } from '../src/tools/status-report.js';
import { run } from '../src/cli.js';

let sb;
beforeEach(() => { sb = sandbox(); });
afterEach(() => sb.cleanup());

const mission = (extra = {}, biz = 'alpha') =>
  T.createTask(biz, { title: 'Missão', assignee: 'chief-of-staff', createdBy: 'founder', ...extra });
const delegate = (parent, assignee = 'director-operations', extra = {}) =>
  T.createTask('alpha', { title: 'Sub', assignee, createdBy: 'chief-of-staff', parent: parent.id, ...extra });
const logRun = (task, agent = 'chief-of-staff') =>
  T.logRun('alpha', { task: task.id, agent, mode: 'real', summary: 'trabalho' });

// ------------------------------------------------------------ limite de uso

test('missão sem limite: comportamento atual, sem aviso', () => {
  const m = mission();
  for (let i = 0; i < 5; i++) assert.equal(logRun(m).warning, undefined);
  assert.equal(T.budgetStatus('alpha', m.id).level, 'none');
});

test('limite: aviso a partir de 80% e recusa ao atingir o limite', () => {
  const m = mission({ budgetRuns: 5 });
  assert.deepEqual(m.budget, { runs: 5, warn_percent: 80 });
  for (let i = 0; i < 3; i++) assert.equal(logRun(m).warning, undefined);
  const r4 = logRun(m); // 4/5 = 80%
  assert.match(r4.warning, /atenção: a missão T-0001 já usou 4 de 5/);
  const r5 = logRun(m);
  assert.match(r5.warning, /atingiu o limite/);
  assert.throws(() => logRun(m), /limite de uso da missão T-0001 atingido \(5\/5\)\. Só o fundador pode aumentar/);
  // o aviso não é gravado no registro de execuções
  assert.equal(T.listRuns('alpha').filter((r) => 'warning' in r).length, 0);
  assert.equal(T.listRuns('alpha').length, 5);
});

test('limite: --warn-percent configurável e validado', () => {
  const m = mission({ budgetRuns: 10, warnPercent: '50' });
  for (let i = 0; i < 4; i++) logRun(m);
  assert.match(logRun(m).warning, /50%/);
  assert.throws(() => mission({ budgetRuns: 3, warnPercent: '150' }), /warn-percent/);
  assert.throws(() => mission({ budgetRuns: '0' }), /maior que zero/);
  assert.throws(() => mission({ budgetRuns: 'abc' }), /maior que zero/);
  assert.throws(() => mission({ warnPercent: '50' }), /só vale junto com --budget-runs/);
});

test('limite: subtarefas contam no uso da missão e herdam a parada', () => {
  const m = mission({ budgetRuns: 3 });
  const s = delegate(m);
  const sp = T.createTask('alpha', { title: 'x', assignee: 'ops-analyst', createdBy: 'director-operations', parent: s.id });
  logRun(m);
  logRun(s, 'director-operations');
  logRun(sp, 'ops-analyst');
  assert.equal(T.budgetStatus('alpha', sp.id).used, 3);
  assert.equal(T.budgetStatus('alpha', sp.id).mission, m.id);
  assert.throws(() => logRun(sp, 'ops-analyst'), /limite de uso da missão T-0001 atingido/);
  assert.throws(() => delegate(m, 'director-strategy'), /limite de uso da missão T-0001 atingido/);
  assert.throws(
    () => T.createTask('alpha', { title: 'y', assignee: 'ops-analyst', createdBy: 'director-operations', parent: s.id }),
    /atingido/
  );
  // execuções de outra missão e sem tarefa não contam
  const other = mission();
  logRun(other);
  T.logRun('alpha', { agent: 'chief-of-staff', mode: 'real', summary: 'solta' });
  assert.equal(T.budgetStatus('alpha', m.id).used, 3);
});

test('limite: só na tarefa raiz e só fundador/CoS definem na criação', () => {
  const m = mission();
  assert.throws(() => delegate(m, 'director-operations', { budgetRuns: 3 }), /só na tarefa raiz/);
  assert.throws(
    () => T.createTask('alpha', { title: 'x', assignee: 'director-operations', createdBy: 'director-operations', budgetRuns: 3 }),
    /só o fundador/
  );
});

test('limite: só o fundador aumenta (CoS só com as palavras dele); histórico auditável', () => {
  const m = mission({ budgetRuns: 1 });
  logRun(m);
  assert.throws(() => T.setBudget('alpha', m.id, { runs: 5, by: 'director-operations' }), /só o fundador/);
  assert.throws(() => T.setBudget('alpha', m.id, { runs: 5, by: 'chief-of-staff' }), /exige --quote/);
  assert.throws(() => T.setBudget('alpha', m.id, { runs: 5 }), /faltando --by/);
  const st = T.setBudget('alpha', m.id, { runs: 3, by: 'chief-of-staff', quote: 'pode subir para 3' });
  assert.equal(st.limit, 3);
  assert.equal(st.warn_percent, 80);
  logRun(m);
  T.setBudget('alpha', m.id, { runs: 10, warnPercent: '90', by: 'founder' });
  const ev = T.loadTask('alpha', m.id).history.filter((h) => h.type === 'budget');
  assert.equal(ev.length, 3); // criação + 2 mudanças
  assert.deepEqual(ev[1].from, { runs: 1, warn_percent: 80 });
  assert.equal(ev[1].recorded_by, 'chief-of-staff');
  assert.equal(ev[1].quote, 'pode subir para 3');
  assert.equal(ev[1].channel, 'chat');
  assert.equal(ev[2].decided_by, 'founder');
  assert.deepEqual(ev[2].to, { runs: 10, warn_percent: 90 });
});

test('limite: não se define em subtarefa', () => {
  const m = mission();
  const s = delegate(m);
  assert.throws(() => T.setBudget('alpha', s.id, { runs: 3, by: 'founder' }), /tarefa raiz T-0001/);
});

test('CLI: budget status, run log com aviso e task show com o limite', () => {
  run(['task', 'create', '--business', 'alpha', '--title', 'M', '--assignee', 'chief-of-staff',
    '--created-by', 'founder', '--budget-runs', '2']);
  const r1 = run(['run', 'log', '--business', 'alpha', '--task', 'T-0001', '--agent', 'chief-of-staff', '--mode', 'real', '--summary', 's']);
  assert.equal(r1, 'execução registrada (real)');
  assert.match(run(['budget', 'status', '--business', 'alpha']), /T-0001: 1\/2 execuções \(50%\)/);
  assert.match(run(['task', 'show', '--business', 'alpha', '--id', 'T-0001']), /^Limite de uso: T-0001: 1\/2/);
  const r2 = run(['run', 'log', '--business', 'alpha', '--task', 'T-0001', '--agent', 'chief-of-staff', '--mode', 'real', '--summary', 's']);
  assert.match(r2, /execução registrada \(real\)\natenção: a missão T-0001 atingiu o limite de uso \(2\/2\)/);
  assert.match(run(['task', 'show', '--business', 'alpha', '--id', 'T-0001']), /\natenção: a missão T-0001 atingiu/);
  assert.throws(
    () => run(['run', 'log', '--business', 'alpha', '--task', 'T-0001', '--agent', 'chief-of-staff', '--mode', 'real', '--summary', 's']),
    /atingido \(2\/2\)/
  );
  assert.throws(() => run(['budget', 'set', '--business', 'alpha', '--id', 'T-0001', '--runs', '4', '--recorded-by', 'chief-of-staff']), /--quote/);
  const out = run(['budget', 'set', '--business', 'alpha', '--id', 'T-0001', '--runs', '4', '--by', 'founder']);
  assert.match(out, /2\/4/);
  assert.match(statusReport('alpha', {}), /## Limites de uso das missões\n- T-0001: 2\/4 execuções \(50%\)/);
});

// ------------------------------------------------------------ metas

test('metas: criação, ids sequenciais, só fundador/CoS', () => {
  const g1 = G.createGoal('alpha', { title: 'Lançar', why: 'validar', by: 'chief-of-staff' });
  const g2 = G.createGoal('alpha', { title: 'Receita', target: '100 assinantes', by: 'founder' });
  assert.equal(g1.id, 'G-01');
  assert.equal(g2.id, 'G-02');
  assert.equal(g1.status, 'open');
  assert.throws(() => G.createGoal('alpha', { title: 'x', by: 'director-operations' }), /fundador ou pelo Chief of Staff/);
  assert.throws(() => G.createGoal('alpha', { title: '', by: 'founder' }), /--title/);
  assert.equal(G.createGoal('beta', { title: 'B', by: 'founder' }).id, 'G-01'); // numeração por negócio
});

test('metas: subtarefas herdam; meta inexistente, fechada ou de outro negócio é recusada', () => {
  G.createGoal('alpha', { title: 'A', why: 'porque sim', by: 'founder' });
  G.createGoal('beta', { title: 'B', by: 'founder' });
  G.createGoal('beta', { title: 'B2', by: 'founder' }); // G-02 só existe em beta
  const m = mission({ goal: 'G-01' });
  assert.equal(m.goal, 'G-01');
  const s = delegate(m);
  assert.equal(s.goal, 'G-01');
  const sp = T.createTask('alpha', { title: 'x', assignee: 'ops-analyst', createdBy: 'director-operations', parent: s.id });
  assert.equal(sp.goal, 'G-01');
  assert.equal(mission().goal, null);
  assert.throws(() => mission({ goal: 'G-02' }), /meta G-02 não existe no negócio "alpha"/); // isolamento
  assert.throws(() => mission({ goal: 'beta/G-01' }), /id de meta inválido/);
  assert.throws(() => mission({ goal: 'G-09' }), /não existe/);
  G.createGoal('alpha', { title: 'Outra', by: 'founder' });
  assert.throws(() => delegate(m, 'director-strategy', { goal: 'G-02' }), /herdam a meta da mãe/);
  G.closeGoal('alpha', 'G-02', { by: 'founder' });
  assert.throws(() => mission({ goal: 'G-02' }), /fechada/);
  assert.throws(() => G.closeGoal('alpha', 'G-02', { by: 'founder' }), /já está fechada/);
  assert.match(run(['task', 'show', '--business', 'alpha', '--id', s.id]), /^Meta: G-01 — A\nPor quê: porque sim/);
});

test('metas: progresso = concluídas / total, sem contar canceladas', () => {
  G.createGoal('alpha', { title: 'A', by: 'founder' });
  const m = mission({ goal: 'G-01' });
  const s1 = delegate(m);
  const s2 = delegate(m, 'director-strategy');
  delegate(m, 'director-automation');
  T.moveTask('alpha', s2.id, 'cancelled', 'chief-of-staff');
  T.moveTask('alpha', s1.id, 'in_progress', 'director-operations');
  T.deliver('alpha', s1.id, { agent: 'director-operations', file: sb.write('office/businesses/alpha/deliverables/x.md', 'x') });
  T.moveTask('alpha', s1.id, 'review', 'director-operations');
  T.moveTask('alpha', s1.id, 'done', 'chief-of-staff');
  const p = G.goalProgress('G-01', T.listTasks('alpha'));
  assert.deepEqual(p, { done: 1, total: 3, percent: 33 });
  assert.match(run(['goal', 'list', '--business', 'alpha']), /G-01 \[open\] A — 1\/3 tarefas concluídas \(33%\)/);
  assert.match(run(['goal', 'show', '--business', 'alpha', '--id', 'G-01']), /Progresso: 1\/3/);
  assert.match(statusReport('alpha', {}), /## Metas\n- G-01 A — 1\/3 tarefas concluídas \(33%\)/);
});

test('metas: verify valida goals.json e referências das tarefas', () => {
  G.createGoal('alpha', { title: 'A', by: 'founder' });
  mission({ goal: 'G-01' });
  assert.equal(verifyBusiness('alpha').ok, true);
  const file = path.join(sb.data, 'businesses', 'alpha', 'goals.json');
  const data = JSON.parse(fs.readFileSync(file, 'utf8'));
  data.goals[0].id = 'G-07';
  data.goals.push({ id: 'X1', title: '', status: 'open', business: 'alpha', created_by: 'founder' });
  fs.writeFileSync(file, JSON.stringify(data));
  const r = verifyBusiness('alpha');
  assert.equal(r.ok, false);
  assert.ok(r.problems.some((p) => /T-0001: meta G-01 inexistente/.test(p)));
  assert.ok(r.problems.some((p) => /X1: id inválido/.test(p)));
  fs.writeFileSync(file, '{"nada": 1}');
  assert.ok(verifyBusiness('alpha').problems.some((p) => /formato inválido/.test(p)));
  fs.writeFileSync(file, '{quebrado');
  assert.ok(verifyBusiness('alpha').problems.some((p) => /ilegível/.test(p)));
});

// ------------------------------------------------------------ avaliação dos agentes

function deliverAndReview(t) {
  T.deliver('alpha', t.id, { agent: t.assignee, file: sb.write(`office/businesses/alpha/deliverables/${t.id}.md`, 'x') });
  T.moveTask('alpha', t.id, 'review', t.assignee);
}

test('agent review: 1ª entrega, rodadas de ajuste, bloqueios e reprovações do fundador', () => {
  const m = mission();
  const a = delegate(m); // de primeira
  const b = delegate(m); // 1 rodada de ajuste
  const c = delegate(m); // bloqueada e aberta
  for (const t of [a, b, c]) T.moveTask('alpha', t.id, 'in_progress', 'director-operations');
  deliverAndReview(a);
  T.moveTask('alpha', a.id, 'done', 'chief-of-staff');
  deliverAndReview(b);
  T.moveTask('alpha', b.id, 'changes_requested', 'chief-of-staff', '', { lesson: 'conferir os números antes de entregar' });
  T.moveTask('alpha', b.id, 'in_progress', 'director-operations');
  T.moveTask('alpha', b.id, 'review', 'director-operations');
  T.moveTask('alpha', b.id, 'done', 'chief-of-staff');
  T.moveTask('alpha', c.id, 'blocked', 'director-operations', 'falta dado');
  // reprovação do fundador numa tarefa do CoS
  T.moveTask('alpha', m.id, 'in_progress', 'chief-of-staff');
  deliverAndReview(m);
  T.requestApproval('alpha', m.id, { by: 'chief-of-staff', summary: 's' });
  T.decide('alpha', m.id, { decision: 'changes_requested', lesson: 'resumo curto e com a decisão do fundador no fim' });

  const [ops] = agentReview('alpha', { agent: 'director-operations' });
  assert.equal(ops.tasks, 3);
  assert.equal(ops.done, 2);
  assert.equal(ops.first_time, 1);
  assert.equal(ops.first_time_percent, 50);
  assert.equal(ops.avg_rounds, 0.5);
  assert.equal(ops.blocks, 1);
  assert.equal(ops.founder_rejections, 0);
  const [cos] = agentReview('alpha', { agent: 'chief-of-staff' });
  assert.equal(cos.founder_rejections, 1);
  assert.equal(cos.first_time_percent, null); // nada concluído ainda
  const all = agentReview('alpha');
  assert.deepEqual(all.map((x) => x.agent), ['chief-of-staff', 'director-operations']);
  assert.throws(() => agentReview('alpha', { agent: 'ninguem' }), /agente desconhecido/);
  const human = run(['agent', 'review', '--business', 'alpha', '--agent', 'director-operations']);
  assert.match(human, /director-operations: 2 concluídas de 3 · de primeira 50% · rodadas de ajuste 0.5/);
});

test('agent review: % de revisões do code-reviewer aprovadas de primeira', () => {
  const tasks = [
    { assignee: 'director-automation', status: 'done', quality_gate: 'code-reviewer', history: [],
      quality_checks: [{ verdict: 'pass' }] },
    { assignee: 'director-automation', status: 'done', quality_gate: 'code-reviewer', history: [],
      quality_checks: [{ verdict: 'fail' }, { verdict: 'pass' }] },
    { assignee: 'director-automation', status: 'pending', quality_gate: 'code-reviewer', history: [], quality_checks: [] },
  ];
  const m = agentMetrics('director-automation', tasks);
  assert.equal(m.qa_reviewed, 2);
  assert.equal(m.qa_first_pass_percent, 50);
});

// ------------------------------------------------------------ casos de teste (evals)

test('eval: criar caso valida agente ativo, pedido e critérios', () => {
  const c = E.addCase({ agent: 'director-operations', pedido: 'Organiza a reunião', criterios: ['3 blocos', 'curto'] });
  assert.equal(c.id, 'E-01');
  assert.deepEqual(Object.keys(c).sort(), ['agent', 'criado_em', 'criterios', 'id', 'pedido']);
  assert.ok(fs.existsSync(path.join(sb.data, 'evals', 'director-operations', 'E-01.json')));
  assert.equal(E.addCase({ agent: 'director-operations', pedido: 'outro', criterios: ['x'] }).id, 'E-02');
  assert.throws(() => E.addCase({ agent: 'director-planned', pedido: 'p', criterios: ['x'] }), /não está ativo/);
  assert.throws(() => E.addCase({ agent: 'ninguem', pedido: 'p', criterios: ['x'] }), /agente desconhecido/);
  assert.throws(() => E.addCase({ agent: 'director-operations', pedido: '', criterios: ['x'] }), /--pedido/);
  assert.throws(() => E.addCase({ agent: 'director-operations', pedido: 'p', criterios: [] }), /--criterio/);
  assert.throws(() => E.addCase({ agent: '../x', pedido: 'p', criterios: ['x'] }), /agente desconhecido|inválido/);
  assert.equal(E.listCases().length, 2);
});

test('eval: registrar nota valida score 1-5, caso, agente e quem registra; média aparece no review', () => {
  E.addCase({ agent: 'director-operations', pedido: 'p', criterios: ['c'] });
  for (const bad of ['0', '6', '3.5', 'x', true, undefined]) {
    assert.throws(() => E.recordResult({ agent: 'director-operations', caseId: 'E-01', score: bad, by: 'chief-of-staff' }), /1 a 5/);
  }
  assert.throws(() => E.recordResult({ agent: 'director-operations', caseId: 'E-09', score: 4, by: 'chief-of-staff' }), /não existe/);
  assert.throws(() => E.recordResult({ agent: 'director-operations', caseId: 'E-01', score: 4, by: 'director-operations' }), /Chief of Staff/);
  assert.throws(() => E.recordResult({ agent: 'director-planned', caseId: 'E-01', score: 4, by: 'chief-of-staff' }), /não está ativo/);
  E.recordResult({ agent: 'director-operations', caseId: 'E-01', score: '4', by: 'chief-of-staff', note: 'bom' });
  E.recordResult({ agent: 'director-operations', caseId: 'E-01', score: 5, by: 'chief-of-staff' });
  const lines = fs.readFileSync(path.join(sb.data, 'evals', 'results.jsonl'), 'utf8').trim().split('\n');
  assert.equal(lines.length, 2);
  assert.equal(JSON.parse(lines[0]).score, 4);
  const [ops] = agentReview('alpha', { agent: 'director-operations' });
  assert.equal(ops.eval_average, 4.5);
  assert.equal(ops.eval_count, 2);
  const out = run(['eval', 'record', '--agent', 'director-operations', '--case', 'E-01', '--score', '3', '--by', 'chief-of-staff']);
  assert.match(out, /nota registrada: director-operations\/E-01 = 3\/5/);
  assert.match(run(['agent', 'review', '--business', 'alpha']), /casos de teste: média 4\/5 \(3 notas\)/);
});

test('CLI: eval add/list com critérios repetidos', () => {
  run(['eval', 'add', '--agent', 'director-strategy', '--pedido', 'Quem são os concorrentes?', '--criterio', 'tabela', '--criterio', 'fontes']);
  const list = run(['eval', 'list', '--agent', 'director-strategy']);
  assert.match(list, /director-strategy\/E-01 {2}Quem são os concorrentes\?\n {3}- tabela\n {3}- fontes/);
});
