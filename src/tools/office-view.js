// Escritório 3D: retrato dos dados reais (registro + tarefas dos negócios ativos)
// injetado em office/views/office.template.html. Somente leitura; lê tudo via src/lib/.
// Briefings: office/views/BRIEF-v2.md (T-0013), BRIEF-v3.md (T-0014), BRIEF-v4.md (T-0016).
import fs from 'node:fs';
import path from 'node:path';
import { loadAgents, loadDepartments, loadBusinesses } from '../lib/registry.js';
import { listTasks, listProjects } from '../lib/tasks.js';
import { TERMINAL } from '../lib/states.js';
import { agentMetrics } from '../lib/review.js';
import { lessonsFor } from '../lib/memory.js';
import { listGoals, goalProgress } from '../lib/goals.js';
import { agentHow } from '../lib/agent-how.js';
import { rootDir, isInside, OfficeError } from '../lib/paths.js';

export const meta = {
  id: 'office',
  name: 'Escritório 3D',
  summary: 'Mostra a empresa como um prédio 3D: cada agente na sua sala, quem está trabalhando e em que etapa está a tarefa.',
  usage: 'node src/cli.js office --write',
  owner: 'director-automation',
  task: 'ai-office/T-0013',
};

export const TEMPLATE = 'office/views/office.template.html';
/** Cargo, função e exemplos de cada agente em português (R2 da E5a): arquivo próprio das vistas, o registro não muda. */
export const ROLES_FILE = 'office/views/agent-roles.pt.json';

/** Lê agent-roles.pt.json (se existir) e devolve só campos válidos: title, about (texto) e skills (lista de textos). */
export function loadAgentRoles() {
  const file = path.join(rootDir(), ROLES_FILE);
  if (!fs.existsSync(file)) return {};
  let raw;
  try {
    raw = JSON.parse(fs.readFileSync(file, 'utf8')).roles || {};
  } catch (err) {
    throw new OfficeError(`${ROLES_FILE} inválido: ${err.message}`);
  }
  const str = (v, max) => (typeof v === 'string' && v.trim() ? v.trim().slice(0, max) : null);
  const out = {};
  for (const [id, r] of Object.entries(raw)) {
    if (!r || typeof r !== 'object') continue;
    const skills = Array.isArray(r.skills) ? r.skills.map((x) => str(x, 100)).filter(Boolean).slice(0, 5) : [];
    out[id] = { title: str(r.title, 80), about: str(r.about, 300), skills };
  }
  return out;
}
export const DEFAULT_OUT = 'office/views/office.html';
export const PLACEHOLDER = '__DATA__';

/** Etapa da tarefa → % exibido na barra (definido pelo fundador; não é esforço medido). */
export const STAGE_PERCENT = {
  pending: 10,
  in_progress: 50,
  changes_requested: 40,
  review: 85,
  awaiting_approval: 92,
  done: 100,
};

/** Etapa da tarefa → estado visual da pessoa. */
export const STATUS_STATE = {
  in_progress: 'working',
  changes_requested: 'working',
  pending: 'queued',
  review: 'review',
  awaiting_approval: 'waiting',
  blocked: 'blocked',
};

// Qual tarefa aberta representa "o que a pessoa está fazendo agora".
const FOCUS_ORDER = ['in_progress', 'changes_requested', 'blocked', 'review', 'awaiting_approval', 'pending'];

export const COMMON_ROOMS = [
  { id: 'comum/reunioes', name: 'Salas de Reunião', purpose: 'Alinhamentos entre diretores e o Chief of Staff, revisões de missão e decisões em grupo.' },
  { id: 'comum/criacao', name: 'Sala de Criação', purpose: 'Ideias novas, rascunhos de produto e sessões de brainstorm entre departamentos.' },
  { id: 'comum/projetos', name: 'Projetos (portfólio)', purpose: 'Os projetos ativos de cada negócio e as tarefas que os compõem.' },
  { id: 'comum/lounge', name: 'Café & Lounge', purpose: 'Pausa entre tarefas. Quem está livre costuma passar por aqui.' },
];

/**
 * Mesas por sala (v4, pedido do fundador): uma mesa por agente da sala, mais uma sobra.
 * Sala de equipe ainda vazia mostra 2 mesas livres; sala de diretor tem 1 mesa.
 * Não há limite de pessoas por sala: com muita gente, a página agrupa as mesas em ilhas maiores.
 */
export const SPARE_DESKS = 1;
export const EMPTY_TEAM_DESKS = 2;
export function deskCount(room) {
  if (room.kind === 'director') return 1;
  if (room.kind !== 'team') return 0;
  const n = room.people?.length || 0;
  return n ? n + SPARE_DESKS : EMPTY_TEAM_DESKS;
}

const MAX_TITLE = 90;
const RECENT = 4;
const short = (s, n = MAX_TITLE) => {
  const t = String(s ?? '').replace(/\s+/g, ' ').trim();
  return t.length > n ? `${t.slice(0, n - 1)}…` : t;
};
const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);

/** "a, b, c e d." → ["A", "B", "C", "D"] (até 4 tópicos curtos para a placa). */
export function missionTopics(mission, max = 4) {
  return String(mission ?? '')
    .replace(/\.\s*$/, '')
    .split(/,\s*/)
    .map((s) => s.replace(/^e\s+/, '').trim())
    .filter(Boolean)
    .slice(0, max)
    .map((s) => cap(short(s, 34)));
}

/** Sala de um agente ativo. Devolve o id da sala (ex.: "automation/qualidade"). */
export function roomOf(agent, departments) {
  if (agent.role === 'founder' || agent.role === 'chief_of_staff') return 'direcao';
  const dep = departments.find((d) => d.id === agent.department);
  if (!dep) return null;
  if (agent.role === 'director') return `${dep.id}/diretor`;
  const rooms = dep.rooms || [];
  if (!rooms.length) return `${dep.id}/equipe`;
  const hit = rooms.find((r) => r.id === agent.room);
  // sem sala (ou sala desconhecida): fica na primeira sala do departamento
  return `${dep.id}/${(hit || rooms[0]).id}`;
}

/** Estado e % de um agente a partir das tarefas dele (todas de negócios ativos). */
export function agentStatus(tasks) {
  const open = tasks.filter((t) => !TERMINAL.has(t.status));
  const byRecent = (a, b) => String(b.updated_at || '').localeCompare(String(a.updated_at || ''));
  let focus = null;
  for (const st of FOCUS_ORDER) {
    const hit = open.filter((t) => t.status === st).sort(byRecent)[0];
    if (hit) { focus = hit; break; }
  }
  if (!focus) return { state: 'idle', percent: null, task: null, open: 0 };
  return {
    state: STATUS_STATE[focus.status] || 'idle',
    percent: STAGE_PERCENT[focus.status] ?? null,
    task: taskView(focus),
    open: open.length,
  };
}

function taskView(t) {
  return {
    id: t.id,
    parent: t.parent || null,
    business: t.business,
    title: short(t.title),
    status: t.status,
    percent: STAGE_PERCENT[t.status] ?? null,
  };
}

/** Negócios que entram no escritório: registrados e ativos (opcionalmente filtrados por id). */
export function activeBusinesses(ids) {
  const all = loadBusinesses().filter((b) => b.status === 'active');
  if (!ids) return all;
  const wanted = new Set([].concat(ids));
  return all.filter((b) => wanted.has(b.id));
}

/** T-0041: lições ativas que entram na ficha (até 3 por negócio, erros primeiro: mesma ordem do task show). */
export const CARD_LESSONS = 3;

/**
 * Boletim de um agente num negócio (T-0041), a partir do mesmo cálculo do `agent review` (agentMetrics).
 * Sem tarefa concluída não há boletim (null): a ficha não mostra "0%" nem "—" enganosos.
 */
export function scorecard(agentId, bizTasks) {
  const m = agentMetrics(agentId, bizTasks);
  if (!m.done) return null;
  return { done: m.done, first_time_percent: m.first_time_percent, avg_rounds: m.avg_rounds };
}

/** Metas abertas de cada negócio ativo, com o progresso (concluídas / total, como no `goal list`). */
export function openGoals(bizList, tasks) {
  const out = [];
  for (const b of bizList) {
    const mine = tasks.filter((t) => t.business === b.id);
    for (const g of listGoals(b.id)) {
      if (g.status !== 'open') continue;
      out.push({ id: g.id, business: b.id, title: short(g.title), why: short(g.why || '', 140), ...goalProgress(g.id, mine) });
    }
  }
  return out;
}

/** Monta o JSON pequeno que a página 3D consome. */
export function buildOfficeData({ businesses, now = new Date() } = {}) {
  const departments = loadDepartments();
  const agents = loadAgents().filter((a) => a.status === 'active');
  const bizList = activeBusinesses(businesses);

  const tasks = [];
  const projects = [];
  for (const b of bizList) {
    for (const t of listTasks(b.id)) tasks.push({ ...t, business: b.id });
    for (const p of listProjects(b.id)) {
      if (p.status === 'active') projects.push({ id: p.id, business: b.id, title: short(p.title), goal: short(p.goal) });
    }
  }
  const openTasks = tasks.filter((t) => !TERMINAL.has(t.status));

  // salas
  const rooms = [{ id: 'direcao', department: null, kind: 'board', name: 'Direção', purpose: 'Fundador e Chief of Staff: prioridades, decisões e coordenação de todos os departamentos.' }];
  for (const d of departments) {
    rooms.push({ id: `${d.id}/diretor`, department: d.id, kind: 'director', name: 'Sala do diretor', purpose: `Direção do departamento ${d.name}.` });
    if (d.rooms?.length) {
      for (const r of d.rooms) rooms.push({ id: `${d.id}/${r.id}`, department: d.id, kind: 'team', name: r.name, purpose: r.purpose || '' });
    } else {
      rooms.push({ id: `${d.id}/equipe`, department: d.id, kind: 'team', name: 'Equipe', purpose: d.mission });
    }
  }
  for (const c of COMMON_ROOMS) rooms.push({ ...c, department: null, kind: 'common' });
  const roomById = new Map(rooms.map((r) => [r.id, { ...r, people: [] }]));

  // pessoas
  const people = [];
  const roles = loadAgentRoles();
  for (const a of agents) {
    const room = roomOf(a, departments);
    if (!room || !roomById.has(room)) continue;
    const mine = tasks.filter((t) => t.assignee === a.id);
    const st = agentStatus(mine);
    const recent = [...mine]
      .sort((x, y) => String(y.updated_at || '').localeCompare(String(x.updated_at || '')))
      .slice(0, RECENT)
      .map(taskView);
    const person = {
      id: a.id,
      name: cap(a.name || a.id),
      role: a.role,
      department: a.department,
      room,
      state: st.state,
      percent: st.percent,
      task: st.task,
      open: st.open,
      recent,
    };
    // T-0041: boletim e lições ativas, por negócio (dados de um negócio nunca se misturam com os de outro)
    if (a.role !== 'founder') {
      const review = [];
      const lessons = [];
      for (const b of bizList) {
        const sc = scorecard(a.id, tasks.filter((t) => t.business === b.id));
        if (sc) review.push({ business: b.id, ...sc });
        for (const l of lessonsFor(b.id, a.id, { limit: CARD_LESSONS }).lessons) {
          lessons.push({ business: b.id, id: l.id, type: l.type, task: l.task || null, lesson: short(l.lesson, 300) });
        }
      }
      if (review.length) person.review = review;
      if (lessons.length) person.lessons = lessons;
    }
    // como o agente trabalha (método, ferramentas, materiais, exemplos do livro de receitas), da própria definição dele
    const how = a.role !== 'founder' ? agentHow(rootDir(), a) : null;
    if (how) person.how = how;
    const ro = roles[a.id];
    if (ro) {
      if (ro.title) person.title = ro.title;
      if (ro.about) person.about = ro.about;
      if (ro.skills.length) person.skills = ro.skills;
    }
    if (a.role === 'founder') {
      person.decisions = openTasks.filter((t) => t.status === 'awaiting_approval').length;
    }
    people.push(person);
    roomById.get(room).people.push(a.id);
  }

  for (const r of roomById.values()) r.desks = deskCount(r);

  const deps = departments.map((d) => ({
    id: d.id,
    name: d.name,
    status: d.status,
    director: d.director,
    mission: d.mission,
    topics: missionTopics(d.mission),
  }));

  return {
    generated_at: new Date(now).toISOString(),
    businesses: bizList.map((b) => ({ id: b.id, name: b.name, primary: !!b.primary })),
    stats: {
      agents: people.filter((p) => p.role !== 'founder').length,
      agents_by_department: Object.fromEntries(deps.map((d) => [d.id, people.filter((p) => p.department === d.id).length])),
      departments: deps.length,
      departments_active: deps.filter((d) => d.status === 'active').length,
      rooms: rooms.length,
      people: people.length,
      desks: [...roomById.values()].reduce((n, r) => n + r.desks, 0),
      businesses: bizList.length,
      open_tasks: openTasks.length,
      working: people.filter((p) => p.state === 'working').length,
    },
    departments: deps,
    rooms: [...roomById.values()],
    people,
    projects,
    goals: openGoals(bizList, tasks),
    brief: businessBrief(bizList),
  };
}

/** JSON seguro para ficar dentro de <script> (sem "</script>", sem U+2028/2029). */
export function safeJSON(data) {
  return JSON.stringify(data)
    .replace(/</g, '\\u003c')
    .replace(new RegExp('\\u2028', 'g'), '\\u2028')
    .replace(new RegExp('\\u2029', 'g'), '\\u2029');
}

/** Função pura: template + dados → HTML. */
export function renderOffice(template, data) {
  const parts = String(template).split(PLACEHOLDER);
  if (parts.length !== 2) throw new OfficeError(`o template precisa ter exatamente um ${PLACEHOLDER}`);
  // "__DATA__" dentro de um título não pode sobrar no HTML final
  const json = safeJSON(data).replace(/__DATA__/g, '__\\u0044ATA__');
  return parts[0] + json + parts[1];
}

/** Gera o HTML do escritório e grava em `out` (só dentro de office/views/). Retorna o caminho relativo. */
export function writeOffice({ out = DEFAULT_OUT, businesses, now } = {}) {
  if (out === true) throw new OfficeError('faltando valor de --out');
  const abs = path.resolve(rootDir(), out);
  const viewsDir = path.join(rootDir(), 'office', 'views');
  if (!isInside(viewsDir, abs) || !abs.endsWith('.html')) {
    throw new OfficeError('--out deve ser um arquivo .html dentro de office/views/');
  }
  const tplFile = path.join(rootDir(), TEMPLATE);
  if (!fs.existsSync(tplFile)) throw new OfficeError(`template não encontrado: ${TEMPLATE}`);
  const html = renderOffice(fs.readFileSync(tplFile, 'utf8'), buildOfficeData({ businesses, now }));
  fs.mkdirSync(path.dirname(abs), { recursive: true });
  fs.writeFileSync(abs, html);
  return path.relative(rootDir(), abs);
}

/**
 * Versão enxuta dos dados para páginas publicadas (trecho 3D, T-0028): só o que a página usa.
 * Ficam de fora negócios, metas dos projetos e as outras estatísticas; de cada pessoa ficam a tarefa atual (id, título,
 * etapa, %, tarefa mãe) e as últimas 4 (id, título, status). E5b: missão e foco dos departamentos, os 5 números do topo.
 */
export const LEAN_PERSON = ['id', 'name', 'role', 'department', 'room', 'state', 'percent', 'open', 'title', 'about', 'skills', 'decisions', 'how'];
export const LEAN_REVIEW = ['business', 'done', 'first_time_percent', 'avg_rounds'];   // T-0041: boletim da ficha
export const LEAN_LESSON = ['business', 'id', 'type', 'task', 'lesson'];               // T-0041: lições ativas da ficha
export const LEAN_GOAL = ['id', 'business', 'title', 'done', 'total', 'percent'];     // T-0041: metas do totem
export const LEAN_RECENT = ['id', 'title', 'status'];      // E5b: as últimas 4 tarefas da ficha (como na v3), sem descrição
export const LEAN_TASK = ['id', 'title', 'status', 'percent', 'parent'];
export const LEAN_COUNTS = ['agents', 'departments', 'rooms', 'businesses', 'open_tasks'];
// O pacote publicado é público (repositório e prévia): títulos que tocam a sociedade, sócios ou investimento viram um título
// genérico (revisão final do T-0032: "Constituição da S.L. e entrada do investidor" vazava pelos projetos e tarefas).
export const SENSITIVE_TERMS = ['s.l.', 'sócio', 'socio', 'sociedade', 'societ', 'investid', 'investim', 'aporte', 'equity',
  'valuation', 'capital social', 'cotas', 'constitui', 'contrato', 'acordo de'];
export const REDACTED_TITLE = 'Assunto confidencial';
export function isSensitiveTitle(t) {
  const s = String(t || '').toLowerCase();
  return SENSITIVE_TERMS.some((w) => s.includes(w));
}
const safeTitle = (t) => (isSensitiveTitle(t) ? REDACTED_TITLE : t);
/**
 * O que é cada negócio, em poucas linhas, para a conversa dos agentes no escritório 3D (o agente precisa saber do que se
 * trata o negócio): as seções "O que é" e "Produto" do context.md, sem linhas que toquem a sociedade ou investimento.
 */
// sociedade e dinheiro da empresa (o público do produto inclui "investidores": isso é produto, não sociedade)
export const SOCIETY_TERMS = ['s.l.', 'sócio', 'socio', 'sociedade', 'societ', 'aporte', 'equity', 'valuation', 'capital social', 'cotas',
  'constitui', 'contrato', 'acordo de', '€', 'eur ', 'euros'];
export function isSocietyText(t) {
  const s = String(t || '').toLowerCase();
  return SOCIETY_TERMS.some((w) => s.includes(w));
}
export function businessBrief(bizList, max = 10) {
  const out = {};
  for (const b of bizList || []) {
    const file = path.join(rootDir(), 'office/businesses', b.id, 'context.md');
    if (!fs.existsSync(file)) continue;
    // itens = parágrafos e tópicos das seções (o context.md quebra as linhas; a continuação junta ao item anterior)
    const items = [];
    let on = false;
    for (const raw of fs.readFileSync(file, 'utf8').split('\n')) {
      if (/^#{1,6}\s/.test(raw)) { on = /^##\s+(O que é|Produto)/i.test(raw); continue; }
      if (!on || /^\s*>/.test(raw)) continue;
      if (!raw.trim()) { items.push(null); continue; }
      const bullet = /^\s*[-*]\s+/.test(raw);
      const t = raw.replace(/^\s*[-*]\s+/, '').replace(/\*\*/g, '').trim();
      if (bullet || !items.length || items[items.length - 1] === null) items.push(t);
      else items[items.length - 1] += ` ${t}`;
    }
    const lines = items.filter(Boolean).map((t) => t.replace(/\s+/g, ' ')).filter((t) => t.length >= 8 && !isSocietyText(t))
      .slice(0, max).map((t) => t.slice(0, 260));
    if (lines.length) out[b.id] = lines;
  }
  return out;
}
export function leanOfficeData(data) {
  const pick0 = (o, keys) => Object.fromEntries(keys.filter((k) => o[k] !== undefined).map((k) => [k, o[k]]));
  const pick = (o, keys) => { const r = pick0(o, keys); if ('title' in r && keys !== LEAN_PERSON) r.title = safeTitle(r.title); return r; };
  return {
    generated_at: data.generated_at,
    departments: data.departments.map((d) => pick(d, ['id', 'name', 'status', 'mission', 'topics'])),
    rooms: data.rooms.map((r) => pick(r, ['id', 'name', 'kind', 'department'])),
    people: data.people.map((p) => {
      const out = { ...pick(p, LEAN_PERSON), task: p.task ? pick(p.task, LEAN_TASK) : null, recent: (p.recent || []).map((t) => pick(t, LEAN_RECENT)) };
      if (p.review?.length) out.review = p.review.map((r) => pick0(r, LEAN_REVIEW));
      // lição que toca a sociedade ou investimento não vai para o pacote público (não há versão "genérica" útil dela)
      const lessons = (p.lessons || []).filter((l) => !isSensitiveTitle(l.lesson)).map((l) => pick0(l, LEAN_LESSON));
      if (lessons.length) out.lessons = lessons;
      return out;
    }),
    // o que é cada negócio (para a conversa dos agentes): só o produto, sem nada da sociedade
    brief: data.brief || {},
    // T-0041: metas abertas com o progresso (título protegido como os dos projetos; o "porquê" fica de fora)
    goals: (data.goals || []).map((g) => ({ ...pick0(g, LEAN_GOAL), title: safeTitle(g.title) })),
    // E5b: a sala Projetos (portfólio) mostra os projetos ativos de verdade, como na v3: só título e negócio (sem metas)
    projects: (data.projects || []).map((p) => ({ id: p.id, title: safeTitle(p.title), business: (data.businesses.find((b) => b.id === p.business) || {}).name || p.business })),
    // E5b: os 5 números do topo da v3 (mesmo cálculo do buildOfficeData), sem as outras estatísticas
    counts: pick(data.stats || {}, LEAN_COUNTS),
  };
}

/**
 * Grava os dados do escritório num arquivo .json dentro de office/views/, já na versão enxuta (leanOfficeData).
 * Usado pelo trecho 3D da Fase 1 (office/views/prototype/phase1b/agents.json, T-0028): a página lê as pessoas,
 * os estados e as tarefas atuais daqui. Retorna o caminho relativo.
 */
export function writeOfficeData({ out, businesses, now } = {}) {
  if (!out || out === true) throw new OfficeError('faltando valor de --data-out');
  const abs = path.resolve(rootDir(), out);
  const viewsDir = path.join(rootDir(), 'office', 'views');
  if (!isInside(viewsDir, abs) || !abs.endsWith('.json')) {
    throw new OfficeError('--data-out deve ser um arquivo .json dentro de office/views/');
  }
  const data = leanOfficeData(buildOfficeData({ businesses, now }));
  fs.mkdirSync(path.dirname(abs), { recursive: true });
  const tmp = `${abs}.part`;
  fs.writeFileSync(tmp, `${JSON.stringify(data, null, 1)}\n`);
  fs.renameSync(tmp, abs);
  return path.relative(rootDir(), abs);
}

/** Resumo legível (sem --write). */
export function officeSummary(data) {
  const s = data.stats;
  const lines = [
    `Escritório 3D — ${data.businesses.map((b) => b.name).join(', ') || 'nenhum negócio ativo'}`,
    `${s.agents} agentes · ${s.departments} departamentos (${s.departments_active} ativos) · ${s.rooms} salas · ${s.businesses} ${s.businesses === 1 ? 'negócio ativo' : 'negócios ativos'} · ${s.open_tasks} tarefas abertas`,
    `${s.people} pessoas no prédio (com o fundador) · ${s.desks} mesas de trabalho`,
    '',
  ];
  const busy = data.people.filter((p) => p.task);
  if (!busy.length) lines.push('Ninguém com tarefa aberta agora.');
  for (const p of busy) lines.push(`- ${p.name} (${p.room}): ${p.task.id} ${p.task.status} ${p.percent ?? '—'}%`);
  lines.push('', 'Use --write para gravar office/views/office.html.');
  return lines.join('\n');
}
