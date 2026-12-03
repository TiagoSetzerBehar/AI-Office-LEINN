// Molde do escritório: gera uma cópia limpa e independente da AI Office numa pasta fora do git
// (padrão: dist/escritorio-ia/), sem os dados e as menções de nenhum negócio. Uma fonte só: melhorias
// feitas aqui chegam ao molde gerando de novo. O que entra, o que fica de fora e as trocas de texto
// ficam em office/molde/regras.json (o arquivo de regras não vai para o molde).
// Molde pessoal (--pessoal, T-0079): o mesmo, mas leva o manual do fundador e o CoS inteiro (para os repositórios do
// próprio fundador); --atualizar regenera um repositório já montado sem tocar nas gavetas dele e traz de volta para o
// manual daqui as lições novas escritas lá.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import crypto from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { rootDir, isInside, OfficeError } from '../lib/paths.js';

export const meta = {
  id: 'molde',
  name: 'Molde do escritório',
  summary: 'Gera uma cópia limpa do escritório (sem dados de negócio) para usar em outros projetos; confere que nada do negócio vazou.',
  usage: 'node src/cli.js molde [--pessoal] [--out <pasta>] | molde --pessoal --atualizar <pasta>',
  owner: 'director-automation',
  task: 'ai-office/T-0077, ai-office/T-0079',
};

export const RULES_FILE = 'office/molde/regras.json';
export const MANUAL = 'docs/MANUAL-DO-FUNDADOR.md';
const MARKER = '.molde.json';
const PLACEHOLDER = '{{repositorio}}';

/** Texto normalizado para a varredura: minúsculas e sem acentos. */
export function normalize(s) {
  return String(s).normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
}

/** Hash de um termo pessoal (para a lista "proibidos_hash", sem gravar o termo em claro). */
export function termHash(term) {
  return crypto.createHash('sha256').update(normalize(term).trim()).digest('hex');
}

export function loadRules(source = rootDir()) {
  const file = path.join(source, RULES_FILE);
  if (!fs.existsSync(file)) throw new OfficeError(`regras do molde não encontradas: ${RULES_FILE}`);
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8'));
  } catch (err) {
    throw new OfficeError(`regras do molde inválidas (${RULES_FILE}): ${err.message}`);
  }
}

/** Padrão simples: "*" vale dentro de um trecho do caminho; um padrão de pasta vale para tudo dentro dela. */
function globRe(pattern) {
  const body = pattern.split('*').map((p) => p.replace(/[.+?^${}()|[\]\\]/g, '\\$&')).join('[^/]*');
  return new RegExp(`^${body}(/.*)?$`);
}
const matcher = (patterns = []) => {
  const res = patterns.map(globRe);
  return (rel) => res.some((re) => re.test(rel));
};
/** Dados do repositório de destino: a atualização nunca grava, apaga nem altera nada aqui. */
const isData = matcher(['office/businesses', 'office/registry/businesses.json']);
/** O que nunca é apagado nem varrido numa pasta de destino. */
const isOwn = matcher(['.git', 'node_modules']);

function walk(abs, rel, out, skip = () => false) {
  if (rel && skip(rel)) return;
  const st = fs.lstatSync(abs);
  if (st.isSymbolicLink()) return; // links não entram no molde
  if (st.isDirectory()) {
    for (const name of fs.readdirSync(abs).sort()) walk(path.join(abs, name), rel ? `${rel}/${name}` : name, out, skip);
  } else if (st.isFile()) out.push(rel);
}

const isBinary = (buf) => buf.subarray(0, 8000).includes(0);

/** Aplica as trocas de texto que valem para o arquivo; conta quantas vezes cada uma pegou. */
function applySwaps(rel, text, swaps, counts) {
  let t = text;
  swaps.forEach((s, i) => {
    if (s.arquivos && !matcher(s.arquivos)(rel)) return;
    const re = s.regex ? new RegExp(s.de, 'g') : null;
    const n = re ? (t.match(re) || []).length : t.split(s.de).length - 1;
    if (!n) return;
    counts[i] += n;
    t = re ? t.replace(re, s.para) : t.split(s.de).join(s.para);
  });
  return t;
}

/** Procura termos proibidos num conteúdo. Devolve a lista de termos encontrados (hash aparece como "termo pessoal"). */
export function findForbidden(buf, rules) {
  const found = new Set();
  const plain = (rules.proibidos || []).map(normalize);
  const wordStart = (rules.proibidos_palavra || []).map(normalize);
  const hashes = new Set(rules.proibidos_hash || []);
  if (isBinary(buf)) {
    const low = buf.toString('latin1').toLowerCase();
    for (const p of plain) if (/^[\x20-\x7e]+$/.test(p) && low.includes(p)) found.add(p);
    for (const w of wordStart) if (new RegExp(`${w}(?![a-z])`).test(low)) found.add(w);
    return [...found];
  }
  const text = normalize(buf.toString('utf8'));
  for (const p of plain) if (text.includes(p)) found.add(p);
  for (const w of wordStart) if (new RegExp(`${w}(?![a-z])`).test(text)) found.add(w);
  if (hashes.size) {
    for (const tok of new Set(text.split(/[^a-z0-9]+/))) {
      if (tok && hashes.has(crypto.createHash('sha256').update(tok).digest('hex'))) found.add('(termo pessoal)');
    }
  }
  return [...found];
}

/** Varre uma pasta inteira (ou só a lista `only`), sem .git e node_modules; devolve [{ file, terms }]. */
export function scanForbidden(dir, rules, only) {
  const files = only ? [...only] : [];
  if (!only) walk(dir, '', files, isOwn);
  const hits = [];
  for (const rel of files) {
    const terms = findForbidden(fs.readFileSync(path.join(dir, rel)), rules);
    if (terms.length) hits.push({ file: rel, terms });
  }
  return hits;
}


/**
 * Regras efetivas de um tipo de molde. Puro: as regras como estão. Pessoal: leva também o que está em
 * "pessoal.liberar" (o manual do fundador), pula as trocas marcadas "so_puro" (o jeito do CoS fica inteiro), usa
 * "para_pessoal" quando houver, não sobrepõe "pessoal.sem_sobrepor" e soma os proibidos de "pessoal.proibidos".
 */
export function rulesFor(rules, pessoal = false) {
  const base = { ...rules, sobrepor: [].concat(rules.sobrepor || []), sem_sobrepor: [], trocas: rules.trocas || [], pessoal: false };
  if (!pessoal) return { ...base, trocas: base.trocas.filter((t) => !t.so_pessoal) };
  const p = rules.pessoal;
  if (!p) throw new OfficeError(`regras do molde sem a parte "pessoal" (${RULES_FILE})`);
  const liberar = new Set(p.liberar || []);
  return {
    ...base,
    saida_padrao: p.saida_padrao || rules.saida_padrao,
    excluir: (rules.excluir || []).filter((e) => !liberar.has(e)),
    sobrepor: [...base.sobrepor, ...[].concat(p.sobrepor || [])],
    sem_sobrepor: p.sem_sobrepor || [],
    trocas: base.trocas.filter((t) => !t.so_puro).map((t) => (t.para_pessoal === undefined ? t : { ...t, para: t.para_pessoal })),
    proibidos: [...(rules.proibidos || []), ...(p.proibidos || [])],
    pessoal: true,
  };
}

function readMarker(dir) {
  const file = path.join(dir, MARKER);
  if (!fs.existsSync(file)) return null;
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8'));
  } catch {
    return {};
  }
}

/** Gavetas que existem numa pasta (office/businesses/<id>/). */
function drawers(dir) {
  const b = path.join(dir, 'office/businesses');
  return fs.existsSync(b) ? fs.readdirSync(b).filter((f) => fs.statSync(path.join(b, f)).isDirectory()) : [];
}

/** Negócio principal registrado numa pasta (o marcado "primary" ou o primeiro). */
export function mainBusiness(dir) {
  const file = path.join(dir, 'office/registry/businesses.json');
  if (!fs.existsSync(file)) return null;
  try {
    const list = JSON.parse(fs.readFileSync(file, 'utf8')).businesses || [];
    const b = list.find((x) => x.primary) || list[0];
    return b ? { id: b.id, name: b.name || b.id } : null;
  } catch {
    return null;
  }
}

/** Trecho do CLAUDE.md do molde pessoal que diz de quem é o repositório. */
export function repoSection(principal) {
  const id = principal ? principal.id : '<id>';
  const head = principal
    ? `## Este repositório é o escritório do negócio ${principal.name} (\`${id}\`)\n` +
      `Toda sessão neste repositório trabalha para o negócio \`${id}\` (${principal.name}): leia também\n` +
      `\`office/businesses/${id}/context.md\`. Outros contextos (outros projetos, clientes, outras pessoas) ganham\n` +
      '**repositório próprio**; não abra outras gavetas aqui.\n'
    : '## Este repositório é o escritório de um negócio só\n' +
      'Abra a gaveta dele (`npm run office -- negocio novo --id <id> --nome "<nome>" --by founder`); na próxima\n' +
      'atualização este trecho passa a dizer o nome dele. Outros contextos ganham **repositório próprio**.\n';
  return head + '\n' +
    'Este é um escritório pessoal do fundador, gerado do escritório principal dele (`molde --pessoal`): o Chief of Staff\n' +
    'vem inteiro, com o `docs/MANUAL-DO-FUNDADOR.md`. Agentes, ferramentas, docs e o manual são atualizados a partir de\n' +
    'lá (`npm run office -- molde --pessoal --atualizar <esta pasta>`, rodado no escritório principal), e a atualização\n' +
    'nunca apaga nem altera `office/businesses/` nem `office/registry/businesses.json`. Por isso:\n' +
    '- **Lição nova do fundador entra no `docs/MANUAL-DO-FUNDADOR.md` daqui** (seção "Aprendizados"), em termos gerais: na\n' +
    '  próxima atualização ela volta para o manual principal, com a origem marcada, e chega a todos os escritórios dele.\n' +
    `- Lição que só vale para este negócio vai para a seção "Aprendizados" do \`office/businesses/${id}/context.md\`.\n` +
    '- Mudanças em agentes, ferramentas e docs feitas aqui são substituídas na atualização: peça-as no escritório principal.';
}

function resolveOut(source, out, rules) {
  const abs = path.resolve(source, out);
  const distDir = path.join(source, 'dist');
  if (isInside(source, abs) && !(isInside(distDir, abs) && abs !== distDir)) {
    throw new OfficeError('o molde vai para uma pasta fora do escritório ou dentro de dist/ (ex.: dist/escritorio-ia)');
  }
  if (isInside(abs, source)) throw new OfficeError('a pasta do molde não pode conter o próprio escritório');
  if (fs.existsSync(abs)) {
    const items = fs.readdirSync(abs).filter((f) => f !== '.git'); // repositório git vazio conta como pasta vazia
    if (items.length && !items.includes(MARKER)) {
      throw new OfficeError(`a pasta ${out} já existe e não é um molde gerado antes: escolha outra (--out)`);
    }
    const marker = readMarker(abs);
    if (marker && (marker.tipo === 'pessoal' || rules.pessoal) && drawers(abs).length) {
      throw new OfficeError(`a pasta ${out} já tem gavetas (${drawers(abs).join(', ')}): para não apagá-las, use --atualizar`);
    }
  }
  return abs;
}

/** Roda a CLI do próprio molde (com os dados dele, nunca os do escritório de origem). */
function runInMolde(out, args) {
  const env = { ...process.env };
  delete env.AI_OFFICE_ROOT;
  delete env.AI_OFFICE_DATA;
  const r = spawnSync(process.execPath, ['src/cli.js', ...args], { cwd: out, env, encoding: 'utf8' });
  if (r.status !== 0) throw new OfficeError(`no molde, "${args.join(' ')}" falhou: ${(r.stderr || r.stdout || '').trim()}`);
  return r.stdout;
}

/** Apaga o conteúdo de uma pasta, menos o .git (o histórico do repositório de destino nunca é tocado). */
function wipe(dir) {
  if (!fs.existsSync(dir)) return;
  for (const name of fs.readdirSync(dir)) if (name !== '.git') fs.rmSync(path.join(dir, name), { recursive: true, force: true });
}

/**
 * Gera o molde. Não grava nada no escritório de origem (só lê).
 * @param {object} o
 * @param {boolean} [o.pessoal] molde pessoal (manual do fundador e CoS inteiro)
 * @param {{id,name}|null} [o.principal] negócio principal da pasta de destino (só para o texto do CLAUDE.md pessoal)
 * @returns {{ out, files, bytes, swaps, list }}
 */
export function generateMolde({ source = rootDir(), out, rules, pessoal = false, principal = null } = {}) {
  source = path.resolve(source);
  const r = rulesFor(rules || loadRules(source), pessoal);
  const target = resolveOut(source, out || r.saida_padrao || 'dist/escritorio-ia', r);
  const included = matcher(r.incluir);
  const excluded = matcher([...(r.excluir || []), RULES_FILE.split('/').slice(0, 2).join('/'), 'dist', '.git', 'node_modules']);
  const noOverlay = matcher(r.sem_sobrepor);
  const swaps = r.trocas;
  const counts = swaps.map(() => 0);
  const tipo = pessoal ? 'pessoal' : 'puro';

  const files = [];
  walk(source, '', files);
  const chosen = files.filter((rel) => included(rel) && !excluded(rel));

  wipe(target);
  fs.mkdirSync(target, { recursive: true });
  // a marca vem antes de tudo: se a geração falhar no meio, a pasta continua reconhecida como molde e pode ser refeita
  fs.writeFileSync(path.join(target, MARKER), JSON.stringify({ incompleto: true, tipo }) + '\n');
  const put = (rel, buf) => {
    const abs = path.join(target, rel);
    if (!isInside(target, abs)) throw new OfficeError(`caminho fora do molde: ${rel}`);
    fs.mkdirSync(path.dirname(abs), { recursive: true });
    fs.writeFileSync(abs, buf);
  };
  const transform = (rel, buf) => {
    if (isBinary(buf)) return buf;
    let t = applySwaps(rel, buf.toString('utf8'), swaps, counts);
    if (pessoal && rel === 'CLAUDE.md') t = t.split(PLACEHOLDER).join(repoSection(principal));
    return Buffer.from(t);
  };

  for (const rel of chosen) put(rel, transform(rel, fs.readFileSync(path.join(source, rel))));
  for (const c of r.copiar || []) {
    const from = path.join(source, c.de);
    if (!fs.existsSync(from)) throw new OfficeError(`regra "copiar" desatualizada: ${c.de} não existe`);
    put(c.para, transform(c.para, fs.readFileSync(from)));
  }
  for (const dir of r.sobrepor) {
    const base = path.join(source, dir);
    const extra = [];
    walk(base, '', extra);
    for (const rel of extra) if (!noOverlay(rel)) put(rel, fs.readFileSync(path.join(base, rel)));
  }
  for (const d of r.pastas_vazias || []) {
    fs.mkdirSync(path.join(target, d), { recursive: true });
    fs.writeFileSync(path.join(target, d, '.gitkeep'), '');
  }

  // regra que não pegou nada = o texto de origem mudou: a regra precisa ser revista (nada passa sem conferência)
  const stale = swaps.filter((t, i) => counts[i] < (t.minimo ?? 1)).map((t) => `"${t.de}"${t.arquivos ? ` em ${t.arquivos.join(', ')}` : ''}`);
  if (stale.length) throw new OfficeError(`regras do molde desatualizadas (não acharam o texto): ${stale.join('; ')}`);

  // arquivos gerados a partir dos dados: refeitos com os dados do molde (sem negócios)
  for (const args of r.regerar || []) runInMolde(target, args);

  const hits = scanForbidden(target, r);
  if (hits.length) {
    throw new OfficeError(`o molde ainda menciona termos proibidos:\n${hits.map((h) => `- ${h.file}: ${h.terms.join(', ')}`).join('\n')}`);
  }

  const all = [];
  walk(target, '', all, isOwn);
  const list = all.filter((f) => f !== MARKER);
  const bytes = all.reduce((sum, rel) => sum + fs.statSync(path.join(target, rel)).size, 0);
  const manualKeys = pessoal ? manualKeyHashes(target) : [];
  writeMarker(target, { tipo, list, pessoal, extra: pessoal ? { manual_chaves: manualKeys } : {} });
  return { out: target, files: all.length, bytes, swaps: counts.reduce((a, b) => a + b, 0), list, manualKeys };
}

function writeMarker(target, { tipo, list, pessoal, extra = {} }) {
  const m = {
    tipo, gerado_em: new Date().toISOString(), arquivos: list.length + 1,
    aviso: pessoal
      ? 'Escritório pessoal gerado por "npm run office -- molde --pessoal". Atualize com "molde --pessoal --atualizar <pasta>" ' +
        '(rodado no escritório principal): office/businesses/ e office/registry/businesses.json nunca são tocados.'
      : 'Pasta gerada por "npm run office -- molde". Pode apagar e gerar de novo.',
    ...extra,
  };
  if (pessoal) m.lista = list; // a atualização só apaga o que ela mesma gerou antes
  fs.writeFileSync(path.join(target, MARKER), JSON.stringify(m, null, 2) + '\n');
}

// ---------------------------------------------------------------- lições do manual (ida e volta)

const ORIGIN_RE = /\s*\(origem: [^()]*\)\s*$/;
const lessonKey = (text) => text.replace(/\s+/g, ' ').trim().replace(ORIGIN_RE, '').trim();

/** Divide um manual em blocos: cada item de lista (com as linhas recuadas que o seguem) ou parágrafo, com a seção. */
export function manualBlocks(text) {
  const blocks = [];
  let section = '';
  let cur = null;
  const close = () => { if (cur) blocks.push(cur); cur = null; };
  for (const line of String(text).split('\n')) {
    if (/^#{1,6} /.test(line)) { close(); section = line.trim(); continue; }
    if (!line.trim()) { close(); continue; }
    if (/^[-*] |^\d+\. /.test(line)) { close(); cur = { section, lines: [line] }; continue; }
    if (cur && (/^\s/.test(line) || !/^[-*] /.test(cur.lines[0]))) { cur.lines.push(line); continue; }
    close();
    cur = { section, lines: [line] };
  }
  close();
  return blocks.map((b) => ({ ...b, text: b.lines.join('\n'), key: lessonKey(b.lines.join(' ')) }));
}

const keyHash = (key) => crypto.createHash('sha256').update(key).digest('hex').slice(0, 16);
/** Impressão (hash) de cada bloco do manual entregue: o que foi entregue e depois corrigido aqui não volta como "novo". */
function manualKeyHashes(dir) {
  const file = path.join(dir, MANUAL);
  return fs.existsSync(file) ? [...new Set(manualBlocks(fs.readFileSync(file, 'utf8')).map((b) => keyHash(b.key)))] : [];
}

/** Blocos do manual da cópia que não existem no manual daqui (nem no texto gerado a partir dele). */
export function newLessons(copyText, ...knownTexts) {
  const known = new Set(knownTexts.flatMap((t) => manualBlocks(t).map((b) => b.key)));
  const seen = new Set();
  return manualBlocks(copyText).filter((b) => {
    if (!b.key || known.has(b.key) || seen.has(b.key)) return false;
    seen.add(b.key);
    return true;
  });
}

/** Acrescenta as lições ao fim da seção "Aprendizados" do manual, com a origem marcada. */
export function mergeLessons(manualText, lessons, label) {
  if (!lessons.length) return manualText;
  const items = lessons.map((b) => {
    const where = /^## Aprendizados/.test(b.section) ? '' : `, seção "${b.section.replace(/^#+\s*/, '') || 'início'}"`;
    const lines = [...b.lines];
    if (!/^[-*] /.test(lines[0])) lines[0] = `- ${lines[0].replace(/^\d+\.\s+/, '')}`;
    lines[lines.length - 1] += ` (origem: ${label}${where})`;
    return lines.join('\n');
  });
  const lines = manualText.replace(/\s+$/, '').split('\n');
  let start = lines.findIndex((l) => /^## Aprendizados/.test(l));
  if (start < 0) {
    lines.push('', '## Aprendizados (correções do fundador; não repetir)');
    start = lines.length - 1;
  }
  let end = lines.findIndex((l, i) => i > start && /^## /.test(l));
  if (end < 0) end = lines.length;
  while (end > start + 1 && !lines[end - 1].trim()) end--;
  lines.splice(end, 0, ...items);
  return lines.join('\n') + '\n';
}

// ---------------------------------------------------------------- atualizar um escritório pessoal já montado

/** Recusa gravar/apagar se algum trecho do caminho dentro da pasta (ou a própria pasta) for link simbólico. */
function assertNoSymlink(base, to) {
  const rel = path.relative(base, to).split(path.sep);
  let cur = base;
  if (fs.lstatSync(base).isSymbolicLink()) throw new OfficeError(`a pasta ${base} é um link simbólico: nada foi alterado`);
  for (const seg of rel.slice(0, -1).concat(rel.slice(-1))) {
    cur = path.join(cur, seg);
    let st;
    try { st = fs.lstatSync(cur); } catch { return; }
    if (st.isSymbolicLink()) throw new OfficeError(`caminho com link simbólico na pasta a atualizar: ${path.relative(base, cur)}`);
  }
}

/**
 * Atualiza um escritório pessoal já montado:
 * (a) traz para o manual daqui as lições novas escritas no manual de lá (origem marcada);
 * (b) regenera agentes, regras, ferramentas, docs e o manual;
 * (c) nunca grava, apaga ou altera office/businesses/* nem office/registry/businesses.json de lá, nem arquivos que
 *     não foram gerados pelo molde (ex.: products/ feitos lá);
 * (d) recusa pasta sem a marca do molde pessoal.
 * @returns {{ out, files, lessons, removed }}
 */
export function updateMolde({ source = rootDir(), target, rules, now = new Date() } = {}) {
  source = path.resolve(source);
  if (!target || target === true) throw new OfficeError('use: molde --pessoal --atualizar <pasta>');
  const abs = path.resolve(source, String(target));
  if (!fs.existsSync(abs) || !fs.statSync(abs).isDirectory()) throw new OfficeError(`pasta não encontrada: ${target}`);
  if (isInside(source, abs) || isInside(abs, source)) throw new OfficeError('a pasta a atualizar fica fora do escritório principal');
  const marker = readMarker(abs);
  if (!marker) throw new OfficeError(`a pasta ${target} não tem a marca do molde (${MARKER}): nada foi alterado`);
  if (marker.tipo !== 'pessoal') {
    throw new OfficeError(`a pasta ${target} não é um escritório pessoal (marca "${marker.tipo || 'puro'}"): nada foi alterado`);
  }
  const allRules = rules || loadRules(source);
  const r = rulesFor(allRules, true);
  const principal = mainBusiness(abs);
  assertNoSymlink(abs, path.join(abs, MANUAL));

  // (a) lições novas de lá voltam para cá antes de tudo: se o resto falhar, elas já estão salvas aqui
  const lessons = [];
  const held = [];
  const copyManual = path.join(abs, MANUAL);
  const hereManual = path.join(source, MANUAL);
  if (fs.existsSync(copyManual) && fs.existsSync(hereManual)) {
    const here = fs.readFileSync(hereManual, 'utf8');
    const generated = applySwaps(MANUAL, here, r.trocas, r.trocas.map(() => 0));
    const delivered = new Set(marker.manual_chaves || []); // o que o molde entregou lá (pode ter sido corrigido aqui depois)
    const candidates = newLessons(fs.readFileSync(copyManual, 'utf8'), here, generated).filter((b) => !delivered.has(keyHash(b.key)));
    // Lição com termo proibido ou com o nome/id do negócio de lá é dado daquele negócio: fica retida, não entra aqui.
    const guard = { ...r, proibidos: [...(r.proibidos || []), ...(principal ? [principal.id, principal.name] : [])].filter(Boolean) };
    for (const b of candidates) {
      const hits = findForbidden(Buffer.from(b.lines.join('\n')), guard);
      if (hits.length) held.push({ text: b.lines.join('\n'), terms: hits });
      else lessons.push(b);
    }
    if (lessons.length) {
      const label = `escritório ${principal ? principal.name : path.basename(abs)}, ${now.toISOString().slice(0, 10)}`;
      fs.writeFileSync(hereManual, mergeLessons(here, lessons, label));
    }
  }

  // (b) gera numa pasta temporária (com as mesmas conferências do molde) e copia por cima, fora dos dados de lá
  const stageRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'molde-atualizar-'));
  try {
    const stage = path.join(stageRoot, 'm');
    const g = generateMolde({ source, out: stage, rules: allRules, pessoal: true, principal });
    fs.writeFileSync(path.join(abs, MARKER), JSON.stringify({ ...marker, incompleto: true }, null, 2) + '\n');
    const fresh = g.list.filter((rel) => !isData(rel));
    for (const rel of fresh) {
      const to = path.join(abs, rel);
      if (!isInside(abs, to)) throw new OfficeError(`caminho fora da pasta: ${rel}`);
      assertNoSymlink(abs, to);
      fs.mkdirSync(path.dirname(to), { recursive: true });
      fs.copyFileSync(path.join(stage, rel), to);
    }
    const keep = new Set(fresh);
    const removed = (marker.lista || []).filter((rel) => !keep.has(rel) && !isData(rel) && !isOwn(rel) && rel !== MARKER);
    for (const rel of removed) {
      const p = path.join(abs, rel);
      if (isInside(abs, p)) { assertNoSymlink(abs, p); fs.rmSync(p, { force: true }); }
    }
    // (c) arquivos derivados dos dados refeitos com os dados de lá (as gavetas dele), nunca os daqui
    for (const args of r.regerar || []) runInMolde(abs, args);
    const hits = scanForbidden(abs, r, fresh.filter((rel) => fs.existsSync(path.join(abs, rel))));
    if (hits.length) {
      throw new OfficeError(`a atualização deixou termos proibidos:\n${hits.map((h) => `- ${h.file}: ${h.terms.join(', ')}`).join('\n')}`);
    }
    writeMarker(abs, { tipo: 'pessoal', list: g.list, pessoal: true, extra: { manual_chaves: g.manualKeys, atualizado_em: now.toISOString() } });
    return { out: abs, files: fresh.length, lessons, held, removed };
  } finally {
    fs.rmSync(stageRoot, { recursive: true, force: true });
  }
}

export function moldeCommand({ out, hash, pessoal, atualizar } = {}) {
  if (hash !== undefined) {
    if (hash === true || !String(hash).trim()) throw new OfficeError('use: molde --hash "<termo>"');
    return termHash(String(hash));
  }
  const isP = pessoal === true;
  if (pessoal !== undefined && !isP) throw new OfficeError('use: molde --pessoal (sem valor) [--out <pasta>] | molde --pessoal --atualizar <pasta>');
  if (atualizar !== undefined) {
    if (!isP) throw new OfficeError('a atualização é só do molde pessoal: molde --pessoal --atualizar <pasta>');
    const u = updateMolde({ target: atualizar });
    const show = (b) => `  - ${b.lines.join(' ').slice(0, 160)}`;
    let back = u.lessons.length
      ? `${u.lessons.length} lição(ões) nova(s) de lá entraram no ${MANUAL} daqui (origem marcada). ` +
        `Mostre ao fundador antes do commit:\n${u.lessons.map(show).join('\n')}`
      : 'nenhuma lição nova no manual de lá.';
    if (u.held.length) {
      back += `\n${u.held.length} lição(ões) RETIDA(S) por citar dados de um negócio (${[...new Set(u.held.flatMap((h) => h.terms))].join(', ')}); ` +
        'reescreva em termos gerais lá ou leve ao context.md do negócio:\n' + u.held.map((h) => `  - ${h.text.replace(/\n/g, ' ').slice(0, 160)}`).join('\n');
    }
    return `escritório pessoal atualizado em ${u.out} — ${u.files} arquivos regenerados, ${u.removed.length} antigos removidos, ` +
      `gavetas e registro de negócios de lá intactos.\n${back}`;
  }
  const r = generateMolde({ out: out === true ? undefined : out, pessoal: isP });
  const where = path.relative(rootDir(), r.out) || r.out;
  return `molde${isP ? ' pessoal' : ''} gerado em ${where.startsWith('..') ? r.out : where} — ${r.files} arquivos, ` +
    `${(r.bytes / 1e6).toFixed(1)} MB, ${r.swaps} trocas de texto, nenhuma menção proibida.\n` +
    'Próximo passo: abra a pasta e siga o README.md (primeiro projeto: npm run office -- negocio novo --id <id> --nome "<nome>" --by founder).';
}
