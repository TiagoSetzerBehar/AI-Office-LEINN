// Planta da sede completa (E4, tarefa ai-office/T-0029), gerada a partir dos dados do escritório.
// Entrada: buildOfficeData (registro + departamentos + salas + mesas), só leitura. Saída: JSON com o prédio,
// as zonas por departamento, cada sala (id da v3, retângulo, andar, nº de mesas), circulação, áreas comuns,
// apoio e zonas de expansão. Determinístico: mesma entrada, mesma planta (não grava data nem nada aleatório).
//
// Uso: npm run office -- office layout [--json] [--out <arquivo.json>] [--svg <arquivo.svg>]
//      (ou node src/tools/hq-layout.js com as mesmas opções). Saída só em office/views/ ou deliverables/.
//
// Coordenadas em metros, no MESMO referencial do trecho atual (office/views/build3d/build_phase1b.py):
// x para leste (direita), y para o norte (fundo do átrio, onde fica a Direção), z para cima.
// O coração (trecho atual) fica em x −14…14, y −12,5…10 e não é alterado: a sede cresce em volta dele.
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { buildOfficeData } from './office-view.js';
import { rootDir, isInside, OfficeError } from '../lib/paths.js';
import { renderPlanSVG } from './hq/plan-svg.js';

export const meta = {
  id: 'hq-layout',
  name: 'Planta da sede',
  summary: 'Gera a planta da sede completa a partir do registro: zonas por departamento, salas, circulação, áreas comuns e expansão.',
  usage: 'npm run office -- office layout [--json] [--out <arquivo.json>] [--svg <arquivo.svg>]',
  owner: 'director-automation',
  task: 'ai-office/T-0029',
};

/** Cores da v3 (office.template.html → DEP_COLOR / BOARD_COLOR). Departamento novo recebe uma cor da reserva. */
export const DEP_COLOR = { operations: '#45c4b0', automation: '#5d9bff', strategy: '#f0a35e', finance: '#7bcf7f', commercial: '#ff7f6e', marketing: '#f46fb0' };
export const SPARE_COLORS = ['#b48cff', '#5fd3d3', '#e0c35a', '#9fb4cc', '#d98bd0', '#8fd16a'];
export const BOARD_COLOR = '#f3b664';
export const COMMON_COLOR = '#c9b38c';

/** Parâmetros da planta (metros). Ficam no JSON de saída para a E5 reproduzir as mesmas medidas. */
export const P = Object.freeze({
  ring: 3.0,          // corredores em volta do coração (anel)
  alameda: 4.0,       // eixo principal leste-oeste, com as duas entradas
  street: 2.4,        // ruas internas (faixas dos departamentos, galeria sul, passagens nas pontas da ala)
  techCorridor: 3.0,  // corredor da ala de Tecnologia
  deptDepth: 8.0,     // fundo das salas dos departamentos das colunas
  techDepth: 8.5,     // fundo das salas da ala de Tecnologia
  midDepth: 9.0,      // fundo da fileira de áreas comuns (Criação | Reuniões | Projetos)
  northMin: 5.5,      // faixa mínima atrás do coração (apoio)
  supportMax: 6.0,    // fundo máximo do bloco de apoio atrás do coração
  dirW: 6.0,          // largura da sala do diretor
  minRoomW: 7.5,      // largura mínima de uma sala de equipe
  areaPerDesk: 8.0,   // m² por mesa dentro da sala (mesa, cadeira e circulação da sala)
  featureArea: 4.0,   // m² da identidade da sala (painel, quadro…) quando não há valor próprio
  zoneMinLen: 18.0,   // frente mínima da zona de um departamento (sala do diretor + equipe + reserva)
  reserveMin: 3.0,    // reserva mínima dentro da zona para a equipe crescer
  loungeMinW: 14.0,   // Café & Lounge
  stretchCap: 1.5,    // salas de Tecnologia podem ficar até 50% maiores que o mínimo, se sobrar largura
  minExpansion: 3.0,  // sobra menor que isto vira parte da sala vizinha (sem faixa de expansão estreita)
  heights: { atrium: 8.4, mezzanine: 4.2, roomClear: 3.65, wingSlab: 4.2, partitions: 3.0 },
});

/** Área extra por identidade (racks, mesa colaborativa, estantes…), em m². Chave = id curto da sala. */
export const FEATURE_AREA = { desenvolvimento: 8, 'ia-dados': 12, produto: 8, design: 8, docs: 8 };

/** O coração: o trecho atual, com as medidas de build_phase1b.py. Não é recalculado. */
export const CORE = Object.freeze({
  rect: { x0: -14, y0: -12.5, x1: 14, y1: 10 },
  slots: {
    // salas de vidro do térreo do trecho; capacidade = mesas que já existem nelas
    west: { rect: { x0: -13.6, y0: -6.0, x1: -5.3, y1: 1.6 }, capacity: 9, label_today: 'Automação & Tecnologia', built: '2 ilhas de 4 mesas + 1 mesa' },
    east: { rect: { x0: 7.1, y0: -5.1, x1: 13.6, y1: 2.4 }, capacity: 6, label_today: 'Dados & IA', built: 'ilha de 4 mesas + 2 mesas voltadas para o telão' },
  },
  direcao: { x0: -3.6, y0: 2.7, x1: 4.3, y1: 8.6 }, // volume de vidro no mezanino
});

/**
 * Proposta de reconciliação de nomes (para o fundador decidir): as duas salas de vidro do trecho viram salas
 * da ala de Tecnologia. A do leste mantém o nome "Dados & IA" que o fundador pediu.
 * Passe { anchors: {} } para a alternativa B (as 9 salas na ala; as salas do coração ficam livres).
 */
export const DEFAULT_ANCHORS = Object.freeze({ 'automation/desenvolvimento': 'west', 'automation/ia-dados': 'east' });

/** Áreas comuns: Café & Lounge na coluna leste (como na v3); as demais na fileira do meio, na ordem da v3. */
const COMMON_IN_COLUMN = new Set(['comum/lounge']);
const COMMON_ORDER = ['comum/criacao', 'comum/reunioes', 'comum/projetos'];

/** Identidade de cada sala (v3/v4, office.template.html → ROOM_STYLE e mobiliário). */
export const IDENTITY = {
  direcao: 'Mesa de reunião de nogueira (12 lugares), painel da missão, sofás, plantas',
  'automation/produto': 'Kanban na parede e mesa colaborativa',
  'automation/arquitetura': 'Diagrama de arquitetura e telas azuis',
  'automation/design': 'Monitores largos rosa e roxo, mesa de desenho e mural',
  'automation/desenvolvimento': '3 monitores com código, 2 racks de servidores, painel de pipeline',
  'automation/ia-dados': '4 racks de GPUs azul-roxo e tela de gráficos',
  'automation/revisao': 'Telas com diffs verde/vermelho e painel de PRs',
  'automation/qualidade': 'Painel de testes verdes',
  'automation/seguranca': 'Luz fria e monitor com escudo',
  'automation/docs': 'Estantes e poltrona de leitura',
  'operations/equipe': 'Quadro kanban na parede',
  'strategy/equipe': 'Parede com gráfico',
  'comum/reunioes': 'Mesa longa, 8 cadeiras e tela na parede',
  'comum/criacao': 'Quadro branco com post-its, mesa redonda e pufes',
  'comum/projetos': 'Painel com os projetos ativos reais (até 6)',
  'comum/lounge': 'Balcão de nogueira com máquina de café, banquetas, sofás e poltronas',
};
const DIRECTOR_IDENTITY = 'Piso de madeira, mesa de nogueira, painel ripado, tapete, 2 poltronas, estante, luminária';
const TEAM_IDENTITY = 'Mesas prontas e parede para o quadro do departamento';

// ---------------------------------------------------------------- geometria
const r2 = (v) => Math.round(v * 100) / 100;
const up = (v, step = 0.5) => Math.ceil(v / step - 1e-9) * step;
export function rect(x0, y0, x1, y1) {
  return { x0: r2(Math.min(x0, x1)), y0: r2(Math.min(y0, y1)), x1: r2(Math.max(x0, x1)), y1: r2(Math.max(y0, y1)) };
}
export const area = (r) => (r.x1 - r.x0) * (r.y1 - r.y0);
export function overlaps(a, b, eps = 1e-6) {
  return a.x0 < b.x1 - eps && b.x0 < a.x1 - eps && a.y0 < b.y1 - eps && b.y0 < a.y1 - eps;
}
export function contains(outer, inner, eps = 1e-6) {
  return inner.x0 >= outer.x0 - eps && inner.y0 >= outer.y0 - eps && inner.x1 <= outer.x1 + eps && inner.y1 <= outer.y1 + eps;
}
function polygonArea(pts) {
  let s = 0;
  for (let i = 0; i < pts.length; i++) {
    const [x0, y0] = pts[i];
    const [x1, y1] = pts[(i + 1) % pts.length];
    s += x0 * y1 - x1 * y0;
  }
  return Math.abs(s) / 2;
}
function arc(cx, cy, r, a0, a1, n) {
  const pts = [];
  for (let i = 0; i <= n; i++) {
    const a = a0 + ((a1 - a0) * i) / n;
    pts.push([r2(cx + r * Math.cos(a)), r2(cy + r * Math.sin(a))]);
  }
  return pts;
}

/** Laje do mezanino do trecho (mesma borda em U de build_phase1b.py → EDGE / SLAB_POLY). */
export function mezzaninePolygon() {
  const { x0, x1, y1 } = CORE.rect;
  const pi = Math.PI;
  return [
    [x0, -6.5],
    ...arc(-6.3, -5.0, 1.5, -pi / 2, 0, 6),
    ...arc(-2.8, 0.4, 2.0, pi, pi / 2, 6),
    ...arc(3.0, 3.6, 1.2, -pi / 2, 0, 4),
    [6.4, 3.6],
    [6.4, -4.0],
    ...arc(7.9, -4.0, 1.5, pi, 1.5 * pi, 6),
    [x1, -5.5],
    [x1, y1],
    [x0, y1],
  ];
}

/** Escada do trecho: chega ao mezanino em (5,55; 3,6), girada −25°, 22 degraus de 0,29 m, 1,9 m de largura. */
function stairPolygon() {
  const top = [5.55, 3.6];
  const ang = (-25 * Math.PI) / 180;
  const run = 21 * 0.29;
  const d = [Math.sin(ang), -Math.cos(ang)]; // do topo para a base
  const n = [-d[1], d[0]];
  const hw = 0.95;
  const bot = [top[0] + d[0] * run, top[1] + d[1] * run];
  return [
    [r2(top[0] + n[0] * hw), r2(top[1] + n[1] * hw)],
    [r2(top[0] - n[0] * hw), r2(top[1] - n[1] * hw)],
    [r2(bot[0] - n[0] * hw), r2(bot[1] - n[1] * hw)],
    [r2(bot[0] + n[0] * hw), r2(bot[1] + n[1] * hw)],
  ];
}

// ---------------------------------------------------------------- regras de tamanho
const shortId = (id) => id.split('/').pop();

/** Largura de uma sala para um dado fundo: mesas × m² por mesa + área da identidade, arredondada a 0,5 m. */
export function roomWidth(room, depth = P.deptDepth) {
  if (room.kind === 'director') return P.dirW;
  const extra = FEATURE_AREA[shortId(room.id)] ?? P.featureArea;
  return Math.max(P.minRoomW, up(((room.desks || 0) * P.areaPerDesk + extra) / depth));
}

function depColors(deps) {
  const out = {};
  let k = 0;
  for (const d of deps) out[d.id] = DEP_COLOR[d.id] || SPARE_COLORS[k++ % SPARE_COLORS.length];
  return out;
}

/** A ala principal vai para o departamento com mais mesas entre os que têm salas internas próprias (rooms[]). */
export function pickWing(deps, rooms) {
  let best = null;
  for (const d of deps) {
    const mine = rooms.filter((r) => r.department === d.id);
    const teams = mine.filter((r) => r.kind === 'team');
    const desks = mine.reduce((n, r) => n + (r.desks || 0), 0);
    const score = teams.length > 1 ? desks : -1;
    if (score >= 0 && (!best || score > best.score)) best = { id: d.id, score };
  }
  return best?.id ?? null;
}

/** Divide as salas da ala em 2 fileiras de largura parecida (ordem da v3: a sala do diretor no meio da 1ª). */
function splitRows(items, widthOf) {
  const total = items.reduce((s, it) => s + widthOf(it), 0);
  const row1 = [];
  let acc = 0;
  for (const it of items) {
    const w = widthOf(it);
    if (row1.length && acc + w > total / 2 + 1e-9) break;
    row1.push(it);
    acc += w;
  }
  return [row1, items.slice(row1.length)];
}

/**
 * Distribui as salas numa fileira [x0, x1]: as salas de equipe podem crescer até `stretchCap`; o que sobra nas pontas
 * vira expansão. Com `pivot`, essa sala fica centrada em x = 0 (a Sala do diretor no eixo do átrio, como na v3).
 */
function packRow(items, x0, x1, widthOf, pivot = null) {
  const need = items.map(widthOf);
  const avail = x1 - x0;
  const teamNeed = items.reduce((s, it, i) => s + (it.kind === 'team' ? need[i] : 0), 0);
  const sumNeed = need.reduce((a, b) => a + b, 0);
  const f = teamNeed > 0 ? Math.min(P.stretchCap, Math.max(1, 1 + (avail - sumNeed) / teamNeed)) : 1;
  const w = items.map((it, i) => r2(it.kind === 'team' ? need[i] * f : need[i]));
  const total = w.reduce((a, b) => a + b, 0);
  let start = x0 + (avail - total) / 2;
  const pi = pivot ? items.indexOf(pivot) : -1;
  if (pi >= 0) {
    const before = w.slice(0, pi).reduce((a, b) => a + b, 0);
    start = Math.min(Math.max(-w[pi] / 2 - before, x0), x1 - total);
  }
  start = r2(start);
  const cells = [];
  let x = start;
  items.forEach((it, i) => {
    cells.push({ item: it, x0: x, x1: r2(x + w[i]) });
    x = r2(x + w[i]);
  });
  // sobras estreitas viram parte da sala da ponta
  let left = r2(start - x0);
  let right = r2(x1 - x);
  if (cells.length && left > 0 && left < P.minExpansion) { cells[0].x0 = x0; left = 0; }
  if (cells.length && right > 0 && right < P.minExpansion) { cells[cells.length - 1].x1 = x1; right = 0; }
  return { cells, left: left > 0 ? [x0, r2(x0 + left)] : null, right: right > 0 ? [r2(x1 - right), x1] : null };
}

// ---------------------------------------------------------------- planta
/**
 * Monta a planta a partir do JSON de buildOfficeData. Função pura (não lê disco).
 * @param {object} data  saída de buildOfficeData
 * @param {{anchors?: Record<string,string>}} [opts]  salas do registro que ocupam as salas de vidro do coração
 */
export function computeLayout(data, { anchors = DEFAULT_ANCHORS } = {}) {
  const deps = data.departments;
  const rooms = data.rooms;
  const depById = new Map(deps.map((d) => [d.id, d]));
  const color = depColors(deps);
  const warnings = [];
  const out = { rooms: [], circulation: [], support: [], expansion: [], zones: [], entrances: [] };
  const C = CORE.rect;
  const colX = C.x1 + P.ring; // borda interna das colunas (17 m)

  const placeRoom = (room, r, extra = {}) => {
    const dep = room.department ? depById.get(room.department) : null;
    const w = r.x1 - r.x0;
    const d = r.y1 - r.y0;
    out.rooms.push({
      id: room.id,
      name: room.name,
      ...(extra.aka ? { aka: extra.aka } : {}),
      department: room.department,
      kind: room.kind,
      floor: extra.floor || 'terreo',
      zone: extra.zone ?? (room.department ? `dep:${room.department}` : 'comum'),
      in_core: !!extra.in_core,
      rect: rect(r.x0, r.y0, r.x1, r.y1),
      w: r2(w),
      d: r2(d),
      area: r2(w * d),
      desks: room.desks || 0,
      people: room.people?.length || 0,
      status: dep ? dep.status : 'active',
      light: dep && dep.status !== 'active' ? 'baixa' : 'normal',
      color: room.department ? color[room.department] : room.kind === 'board' ? BOARD_COLOR : COMMON_COLOR,
      identity: IDENTITY[room.id] || (room.kind === 'director' ? DIRECTOR_IDENTITY : room.kind === 'team' ? TEAM_IDENTITY : ''),
      ...(extra.core_slot ? { core_slot: extra.core_slot, label_today: extra.label_today } : {}),
    });
  };
  const addExpansion = (id, name, r, more = {}) => {
    const a = area(r);
    out.expansion.push({ id, name, rect: rect(r.x0, r.y0, r.x1, r.y1), area: r2(a), desks_capacity: Math.floor(a / P.areaPerDesk), inside: true, ...more });
  };

  // 1) coração: Direção no mezanino e as salas de vidro (âncoras)
  const anchored = new Map();
  for (const [rid, slot] of Object.entries(anchors || {})) {
    const room = rooms.find((r) => r.id === rid);
    const s = CORE.slots[slot];
    if (!room || !s || [...anchored.values()].includes(slot)) continue;
    if ((room.desks || 0) <= s.capacity) anchored.set(rid, slot);
    else warnings.push(`${room.name} precisa de ${room.desks} mesas e a sala do coração comporta ${s.capacity}: a sala vai para a ala e a sala do coração fica livre.`);
  }
  const usedSlots = new Set(anchored.values());
  const freeSlots = Object.entries(CORE.slots).filter(([k]) => !usedSlots.has(k)).map(([k, s]) => ({ slot: k, rect: s.rect, label_today: s.label_today, capacity: s.capacity }));

  for (const room of rooms.filter((r) => r.kind === 'board')) {
    placeRoom(room, CORE.direcao, { floor: 'mezanino', in_core: true, zone: 'direcao' });
  }
  for (const [rid, slot] of anchored) {
    const s = CORE.slots[slot];
    const room = rooms.find((r) => r.id === rid);
    placeRoom(room, s.rect, { in_core: true, core_slot: slot, label_today: s.label_today, aka: s.label_today !== room.name && slot === 'east' ? s.label_today : undefined });
  }

  // 2) ala principal (a de Tecnologia hoje): salas que não estão no coração, em 2 fileiras
  const wingId = pickWing(deps, rooms);
  const wingRooms = wingId ? rooms.filter((r) => r.department === wingId && !anchored.has(r.id)) : [];
  const wingDirector = wingRooms.find((r) => r.kind === 'director');
  const wingTeams = wingRooms.filter((r) => r.kind === 'team');
  const tw = (r) => roomWidth(r, P.techDepth);
  let [row1, row2] = splitRows(wingTeams, tw);
  if (wingDirector) {
    row1 = [...row1];
    row1.splice(Math.ceil(row1.length / 2), 0, wingDirector);
  }
  const rowNeed = (row) => row.reduce((s, r) => s + tw(r), 0);
  const wingHalf = Math.max(rowNeed(row1), rowNeed(row2)) / 2 + P.street;

  // 3) colunas de departamentos (oeste e leste da v3) e Café & Lounge
  const others = deps.filter((d) => d.id !== wingId);
  const half = Math.ceil(others.length / 2);
  const west = others.slice(0, half);
  const east = others.slice(half);
  const zoneSpec = (d) => {
    const mine = rooms.filter((r) => r.department === d.id);
    const items = [...mine.filter((r) => r.kind === 'director'), ...mine.filter((r) => r.kind === 'team')];
    const widths = items.map((r) => roomWidth(r, P.deptDepth));
    const len = widths.reduce((a, b) => a + b, 0);
    return { dep: d, items, widths, len: Math.max(P.zoneMinLen, len + P.reserveMin) };
  };
  const columnCommons = rooms.filter((r) => r.kind === 'common' && COMMON_IN_COLUMN.has(r.id));
  const commonSpec = (r) => ({ common: r, items: [r], widths: [P.loungeMinW], len: Math.max(P.zoneMinLen, P.loungeMinW) });
  const westBands = [...west].reverse().map(zoneSpec); // do sul (alameda) para o norte: a ordem da v3 lida de cima para baixo
  const eastBands = [...columnCommons.map(commonSpec), ...[...east].reverse().map(zoneSpec)];
  const colWidth = Math.max(P.zoneMinLen, ...westBands.map((b) => b.len), ...eastBands.map((b) => b.len));
  const X = r2(Math.max(colX + colWidth, wingHalf + 0.0, colX + P.zoneMinLen)); // meia largura do prédio
  const nBands = Math.max(westBands.length, eastBands.length, 1);
  const band = P.deptDepth + P.street;
  const colTop = C.y0 + nBands * band;
  const top = r2(Math.max(colTop, C.y1 + P.ring + P.northMin));

  for (const [side, sgn, bands] of [['oeste', -1, westBands], ['leste', 1, eastBands]]) {
    for (let k = 0; k < nBands; k++) {
      const y0 = C.y0 + k * band;
      const y1 = y0 + P.deptDepth;
      const spec = bands[k];
      const zr = rect(sgn * colX, y0, sgn * X, y1);
      out.circulation.push({ id: `rua-${side}-${k + 1}`, kind: 'rua', name: `Rua ${side} ${k + 1}`, width: P.street, rect: rect(sgn * colX, y1, sgn * X, y1 + P.street) });
      if (!spec) {
        addExpansion(`exp-coluna-${side}-${k + 1}`, 'Expansão: zona pronta para um novo departamento', zr, { for: 'departamento' });
        continue;
      }
      let cursor = colX;
      const ids = [];
      spec.items.forEach((room, i) => {
        const w = spec.widths[i];
        const rr = rect(sgn * cursor, y0, sgn * (cursor + w), y1);
        cursor += w;
        if (spec.common) {
          // área comum ocupa a faixa inteira
          placeRoom(room, rect(sgn * colX, y0, sgn * X, y1), { zone: 'comum' });
          cursor = X;
        } else placeRoom(room, rr);
        ids.push(room.id);
      });
      if (spec.common) continue;
      const d = spec.dep;
      let reserve = null;
      if (X - cursor > 0.01) {
        reserve = rect(sgn * cursor, y0, sgn * X, y1);
        addExpansion(`reserva-${d.id}`, `Reserva da zona ${d.name}: a equipe cresce aqui`, reserve, { for: d.id, kind: 'reserva' });
      }
      out.zones.push({
        id: `dep:${d.id}`,
        department: d.id,
        name: d.name,
        status: d.status,
        light: d.status === 'active' ? 'normal' : 'baixa',
        badge: d.status === 'active' ? null : 'em breve',
        color: color[d.id],
        placement: `coluna ${side}, faixa ${k + 1} (do sul para o norte)`,
        rect: zr,
        rooms: ids,
        reserve,
        sign: { x: r2(sgn * (colX + 1.6)), y: r2(y1 + P.street / 2), text: d.name, sub: d.status === 'active' ? `${data.stats?.agents_by_department?.[d.id] ?? 0} agente(s)` : 'Departamento planejado', badge: d.status === 'active' ? null : 'em breve' },
      });
    }
    if (top - colTop > 0.01) addExpansion(`exp-coluna-${side}-topo`, 'Expansão', rect(sgn * colX, colTop, sgn * X, top));
  }

  // 4) anel em volta do coração, alameda, apoio atrás do coração
  out.circulation.push(
    { id: 'anel-oeste', kind: 'eixo', name: 'Eixo oeste (anel do coração)', width: P.ring, rect: rect(-colX, C.y0, C.x0, top) },
    { id: 'anel-leste', kind: 'eixo', name: 'Eixo leste (anel do coração)', width: P.ring, rect: rect(C.x1, C.y0, colX, top) },
    { id: 'anel-norte', kind: 'corredor', name: 'Corredor norte (atrás da Direção)', width: P.ring, rect: rect(C.x0, C.y1, C.x1, C.y1 + P.ring) },
    { id: 'alameda', kind: 'alameda', name: 'Alameda (eixo principal, de entrada a entrada)', width: P.alameda, rect: rect(-X, C.y0 - P.alameda, X, C.y0) },
  );
  const nb0 = C.y1 + P.ring;
  const sup1 = r2(Math.min(top, nb0 + P.supportMax));
  out.support.push({ id: 'apoio-norte', name: 'Apoio: sanitários, copa e sala técnica', rect: rect(C.x0, nb0, C.x1, sup1) });
  if (top - sup1 > 0.5) addExpansion('exp-norte-centro', 'Expansão: futuras áreas comuns', rect(C.x0, sup1, C.x1, top));
  const aly = C.y0 - P.alameda;
  out.entrances.push(
    { id: 'entrada-oeste', name: 'Entrada oeste', x: -X, y: r2(aly + P.alameda / 2) },
    { id: 'entrada-leste', name: 'Entrada principal (leste) e recepção', x: X, y: r2(aly + P.alameda / 2) },
  );

  // 5) fileira do meio: Criação | Reuniões | Projetos (v3), apoio e recepção nas pontas
  const my0 = aly - P.midDepth;
  const mids = rooms.filter((r) => r.kind === 'common' && !COMMON_IN_COLUMN.has(r.id));
  mids.sort((a, b) => {
    const ia = COMMON_ORDER.indexOf(a.id), ib = COMMON_ORDER.indexOf(b.id);
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
  });
  if (mids.length) {
    const w = (C.x1 - C.x0) / mids.length;
    mids.forEach((room, i) => placeRoom(room, rect(C.x0 + i * w, my0, C.x0 + (i + 1) * w, aly), { zone: 'comum' }));
  } else addExpansion('exp-meio', 'Expansão: áreas comuns', rect(C.x0, my0, C.x1, aly));
  out.circulation.push(
    { id: 'eixo-sul-oeste', kind: 'eixo', name: 'Passagem oeste para a Tecnologia', width: P.ring, rect: rect(-colX, my0, C.x0, aly) },
    { id: 'eixo-sul-leste', kind: 'eixo', name: 'Passagem leste para a Tecnologia', width: P.ring, rect: rect(C.x1, my0, colX, aly) },
  );
  out.support.push(
    { id: 'apoio-sul', name: 'Apoio: sanitários e copa', rect: rect(-X, my0, -colX, aly) },
    { id: 'recepcao', name: 'Recepção e espera (junto à entrada principal)', rect: rect(colX, my0, X, aly) },
  );

  // 6) ala principal: corredor, 2 fileiras, galeria sul e passagens nas pontas
  const cy1 = my0;
  const cy0 = cy1 - P.techCorridor;
  const r1y0 = cy0 - P.techDepth;
  const r2y0 = r1y0 - P.techDepth;
  const gy0 = r2y0 - P.street;
  const wx0 = -X + P.street;
  const wx1 = X - P.street;
  out.circulation.push(
    { id: 'corredor-tecnologia', kind: 'corredor', name: 'Corredor da Tecnologia', width: P.techCorridor, rect: rect(-X, cy0, X, cy1) },
    { id: 'galeria-sul', kind: 'rua', name: 'Galeria sul', width: P.street, rect: rect(-X, gy0, X, r2y0) },
    { id: 'passagem-oeste', kind: 'rua', name: 'Passagem da ponta oeste', width: P.street, rect: rect(-X, r2y0, wx0, cy0) },
    { id: 'passagem-leste', kind: 'rua', name: 'Passagem da ponta leste', width: P.street, rect: rect(wx1, r2y0, X, cy0) },
  );
  if (wingId) {
    const wd = depById.get(wingId);
    const ids = [];
    for (const [row, ry0, ry1, pivot, tag] of [[row1, r1y0, cy0, wingDirector, '1'], [row2, r2y0, r1y0, null, '2']]) {
      const packed = packRow(row, wx0, wx1, tw, pivot);
      for (const c of packed.cells) {
        placeRoom(c.item, rect(c.x0, ry0, c.x1, ry1));
        ids.push(c.item.id);
      }
      if (!row.length) addExpansion(`exp-ala-${tag}`, `Expansão da ${wd.name}`, rect(wx0, ry0, wx1, ry1), { for: wingId });
      if (packed.left) addExpansion(`exp-ala-${tag}-oeste`, `Expansão da ${wd.name}: novas salas`, rect(packed.left[0], ry0, packed.left[1], ry1), { for: wingId });
      if (packed.right) addExpansion(`exp-ala-${tag}-leste`, `Expansão da ${wd.name}: novas salas`, rect(packed.right[0], ry0, packed.right[1], ry1), { for: wingId });
    }
    out.zones.push({
      id: `dep:${wingId}`,
      department: wingId,
      name: wd.name,
      status: wd.status,
      light: wd.status === 'active' ? 'normal' : 'baixa',
      badge: wd.status === 'active' ? null : 'em breve',
      color: color[wingId],
      placement: 'ala sul (a maior), com salas também no coração',
      rect: rect(wx0, r2y0, wx1, cy0),
      rooms: ids,
      core_rooms: [...anchored.keys()],
      reserve: null,
      sign: { x: 0, y: r2((cy0 + cy1) / 2), text: wd.name, sub: `${data.stats?.agents_by_department?.[wingId] ?? 0} agentes`, hero: true, badge: null },
    });
  } else addExpansion('exp-ala', 'Expansão: ala sul', rect(wx0, r2y0, wx1, cy0));

  // 7) prédio, coração, mezanino, totem, terreno de expansão
  const building = rect(-X, gy0, X, top);
  const mezz = mezzaninePolygon();
  const groundArea = area(building);
  const mezzArea = polygonArea(mezz);
  out.expansion.push({
    id: 'terreno-norte',
    name: 'Terreno de expansão: o prédio cresce para o norte, uma faixa por departamento novo',
    rect: rect(-X, top, X, top + band),
    area: r2(2 * X * band),
    desks_capacity: Math.floor((2 * (X - colX) * P.deptDepth) / P.areaPerDesk),
    inside: false,
  });

  const totem = {
    x: 2.1,
    y: -8.4,
    entries: [
      { label: 'Direção', target: 'direcao' },
      ...deps.map((d) => ({ label: d.name, target: `dep:${d.id}`, badge: d.status === 'active' ? null : 'em breve' })),
      { label: 'Áreas comuns', target: 'comum' },
      { label: 'Pessoas e salas', target: 'diretorio' },
    ],
  };

  const core = {
    rect: rect(C.x0, C.y0, C.x1, C.y1),
    name: 'Coração (trecho atual, preservado)',
    heights: { atrium: P.heights.atrium, mezzanine: P.heights.mezzanine },
    mezzanine: { z: P.heights.mezzanine, polygon: mezz, area: r2(mezzArea) },
    features: [
      { id: 'atrio', name: 'Átrio (pé-direito duplo de 8,4 m)', kind: 'atrium' },
      { id: 'canteiro', name: 'Canteiro com a árvore', kind: 'tree', x: -0.4, y: -1.5, r: 2.0 },
      { id: 'logo', name: 'Logo "AI Office" (visto de cima)', kind: 'logo', x: -0.4, y: -1.5 },
      { id: 'escada', name: 'Escada para o mezanino', kind: 'stair', polygon: stairPolygon() },
      { id: 'lounge-atrio', name: 'Lounge do átrio (sofás, mesas de centro, poltronas)', kind: 'lounge', rect: rect(-5.4, -8.0, -0.4, -4.4) },
      { id: 'totem', name: 'Totem de sinalização', kind: 'totem', x: totem.x, y: totem.y },
      { id: 'bancada', name: 'Bancada coletiva sob o mezanino', kind: 'bench', x: -2.4, y: 7.0 },
      { id: 'estar-mezanino', name: 'Estar do mezanino (sofá, poltronas)', kind: 'lounge', floor: 'mezanino', x: -9.0, y: -2.8 },
    ],
    rooms: [...anchored.keys(), ...rooms.filter((r) => r.kind === 'board').map((r) => r.id)],
    free_rooms: freeSlots,
  };

  const depOrder = new Map(deps.map((d, i) => [d.id, i]));
  out.zones.sort((a, b) => depOrder.get(a.department) - depOrder.get(b.department));
  const deskTotal = out.rooms.reduce((n, r) => n + r.desks, 0);
  const capacity = out.expansion.filter((e) => e.inside).reduce((n, e) => n + e.desks_capacity, 0);
  return {
    version: 1,
    units: 'm',
    axes: 'x = leste, y = norte (fundo, lado da Direção), z = altura; mesmo referencial do trecho (build_phase1b.py)',
    source: {
      departments: deps.length,
      rooms: rooms.length,
      desks: data.stats?.desks ?? deskTotal,
      people: data.stats?.people ?? null,
      agents: data.stats?.agents ?? null,
    },
    params: P,
    building: {
      rect: building,
      width: r2(building.x1 - building.x0),
      depth: r2(building.y1 - building.y0),
      floors: [
        { id: 'terreo', name: 'Térreo', z: 0, clear_height: P.heights.roomClear, note: 'alas com laje a 4,2 m; salas com pé-direito livre de 3,65 m (como as do trecho)' },
        { id: 'mezanino', name: 'Mezanino (só no coração)', z: P.heights.mezzanine, note: 'Direção e estar; átrio com pé-direito duplo de 8,4 m' },
      ],
      area_ground: r2(groundArea),
      area_mezzanine: r2(mezzArea),
      area_total: r2(groundArea + mezzArea),
      corridors: { principal: P.alameda, anel: P.ring, tecnologia: P.techCorridor, ruas: P.street },
      desks_now: deskTotal,
      desks_room_to_grow: capacity,
    },
    core,
    zones: out.zones,
    rooms: out.rooms,
    circulation: out.circulation,
    support: out.support,
    expansion: out.expansion,
    entrances: out.entrances,
    totem,
    warnings,
  };
}

/** Confere a planta contra os dados: todas as salas uma vez, mesas iguais, nada sobreposto, tudo dentro do prédio. */
export function checkLayout(layout, data) {
  const errors = [];
  const ids = layout.rooms.map((r) => r.id);
  for (const r of data.rooms) {
    const n = ids.filter((id) => id === r.id).length;
    if (n !== 1) errors.push(`sala ${r.id} aparece ${n} vez(es) na planta`);
  }
  for (const id of ids) if (!data.rooms.some((r) => r.id === id)) errors.push(`sala ${id} não existe nos dados`);
  const desks = layout.rooms.reduce((n, r) => n + r.desks, 0);
  const want = data.rooms.reduce((n, r) => n + (r.desks || 0), 0);
  if (desks !== want) errors.push(`mesas: planta ${desks}, dados ${want}`);
  for (const d of data.departments) {
    const z = layout.zones.find((zz) => zz.department === d.id);
    if (!z) errors.push(`departamento ${d.id} sem zona`);
    else if (!z.sign) errors.push(`zona ${d.id} sem placa`);
  }
  const B = layout.building.rect;
  const ground = [
    { id: 'coração', rect: layout.core.rect },
    ...layout.rooms.filter((r) => !r.in_core).map((r) => ({ id: r.id, rect: r.rect })),
    ...layout.circulation.map((c) => ({ id: c.id, rect: c.rect })),
    ...layout.support.map((s) => ({ id: s.id, rect: s.rect })),
    ...layout.expansion.filter((e) => e.inside).map((e) => ({ id: e.id, rect: e.rect })),
  ];
  for (const g of ground) if (!contains(B, g.rect)) errors.push(`${g.id} sai do prédio`);
  for (let i = 0; i < ground.length; i++) {
    for (let j = i + 1; j < ground.length; j++) {
      if (overlaps(ground[i].rect, ground[j].rect)) errors.push(`${ground[i].id} sobrepõe ${ground[j].id}`);
    }
  }
  for (const r of layout.rooms.filter((rr) => rr.in_core)) {
    if (!contains(layout.core.rect, r.rect)) errors.push(`${r.id} deveria estar dentro do coração`);
  }
  // cobertura: a soma das áreas do térreo fecha com a área do prédio (sem buracos)
  const sum = ground.reduce((s, g) => s + area(g.rect), 0);
  if (Math.abs(sum - area(B)) > 0.5) errors.push(`áreas do térreo somam ${r2(sum)} m², prédio tem ${r2(area(B))} m²`);
  return { ok: errors.length === 0, errors };
}

/** Resumo em texto para o terminal. */
export function layoutSummary(layout) {
  const b = layout.building;
  const lines = [
    `Sede: ${b.width} m × ${b.depth} m · térreo ${Math.round(b.area_ground)} m² + mezanino ${Math.round(b.area_mezzanine)} m² = ${Math.round(b.area_total)} m²`,
    `Salas: ${layout.rooms.length} · mesas hoje: ${b.desks_now} · cabem mais ~${b.desks_room_to_grow} mesas nas áreas de expansão internas`,
    'Zonas:',
    ...layout.zones.map((z) => `  - ${z.name}${z.badge ? ` (${z.badge})` : ''}: ${z.rooms.length + (z.core_rooms?.length || 0)} sala(s) · ${z.placement}`),
    `Áreas comuns: ${layout.rooms.filter((r) => r.kind === 'common').map((r) => r.name).join(', ')}`,
    `Expansão: ${layout.expansion.length} área(s) marcadas`,
  ];
  for (const w of layout.warnings) lines.push(`Aviso: ${w}`);
  return lines.join('\n');
}

/** Pastas onde a planta pode ser gravada (relativas à raiz): as vistas e as entregas de cada negócio.
 *  Nunca o registro, as tarefas, o .git nem qualquer outra pasta (essas só a CLI/biblioteca escrevem). */
export const OUT_DIRS = ['office/views', 'office/businesses/*/deliverables'];
const FORBIDDEN = /(^|[\\/])(registry|tasks|\.git)([\\/]|$)/;

/** Caminho real da pasta pai mais próxima que existe (resolve symlinks; o resto do caminho é anexado). */
function realParent(abs) {
  let dir = path.dirname(abs);
  const rest = [path.basename(abs)];
  while (!fs.existsSync(dir)) {
    rest.unshift(path.basename(dir));
    const up = path.dirname(dir);
    if (up === dir) break;
    dir = up;
  }
  return path.join(fs.realpathSync(dir), ...rest);
}

/** Valida um caminho de saída sem gravar nada. Devolve o caminho absoluto (real). `flag` entra na mensagem. */
export function safeOut(file, ext, flag = '--out') {
  if (!file || file === true) throw new OfficeError(`faltando valor para ${flag}`);
  const root = fs.realpathSync(rootDir());
  const abs = realParent(path.resolve(rootDir(), file));
  if (!isInside(root, abs)) throw new OfficeError(`${flag} precisa ficar dentro do repositório: ${file}`);
  if (path.extname(abs) !== ext) throw new OfficeError(`${flag}: o arquivo precisa terminar em ${ext}: ${file}`);
  const rel = path.relative(root, abs).split(path.sep).join('/');
  const okDir = rel.startsWith('office/views/') || /^office\/businesses\/[a-z0-9][a-z0-9-]*\/deliverables\//.test(rel);
  if (!okDir || FORBIDDEN.test(rel)) {
    throw new OfficeError(`${flag} só pode gravar em office/views/ ou office/businesses/<negócio>/deliverables/: ${file}`);
  }
  return abs;
}

/**
 * A ferramenta inteira (síncrona, usada pela CLI `office layout` e pela entrada própria).
 * Valida os DOIS caminhos antes de gravar qualquer coisa. Devolve o texto a imprimir.
 */
export function layoutCommand({ json = false, out = null, svg = null } = {}) {
  const outAbs = out ? safeOut(out, '.json', '--out') : null;
  const svgAbs = svg ? safeOut(svg, '.svg', '--svg') : null;
  const data = buildOfficeData();
  const layout = computeLayout(data);
  const check = checkLayout(layout, data);
  if (!check.ok) throw new OfficeError(`planta inconsistente:\n- ${check.errors.join('\n- ')}`);
  const text = `${JSON.stringify(layout, null, 1)}\n`;
  const msgs = [];
  for (const [abs, content, file, what] of [[outAbs, text, out, 'planta'], [svgAbs, svgAbs ? renderPlanSVG(layout) : '', svg, 'desenho']]) {
    if (!abs) continue;
    fs.mkdirSync(path.dirname(abs), { recursive: true });
    const part = `${abs}.part`;
    fs.rmSync(part, { force: true });                       // um .part antigo (ou link) nunca é seguido
    fs.writeFileSync(part, content, { flag: 'wx' });
    fs.renameSync(part, abs);
    msgs.push(`${what} gravad${what === 'planta' ? 'a' : 'o'} em ${file}`);
  }
  if (json) return text.trimEnd();
  return [layoutSummary(layout), ...msgs].join('\n');
}

/** Entrada própria: node src/tools/hq-layout.js [--json] [--out <arquivo.json>] [--svg <arquivo.svg>]. */
export async function main(argv = process.argv.slice(2)) {
  const val = (f) => {
    const i = argv.indexOf(f);
    if (i < 0) return null;
    const v = argv[i + 1];
    if (!v || v.startsWith('--')) throw new OfficeError(`faltando valor para ${f}`);
    return v;
  };
  return layoutCommand({ json: argv.includes('--json'), out: val('--out'), svg: val('--svg') });
}

const isMain = process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href;
if (isMain) {
  main().then(
    (text) => console.log(text),
    (err) => {
      console.error(`erro: ${err.message}`);
      process.exitCode = 1;
    },
  );
}
