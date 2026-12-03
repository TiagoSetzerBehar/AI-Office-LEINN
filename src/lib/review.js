// Avaliação dos agentes a partir do histórico das tarefas (somente leitura).
import { getAgent, FOUNDER } from './registry.js';
import { listTasks } from './tasks.js';
import { listResults, evalAverage } from './evals.js';
import { memorySummary, fmtCounts } from './memory.js';

const pct = (n, d) => (d ? Math.round((n / d) * 100) : null);
const statusEvents = (t, to) => (t.history || []).filter((h) => h.type === 'status' && h.to === to);

/** Indicadores de UM agente sobre uma lista de tarefas (função pura). */
export function agentMetrics(agent, tasks, results = [], memory = []) {
  const mine = tasks.filter((t) => t.assignee === agent);
  const done = mine.filter((t) => t.status === 'done');
  const rounds = (t) => statusEvents(t, 'changes_requested').length;
  const rejectedOnce = (t) => statusEvents(t, 'rejected').length > 0;
  const firstTime = done.filter((t) => rounds(t) === 0 && !rejectedOnce(t));
  const founderRejections = mine.reduce(
    (n, t) => n + (t.history || []).filter((h) => h.type === 'status' && h.by === FOUNDER &&
      (h.to === 'rejected' || h.to === 'changes_requested')).length, 0);
  const blocks = mine.reduce(
    (n, t) => n + statusEvents(t, 'blocked').length +
      (t.history || []).filter((h) => h.type === 'revision_limit').length, 0);
  const reviewed = mine.filter((t) => t.quality_gate && (t.quality_checks || []).length);
  const qaFirst = reviewed.filter((t) => t.quality_checks[0].verdict === 'pass');
  const ev = evalAverage(results, agent);
  const mem = memory.find((m) => m.agent === agent);
  return {
    agent,
    tasks: mine.length,
    done: done.length,
    first_time: firstTime.length,
    first_time_percent: pct(firstTime.length, done.length),
    avg_rounds: done.length ? Math.round((done.reduce((s, t) => s + rounds(t), 0) / done.length) * 10) / 10 : null,
    founder_rejections: founderRejections,
    blocks,
    qa_reviewed: reviewed.length,
    qa_first_pass_percent: pct(qaFirst.length, reviewed.length),
    eval_count: ev.count,
    eval_average: ev.average,
    lessons_active: mem ? mem.active : 0,
    lessons_erros: mem ? mem.erros : 0,
    lessons_acertos: mem ? mem.acertos : 0,
  };
}

/** Avaliação por agente num negócio. Sem --agent: todos os que têm tarefas ou notas. */
export function agentReview(biz, { agent } = {}) {
  const tasks = listTasks(biz);
  const results = listResults();
  const memory = memorySummary(biz);
  let agents;
  if (agent) {
    getAgent(agent);
    agents = [agent];
  } else {
    agents = [...new Set(tasks.map((t) => t.assignee).concat(results.map((r) => r.agent), memory.map((m) => m.agent)))]
      .filter((a) => a !== FOUNDER).sort();
  }
  return agents.map((a) => agentMetrics(a, tasks, results, memory));
}

const show = (v, suffix = '') => (v === null ? '—' : `${v}${suffix}`);

export function fmtReview(m) {
  const lines = [
    `${m.agent}: ${m.done} concluídas de ${m.tasks} · de primeira ${show(m.first_time_percent, '%')} · ` +
      `rodadas de ajuste ${show(m.avg_rounds)} · reprovações do fundador ${m.founder_rejections} · bloqueios ${m.blocks}`,
  ];
  const extra = [];
  if (m.qa_reviewed) extra.push(`revisão de código aprovada de primeira ${show(m.qa_first_pass_percent, '%')} (${m.qa_reviewed} revisadas)`);
  extra.push(m.eval_count ? `casos de teste: média ${m.eval_average}/5 (${m.eval_count} notas)` : 'casos de teste: sem notas');
  extra.push(m.lessons_active
    ? `lições ativas ${m.lessons_active} (${fmtCounts(m.lessons_erros, m.lessons_acertos)})`
    : 'lições ativas 0');
  lines.push(`   ${extra.join(' · ')}`);
  return lines.join('\n');
}
