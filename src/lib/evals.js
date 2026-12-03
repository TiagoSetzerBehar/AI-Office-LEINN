// Casos de teste por agente (evals) e notas registradas pelo CoS.
// Casos: office/evals/<agent-id>/<E-01>.json · notas: office/evals/results.jsonl (só acrescenta).
// O CoS roda os casos dentro da sessão do Claude Code (sem API paga) e registra a nota.
import path from 'node:path';
import fs from 'node:fs';
import { dataDir, assertId, OfficeError } from './paths.js';
import { readJSON, writeJSON, appendJSONL, readJSONL, listFiles, now } from './store.js';
import { assertActiveAgent, getAgent, FOUNDER, CHIEF_OF_STAFF } from './registry.js';

export const CASE_ID_RE = /^E-\d{2,}$/;

export function evalsDir() {
  return path.join(dataDir(), 'evals');
}
function agentDir(agent) {
  return path.join(evalsDir(), assertId(agent, 'agente'));
}
function resultsFile() {
  return path.join(evalsDir(), 'results.jsonl');
}

function assertCaseId(id) {
  if (typeof id !== 'string' || !CASE_ID_RE.test(id)) {
    throw new OfficeError(`id de caso inválido: "${id}" (formato E-01)`);
  }
  return id;
}

export function listCases(agent) {
  if (agent) {
    getAgent(agent);
    const dir = agentDir(agent);
    return listFiles(dir, '.json').map((f) => readJSON(path.join(dir, f)));
  }
  if (!fs.existsSync(evalsDir())) return [];
  return fs.readdirSync(evalsDir(), { withFileTypes: true })
    .filter((d) => d.isDirectory())
    .map((d) => d.name)
    .sort()
    .flatMap((a) => listFiles(path.join(evalsDir(), a), '.json').map((f) => readJSON(path.join(evalsDir(), a, f))));
}

export function getCase(agent, id) {
  assertCaseId(id);
  const file = path.join(agentDir(agent), `${id}.json`);
  if (!fs.existsSync(file)) throw new OfficeError(`caso ${id} não existe para ${agent}`);
  return readJSON(file);
}

export function addCase({ agent, pedido, criterios = [] }) {
  if (!agent || agent === true) throw new OfficeError('faltando --agent');
  assertActiveAgent(agent);
  if (!pedido || pedido === true || !String(pedido).trim()) throw new OfficeError('caso precisa de --pedido');
  const crit = [].concat(criterios).filter((c) => c !== true && String(c).trim());
  if (!crit.length) throw new OfficeError('caso precisa de pelo menos um --criterio');
  const existing = listCases(agent).map((c) => parseInt(c.id.slice(2), 10)).filter(Number.isFinite);
  const id = `E-${String((existing.length ? Math.max(...existing) : 0) + 1).padStart(2, '0')}`;
  const item = { id, agent, pedido: String(pedido), criterios: crit.map(String), criado_em: now() };
  writeJSON(path.join(agentDir(agent), `${id}.json`), item);
  return item;
}

export function recordResult({ agent, caseId, score, by, note = '' }) {
  if (!agent || agent === true) throw new OfficeError('faltando --agent');
  assertActiveAgent(agent);
  if (by !== CHIEF_OF_STAFF && by !== FOUNDER) {
    throw new OfficeError('notas de avaliação são registradas pelo Chief of Staff (ou pelo fundador)');
  }
  const n = typeof score === 'number' ? score : Number(score);
  if (score === true || score === undefined || !Number.isInteger(n) || n < 1 || n > 5) {
    throw new OfficeError('--score deve ser um número inteiro de 1 a 5');
  }
  getCase(agent, caseId);
  const entry = { at: now(), agent, case: caseId, score: n, by, note: note === true ? '' : String(note || '') };
  appendJSONL(resultsFile(), entry);
  return entry;
}

export function listResults(agent) {
  return readJSONL(resultsFile()).filter((r) => !agent || r.agent === agent);
}

/** Média das notas de um agente: { count, average } (average null sem notas). */
export function evalAverage(results, agent) {
  const mine = results.filter((r) => r.agent === agent);
  if (!mine.length) return { count: 0, average: null };
  const avg = mine.reduce((s, r) => s + r.score, 0) / mine.length;
  return { count: mine.length, average: Math.round(avg * 10) / 10 };
}
