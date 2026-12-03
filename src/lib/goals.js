// Metas (goals) de UM negócio: o "porquê" das missões.
// Arquivo office/businesses/<id>/goals.json, gerido só pela CLI.
// Ideia inspirada no Paperclip (paperclipai/paperclip, MIT) — só o conceito, nenhum código copiado.
import path from 'node:path';
import { businessDir, OfficeError } from './paths.js';
import { readJSON, writeJSON, now } from './store.js';
import { getBusiness, assertActiveAgent, FOUNDER, CHIEF_OF_STAFF } from './registry.js';

export const GOAL_ID_RE = /^G-\d{2,}$/;
export const GOAL_STATES = ['open', 'closed'];

function goalsFile(biz) {
  return path.join(businessDir(biz), 'goals.json');
}

export function assertGoalId(id) {
  if (typeof id !== 'string' || !GOAL_ID_RE.test(id)) {
    throw new OfficeError(`id de meta inválido: "${id}" (formato G-01)`);
  }
  return id;
}

export function listGoals(biz) {
  getBusiness(biz);
  return readJSON(goalsFile(biz), { goals: [] }).goals;
}

/** Carrega uma meta DESTE negócio (metas de outro negócio nunca são visíveis aqui). */
export function getGoal(biz, id) {
  assertGoalId(id);
  const goal = listGoals(biz).find((g) => g.id === id);
  if (!goal) throw new OfficeError(`meta ${id} não existe no negócio "${biz}"`);
  return goal;
}

/** Meta aberta, usada ao criar tarefas com --goal. */
export function assertOpenGoal(biz, id) {
  const goal = getGoal(biz, id);
  if (goal.status !== 'open') throw new OfficeError(`meta ${id} está fechada: não recebe tarefas novas`);
  return goal;
}

/** Metas são decisões de direção: só o fundador ou o CoS (em nome dele). */
function assertGoalActor(by) {
  if (!by || by === true) throw new OfficeError('faltando --by (founder ou chief-of-staff)');
  if (by !== FOUNDER && by !== CHIEF_OF_STAFF) {
    throw new OfficeError('metas só são criadas ou fechadas pelo fundador ou pelo Chief of Staff');
  }
  assertActiveAgent(by);
}

function nextGoalId(goals) {
  const nums = goals.map((g) => parseInt(g.id.slice(2), 10)).filter(Number.isFinite);
  const n = (nums.length ? Math.max(...nums) : 0) + 1;
  return `G-${String(n).padStart(2, '0')}`;
}

export function createGoal(biz, { title, why = '', target = '', by, quote = '' }) {
  getBusiness(biz);
  if (!title || title === true) throw new OfficeError('meta precisa de --title');
  assertGoalActor(by);
  const file = goalsFile(biz);
  const data = readJSON(file, { goals: [] });
  const goal = {
    id: nextGoalId(data.goals),
    business: biz,
    title,
    why: why === true ? '' : why,
    target: target === true ? '' : target,
    status: 'open',
    created_by: by,
    created_at: now(),
    history: [{ at: now(), by, type: 'created', quote: quote && quote !== true ? quote : null }],
  };
  data.goals.push(goal);
  writeJSON(file, data);
  return goal;
}

export function closeGoal(biz, id, { by, note = '', quote = '' }) {
  getBusiness(biz);
  assertGoalId(id);
  assertGoalActor(by);
  const file = goalsFile(biz);
  const data = readJSON(file, { goals: [] });
  const goal = data.goals.find((g) => g.id === id);
  if (!goal) throw new OfficeError(`meta ${id} não existe no negócio "${biz}"`);
  if (goal.status === 'closed') throw new OfficeError(`meta ${id} já está fechada`);
  goal.status = 'closed';
  goal.closed_by = by;
  goal.closed_at = now();
  goal.history.push({ at: now(), by, type: 'closed', note: note === true ? '' : note, quote: quote && quote !== true ? quote : null });
  writeJSON(file, data);
  return goal;
}

/** Progresso = concluídas / total (canceladas não contam). Função pura sobre a lista de tarefas. */
export function goalProgress(goalId, tasks) {
  const mine = tasks.filter((t) => t.goal === goalId && t.status !== 'cancelled');
  const done = mine.filter((t) => t.status === 'done').length;
  const total = mine.length;
  return { done, total, percent: total ? Math.round((done / total) * 100) : 0 };
}

export function fmtProgress(p) {
  return `${p.done}/${p.total} tarefas concluídas (${p.percent}%)`;
}

/** Problemas de formato do goals.json e das referências das tarefas (usado pelo verify). */
export function goalProblems(biz, tasks, readRaw) {
  const problems = [];
  let data;
  try {
    data = readRaw();
  } catch (err) {
    return [`goals.json ilegível: ${err.message}`];
  }
  if (data === null) {
    // sem arquivo: nenhuma tarefa pode apontar para meta
    for (const t of tasks) if (t.goal) problems.push(`${t.id}: meta ${t.goal} inexistente (não há goals.json)`);
    return problems;
  }
  if (!data || !Array.isArray(data.goals)) return ['goals.json: formato inválido (esperado { "goals": [...] })'];
  const seen = new Set();
  for (const g of data.goals) {
    const where = `goals.json ${g?.id ?? '?'}`;
    if (!g || typeof g.id !== 'string' || !GOAL_ID_RE.test(g.id)) { problems.push(`${where}: id inválido`); continue; }
    if (seen.has(g.id)) problems.push(`${where}: id repetido`);
    seen.add(g.id);
    if (g.business !== biz) problems.push(`${where}: pertence a "${g.business}", mas está em "${biz}"`);
    if (typeof g.title !== 'string' || !g.title.trim()) problems.push(`${where}: sem título`);
    if (!GOAL_STATES.includes(g.status)) problems.push(`${where}: estado inválido ${g.status}`);
    if (g.created_by !== FOUNDER && g.created_by !== CHIEF_OF_STAFF) problems.push(`${where}: criada por ${g.created_by} (só fundador ou CoS)`);
  }
  for (const t of tasks) {
    if (t.goal && !seen.has(t.goal)) problems.push(`${t.id}: meta ${t.goal} inexistente`);
  }
  return problems;
}
