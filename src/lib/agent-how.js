// Como cada agente trabalha (fundador, 2026-12-02: "o que você faz? qual skill você usa? ou você é só um fulano com um nome
// e uma função?"). A conversa do escritório 3D só conhecia cargo, uma frase e 3 habilidades; o agente não sabia dizer o
// método, as ferramentas nem os materiais que usa. Aqui isso sai da própria definição do agente (.claude/agents/<id>.md ou
// office/agents-planned/<id>.md) e do livro de receitas do departamento (docs/receitas/<dep>.md), sem inventar nada.
import fs from 'node:fs';
import path from 'node:path';

/** Ferramentas da definição do agente, em português simples (o que ele consegue fazer de verdade quando trabalha). */
const TOOL_TEXT = [
  [/^(Read|Glob|Grep)$/, 'Lê e procura nos arquivos da empresa'],
  [/^(Write|Edit|NotebookEdit)$/, 'Escreve e edita documentos'],
  [/^WebSearch$/, 'Pesquisa na internet'],
  [/^WebFetch$/, 'Lê páginas da internet e cita a fonte'],
  [/^Bash$/, 'Roda a CLI da empresa e scripts (testes, verificações)'],
  [/^Skill$/, 'Usa as skills da empresa (guias de trabalho prontos)'],
  [/^Agent\b/, 'Passa trabalho para os diretores'],
  [/^mcp__playwright__/, 'Testa páginas num navegador de verdade'],
  [/^mcp__context7__/, 'Consulta a documentação oficial de bibliotecas'],
];
// títulos genéricos das definições (não dizem nada sobre o método)
const SKIP = /^(your role|the role|seu papel|antes de tudo|regras|especialistas|skills que você usa|skills|livro de receitas|o que você faz|your core mission|core mission|mission|role definition|communication style|success metrics|instructions reference|your identity|identity|critical rules|learning|memory|prompt defense|regras da ai office|example|examples|output format|when to use|usage|notes?|summary|reference|related|deliverables?|core capabilities|core responsibilities|core mission|workflow process|tools?|analysis commands|manual do fundador|escopo|fora do escopo|como trabalhar|approval|when invoked)\b/i;

const clean = (s, max = 70) => String(s || '').replace(/[*_`#>\[\]]/g, '').replace(/\s+/g, ' ').replace(/^(?:\d+[.)]\s+|[—–-]\s*)/, '')
  .replace(/^[^\p{L}\p{N}]+/u, '').trim().slice(0, max);

/** Ferramentas da linha `tools:` do cabeçalho, sem repetir. */
export function toolsText(frontTools) {
  const out = [];
  for (const raw of String(frontTools || '').split(/,(?![^(]*\))/)) {
    const t = raw.trim();
    const hit = TOOL_TEXT.find(([re]) => re.test(t));
    if (hit && !out.includes(hit[1])) out.push(hit[1]);
  }
  return out;
}

/** Cabeçalho YAML simples (name, description, tools) e o corpo. */
export function splitFront(md) {
  const m = /^---\n([\s\S]*?)\n---\n?([\s\S]*)$/.exec(String(md || ''));
  if (!m) return { front: {}, body: String(md || '') };
  const front = {};
  for (const line of m[1].split('\n')) {
    const kv = /^(\w+):\s*(.*)$/.exec(line);
    if (kv) front[kv[1]] = kv[2].replace(/^"(.*)"$/, '$1');
  }
  return { front, body: m[2] };
}

/**
 * O método do agente: os nomes em negrito das listas de capacidades/responsabilidades e os títulos das seções (sem os
 * genéricos), na ordem em que aparecem. Também os modelos de entrega (títulos "# ..." dentro dos blocos de exemplo).
 */
export function methodOf(body, max = 8) {
  const method = [];
  const deliver = [];
  const add = (list, s, lim) => { const c = clean(s); if (c.length >= 3 && !list.some((x) => x.toLowerCase() === c.toLowerCase()) && list.length < lim) list.push(c); };
  let inCode = false;
  for (const line of String(body).split('\n')) {
    if (/^```/.test(line)) { inCode = !inCode; continue; }
    if (inCode) {
      const t = /^#\s+(.+)$/.exec(line);
      if (t) { const d = t[1].replace(/:\s*\[.*$/, '').replace(/\[.*?\]/g, '').replace(/[\s—–-]+$/, ''); if (d.length >= 6) add(deliver, d, 4); }
      continue;
    }
    const h = /^#{2,3}\s+(.+)$/.exec(line);
    if (h && !SKIP.test(clean(h[1]))) add(method, h[1].replace(/\s*[—–-]\s.*$/, ''), max);
    const b = /^\s*(?:[*-]|\d+\.)\s+\*\*([^*]{3,60})\*\*/.exec(line);
    if (b) add(method, b[1].replace(/:$/, ''), max);
  }
  return { method, deliver };
}

/** De onde veio o método (comentário `<!-- origem: ... -->` das definições importadas). */
export function originOf(body) {
  const m = /<!--\s*origem:\s*([^>]*?)-->/.exec(String(body));
  if (!m) return null;
  const src = m[1].trim();
  const repo = src.split('/')[0];
  const file = (src.split(' ')[0].split('/').pop() || '').replace(/\.md$/, '');
  return clean(`${repo}${file && file !== repo ? ` (${file})` : ''}`, 80);
}

/** Arquivos que a definição manda ler antes de começar (caminhos entre crases). */
export function materialsOf(body) {
  const out = [];
  for (const m of String(body).matchAll(/`((?:docs|office|CLAUDE)[^`\s]*\.md|context\.md)`/g)) {
    const p = m[1];
    const label = p === 'CLAUDE.md' ? 'Regras da empresa (CLAUDE.md)'
      : p.includes('MANUAL-DO-FUNDADOR') ? 'Manual do fundador'
        : p.includes('/receitas/') ? 'Livro de receitas do departamento'
          : p.includes('PROTOCOL') ? 'Protocolo de trabalho (estados, relatório)'
            : p === 'context.md' ? 'Contexto do negócio (context.md)' : null;
    if (label && !out.includes(label)) out.push(label);
  }
  return out;
}

/** Linhas do livro de receitas do departamento em que este agente é quem faz (o diretor aparece como "diretor"). */
export function recipesOf(recipesMd, agentId, isDirector, max = isDirector ? 6 : 4) {
  const out = [];
  for (const line of String(recipesMd || '').split('\n')) {
    const cells = line.split('|').slice(1, -1).map((c) => c.trim());
    if (cells.length < 4 || /^-+$/.test(cells[0]) || /^Pedido/i.test(cells[0])) continue;
    const who = cells[1].replace(/`/g, '');
    // o diretor planeja e distribui: vê todas as receitas do departamento (com quem faz cada uma)
    if (!(who.split(/[,\s/+]+/).includes(agentId) || isDirector)) continue;
    const skills = [...cells[2].matchAll(/skill `([\w:-]+)`/g)].map((m) => m[1]);
    out.push({ ...(isDirector && !/^diretor\b/i.test(who) ? { who } : {}), ask: clean(cells[0].replace(/^"|"$/g, ''), 120), how: clean(cells[2].replace(/\(skill `[^`]+`\)/g, ''), 200), deliver: clean(cells[3], 160), ...(skills.length ? { skills } : {}) });
    if (out.length >= max) break;
  }
  return out;
}

/** Junta tudo para um agente. `root` é a raiz do repositório. Sem definição: null (o fundador, por exemplo). */
export function agentHow(root, agent) {
  const files = [path.join(root, '.claude/agents', `${agent.id}.md`), path.join(root, 'office/agents-planned', `${agent.id}.md`)];
  const file = files.find((f) => fs.existsSync(f));
  if (!file) return null;
  const { front, body } = splitFront(fs.readFileSync(file, 'utf8'));
  // definições importadas: o método está depois do comentário de origem (antes dele vêm só as regras da AI Office)
  const at = body.indexOf('<!-- origem');
  const { method, deliver } = methodOf(at >= 0 ? body.slice(at) : body);
  const dep = agent.department;
  const rfile = dep ? path.join(root, 'docs/receitas', `${dep}.md`) : null;
  const recipes = rfile && fs.existsSync(rfile) ? recipesOf(fs.readFileSync(rfile, 'utf8'), agent.id, agent.role === 'director') : [];
  // diretores: o método é o Protocolo do Diretor (docs/PROTOCOL.md, seção 3), que toda definição de diretor manda seguir
  if (agent.role === 'director' && !method.length && /PROTOCOL\.md/.test(body)) {
    method.push('Planeja a missão e divide entre os especialistas', 'Confere as entregas de cada especialista', 'Relatório do diretor para o Chief of Staff');
  }
  const how = { tools: toolsText(front.tools), method, deliver, materials: materialsOf(body), recipes };
  const origin = originOf(body);
  if (origin) how.origin = origin;
  // a ferramenta Skill não está na definição: as skills da sessão não estão ao alcance deste agente (dizer isso, não inventar)
  how.usesSkills = /\bSkill\b/.test(front.tools || '');
  // skills da área: a seção "## Skills" da definição (diretores) e as citadas nas receitas do próprio agente
  const sk = /^##\s+Skills[^\n]*\n([\s\S]*?)(?=^##\s|(?![\s\S]))/m.exec(body);
  const names = new Set(sk ? [...sk[1].matchAll(/`([\w:-]{3,60})`/g)].map((m) => m[1]) : []);
  for (const r of recipes) for (const x of r.skills || []) names.add(x);
  if (names.size) how.skills = [...names].slice(0, 14);
  return how;
}
