// Limite de uso por missão (budget). Funções puras sobre listas de tarefas e execuções.
// Conceito inspirado no Paperclip (paperclipai/paperclip, MIT), adaptado: o Paperclip mede em
// dólares; aqui rodamos na assinatura do fundador, então o limite conta EXECUÇÕES de agentes
// (linhas de "run log" em runs.jsonl ligadas à missão e às suas subtarefas).
import { OfficeError } from './paths.js';

export const DEFAULT_WARN_PERCENT = 80;

/** Tarefa raiz (missão) de uma tarefa, subindo pelos pais. */
export function missionOf(tasks, id) {
  const byId = new Map(tasks.map((t) => [t.id, t]));
  let t = byId.get(id);
  const seen = new Set();
  while (t && t.parent && byId.has(t.parent) && !seen.has(t.id)) {
    seen.add(t.id);
    t = byId.get(t.parent);
  }
  return t || null;
}

/** Ids da missão e de todas as subtarefas descendentes. */
export function missionTaskIds(tasks, rootId) {
  const ids = new Set([rootId]);
  let grew = true;
  while (grew) {
    grew = false;
    for (const t of tasks) {
      if (t.parent && ids.has(t.parent) && !ids.has(t.id)) { ids.add(t.id); grew = true; }
    }
  }
  return ids;
}

/**
 * Situação do limite de uma missão:
 * { mission, limit, warn_percent, used, percent, level: 'none'|'ok'|'warn'|'exceeded' }.
 * 'exceeded' = uso >= limite (nada novo é aceito).
 */
export function budgetOf(mission, tasks, runs) {
  const ids = missionTaskIds(tasks, mission.id);
  const used = runs.filter((r) => r.task && ids.has(r.task)).length;
  const b = mission.budget;
  if (!b || !Number.isInteger(b.runs)) {
    return { mission: mission.id, limit: null, warn_percent: null, used, percent: null, level: 'none' };
  }
  const warn = Number.isInteger(b.warn_percent) ? b.warn_percent : DEFAULT_WARN_PERCENT;
  const percent = Math.round((used / b.runs) * 100);
  const level = used >= b.runs ? 'exceeded' : percent >= warn ? 'warn' : 'ok';
  return { mission: mission.id, limit: b.runs, warn_percent: warn, used, percent, level };
}

export function fmtBudget(s) {
  if (s.level === 'none') return `${s.mission}: sem limite (${s.used} ${s.used === 1 ? 'execução' : 'execuções'})`;
  return `${s.mission}: ${s.used}/${s.limit} execuções (${s.percent}%)`;
}

export function warningText(s) {
  if (s.level === 'warn') {
    return `atenção: a missão ${s.mission} já usou ${s.used} de ${s.limit} execuções (${s.percent}%). ` +
      'Perto do limite: priorize o essencial ou peça ao fundador para aumentar.';
  }
  if (s.level === 'exceeded') {
    return `atenção: a missão ${s.mission} atingiu o limite de uso (${s.used}/${s.limit}). ` +
      'Novas execuções e subtarefas serão recusadas até o fundador aumentar o limite.';
  }
  return null;
}

export function limitReachedText(s) {
  return `limite de uso da missão ${s.mission} atingido (${s.used}/${s.limit}). ` +
    `Só o fundador pode aumentar: budget set --business <id> --id ${s.mission} --runs <novo limite> --by founder ` +
    '(ou o CoS com --by chief-of-staff --quote "<palavras exatas do fundador>")';
}

export function parseRuns(v, label = '--runs') {
  const n = typeof v === 'number' ? v : Number(v);
  if (v === true || v === undefined || !Number.isInteger(n) || n < 1) {
    throw new OfficeError(`${label} deve ser um número inteiro maior que zero`);
  }
  return n;
}

export function parseWarnPercent(v) {
  if (v === undefined) return DEFAULT_WARN_PERCENT;
  const n = typeof v === 'number' ? v : Number(v);
  if (v === true || !Number.isInteger(n) || n < 1 || n > 100) {
    throw new OfficeError('--warn-percent deve ser um número inteiro de 1 a 100');
  }
  return n;
}
