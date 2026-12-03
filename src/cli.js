#!/usr/bin/env node
// CLI da AI Office: a única porta de escrita no registro de tarefas.
// Uso: node src/cli.js <comando> [subcomando] --flag valor ...   (ver "help")
import {
  loadDepartments, loadAgents, loadBusinesses, getBusiness,
} from './lib/registry.js';
import * as T from './lib/tasks.js';
import { verifyBusiness } from './lib/verify.js';
import * as G from './lib/goals.js';
import * as E from './lib/evals.js';
import * as M from './lib/memory.js';
import { agentReview, fmtReview } from './lib/review.js';
import { fmtBudget, warningText } from './lib/budget.js';
import { OfficeError } from './lib/paths.js';
import { statusReport } from './tools/status-report.js';
import { automationsMarkdown, writeAutomations } from './tools/automations.js';
import { buildOfficeData, officeSummary, writeOffice, writeOfficeData } from './tools/office-view.js';
import { layoutCommand } from './tools/hq-layout.js';
import { createBusiness } from './lib/negocios.js';
import { moldeCommand } from './tools/molde.js';
import { pathToFileURL } from 'node:url';

const HELP = `AI Office CLI

  registry                                   departamentos e agentes
  business list | show --business <id>
  negocio novo --id <id> --nome "<nome>" --by founder [--descricao <d>]   abre um negócio novo (gaveta)
              (ou --by chief-of-staff --quote "<palavras exatas do fundador>")
  project list|create --business <id> [--id --title --owner --goal]
  task create --business <id> --title <t> --assignee <agente> --created-by <agente>
              [--parent T-0001] [--project <id>] [--description <d>]
              [--acceptance "critério"]... [--external] [--requires-approval]
              [--goal G-01] [--budget-runs N [--warn-percent 80]]   (limite só na missão raiz)
  task list   --business <id> [--status s] [--assignee a] [--project p]
  task show   --business <id> --id T-0001         (mostra no topo as Lições do responsável)
  task move   --business <id> --id T-0001 --to <estado> --by <agente> [--note n] [--lesson "<lição>"]
              --lesson é obrigatório em --to changes_requested (vira "erro" na memória do responsável)
              e opcional em --to done (vira "acerto")
  task note   --business <id> --id T-0001 --from <agente> [--to <agente>] --body <texto>
  inbox       --business <id> --agent <agente>       tarefas abertas de um agente
  deliver     --business <id> --id T-0001 --agent <a> --file <caminho> [--summary s]
              deliver --remove  (tira uma entrega; só o responsável, tarefa em in_progress)
  run log     --business <id> --agent <a> --mode real|simulated --summary <s>
              [--task T-0001] [--action a]
  run list    --business <id>
  budget set    --business <id> --id T-0001 --runs N [--warn-percent 80] --by founder
                (ou --by chief-of-staff --quote "<palavras exatas do fundador>")
  budget status --business <id> [--id T-0001] [--all]   uso/limite das missões abertas
                (o limite conta execuções de agentes: "run log" na missão e subtarefas)
  goal create --business <id> --title <t> [--why <por quê>] [--target <meta mensurável>]
              --by founder|chief-of-staff [--quote "<palavras do fundador>"]
  goal list   --business <id> [--all]                metas abertas e progresso
  goal show   --business <id> --id G-01
  goal close  --business <id> --id G-01 --by founder|chief-of-staff [--note n]
  agent review --business <id> [--agent a]           desempenho dos agentes (somente leitura)
  eval add    --agent <a> --pedido "<pedido>" --criterio "<critério>"...   caso de teste
  eval list   [--agent <a>]
  eval record --agent <a> --case E-01 --score 1-5 --by chief-of-staff [--note n]
  approval request --business <id> --id T-0001 --by <agente> --summary <s>
  approval list    --business <id>
  approve     --business <id> --id T-0001 [--note n] [--lesson "<acerto>"]          decisão do fundador
  reject      --business <id> --id T-0001 --lesson "<o que corrigir>" [--note n] [--changes]
              (o CoS registra decisões dadas no chat com:
               --recorded-by chief-of-staff --quote "<palavras exatas do fundador>")
  qa record   --business <id> --id T-0001 --by code-reviewer --verdict pass|fail --file <relatório>
              [--lesson "<o que corrigir>"]   (obrigatório com fail)
  qa status   --business <id> --id T-0001            situação do controle de qualidade
  memory show    --business <id> --agent <a> [--all]   lições ativas (--all inclui arquivadas)
  memory add     --business <id> --agent <a> --type erro|acerto --lesson "<lição>" [--task T-0001]
                 --by chief-of-staff|founder
  memory archive --business <id> --id L-001 --reason "<motivo>" --by chief-of-staff|founder
  memory merge   --business <id> --ids L-001,L-002 --lesson "<versão consolidada>" [--type t]
                 --by chief-of-staff|founder
  memory promote --business <id> --id L-001 --to docs/receitas/<dept>.md --by chief-of-staff|founder
                 (arquiva a lição; a regra é escrita à mão no arquivo de destino)
  verify      --business <id>                        integridade e hashes
  report      --business <id> [--now <ISO>] [--out <arquivo>]   relatório semanal (somente leitura)
  automations [--write]                      vitrine das automações (--write grava docs/AUTOMATIONS.md)
  office      [--write] [--out <arquivo>]    escritório 3D (--write grava office/views/office.html)
              [--data-out <arquivo.json>]    só os dados do escritório (ex.: office/views/prototype/phase1b/agents.json)
  office layout [--json] [--out <arq.json>] [--svg <arq.svg>]   planta da sede gerada do registro
              (grava só em office/views/ ou office/businesses/<id>/deliverables/)
  molde       [--out <pasta>]                 cópia limpa do escritório, sem negócios (padrão: dist/escritorio-ia)
              molde --pessoal [--out <pasta>] escritório pessoal do fundador: manual e CoS inteiros, sem dados de negócio
              molde --pessoal --atualizar <pasta>   atualiza um escritório pessoal (gavetas intactas; lições de lá voltam)
              molde --hash "<termo>"          hash de um termo pessoal para a lista de proibidos do molde

Flags globais: --json (saída em JSON)
`;

export function parseArgs(argv) {
  const positional = [];
  const flags = {};
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a.startsWith('--')) {
      const key = a.slice(2);
      const next = argv[i + 1];
      const value = next === undefined || next.startsWith('--') ? true : (i++, next);
      if (key in flags) flags[key] = [].concat(flags[key], value);
      else flags[key] = value;
    } else positional.push(a);
  }
  return { positional, flags };
}

function req(flags, key) {
  const v = flags[key];
  if (v === undefined || v === true) throw new OfficeError(`faltando --${key}`);
  return v;
}

function fmtTask(t) {
  const flag = t.requires_approval ? ' [aprovação]' : '';
  const indent = '  '.repeat(t.depth);
  return `${indent}${t.id}  ${t.status.padEnd(17)} ${t.assignee.padEnd(22)} ${t.title}${flag}`;
}

/** --lesson: texto, ou ausente; "--lesson" sem valor é erro. */
function lessonFlag(flags) {
  const v = flags.lesson;
  if (v === undefined) return undefined;
  if (v === true) throw new OfficeError('faltando valor de --lesson');
  if (Array.isArray(v)) throw new OfficeError('use --lesson uma vez só');
  return v;
}

const lessonSaved = (l) => (l ? ` · lição ${l.id} (${l.type}) gravada na memória de ${l.agent}` : '');

export function run(argv) {
  const { positional: [cmd, sub], flags } = parseArgs(argv);
  const out = (human, data) => (flags.json ? JSON.stringify(data, null, 2) : human);
  const biz = () => req(flags, 'business');

  switch (cmd) {
    case undefined:
    case 'help':
      return HELP;

    case 'registry': {
      const deps = loadDepartments();
      const agents = loadAgents();
      const lines = deps.map((d) => {
        const members = agents.filter((a) => a.department === d.id);
        return `${d.id} [${d.status}] — ${d.name}\n` +
          members.map((a) => `   - ${a.id} (${a.role}, ${a.status})`).join('\n');
      });
      const top = agents.filter((a) => !a.department).map((a) => `${a.id} (${a.role}, ${a.status})`);
      return out(`${top.join('\n')}\n\n${lines.join('\n')}`, { departments: deps, agents });
    }

    case 'business': {
      if (sub === 'show') {
        const b = getBusiness(biz());
        return out(JSON.stringify(b, null, 2), b);
      }
      const list = loadBusinesses();
      return out(list.map((b) => `${b.id} [${b.status}] ${b.name}`).join('\n'), list);
    }

    case 'negocio': {
      if (sub !== 'novo') throw new OfficeError('use: negocio novo --id <id> --nome "<nome>" --by founder');
      const b = createBusiness({
        id: req(flags, 'id'), name: req(flags, 'nome'), by: req(flags, 'by'),
        quote: flags.quote, description: flags.descricao,
      });
      return out(`negócio aberto: ${b.id} (${b.name}) — pasta office/businesses/${b.id}/\n` +
        `Próximo passo: preencher office/businesses/${b.id}/context.md com o fundador.`, b);
    }

    case 'molde': {
      if (sub !== undefined) throw new OfficeError(`subcomando desconhecido: molde ${sub} (use: molde [--pessoal] [--out <pasta>])`);
      return moldeCommand({ out: flags.out, hash: flags.hash, pessoal: flags.pessoal, atualizar: flags.atualizar });
    }

    case 'project': {
      if (sub === 'create') {
        const p = T.createProject(biz(), {
          id: req(flags, 'id'), title: req(flags, 'title'), owner: req(flags, 'owner'), goal: flags.goal || '',
        });
        return out(`projeto criado: ${p.id}`, p);
      }
      const ps = T.listProjects(biz());
      return out(ps.map((p) => `${p.id} [${p.status}] ${p.title} (dono: ${p.owner})`).join('\n') || '(nenhum)', ps);
    }

    case 'task': {
      if (sub === 'create') {
        const t = T.createTask(biz(), {
          title: req(flags, 'title'),
          assignee: req(flags, 'assignee'),
          createdBy: req(flags, 'created-by'),
          parent: flags.parent,
          project: flags.project,
          description: flags.description || '',
          acceptance: flags.acceptance ? [].concat(flags.acceptance) : [],
          external: flags.external === true,
          requiresApproval: flags['requires-approval'] === true,
          goal: flags.goal,
          budgetRuns: flags['budget-runs'],
          warnPercent: flags['warn-percent'],
        });
        return out(`tarefa criada: ${t.id} -> ${t.assignee}`, t);
      }
      if (sub === 'show') {
        const t = T.loadTask(biz(), req(flags, 'id'));
        const goal = t.goal ? G.listGoals(biz()).find((g) => g.id === t.goal) || null : null;
        const budget = T.budgetStatus(biz(), t.id);
        const mem = M.lessonsFor(biz(), t.assignee);
        if (flags.json) {
          return JSON.stringify({ ...t, goal_detail: goal, budget_status: budget, lessons: mem.lessons,
            lessons_total: mem.total, memory_big: mem.big }, null, 2);
        }
        const head = [];
        const block = M.fmtLessonsBlock(mem);
        if (block) head.push(block, '');
        if (goal) {
          head.push(`Meta: ${goal.id} — ${goal.title}${goal.status === 'closed' ? ' (fechada)' : ''}`);
          if (goal.why) head.push(`Por quê: ${goal.why}`);
          if (goal.target) head.push(`Alvo: ${goal.target}`);
        }
        if (budget.level !== 'none') head.push(`Limite de uso: ${fmtBudget(budget)}`);
        const warn = warningText(budget);
        if (warn) head.push(warn);
        return (head.length ? `${head.join('\n')}\n\n` : '') + JSON.stringify(t, null, 2);
      }
      if (sub === 'move') {
        const t = T.moveTask(biz(), req(flags, 'id'), req(flags, 'to'), req(flags, 'by'), flags.note || '',
          { lesson: lessonFlag(flags) });
        return out(`${t.id}: ${t.status}${lessonSaved(t.recorded_lesson)}`, t);
      }
      if (sub === 'note') {
        const m = T.addNote(biz(), req(flags, 'id'), { from: req(flags, 'from'), to: flags.to, body: req(flags, 'body') });
        return out('mensagem registrada', m);
      }
      const ts = T.listTasks(biz(), { status: flags.status, assignee: flags.assignee, project: flags.project });
      return out(ts.map(fmtTask).join('\n') || '(nenhuma tarefa)', ts);
    }

    case 'inbox': {
      const agent = req(flags, 'agent');
      const ts = T.listTasks(biz(), { assignee: agent })
        .filter((t) => !['done', 'rejected', 'cancelled'].includes(t.status));
      const mem = M.lessonsFor(biz(), agent);
      if (flags.json) return JSON.stringify({ agent, lessons: mem.lessons, lessons_total: mem.total, memory_big: mem.big, tasks: ts }, null, 2);
      const block = M.fmtLessonsBlock(mem);
      return (block ? `${block}\n\n` : '') + (ts.map(fmtTask).join('\n') || '(caixa vazia)');
    }

    case 'memory': {
      if (sub === 'add') {
        const l = M.addLesson(biz(), {
          agent: req(flags, 'agent'), type: req(flags, 'type'), lesson: req(flags, 'lesson'),
          task: flags.task, by: req(flags, 'by'),
        });
        return out(`lição registrada: ${l.id} (${l.type}) na memória de ${l.agent}`, l);
      }
      if (sub === 'archive') {
        const l = M.archiveLesson(biz(), { id: req(flags, 'id'), reason: req(flags, 'reason'), by: req(flags, 'by') });
        return out(`${l.id} arquivada: ${l.archived_reason}`, l);
      }
      if (sub === 'merge') {
        const r = M.mergeLessons(biz(), { ids: req(flags, 'ids'), lesson: req(flags, 'lesson'), type: flags.type, by: req(flags, 'by') });
        return out(`${r.archived.join(', ')} fundidas em ${r.merged.id}`, r);
      }
      if (sub === 'promote') {
        const l = M.promoteLesson(biz(), { id: req(flags, 'id'), to: req(flags, 'to'), by: req(flags, 'by') });
        return out(`${l.id} arquivada: ${l.archived_reason} (escreva a regra nesse arquivo à mão)`, l);
      }
      if (sub === 'show' || sub === undefined) {
        const agent = req(flags, 'agent');
        if (flags.all === true) {
          const all = M.listLessons(biz(), { agent });
          return out(all.map((l) => `${M.fmtLesson(l)}${l.status === 'archived' ? `  [arquivada: ${l.archived_reason}]` : ''}`)
            .join('\n') || `(memória de ${agent} vazia)`, all);
        }
        const mem = M.lessonsFor(biz(), agent, { limit: 0 });
        const human = mem.total
          ? [`Lições ativas de ${agent} (${mem.total}):`, ...mem.lessons.map(M.fmtLesson), mem.big ? M.bigMemoryText(agent) : null]
            .filter(Boolean).join('\n')
          : `(nenhuma lição ativa de ${agent})`;
        return out(human, mem);
      }
      throw new OfficeError(`subcomando desconhecido: memory ${sub} (use: show | add | archive | merge | promote)`);
    }

    case 'deliver': {
      if (flags.remove) {
        const d = T.removeDeliverable(biz(), req(flags, 'id'), { agent: req(flags, 'agent'), file: req(flags, 'file') });
        return out(`entrega removida: ${d.path}`, d);
      }
      const d = T.deliver(biz(), req(flags, 'id'), {
        agent: req(flags, 'agent'), file: req(flags, 'file'), summary: flags.summary,
      });
      return out(`entrega registrada: ${d.path} (sha256 ${d.sha256.slice(0, 12)}…)`, d);
    }

    case 'run': {
      if (sub === 'log') {
        const r = T.logRun(biz(), {
          task: flags.task, agent: req(flags, 'agent'), action: flags.action,
          summary: req(flags, 'summary'), mode: req(flags, 'mode'),
        });
        return out(`execução registrada (${r.mode})${r.warning ? `\n${r.warning}` : ''}`, r);
      }
      const rs = T.listRuns(biz());
      return out(rs.map((r) => `${r.at} [${r.mode}] ${r.agent} ${r.task || '-'}: ${r.summary}`).join('\n') || '(nenhuma)', rs);
    }

    case 'budget': {
      const quote = flags.quote;
      if (sub === 'set') {
        const s = T.setBudget(biz(), req(flags, 'id'), {
          runs: req(flags, 'runs'), warnPercent: flags['warn-percent'],
          by: flags['recorded-by'] || flags.by, quote,
        });
        return out(`limite definido — ${fmtBudget(s)}, aviso a partir de ${s.warn_percent}%`, s);
      }
      if (sub === 'status' || sub === undefined) {
        const list = flags.id ? [T.budgetStatus(biz(), req(flags, 'id'))] : T.budgetOverview(biz(), { all: flags.all === true });
        const lines = list.map((s) => `${fmtBudget(s)}${warningText(s) ? `\n   ${warningText(s)}` : ''}`);
        return out(lines.join('\n') || '(nenhuma missão aberta)', list);
      }
      throw new OfficeError(`subcomando desconhecido: budget ${sub} (use: set | status)`);
    }

    case 'goal': {
      if (sub === 'create') {
        const g = G.createGoal(biz(), {
          title: req(flags, 'title'), why: flags.why || '', target: flags.target || '',
          by: req(flags, 'by'), quote: flags.quote,
        });
        return out(`meta criada: ${g.id} — ${g.title}`, g);
      }
      if (sub === 'close') {
        const g = G.closeGoal(biz(), req(flags, 'id'), { by: req(flags, 'by'), note: flags.note || '', quote: flags.quote });
        return out(`meta ${g.id} fechada`, g);
      }
      const tasks = T.listTasks(biz());
      const withProgress = (g) => ({ ...g, progress: G.goalProgress(g.id, tasks) });
      if (sub === 'show') {
        const g = withProgress(G.getGoal(biz(), req(flags, 'id')));
        const linked = tasks.filter((t) => t.goal === g.id);
        const human = [
          `${g.id} [${g.status}] ${g.title}`,
          g.why ? `Por quê: ${g.why}` : null,
          g.target ? `Alvo: ${g.target}` : null,
          `Progresso: ${G.fmtProgress(g.progress)}`,
          linked.length ? linked.map(fmtTask).join('\n') : '(nenhuma tarefa ligada a esta meta)',
        ].filter(Boolean).join('\n');
        return out(human, { ...g, tasks: linked.map((t) => ({ id: t.id, status: t.status, title: t.title })) });
      }
      if (sub === 'list' || sub === undefined) {
        const gs = G.listGoals(biz()).filter((g) => flags.all === true || g.status === 'open').map(withProgress);
        return out(gs.map((g) => `${g.id} [${g.status}] ${g.title} — ${G.fmtProgress(g.progress)}`).join('\n') || '(nenhuma meta)', gs);
      }
      throw new OfficeError(`subcomando desconhecido: goal ${sub} (use: create | list | show | close)`);
    }

    case 'agent': {
      if (sub !== 'review') throw new OfficeError('use: agent review --business <id> [--agent a]');
      const list = agentReview(biz(), { agent: flags.agent });
      return out(list.map(fmtReview).join('\n') || '(nenhum agente com tarefas)', list);
    }

    case 'eval': {
      if (sub === 'add') {
        const c = E.addCase({ agent: req(flags, 'agent'), pedido: req(flags, 'pedido'), criterios: flags.criterio ? [].concat(flags.criterio) : [] });
        return out(`caso criado: ${c.agent}/${c.id}`, c);
      }
      if (sub === 'record') {
        const r = E.recordResult({
          agent: req(flags, 'agent'), caseId: req(flags, 'case'), score: req(flags, 'score'),
          by: req(flags, 'by'), note: flags.note || '',
        });
        return out(`nota registrada: ${r.agent}/${r.case} = ${r.score}/5`, r);
      }
      if (sub === 'list' || sub === undefined) {
        const cs = E.listCases(flags.agent === true ? undefined : flags.agent);
        return out(cs.map((c) => `${c.agent}/${c.id}  ${c.pedido}\n${c.criterios.map((k) => `   - ${k}`).join('\n')}`).join('\n') || '(nenhum caso)', cs);
      }
      throw new OfficeError(`subcomando desconhecido: eval ${sub} (use: add | list | record)`);
    }

    case 'approval': {
      if (sub === 'request') {
        const t = T.requestApproval(biz(), req(flags, 'id'), { by: req(flags, 'by'), summary: req(flags, 'summary') });
        return out(`${t.id} aguardando aprovação do fundador`, t);
      }
      const ts = T.pendingApprovals(biz());
      return out(ts.map((t) => `${t.id} ${t.title}\n   ${t.approval?.summary || ''}`).join('\n') || '(nada pendente)', ts);
    }

    case 'approve':
    case 'reject': {
      const decision = cmd === 'approve' ? 'approved' : flags.changes ? 'changes_requested' : 'rejected';
      const recordedBy = flags['recorded-by'] || 'founder';
      const t = T.decide(biz(), req(flags, 'id'), {
        decision,
        note: flags.note || '',
        recordedBy,
        channel: recordedBy === 'founder' ? 'cli' : 'chat',
        quote: flags.quote,
        lesson: lessonFlag(flags),
      });
      const via = recordedBy === 'founder' ? '' : ` (decisão do fundador no chat, registrada por ${recordedBy})`;
      return out(`${t.id}: ${t.status}${via}${lessonSaved(t.recorded_lesson)}`, t);
    }

    case 'qa': {
      if (sub === 'record') {
        const c = T.recordQualityCheck(biz(), req(flags, 'id'), {
          by: req(flags, 'by'), verdict: req(flags, 'verdict'), file: req(flags, 'file'), summary: flags.summary || '',
          lesson: lessonFlag(flags),
        });
        return out(`revisão registrada: ${c.verdict} por ${c.by}${c.lesson_id ? ` · lição ${c.lesson_id} gravada na memória` : ''}`, c);
      }
      const t = T.loadTask(biz(), req(flags, 'id'));
      const q = T.qualityStatus(t);
      return out(`${t.id}: ${q.required ? (q.ok ? 'OK' : 'PENDENTE') : 'não exigida'} — ${q.reason}`, q);
    }

    case 'verify': {
      const r = verifyBusiness(biz());
      const human = r.ok
        ? `OK — ${r.tasks} tarefas verificadas, nenhum problema` +
          (r.superseded.length ? `\nversões substituídas (normal):\n- ${r.superseded.join('\n- ')}` : '')
        : `PROBLEMAS (${r.problems.length}):\n- ${r.problems.join('\n- ')}`;
      return out(human, r);
    }

    case 'report': {
      const md = statusReport(biz(), { now: flags.now, out: flags.out });
      return flags.out ? `relatório gravado em ${flags.out}` : md;
    }

    case 'automations': {
      if (flags.write) return `gravado em ${writeAutomations()}`;
      return automationsMarkdown();
    }

    case 'office': {
      if (sub === 'layout') {
        const opt = (k) => (flags[k] === undefined ? null : flags[k] === true ? true : String([].concat(flags[k]).pop()));
        return layoutCommand({ json: !!flags.json, out: opt('out'), svg: opt('svg') });
      }
      if (sub !== undefined) throw new OfficeError(`subcomando desconhecido: office ${sub} (use: office layout)`);
      if (flags['data-out']) return `gravado em ${writeOfficeData({ out: flags['data-out'] })}`;
      if (flags.write || flags.out) return `gravado em ${writeOffice({ out: flags.out || undefined })}`;
      const data = buildOfficeData();
      return out(officeSummary(data), data);
    }

    default:
      throw new OfficeError(`comando desconhecido: ${cmd}\n\n${HELP}`);
  }
}

const isMain = process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href;
if (isMain) {
  try {
    const result = run(process.argv.slice(2));
    if (result) console.log(result);
    if (process.argv.includes('verify') && result?.startsWith?.('PROBLEMAS')) process.exitCode = 1;
  } catch (err) {
    console.error(`erro: ${err.message}`);
    process.exitCode = err instanceof OfficeError ? 2 : 1;
  }
}
