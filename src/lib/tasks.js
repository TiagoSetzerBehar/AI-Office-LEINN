// Operações sobre tarefas, execuções, entregas e aprovações de UM negócio.
// Todas as funções recebem o businessId e só leem/escrevem dentro da pasta dele.
import fs from 'node:fs';
import path from 'node:path';
import { businessDir, rootDir, dataDir, assertTaskId, assertId, isInside, OfficeError } from './paths.js';
import { readJSON, writeJSON, appendJSONL, readJSONL, listFiles, sha256File, now } from './store.js';
import {
  getBusiness,
  getAgent,
  assertActiveAgent,
  assertAgentAllowedInBusiness,
  assertCanDelegate,
  loadDepartments,
  FOUNDER,
  CHIEF_OF_STAFF,
} from './registry.js';
import { STATES, TERMINAL, TRANSITIONS, LIMITS } from './states.js';
import { assertOpenGoal, assertGoalId } from './goals.js';
import {
  missionOf, budgetOf, limitReachedText, warningText, parseRuns, parseWarnPercent,
} from './budget.js';
import { recordLesson, cleanLesson } from './memory.js';

const RUN_MODES = new Set(['real', 'simulated']);

function tasksDir(biz) {
  return path.join(businessDir(biz), 'tasks');
}
function taskFile(biz, id) {
  return path.join(tasksDir(biz), `${assertTaskId(id)}.json`);
}

export function loadTask(biz, id) {
  getBusiness(biz);
  const file = taskFile(biz, id);
  if (!fs.existsSync(file)) throw new OfficeError(`tarefa ${id} não existe no negócio "${biz}"`);
  return readJSON(file);
}

function saveTask(biz, task) {
  task.updated_at = now();
  writeJSON(taskFile(biz, task.id), task);
}

export function listTasks(biz, filter = {}) {
  getBusiness(biz);
  return listFiles(tasksDir(biz), '.json')
    .map((f) => readJSON(path.join(tasksDir(biz), f)))
    .filter((t) => !filter.status || t.status === filter.status)
    .filter((t) => !filter.assignee || t.assignee === filter.assignee)
    .filter((t) => !filter.project || t.project === filter.project);
}

function nextTaskId(biz) {
  const nums = listFiles(tasksDir(biz), '.json').map((f) => parseInt(f.slice(2), 10));
  const n = (nums.length ? Math.max(...nums) : 0) + 1;
  return `T-${String(n).padStart(4, '0')}`;
}

function event(task, by, type, data = {}) {
  task.history.push({ at: now(), by, type, ...data });
}

// ---------------------------------------------------------------- projetos

export function listProjects(biz) {
  getBusiness(biz);
  return readJSON(path.join(businessDir(biz), 'projects.json'), { projects: [] }).projects;
}

export function createProject(biz, { id, title, owner, goal = '' }) {
  getBusiness(biz);
  assertId(id, 'project');
  if (!title) throw new OfficeError('projeto precisa de --title');
  assertActiveAgent(owner);
  const file = path.join(businessDir(biz), 'projects.json');
  const data = readJSON(file, { projects: [] });
  if (data.projects.some((p) => p.id === id)) throw new OfficeError(`projeto "${id}" já existe`);
  const project = { id, title, goal, owner, status: 'active', created_at: now() };
  data.projects.push(project);
  writeJSON(file, data);
  return project;
}

// ---------------------------------------------------------------- tarefas

export function createTask(biz, opts) {
  const business = getBusiness(biz);
  const { title, assignee, createdBy, parent, project, description = '', acceptance = [] } = opts;
  if (!title) throw new OfficeError('tarefa precisa de --title');
  if (opts.goal !== undefined) assertGoalId(opts.goal);
  const creator = assertActiveAgent(createdBy);
  const target = assertActiveAgent(assignee);
  assertAgentAllowedInBusiness(target, business);
  assertCanDelegate(creator, target);

  let depth = 0;
  let goal = null;
  let budget = null;
  if (opts.budgetRuns !== undefined) {
    if (parent) throw new OfficeError('o limite de uso vale para a missão inteira: use --budget-runs só na tarefa raiz');
    if (createdBy !== FOUNDER && createdBy !== CHIEF_OF_STAFF) {
      throw new OfficeError('só o fundador (ou o Chief of Staff em nome dele) define o limite de uma missão');
    }
    budget = { runs: parseRuns(opts.budgetRuns, '--budget-runs'), warn_percent: parseWarnPercent(opts.warnPercent) };
  } else if (opts.warnPercent !== undefined) {
    throw new OfficeError('--warn-percent só vale junto com --budget-runs');
  }
  if (parent) {
    const p = loadTask(biz, parent); // garante que o pai pertence ao MESMO negócio
    if (TERMINAL.has(p.status)) throw new OfficeError(`tarefa-mãe ${parent} já está encerrada`);
    if (creator.id !== FOUNDER && p.assignee !== creator.id) {
      throw new OfficeError(`só o responsável por ${parent} (${p.assignee}) pode dividi-la em subtarefas`);
    }
    depth = p.depth + 1;
    if (depth > LIMITS.MAX_DEPTH) {
      throw new OfficeError(`profundidade máxima de delegação (${LIMITS.MAX_DEPTH}) atingida`);
    }
    const siblings = listTasks(biz).filter((t) => t.parent === parent);
    if (siblings.length >= LIMITS.MAX_CHILDREN) {
      throw new OfficeError(`limite de ${LIMITS.MAX_CHILDREN} subtarefas por tarefa atingido em ${parent}`);
    }
    // limite de uso: missão no limite não recebe subtarefas novas
    const all = listTasks(biz);
    const status = budgetOf(missionOf(all, parent), all, listRuns(biz));
    if (status.level === 'exceeded') throw new OfficeError(limitReachedText(status));
    // meta: subtarefas herdam a meta da mãe
    goal = p.goal || null;
    if (opts.goal && goal && opts.goal !== goal) {
      throw new OfficeError(`a tarefa-mãe ${parent} já serve à meta ${goal}: subtarefas herdam a meta da mãe`);
    }
  }
  if (opts.goal && !goal) goal = assertOpenGoal(biz, opts.goal).id;
  if (project && !listProjects(biz).some((p) => p.id === project)) {
    throw new OfficeError(`projeto "${project}" não existe no negócio "${biz}"`);
  }
  const open = listTasks(biz, { assignee }).filter((t) => !TERMINAL.has(t.status));
  if (open.length >= LIMITS.MAX_OPEN_TASKS_PER_AGENT) {
    throw new OfficeError(`${assignee} já tem ${open.length} tarefas abertas (limite ${LIMITS.MAX_OPEN_TASKS_PER_AGENT})`);
  }

  const external = Boolean(opts.external);
  const task = {
    id: nextTaskId(biz),
    business: biz,
    project: project || null,
    goal,
    parent: parent || null,
    depth,
    title,
    description,
    acceptance_criteria: Array.isArray(acceptance) ? acceptance : [acceptance],
    assignee,
    created_by: createdBy,
    status: 'pending',
    external_action: external,
    // ações externas (publicar, enviar, gastar, alterar sistemas) SEMPRE exigem aprovação
    requires_approval: external || Boolean(opts.requiresApproval) || createdBy === FOUNDER,
    revisions: 0,
    // revisor obrigatório do departamento do responsável, fixado na criação
    quality_gate: qualityGateFor(assignee),
    quality_checks: [],
    deliverables: [],
    thread: [],
    approval: null,
    history: [],
    created_at: now(),
    updated_at: now(),
  };
  if (budget) task.budget = budget;
  event(task, createdBy, 'created', { assignee });
  if (budget) event(task, createdBy, 'budget', { from: null, to: budget });
  saveTask(biz, task);
  return task;
}

function resolveActor(task, actorKind, by) {
  if (by === FOUNDER) return true; // o fundador pode tudo, exceto pular a máquina de estados
  switch (actorKind) {
    case 'assignee':
      return by === task.assignee;
    case 'reviewer':
      return by === task.created_by;
    case 'assignee_or_reviewer':
      return by === task.assignee || by === task.created_by;
    case 'founder':
      return false;
    default:
      return false;
  }
}

const hadAdjustments = (task) => (task.history || []).some(
  (h) => h.type === 'status' && (h.to === 'changes_requested' || h.to === 'rejected'));

/** A revisão de código reprovada mais recente já gravou a lição deste ajuste? */
function qaFailCovers(task) {
  const last = (task.quality_checks || []).at(-1);
  if (!last || last.verdict !== 'fail' || !last.lesson_id || last.snapshot !== snapshot(task)) return false;
  const lastRound = (task.history || []).filter((h) => h.type === 'status' && h.to === 'changes_requested').at(-1);
  return !lastRound || last.at > lastRound.at;
}

/**
 * Lição que a transição grava na memória do responsável (ou null).
 * Pedir ajuste e reprovar exigem lição ("erro"); concluir aceita uma opcional ("acerto").
 */
function planLesson(task, to, { lesson, lessonBy }, by) {
  const has = lesson !== undefined && lesson !== null && lesson !== '';
  const base = { agent: task.assignee, task: task.id, by: lessonBy || by };
  if (to === 'changes_requested') {
    if (!has) {
      if (qaFailCovers(task)) return null; // a lição já veio da revisão reprovada: sem duplicar
      throw new OfficeError(
        `pedir ajuste exige --lesson "<o que corrigir e evitar da próxima vez>" ` +
          `(--note sozinho não basta: a lição entra na memória de ${task.assignee})`);
    }
    return { ...base, type: 'erro', origin: 'changes_requested', lesson: cleanLesson(lesson) };
  }
  if (to === 'rejected') {
    if (!has) {
      throw new OfficeError(
        `reprovar exige --lesson "<o que corrigir e evitar da próxima vez>" (entra na memória de ${task.assignee})`);
    }
    return { ...base, type: 'erro', origin: 'rejected', lesson: cleanLesson(lesson) };
  }
  if (to === 'done') {
    if (!has) return null; // concluída sem lição: nada a gravar (sem lixo)
    return { ...base, type: 'acerto', origin: hadAdjustments(task) ? 'approved' : 'approved_first', lesson: cleanLesson(lesson) };
  }
  if (has) throw new OfficeError(`--lesson só vale ao pedir ajuste, reprovar ou concluir (não em ${to})`);
  return null;
}

/**
 * Move a tarefa na máquina de estados.
 * opts.lesson: lição para a memória do responsável (obrigatória em changes_requested/rejected).
 * opts.lessonBy: autor da lição, se diferente de `by` (ex.: CoS registrando decisão do fundador).
 */
export function moveTask(biz, id, to, by, note = '', opts = {}) {
  if (!STATES.includes(to)) throw new OfficeError(`estado inválido: ${to}`);
  assertActiveAgent(by);
  const task = loadTask(biz, id);
  const allowed = TRANSITIONS[task.status];
  if (!(to in allowed)) {
    throw new OfficeError(
      `transição inválida ${task.status} -> ${to}. Permitidas: ${Object.keys(allowed).join(', ') || 'nenhuma'}`
    );
  }
  const actorKind = allowed[to];
  if (actorKind === 'founder' && by !== FOUNDER) {
    throw new OfficeError('somente o fundador decide tarefas em awaiting_approval (use approve/reject)');
  }
  if (!resolveActor(task, actorKind, by)) {
    throw new OfficeError(`${by} não pode mover ${id} para ${to} (exige: ${actorKind})`);
  }
  if (to === 'review' && task.deliverables.length === 0) {
    throw new OfficeError('não há entregas registradas: use "deliver" antes de enviar para revisão');
  }
  if (to === 'done' || to === 'awaiting_approval') {
    const qa = qualityStatus(task);
    if (!qa.ok) throw new OfficeError(`controle de qualidade pendente em ${id}: ${qa.reason}`);
  }
  if (to === 'done') {
    if (task.requires_approval && task.status !== 'awaiting_approval') {
      throw new OfficeError('esta tarefa exige aprovação do fundador: mova para awaiting_approval');
    }
    const openChildren = listTasks(biz).filter((t) => t.parent === id && !TERMINAL.has(t.status));
    if (openChildren.length) {
      throw new OfficeError(`subtarefas abertas: ${openChildren.map((t) => t.id).join(', ')}`);
    }
  }
  const plan = planLesson(task, to, opts, by);
  // Pedido de ajuste sem lição só chega aqui quando a revisão reprovada já a gravou: liga as duas.
  const coveredId = to === 'changes_requested' && !plan ? task.quality_checks.at(-1).lesson_id : null;
  if (to === 'changes_requested') {
    if (task.revisions >= LIMITS.MAX_REVISIONS) {
      // A lição é gravada ANTES de bloquear: a falha que causou a escalada não pode se perder.
      const limitLesson = plan ? recordLesson(biz, plan) : null;
      const lessonId = limitLesson ? limitLesson.id : coveredId;
      task.status = 'blocked';
      event(task, by, 'revision_limit', {
        note: 'limite de revisões atingido; escalar ao fundador',
        ...(lessonId ? { lesson: lessonId } : {}),
      });
      saveTask(biz, task);
      throw new OfficeError(
        `limite de ${LIMITS.MAX_REVISIONS} revisões atingido; tarefa bloqueada e escalada ao fundador` +
          (limitLesson ? ` (lição ${limitLesson.id} gravada na memória de ${task.assignee})` : '')
      );
    }
    task.revisions += 1;
  }
  const lesson = plan ? recordLesson(biz, plan) : null;
  const lessonId = lesson ? lesson.id : coveredId;
  const from = task.status;
  task.status = to;
  event(task, by, 'status', lessonId ? { from, to, note, lesson: lessonId } : { from, to, note });
  saveTask(biz, task);
  if (lesson) Object.defineProperty(task, 'recorded_lesson', { value: lesson, enumerable: false });
  return task;
}

export function addNote(biz, id, { from, to = null, body }) {
  if (!body) throw new OfficeError('mensagem vazia');
  assertActiveAgent(from);
  if (to) assertActiveAgent(to);
  const task = loadTask(biz, id);
  const msg = { at: now(), from, to, body };
  task.thread.push(msg);
  saveTask(biz, task);
  return msg;
}

// ---------------------------------------------------------------- execuções

export function logRun(biz, { task, agent, action, summary, mode }) {
  getBusiness(biz);
  if (!RUN_MODES.has(mode)) throw new OfficeError('--mode deve ser "real" ou "simulated"');
  if (!summary) throw new OfficeError('registro de execução precisa de --summary');
  assertActiveAgent(agent);
  let mission = null;
  if (task) {
    loadTask(biz, task);
    const all = listTasks(biz);
    mission = missionOf(all, task);
    const before = budgetOf(mission, all, listRuns(biz));
    if (before.level === 'exceeded') throw new OfficeError(limitReachedText(before));
  }
  const entry = { at: now(), business: biz, task: task || null, agent, action: action || 'work', mode, summary };
  appendJSONL(path.join(businessDir(biz), 'runs.jsonl'), entry);
  if (!mission) return entry;
  // o aviso não é gravado no registro; só acompanha a resposta
  const after = budgetOf(mission, listTasks(biz), listRuns(biz));
  const warning = warningText(after);
  return warning ? { ...entry, budget: after, warning } : entry;
}

// ---------------------------------------------------------------- limite de uso por missão

/** Situação do limite da missão a que a tarefa pertence. */
export function budgetStatus(biz, id) {
  loadTask(biz, id);
  const all = listTasks(biz);
  return budgetOf(missionOf(all, id), all, listRuns(biz));
}

/** Situação de todas as missões (tarefas raiz); por padrão só as abertas. */
export function budgetOverview(biz, { all: includeClosed = false } = {}) {
  const tasks = listTasks(biz);
  const runs = listRuns(biz);
  return tasks
    .filter((t) => !t.parent && (includeClosed || !TERMINAL.has(t.status)))
    .map((t) => budgetOf(t, tasks, runs));
}

/**
 * Define ou altera o limite de uma missão. Decisão do fundador, nas mesmas regras de approve:
 * o próprio fundador, ou o CoS registrando com as palavras exatas dele (quote).
 */
export function setBudget(biz, id, { runs, warnPercent, by, quote = '' }) {
  if (!by || by === true) throw new OfficeError('faltando --by (founder ou chief-of-staff)');
  if (by !== FOUNDER) {
    if (by !== CHIEF_OF_STAFF) {
      throw new OfficeError('só o fundador decide o limite de uso (ou o Chief of Staff em nome dele, com --quote)');
    }
    if (!quote || quote === true) {
      throw new OfficeError('registro em nome do fundador exige --quote com as palavras exatas dele');
    }
  }
  assertActiveAgent(by);
  const task = loadTask(biz, id);
  if (task.parent) {
    const root = missionOf(listTasks(biz), id);
    throw new OfficeError(`o limite vale para a missão inteira: use a tarefa raiz ${root?.id || '?'}`);
  }
  const prev = task.budget || null;
  const to = {
    runs: parseRuns(runs),
    warn_percent: warnPercent === undefined ? (prev?.warn_percent ?? parseWarnPercent()) : parseWarnPercent(warnPercent),
  };
  task.budget = to;
  event(task, by, 'budget', {
    from: prev, to, decided_by: FOUNDER, recorded_by: by,
    channel: by === FOUNDER ? 'cli' : 'chat', quote: by === FOUNDER ? null : quote,
  });
  saveTask(biz, task);
  return budgetStatus(biz, id);
}

export function listRuns(biz) {
  getBusiness(biz);
  return readJSONL(path.join(businessDir(biz), 'runs.jsonl'));
}

// ---------------------------------------------------------------- entregas

/** Isolamento: recusa caminhos dentro da pasta de OUTRO negócio. */
export function assertNotOtherBusiness(biz, abs, label = 'entrega') {
  const businessesRoot = path.join(dataDir(), 'businesses');
  if (isInside(businessesRoot, abs) && !isInside(businessDir(biz), abs)) {
    throw new OfficeError(`a ${label} pertence a outro negócio: dados de negócios são isolados`);
  }
}

/**
 * Registra um arquivo como entrega verificável (caminho + hash SHA-256).
 * O arquivo deve estar no repositório e NÃO pode estar na pasta de outro negócio.
 */
function resolveRepoFile(biz, file, label = 'entrega') {
  if (!file || file === true) throw new OfficeError(`${label} precisa de --file`);
  const abs = path.resolve(rootDir(), file);
  if (!isInside(rootDir(), abs)) throw new OfficeError(`a ${label} deve estar dentro do repositório`);
  assertNotOtherBusiness(biz, abs, label);
  if (!fs.existsSync(abs) || !fs.statSync(abs).isFile()) throw new OfficeError(`arquivo não existe: ${file}`);
  return { abs, rel: path.relative(rootDir(), abs).split(path.sep).join('/') };
}

export function deliver(biz, id, { agent, file, summary }) {
  assertActiveAgent(agent);
  const task = loadTask(biz, id);
  if (agent !== task.assignee && agent !== FOUNDER) {
    throw new OfficeError(`só o responsável (${task.assignee}) registra entregas em ${id}`);
  }
  const { abs, rel } = resolveRepoFile(biz, file);
  const item = { path: rel, sha256: sha256File(abs), summary: summary || '', by: agent, at: now() };
  task.deliverables = task.deliverables.filter((d) => d.path !== rel).concat(item);
  event(task, agent, 'deliverable', { path: rel });
  saveTask(biz, task);
  return item;
}

/** Remove uma entrega registrada (ex.: arquivo gerado). Só o responsável, com a tarefa em in_progress. */
export function removeDeliverable(biz, id, { agent, file }) {
  assertActiveAgent(agent);
  const task = loadTask(biz, id);
  if (agent !== task.assignee && agent !== FOUNDER) {
    throw new OfficeError(`só o responsável (${task.assignee}) remove entregas de ${id}`);
  }
  if (task.status !== 'in_progress') {
    throw new OfficeError(`entregas só são removidas com a tarefa em "in_progress" (está ${task.status})`);
  }
  if (!file || file === true) throw new OfficeError('remoção precisa de --file');
  const rel = path.relative(rootDir(), path.resolve(rootDir(), file)).split(path.sep).join('/');
  const item = task.deliverables.find((d) => d.path === rel);
  if (!item) throw new OfficeError(`${rel} não é entrega de ${id}`);
  task.deliverables = task.deliverables.filter((d) => d.path !== rel);
  event(task, agent, 'deliverable_removed', { path: rel });
  saveTask(biz, task);
  return item;
}

// ---------------------------------------------------------------- controle de qualidade

/** Agente revisor obrigatório do departamento (ex.: code-reviewer em Automação), ou null. */
export function qualityGateFor(agentId) {
  const agent = getAgent(agentId);
  if (!agent.department) return null;
  const dep = loadDepartments().find((d) => d.id === agent.department);
  return dep?.quality_gate || null;
}

const snapshot = (task) => task.deliverables.map((d) => `${d.path}:${d.sha256}`).sort().join('|');

/** Situação do controle de qualidade: { required, ok, reason }. */
export function qualityStatus(task) {
  if (!task.quality_gate) return { required: false, ok: true, reason: 'sem revisor obrigatório' };
  const last = (task.quality_checks || []).at(-1);
  if (!last) return { required: true, ok: false, reason: `falta revisão de ${task.quality_gate}` };
  if (last.verdict !== 'pass') return { required: true, ok: false, reason: `reprovada por ${last.by}` };
  if (last.snapshot !== snapshot(task)) {
    return { required: true, ok: false, reason: 'entregas mudaram depois da revisão; revisar de novo' };
  }
  return { required: true, ok: true, reason: `aprovada por ${last.by}` };
}

/**
 * O revisor registra o veredito sobre as entregas atuais de uma tarefa em "review".
 * O veredito fica preso ao hash das entregas: se mudarem, a revisão perde a validade.
 */
export function recordQualityCheck(biz, id, { by, verdict, file, summary = '', lesson }) {
  assertActiveAgent(by);
  const task = loadTask(biz, id);
  if (!task.quality_gate) throw new OfficeError(`${id} não exige revisão de qualidade`);
  if (by !== task.quality_gate) throw new OfficeError(`somente ${task.quality_gate} registra a revisão de ${id}`);
  if (task.status !== 'review') throw new OfficeError(`revisão só é registrada com a tarefa em "review" (está ${task.status})`);
  if (!['pass', 'fail'].includes(verdict)) throw new OfficeError('--verdict deve ser pass ou fail');
  const hasLesson = lesson !== undefined && lesson !== null && lesson !== '';
  let plan = null;
  if (verdict === 'fail') {
    if (!hasLesson) {
      throw new OfficeError(
        `revisão reprovada exige --lesson "<o que corrigir e evitar da próxima vez>" (entra na memória de ${task.assignee})`);
    }
    plan = { agent: task.assignee, type: 'erro', origin: 'qa_fail', task: id, by, lesson: cleanLesson(lesson) };
  } else if (hasLesson) {
    throw new OfficeError('--lesson só vale com --verdict fail');
  }
  const { abs, rel } = resolveRepoFile(biz, file, 'relatório de revisão');
  const recorded = plan ? recordLesson(biz, plan) : null;
  const check = {
    at: now(), by, verdict, summary,
    report: { path: rel, sha256: sha256File(abs) },
    snapshot: snapshot(task),
  };
  if (recorded) check.lesson_id = recorded.id;
  task.quality_checks = (task.quality_checks || []).concat(check);
  event(task, by, 'quality_check', recorded ? { verdict, report: rel, lesson: recorded.id } : { verdict, report: rel });
  saveTask(biz, task);
  return check;
}

// ---------------------------------------------------------------- aprovações

export function requestApproval(biz, id, { by, summary }) {
  const task = moveTask(biz, id, 'awaiting_approval', by, summary);
  task.approval = { requested_by: by, requested_at: now(), summary: summary || '', decision: null };
  saveTask(biz, task);
  appendJSONL(path.join(businessDir(biz), 'approvals.jsonl'), {
    at: now(), task: id, type: 'requested', by, summary: summary || '',
  });
  return task;
}

const DECISIONS = { approved: 'done', rejected: 'rejected', changes_requested: 'changes_requested' };

/**
 * Registra a decisão do fundador. Duas formas:
 * - o próprio fundador executa o comando (recordedBy omitido);
 * - o fundador decide no chat e o Chief of Staff registra em seu nome
 *   (recordedBy = chief-of-staff, channel = chat, quote = palavras exatas do fundador).
 * Em ambos os casos a decisão é do fundador; quem registrou fica auditado.
 */
export function decide(biz, id, { decision, note = '', recordedBy = FOUNDER, channel = 'cli', quote = '', lesson }) {
  if (!(decision in DECISIONS)) throw new OfficeError('decisão: approved | rejected | changes_requested');
  if (recordedBy !== FOUNDER) {
    if (recordedBy !== CHIEF_OF_STAFF) {
      throw new OfficeError('somente o fundador ou o Chief of Staff (em nome dele) registram decisões');
    }
    if (!quote || quote === true) {
      throw new OfficeError('registro em nome do fundador exige --quote com as palavras exatas dele');
    }
  }
  const task = moveTask(biz, id, DECISIONS[decision], FOUNDER, note, { lesson, lessonBy: recordedBy });
  task.approval = {
    ...(task.approval || {}), decision, decided_by: FOUNDER, decided_at: now(), note,
    recorded_by: recordedBy, channel, quote: quote || null,
  };
  saveTask(biz, task);
  appendJSONL(path.join(businessDir(biz), 'approvals.jsonl'), {
    at: now(), task: id, type: 'decision', decision, by: FOUNDER,
    recorded_by: recordedBy, channel, quote: quote || null, note,
  });
  return task;
}

export function pendingApprovals(biz) {
  return listTasks(biz, { status: 'awaiting_approval' });
}

export { getAgent };
