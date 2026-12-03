// Memória dos agentes: um caderno de lições curtas, POR NEGÓCIO e por agente.
// Arquivo office/businesses/<id>/memory/<agent-id>.jsonl, só acrescenta (append-only).
//
// Por que eventos e não reescrita: cada linha é um fato com autor e data. Uma lição
// nasce com um evento "add"; arquivar, fundir ou promover acrescenta um evento
// "archive" que aponta para ela. Nada é apagado nem editado, então dá para auditar
// quem ensinou o quê, quando e por quê. O estado atual é a "dobra" dos eventos.
//
// Gravação automática (ver tasks.js): pedir ajuste, reprovar (fundador) e revisão de
// código reprovada exigem --lesson e gravam um "erro" para o responsável da tarefa.
// Concluir/aprovar aceita --lesson opcional e grava um "acerto".
import fs from 'node:fs';
import path from 'node:path';
import { businessDir, rootDir, assertId, assertTaskId, isInside, OfficeError } from './paths.js';
import { appendJSONL, readJSONL, listFiles, now } from './store.js';
import { getBusiness, getAgent, assertActiveAgent, FOUNDER, CHIEF_OF_STAFF } from './registry.js';

export const LESSON_ID_RE = /^L-\d{3,}$/;
export const LESSON_TYPES = ['erro', 'acerto'];
// "approved" = acerto registrado ao concluir uma tarefa que passou por ajustes
// (a de primeira é "approved_first"); separado para não confundir as duas.
export const ORIGINS = ['changes_requested', 'rejected', 'qa_fail', 'approved_first', 'approved', 'manual'];
export const LESSON_MIN = 10;
export const LESSON_MAX = 300;
export const SHOW_LIMIT = 10;
export const BIG_MEMORY = 15;
const CURATORS = new Set([FOUNDER, CHIEF_OF_STAFF]);

function memoryDir(biz) {
  return path.join(businessDir(biz), 'memory');
}

/** Agente válido (sem path traversal) e registrado. */
function assertMemoryAgent(agent) {
  if (!agent || agent === true) throw new OfficeError('faltando --agent');
  assertId(agent, 'agente');
  getAgent(agent);
  return agent;
}

function memoryFile(biz, agent) {
  return path.join(memoryDir(biz), `${assertMemoryAgent(agent)}.jsonl`);
}

export function assertLessonId(id) {
  if (typeof id !== 'string' || !LESSON_ID_RE.test(id)) {
    throw new OfficeError(`id de lição inválido: "${id}" (formato L-001)`);
  }
  return id;
}

/** Texto da lição: uma linha, 10–300 caracteres. */
export function cleanLesson(text, label = '--lesson') {
  if (text === undefined || text === null || text === true) throw new OfficeError(`faltando ${label}`);
  const s = String(text).trim();
  if (/[\r\n]/.test(s)) throw new OfficeError(`${label} deve ter uma linha só`);
  if (s.length < LESSON_MIN || s.length > LESSON_MAX) {
    throw new OfficeError(`${label} deve ter entre ${LESSON_MIN} e ${LESSON_MAX} caracteres (tem ${s.length})`);
  }
  return s;
}

/** Existe a tarefa NESTE negócio? (sem importar tasks.js, para evitar ciclo) */
function taskExists(biz, id) {
  return fs.existsSync(path.join(businessDir(biz), 'tasks', `${assertTaskId(id)}.json`));
}

function assertCurator(by, what) {
  if (!by || by === true) throw new OfficeError('faltando --by (chief-of-staff ou founder)');
  if (!CURATORS.has(by)) throw new OfficeError(`${what} é feito só pelo Chief of Staff ou pelo fundador`);
  assertActiveAgent(by);
}

// ---------------------------------------------------------------- leitura

/** Lê um arquivo de memória; linha corrompida vira erro claro (arquivo + linha + dica). */
function readMemoryFile(file) {
  if (!fs.existsSync(file)) return [];
  const events = [];
  fs.readFileSync(file, 'utf8').split('\n').forEach((l, i) => {
    if (!l.trim()) return;
    try {
      events.push(JSON.parse(l));
    } catch {
      throw new OfficeError(
        `arquivo de memória corrompido: ${path.basename(file)}, linha ${i + 1} não é JSON válido. ` +
          'Rode "npm run office -- verify --business <id>" e peça ao Chief of Staff para corrigir.'
      );
    }
  });
  return events;
}

/** Eventos crus de todos os agentes do negócio: [{ agent, file, events }]. */
export function rawMemory(biz) {
  getBusiness(biz);
  return listFiles(memoryDir(biz), '.jsonl').map((f) => {
    const agent = f.slice(0, -'.jsonl'.length);
    return { agent, file: f, events: readMemoryFile(path.join(memoryDir(biz), f)) };
  });
}

/** Dobra os eventos de um arquivo no estado atual das lições. */
function fold(events) {
  const byId = new Map();
  for (const e of events) {
    if (e.event === 'add') {
      const { event, ...lesson } = e;
      byId.set(e.id, { ...lesson, status: 'active' });
    } else if (e.event === 'archive' && byId.has(e.id)) {
      const l = byId.get(e.id);
      l.status = 'archived';
      l.archived_reason = e.reason;
      l.archived_by = e.by;
      l.archived_at = e.at;
      if (e.merged_into) l.merged_into = e.merged_into;
      if (e.promoted_to) l.promoted_to = e.promoted_to;
    }
  }
  return [...byId.values()];
}

/** Todas as lições do negócio (ou de um agente), no estado atual. */
export function listLessons(biz, { agent } = {}) {
  if (agent) {
    assertMemoryAgent(agent);
    getBusiness(biz);
    return fold(readMemoryFile(memoryFile(biz, agent)));
  }
  return rawMemory(biz).flatMap((m) => fold(m.events));
}

export function getLesson(biz, id) {
  assertLessonId(id);
  const l = listLessons(biz).find((x) => x.id === id);
  if (!l) throw new OfficeError(`lição ${id} não existe no negócio "${biz}"`);
  return l;
}

/** Ordem de leitura: erros primeiro, depois os mais recentes. */
function byPriority(a, b) {
  if (a.type !== b.type) return a.type === 'erro' ? -1 : 1;
  return b.at.localeCompare(a.at) || b.id.localeCompare(a.id);
}

/**
 * Lições ativas de um agente para mostrar antes do trabalho.
 * Retorna { agent, total, lessons (até `limit`), big (passou de 15) }.
 */
export function lessonsFor(biz, agent, { limit = SHOW_LIMIT } = {}) {
  const active = listLessons(biz, { agent }).filter((l) => l.status === 'active').sort(byPriority);
  return {
    agent,
    total: active.length,
    lessons: limit ? active.slice(0, limit) : active,
    big: active.length > BIG_MEMORY,
  };
}

/** "1 erro, 2 acertos" */
export const fmtCounts = (erros, acertos) =>
  `${erros} erro${erros === 1 ? '' : 's'}, ${acertos} acerto${acertos === 1 ? '' : 's'}`;

export const bigMemoryText = (agent) => `memória de ${agent} grande: faça a faxina (arquivar ou fundir lições)`;

export function fmtLesson(l) {
  return `- [${l.type}] ${l.id} (${l.task || 'sem tarefa'}) ${l.lesson}`;
}

/** Bloco "Lições de <agente>" para o topo de task show / inbox ('' se não houver). */
export function fmtLessonsBlock(view) {
  if (!view.total) return '';
  const lines = [`Lições de ${view.agent} (leia antes de começar):`, ...view.lessons.map(fmtLesson)];
  if (view.total > view.lessons.length) lines.push(`  … +${view.total - view.lessons.length} (memory show --agent ${view.agent})`);
  if (view.big) lines.push(bigMemoryText(view.agent));
  return lines.join('\n');
}

/** Resumo por agente para relatório e avaliação: ativas, erros, acertos, novas entre `sinceIso` e `untilIso`. */
export function memorySummary(biz, { sinceIso, untilIso } = {}) {
  return rawMemory(biz)
    .map(({ agent, events }) => {
      const all = fold(events);
      const active = all.filter((l) => l.status === 'active');
      return {
        agent,
        active: active.length,
        erros: active.filter((l) => l.type === 'erro').length,
        acertos: active.filter((l) => l.type === 'acerto').length,
        new_since: sinceIso ? all.filter((l) => l.at >= sinceIso && (!untilIso || l.at <= untilIso)).length : 0,
        big: active.length > BIG_MEMORY,
      };
    })
    .filter((s) => s.active || s.new_since);
}

// ---------------------------------------------------------------- escrita

function nextLessonId(biz) {
  const nums = rawMemory(biz)
    .flatMap((m) => m.events)
    .filter((e) => e.event === 'add' && typeof e.id === 'string' && LESSON_ID_RE.test(e.id))
    .map((e) => parseInt(e.id.slice(2), 10));
  const n = (nums.length ? Math.max(...nums) : 0) + 1;
  return `L-${String(n).padStart(3, '0')}`;
}

/** Grava uma lição (uso interno dos gatilhos e de memory add). */
export function recordLesson(biz, { agent, type, lesson, task = null, origin, by }) {
  getBusiness(biz);
  assertMemoryAgent(agent);
  if (!LESSON_TYPES.includes(type)) throw new OfficeError('--type deve ser erro ou acerto');
  if (!ORIGINS.includes(origin)) throw new OfficeError(`origem inválida: ${origin}`);
  if (!by || by === true) throw new OfficeError('lição sem autor (--by)');
  getAgent(by);
  const text = cleanLesson(lesson);
  if (task !== null && task !== undefined && task !== true) {
    if (!taskExists(biz, task)) throw new OfficeError(`tarefa ${task} não existe no negócio "${biz}"`);
  } else task = null;
  const entry = { event: 'add', id: nextLessonId(biz), agent, type, lesson: text, task, origin, by, at: now() };
  appendJSONL(memoryFile(biz, agent), entry);
  const { event, ...out } = entry;
  return { ...out, status: 'active' };
}

/** memory add: registro manual pelo CoS ou fundador. */
export function addLesson(biz, { agent, type, lesson, task, by }) {
  assertCurator(by, 'registro manual de lição');
  if (!type || type === true) throw new OfficeError('faltando --type (erro ou acerto)');
  return recordLesson(biz, { agent, type, lesson, task, origin: 'manual', by });
}

function archiveEvent(biz, lesson, { by, reason, merged_into, promoted_to }) {
  const entry = { event: 'archive', id: lesson.id, agent: lesson.agent, reason, by, at: now() };
  if (merged_into) entry.merged_into = merged_into;
  if (promoted_to) entry.promoted_to = promoted_to;
  appendJSONL(memoryFile(biz, lesson.agent), entry);
}

function activeLesson(biz, id) {
  const l = getLesson(biz, id);
  if (l.status !== 'active') throw new OfficeError(`lição ${id} já está arquivada (${l.archived_reason})`);
  return l;
}

export function archiveLesson(biz, { id, reason, by }) {
  assertCurator(by, 'arquivar lição');
  if (!reason || reason === true || !String(reason).trim()) throw new OfficeError('faltando --reason');
  const l = activeLesson(biz, id);
  archiveEvent(biz, l, { by, reason: String(reason).trim() });
  return getLesson(biz, id);
}

/** Funde lições do MESMO agente numa versão consolidada; as antigas apontam para a nova. */
export function mergeLessons(biz, { ids, lesson, type, by }) {
  assertCurator(by, 'fundir lições');
  const list = [...new Set(String(ids === true ? '' : ids || '').split(',').map((s) => s.trim()).filter(Boolean))];
  if (list.length < 2) throw new OfficeError('--ids precisa de pelo menos duas lições (ex.: L-001,L-002)');
  const olds = list.map((id) => activeLesson(biz, id));
  const agents = new Set(olds.map((l) => l.agent));
  if (agents.size > 1) throw new OfficeError('só dá para fundir lições do mesmo agente');
  let kind = type && type !== true ? type : null;
  if (!kind) {
    const types = new Set(olds.map((l) => l.type));
    if (types.size > 1) throw new OfficeError('lições de tipos diferentes: informe --type erro|acerto');
    kind = olds[0].type;
  }
  const tasks = [...new Set(olds.map((l) => l.task).filter(Boolean))];
  const merged = recordLesson(biz, {
    agent: olds[0].agent, type: kind, lesson, task: tasks.length === 1 ? tasks[0] : null, origin: 'manual', by,
  });
  for (const l of olds) archiveEvent(biz, l, { by, reason: `fundida em ${merged.id}`, merged_into: merged.id });
  return { merged, archived: olds.map((l) => l.id) };
}

/** Destino válido para promover: arquivo existente em docs/receitas/ ou o manual do fundador. */
export function assertPromoteTarget(to) {
  if (!to || to === true) throw new OfficeError('faltando --to (docs/receitas/<dept>.md ou docs/MANUAL-DO-FUNDADOR.md)');
  const abs = path.resolve(rootDir(), String(to));
  const recipes = path.join(rootDir(), 'docs', 'receitas');
  const manual = path.join(rootDir(), 'docs', 'MANUAL-DO-FUNDADOR.md');
  const ok = abs === manual || (isInside(recipes, abs) && abs !== recipes);
  if (!ok) throw new OfficeError('--to deve ser um arquivo em docs/receitas/ ou docs/MANUAL-DO-FUNDADOR.md');
  if (!fs.existsSync(abs) || !fs.statSync(abs).isFile()) throw new OfficeError(`arquivo não existe: ${to}`);
  return path.relative(rootDir(), abs).split(path.sep).join('/');
}

/** Lição que se repete vira regra: arquiva apontando para o arquivo (a edição dele é feita à mão). */
export function promoteLesson(biz, { id, to, by }) {
  assertCurator(by, 'promover lição');
  const rel = assertPromoteTarget(to);
  const l = activeLesson(biz, id);
  archiveEvent(biz, l, { by, reason: `promovida para ${rel}`, promoted_to: rel });
  return getLesson(biz, id);
}

// ---------------------------------------------------------------- verificação

/** Problemas nos arquivos de memória do negócio (para "verify"). */
export function memoryProblems(biz, { agentIds, taskIds }) {
  const problems = [];
  const dir = memoryDir(biz);
  if (!fs.existsSync(dir)) return problems;
  const seen = new Set();
  for (const f of fs.readdirSync(dir).sort()) {
    const where = `memória ${f}`;
    if (!f.endsWith('.jsonl')) { problems.push(`${where}: arquivo inesperado`); continue; }
    const agent = f.slice(0, -'.jsonl'.length);
    if (!/^[a-z0-9][a-z0-9-]{0,62}$/.test(agent) || !agentIds.has(agent)) problems.push(`${where}: agente desconhecido`);
    let events;
    try {
      events = readJSONL(path.join(dir, f));
    } catch {
      problems.push(`${where}: linha que não é JSON válido`);
      continue;
    }
    const local = new Map();
    events.forEach((e, i) => {
      const at = `${where} linha ${i + 1}`;
      if (e.agent !== agent) problems.push(`${at}: agente ${e.agent} no arquivo de ${agent}`);
      if (!agentIds.has(e.by)) problems.push(`${at}: autor desconhecido ${e.by}`);
      if (typeof e.at !== 'string' || Number.isNaN(Date.parse(e.at))) problems.push(`${at}: data inválida`);
      if (e.event === 'add') {
        if (typeof e.id !== 'string' || !LESSON_ID_RE.test(e.id)) problems.push(`${at}: id inválido ${e.id}`);
        else if (seen.has(e.id)) problems.push(`${at}: id repetido ${e.id}`);
        seen.add(e.id);
        if (!LESSON_TYPES.includes(e.type)) problems.push(`${at}: tipo inválido ${e.type}`);
        if (!ORIGINS.includes(e.origin)) problems.push(`${at}: origem inválida ${e.origin}`);
        const len = typeof e.lesson === 'string' ? e.lesson.trim().length : 0;
        if (len < LESSON_MIN || len > LESSON_MAX) problems.push(`${at}: lição com tamanho fora de ${LESSON_MIN}–${LESSON_MAX}`);
        if (e.task !== null && !taskIds.has(e.task)) problems.push(`${at}: tarefa ${e.task} inexistente neste negócio`);
        local.set(e.id, 'active');
      } else if (e.event === 'archive') {
        if (local.get(e.id) !== 'active') problems.push(`${at}: arquiva ${e.id}, que não existe ou já foi arquivada`);
        else local.set(e.id, 'archived');
        if (!e.reason) problems.push(`${at}: arquivamento sem motivo`);
        if (e.merged_into && !seen.has(e.merged_into)) problems.push(`${at}: fundida em ${e.merged_into}, que não existe`);
      } else {
        problems.push(`${at}: evento desconhecido ${e.event}`);
      }
    });
  }
  return problems;
}
