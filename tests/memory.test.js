// T-0039: memória dos agentes (lições gravadas e mostradas automaticamente).
import { test, beforeEach, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { sandbox } from './helpers.js';
import * as T from '../src/lib/tasks.js';
import * as M from '../src/lib/memory.js';
import { agentReview } from '../src/lib/review.js';
import { verifyBusiness } from '../src/lib/verify.js';
import { statusReport } from '../src/tools/status-report.js';
import { run } from '../src/cli.js';

let sb;
beforeEach(() => { sb = sandbox(); });
afterEach(() => sb.cleanup());

const mission = (biz = 'alpha') => T.createTask(biz, { title: 'Missão', assignee: 'chief-of-staff', createdBy: 'founder' });
const delegate = (parent, assignee = 'director-operations') =>
  T.createTask('alpha', { title: 'Sub', assignee, createdBy: 'chief-of-staff', parent: parent.id });
function deliverFile(task, biz = 'alpha', text = 'conteúdo') {
  const rel = sb.write(`office/businesses/${biz}/deliverables/${task.id}/out.md`, text);
  return T.deliver(biz, task.id, { agent: task.assignee, file: rel });
}
function inReview(task, biz = 'alpha') {
  T.moveTask(biz, task.id, 'in_progress', task.assignee);
  deliverFile(task, biz);
  T.moveTask(biz, task.id, 'review', task.assignee);
  return task;
}
const subInReview = (assignee) => inReview(delegate(mission(), assignee));
function missionAwaiting() {
  const m = inReview(mission());
  T.requestApproval('alpha', m.id, { by: 'chief-of-staff', summary: 's' });
  return m;
}
const qaReport = (task) => sb.write(`office/businesses/alpha/deliverables/${task.id}/code-review.md`, 'revisão');
const memFile = (agent, biz = 'alpha') => path.join(sb.data, 'businesses', biz, 'memory', `${agent}.jsonl`);
const LESSON = 'conferir os números com a fonte antes de entregar';

// ------------------------------------------------------------ gravação automática

test('pedir ajuste exige --lesson e grava "erro" na memória do responsável', () => {
  const s = subInReview();
  assert.throws(() => T.moveTask('alpha', s.id, 'changes_requested', 'chief-of-staff', 'refazer'), /exige --lesson/);
  assert.equal(T.loadTask('alpha', s.id).status, 'review'); // nada mudou
  assert.equal(T.loadTask('alpha', s.id).revisions, 0);
  assert.throws(() => T.moveTask('alpha', s.id, 'changes_requested', 'chief-of-staff', '', { lesson: 'curta' }), /entre 10 e 300/);
  assert.throws(() => T.moveTask('alpha', s.id, 'changes_requested', 'chief-of-staff', '', { lesson: 'x'.repeat(301) }), /entre 10 e 300/);
  assert.throws(() => T.moveTask('alpha', s.id, 'changes_requested', 'chief-of-staff', '', { lesson: 'linha um\nlinha dois' }), /uma linha/);
  const t = T.moveTask('alpha', s.id, 'changes_requested', 'chief-of-staff', 'refazer', { lesson: LESSON });
  const [l] = M.listLessons('alpha', { agent: 'director-operations' });
  assert.deepEqual(
    { id: l.id, agent: l.agent, type: l.type, task: l.task, origin: l.origin, by: l.by, status: l.status, lesson: l.lesson },
    { id: 'L-001', agent: 'director-operations', type: 'erro', task: s.id, origin: 'changes_requested', by: 'chief-of-staff', status: 'active', lesson: LESSON });
  assert.equal(t.history.at(-1).lesson, 'L-001');
});

test('CLI: só --note ao pedir ajuste é recusado com mensagem clara', () => {
  const s = subInReview();
  assert.throws(() => run(['task', 'move', '--business', 'alpha', '--id', s.id, '--to', 'changes_requested',
    '--by', 'chief-of-staff', '--note', 'refazer']), /--lesson "<o que corrigir e evitar da próxima vez>"/);
  assert.throws(() => run(['task', 'move', '--business', 'alpha', '--id', s.id, '--to', 'changes_requested',
    '--by', 'chief-of-staff', '--lesson']), /faltando valor de --lesson/);
  const outp = run(['task', 'move', '--business', 'alpha', '--id', s.id, '--to', 'changes_requested',
    '--by', 'chief-of-staff', '--note', 'refazer', '--lesson', LESSON]);
  assert.match(outp, /lição L-001 \(erro\) gravada na memória de director-operations/);
});

test('reprovação do fundador (direta ou registrada pelo CoS) exige --lesson e grava "erro"', () => {
  const m = missionAwaiting();
  assert.throws(() => T.decide('alpha', m.id, { decision: 'rejected', note: 'não' }), /reprovar exige --lesson/);
  assert.equal(T.loadTask('alpha', m.id).status, 'awaiting_approval');
  T.decide('alpha', m.id, {
    decision: 'rejected', recordedBy: 'chief-of-staff', channel: 'chat', quote: 'não gostei', lesson: 'respostas curtas, sem planilha',
  });
  const [l] = M.listLessons('alpha', { agent: 'chief-of-staff' });
  assert.equal(l.type, 'erro');
  assert.equal(l.origin, 'rejected');
  assert.equal(l.by, 'chief-of-staff'); // quem escreveu a lição; a decisão segue sendo do fundador
  // pedir ajuste pelo fundador também exige
  const m2 = missionAwaiting();
  assert.throws(() => run(['reject', '--business', 'alpha', '--id', m2.id, '--changes']), /pedir ajuste exige --lesson/);
  run(['reject', '--business', 'alpha', '--id', m2.id, '--changes', '--lesson', 'mostrar capturas em vez de descrever']);
  assert.equal(M.listLessons('alpha', { agent: 'chief-of-staff' }).length, 2);
});

test('revisão de código reprovada exige --lesson; o ajuste seguinte não duplica a lição', () => {
  const s = subInReview('director-automation');
  assert.throws(() => T.recordQualityCheck('alpha', s.id, { by: 'code-reviewer', verdict: 'fail', file: qaReport(s) }), /reprovada exige --lesson/);
  assert.equal(T.loadTask('alpha', s.id).quality_checks.length, 0);
  assert.throws(() => T.recordQualityCheck('alpha', s.id, { by: 'code-reviewer', verdict: 'pass', file: qaReport(s), lesson: LESSON }), /só vale com --verdict fail/);
  const c = T.recordQualityCheck('alpha', s.id, { by: 'code-reviewer', verdict: 'fail', file: qaReport(s), lesson: 'testar o caminho de erro também' });
  assert.equal(c.lesson_id, 'L-001');
  const [l] = M.listLessons('alpha', { agent: 'director-automation' });
  assert.equal(l.origin, 'qa_fail');
  assert.equal(l.by, 'code-reviewer');
  // o CoS devolve sem repetir a lição: a da revisão já cobre este ajuste
  const back = T.moveTask('alpha', s.id, 'changes_requested', 'chief-of-staff');
  assert.equal(M.listLessons('alpha', { agent: 'director-automation' }).length, 1);
  assert.equal(back.history.at(-1).lesson, 'L-001'); // o ajuste aponta para a lição da revisão
  // na rodada seguinte, sem nova revisão reprovada, volta a exigir
  T.moveTask('alpha', s.id, 'in_progress', 'director-automation');
  T.moveTask('alpha', s.id, 'review', 'director-automation');
  assert.throws(() => T.moveTask('alpha', s.id, 'changes_requested', 'chief-of-staff'), /exige --lesson/);
});

test('limite de revisões: a lição informada é gravada ANTES de bloquear e escalar', () => {
  const s = subInReview();
  for (let i = 1; i <= 2; i++) {
    T.moveTask('alpha', s.id, 'changes_requested', 'chief-of-staff', '', { lesson: `${LESSON} (rodada ${i})` });
    T.moveTask('alpha', s.id, 'in_progress', 'director-operations');
    T.moveTask('alpha', s.id, 'review', 'director-operations');
  }
  assert.throws(() => T.moveTask('alpha', s.id, 'changes_requested', 'chief-of-staff', '', { lesson: 'a terceira falha que causou a escalada' }),
    /limite de 2 revisões atingido.*lição L-003 gravada na memória de director-operations/);
  const t = T.loadTask('alpha', s.id);
  assert.equal(t.status, 'blocked');
  const ls = M.listLessons('alpha', { agent: 'director-operations' });
  assert.equal(ls.length, 3);
  assert.equal(ls[2].lesson, 'a terceira falha que causou a escalada');
  assert.equal(t.history.at(-1).type, 'revision_limit');
  assert.equal(t.history.at(-1).lesson, 'L-003');
  // sem lição continua exigindo (nada é gravado nem bloqueado em silêncio)
  const s2 = subInReview();
  assert.throws(() => T.moveTask('alpha', s2.id, 'changes_requested', 'chief-of-staff'), /exige --lesson/);
  assert.equal(T.loadTask('alpha', s2.id).status, 'review');
});

test('arquivo de memória corrompido: erro claro com arquivo, linha e dica de verify', () => {
  const s = delegate(mission());
  M.addLesson('alpha', { agent: 'director-operations', type: 'erro', lesson: LESSON, task: s.id, by: 'chief-of-staff' });
  fs.appendFileSync(memFile('director-operations'), '\n{quebrado\n');
  const expected = { name: 'OfficeError', message: /director-operations\.jsonl, linha 3 não é JSON válido.*verify/ };
  assert.throws(() => run(['task', 'show', '--business', 'alpha', '--id', s.id]), expected);
  // qualquer gravação de lição no negócio também para com a mesma mensagem (não com erro cru de JSON)
  assert.throws(() => run(['memory', 'add', '--business', 'alpha', '--agent', 'director-strategy', '--type', 'erro',
    '--lesson', LESSON, '--by', 'chief-of-staff']), expected);
  assert.equal(fs.existsSync(memFile('director-strategy')), false);
});

test('acerto é opcional: sem --lesson nada é gravado; com --lesson vira "acerto"', () => {
  const a = subInReview();
  T.moveTask('alpha', a.id, 'done', 'chief-of-staff');
  assert.equal(fs.existsSync(memFile('director-operations')), false); // sem lixo
  const b = subInReview();
  T.moveTask('alpha', b.id, 'done', 'chief-of-staff', '', { lesson: 'entregou o e-mail pronto, curto, de primeira' });
  const c = subInReview();
  T.moveTask('alpha', c.id, 'changes_requested', 'chief-of-staff', '', { lesson: LESSON });
  T.moveTask('alpha', c.id, 'in_progress', 'director-operations');
  T.moveTask('alpha', c.id, 'review', 'director-operations');
  T.moveTask('alpha', c.id, 'done', 'chief-of-staff', '', { lesson: 'na segunda volta trouxe a fonte de cada número' });
  const ls = M.listLessons('alpha', { agent: 'director-operations' });
  assert.deepEqual(ls.map((l) => [l.type, l.origin]), [['acerto', 'approved_first'], ['erro', 'changes_requested'], ['acerto', 'approved']]);
  // approve do fundador também aceita lição
  const m = missionAwaiting();
  run(['approve', '--business', 'alpha', '--id', m.id]);
  assert.equal(M.listLessons('alpha', { agent: 'chief-of-staff' }).length, 0);
  const m2 = missionAwaiting();
  run(['approve', '--business', 'alpha', '--id', m2.id, '--lesson', 'resumo em 5 linhas com 2 decisões']);
  assert.equal(M.listLessons('alpha', { agent: 'chief-of-staff' })[0].type, 'acerto');
  // em outras transições --lesson é recusado (não some em silêncio)
  const d = delegate(mission());
  assert.throws(() => T.moveTask('alpha', d.id, 'in_progress', 'director-operations', '', { lesson: LESSON }), /só vale ao pedir ajuste/);
});

// ------------------------------------------------------------ exibição

test('task show e inbox mostram as lições no topo: erros primeiro, recentes primeiro, no máximo 10', () => {
  const m = mission();
  const s = delegate(m);
  for (let i = 1; i <= 7; i++) M.addLesson('alpha', { agent: 'director-operations', type: 'acerto', lesson: `acerto número ${i} registrado`, by: 'founder' });
  for (let i = 1; i <= 5; i++) M.addLesson('alpha', { agent: 'director-operations', type: 'erro', lesson: `erro número ${i} registrado`, task: s.id, by: 'chief-of-staff' });
  const txt = run(['task', 'show', '--business', 'alpha', '--id', s.id]);
  assert.ok(txt.startsWith('Lições de director-operations (leia antes de começar):'));
  const lines = txt.split('\n').filter((l) => l.startsWith('- ['));
  assert.equal(lines.length, 10);
  assert.match(lines[0], /^- \[erro\] L-012 \(T-0002\) erro número 5/);
  assert.match(lines[4], /^- \[erro\] L-008 .*erro número 1/);
  assert.match(lines[5], /^- \[acerto\] L-007 \(sem tarefa\) acerto número 7/);
  assert.match(txt, /… \+2/);
  const js = JSON.parse(run(['task', 'show', '--business', 'alpha', '--id', s.id, '--json']));
  assert.equal(js.lessons.length, 10);
  assert.equal(js.lessons_total, 12);
  assert.equal(js.lessons[0].id, 'L-012');
  const inbox = run(['inbox', '--business', 'alpha', '--agent', 'director-operations']);
  assert.ok(inbox.startsWith('Lições de director-operations'));
  assert.match(inbox, /T-0002/);
  const ij = JSON.parse(run(['inbox', '--business', 'alpha', '--agent', 'director-operations', '--json']));
  assert.equal(ij.lessons.length, 10);
  assert.equal(ij.tasks.length, 1);
  // sem lições: nada no topo
  assert.ok(run(['task', 'show', '--business', 'alpha', '--id', m.id]).startsWith('{'));
  // memory show lista todas as ativas
  assert.equal(run(['memory', 'show', '--business', 'alpha', '--agent', 'director-operations']).split('\n').filter((l) => l.startsWith('- [')).length, 12);
});

test('memória grande (mais de 15 ativas) gera aviso em task show, memory show e report', () => {
  const s = delegate(mission());
  for (let i = 1; i <= 16; i++) M.addLesson('alpha', { agent: 'director-operations', type: 'erro', lesson: `lição de teste número ${i}`, by: 'chief-of-staff' });
  const warn = /memória de director-operations grande: faça a faxina/;
  assert.match(run(['task', 'show', '--business', 'alpha', '--id', s.id]), warn);
  assert.match(run(['memory', 'show', '--business', 'alpha', '--agent', 'director-operations']), warn);
  const md = statusReport('alpha');
  assert.match(md, /## Memória dos agentes/);
  assert.match(md, /- director-operations: 16 ativas \(16 erros, 0 acertos\) · 16 novas na semana — memória de director-operations grande/);
  M.archiveLesson('alpha', { id: 'L-001', reason: 'repetida', by: 'chief-of-staff' });
  assert.doesNotMatch(run(['memory', 'show', '--business', 'alpha', '--agent', 'director-operations']), warn);
  // relatório com data antiga: nenhuma "nova na semana"
  assert.match(statusReport('alpha', { now: '2020-01-01T00:00:00Z' }), /0 novas na semana/);
});

test('report sem memória não ganha a seção', () => {
  mission();
  assert.doesNotMatch(statusReport('alpha'), /Memória dos agentes/);
});

// ------------------------------------------------------------ isolamento e validação

test('isolamento: memória de um negócio não aparece em outro', () => {
  const a = delegate(mission());
  M.addLesson('alpha', { agent: 'director-operations', type: 'erro', lesson: 'lição só do negócio alpha', task: a.id, by: 'chief-of-staff' });
  assert.equal(M.listLessons('beta').length, 0);
  assert.equal(M.lessonsFor('beta', 'director-operations').total, 0);
  // ids são por negócio
  assert.equal(M.addLesson('beta', { agent: 'director-strategy', type: 'acerto', lesson: 'lição do negócio beta', by: 'founder' }).id, 'L-001');
  // tarefa de outro negócio é recusada
  assert.throws(() => M.addLesson('beta', { agent: 'director-strategy', type: 'erro', lesson: 'apontando para alpha', task: a.id, by: 'founder' }), /não existe no negócio "beta"/);
  assert.throws(() => M.getLesson('beta', 'L-002'), /não existe no negócio "beta"/);
});

test('agent id: sem path traversal e só agentes registrados', () => {
  for (const bad of ['../alpha', '..', 'a/b', 'Chief', '../../registry/agents']) {
    assert.throws(() => M.addLesson('alpha', { agent: bad, type: 'erro', lesson: LESSON, by: 'founder' }), /agente inválido/);
    assert.throws(() => run(['memory', 'show', '--business', 'alpha', '--agent', bad]), /agente inválido/);
  }
  assert.throws(() => M.addLesson('alpha', { agent: 'nao-existe', type: 'erro', lesson: LESSON, by: 'founder' }), /agente desconhecido/);
  assert.throws(() => M.addLesson('alpha', { agent: 'director-operations', type: 'talvez', lesson: LESSON, by: 'founder' }), /erro ou acerto/);
  assert.throws(() => M.archiveLesson('alpha', { id: '../L-1', reason: 'x', by: 'founder' }), /id de lição inválido/);
});

// ------------------------------------------------------------ faxina

test('faxina: add/archive/merge/promote só pelo CoS ou fundador', () => {
  const opts = { agent: 'director-operations', type: 'erro', lesson: LESSON };
  for (const by of ['director-operations', 'code-reviewer', 'director-automation']) {
    assert.throws(() => M.addLesson('alpha', { ...opts, by }), /só pelo Chief of Staff ou pelo fundador/);
  }
  const l1 = M.addLesson('alpha', { ...opts, by: 'chief-of-staff' });
  M.addLesson('alpha', { ...opts, lesson: 'checar os números com a fonte', by: 'founder' });
  assert.throws(() => M.archiveLesson('alpha', { id: l1.id, reason: 'x', by: 'director-operations' }), /só pelo Chief of Staff/);
  assert.throws(() => M.mergeLessons('alpha', { ids: 'L-001,L-002', lesson: LESSON, by: 'code-reviewer' }), /só pelo Chief of Staff/);
  sb.write('docs/receitas/operations.md', '# receitas');
  assert.throws(() => M.promoteLesson('alpha', { id: l1.id, to: 'docs/receitas/operations.md', by: 'director-operations' }), /só pelo Chief of Staff/);
  assert.throws(() => M.archiveLesson('alpha', { id: l1.id, by: 'chief-of-staff' }), /--reason/);
});

test('faxina: archive tira da lista ativa; merge arquiva as antigas apontando para a nova', () => {
  const add = (lesson, agent = 'director-operations', type = 'erro') => M.addLesson('alpha', { agent, type, lesson, by: 'chief-of-staff' });
  add('lição repetida número um');
  add('lição repetida número dois');
  add('lição que vai ser arquivada');
  add('lição de outro agente aqui', 'director-strategy');
  add('lição do tipo acerto aqui', 'director-operations', 'acerto');
  const a = M.archiveLesson('alpha', { id: 'L-003', reason: 'não vale mais', by: 'founder' });
  assert.equal(a.status, 'archived');
  assert.throws(() => M.archiveLesson('alpha', { id: 'L-003', reason: 'de novo', by: 'founder' }), /já está arquivada/);
  assert.throws(() => M.mergeLessons('alpha', { ids: 'L-001', lesson: 'consolidada aqui', by: 'chief-of-staff' }), /pelo menos duas/);
  assert.throws(() => M.mergeLessons('alpha', { ids: 'L-001,L-004', lesson: 'consolidada aqui', by: 'chief-of-staff' }), /mesmo agente/);
  assert.throws(() => M.mergeLessons('alpha', { ids: 'L-001,L-005', lesson: 'consolidada aqui', by: 'chief-of-staff' }), /tipos diferentes/);
  assert.throws(() => M.mergeLessons('alpha', { ids: 'L-001,L-003', lesson: 'consolidada aqui', by: 'chief-of-staff' }), /já está arquivada/);
  const r = JSON.parse(run(['memory', 'merge', '--business', 'alpha', '--ids', 'L-001,L-002', '--lesson', 'versão consolidada das duas', '--by', 'chief-of-staff', '--json']));
  assert.equal(r.merged.id, 'L-006');
  assert.deepEqual(r.archived, ['L-001', 'L-002']);
  const all = M.listLessons('alpha', { agent: 'director-operations' });
  assert.equal(all.find((l) => l.id === 'L-001').merged_into, 'L-006');
  assert.deepEqual(M.lessonsFor('alpha', 'director-operations').lessons.map((l) => l.id).sort(), ['L-005', 'L-006']);
  // append-only: nada apagado, histórico auditável
  const lines = fs.readFileSync(memFile('director-operations'), 'utf8').trim().split('\n').map((l) => JSON.parse(l));
  assert.deepEqual(lines.map((e) => `${e.event}:${e.id}`),
    ['add:L-001', 'add:L-002', 'add:L-003', 'add:L-005', 'archive:L-003', 'add:L-006', 'archive:L-001', 'archive:L-002']);
  assert.ok(verifyBusiness('alpha').ok, verifyBusiness('alpha').problems.join('\n'));
});

test('promote: arquiva com "promovida para <arquivo>" e só aceita docs/receitas ou o manual', () => {
  const l = M.addLesson('alpha', { agent: 'director-operations', type: 'erro', lesson: LESSON, by: 'chief-of-staff' });
  sb.write('docs/receitas/operations.md', '# receitas');
  sb.write('docs/MANUAL-DO-FUNDADOR.md', '# manual');
  sb.write('docs/PROTOCOL.md', '# protocolo');
  const bad = ['docs/PROTOCOL.md', 'docs/receitas/../PROTOCOL.md', 'docs/receitas', 'docs/receitas/nao-existe.md', '../fora.md', '/etc/passwd'];
  for (const to of bad) assert.throws(() => M.promoteLesson('alpha', { id: l.id, to, by: 'chief-of-staff' }), /docs\/receitas|não existe/);
  const p = M.promoteLesson('alpha', { id: l.id, to: 'docs/receitas/operations.md', by: 'chief-of-staff' });
  assert.equal(p.status, 'archived');
  assert.equal(p.archived_reason, 'promovida para docs/receitas/operations.md');
  const l2 = M.addLesson('alpha', { agent: 'director-operations', type: 'acerto', lesson: 'outra lição para o manual', by: 'founder' });
  assert.match(run(['memory', 'promote', '--business', 'alpha', '--id', l2.id, '--to', 'docs/MANUAL-DO-FUNDADOR.md', '--by', 'founder']),
    /promovida para docs\/MANUAL-DO-FUNDADOR.md/);
});

// ------------------------------------------------------------ verify e avaliação

test('verify: aponta formato, id repetido, agente e tarefa inexistentes', () => {
  const s = delegate(mission());
  M.addLesson('alpha', { agent: 'director-operations', type: 'erro', lesson: LESSON, task: s.id, by: 'chief-of-staff' });
  assert.ok(verifyBusiness('alpha').ok);
  const dir = path.join(sb.data, 'businesses', 'alpha', 'memory');
  const base = { event: 'add', agent: 'director-operations', type: 'erro', lesson: LESSON, task: null, origin: 'manual', by: 'founder', at: new Date().toISOString() };
  fs.appendFileSync(path.join(dir, 'director-operations.jsonl'), [
    JSON.stringify({ ...base, id: 'L-001' }),
    JSON.stringify({ ...base, id: 'L-002', task: 'T-0999' }),
    JSON.stringify({ ...base, id: 'L-003', type: 'meh', lesson: 'curta' }),
    JSON.stringify({ event: 'archive', id: 'L-404', agent: 'director-operations', reason: 'x', by: 'founder', at: base.at }),
  ].join('\n') + '\n');
  fs.writeFileSync(path.join(dir, 'fantasma.jsonl'), JSON.stringify({ ...base, agent: 'fantasma', id: 'L-010' }) + '\n');
  fs.writeFileSync(path.join(dir, 'director-strategy.jsonl'), '{quebrado\n');
  const r = verifyBusiness('alpha');
  assert.equal(r.ok, false);
  const txt = r.problems.join('\n');
  assert.match(txt, /id repetido L-001/);
  assert.match(txt, /tarefa T-0999 inexistente/);
  assert.match(txt, /tipo inválido meh/);
  assert.match(txt, /tamanho fora/);
  assert.match(txt, /arquiva L-404, que não existe/);
  assert.match(txt, /fantasma.jsonl: agente desconhecido/);
  assert.match(txt, /director-strategy.jsonl: linha que não é JSON válido/);
});

test('agent review mostra lições ativas (erros/acertos)', () => {
  M.addLesson('alpha', { agent: 'director-operations', type: 'erro', lesson: LESSON, by: 'chief-of-staff' });
  M.addLesson('alpha', { agent: 'director-operations', type: 'acerto', lesson: 'entregou pronto e curto', by: 'chief-of-staff' });
  const [m] = agentReview('alpha', { agent: 'director-operations' });
  assert.deepEqual([m.lessons_active, m.lessons_erros, m.lessons_acertos], [2, 1, 1]);
  assert.match(run(['agent', 'review', '--business', 'alpha']), /director-operations: .*\n.*lições ativas 2 \(1 erro, 1 acerto\)/);
});
