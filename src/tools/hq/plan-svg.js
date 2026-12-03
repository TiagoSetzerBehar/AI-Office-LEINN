// Desenho da planta da sede (SVG) a partir do JSON de src/tools/hq-layout.js. Auxiliar (não é ferramenta própria), sem dependências.
// Planta baixa clara (legível impressa ou na tela), colorida por departamento com as cores da v3.

const esc = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const f1 = (v) => Math.round(v * 10) / 10;
const fmt = (n) => Math.round(n).toLocaleString('pt-BR');

/** Quebra um texto em linhas que cabem em `maxPx` (largura média de caractere ≈ 0,56 × fonte). */
function wrap(text, maxPx, size) {
  const max = Math.max(4, Math.floor(maxPx / (size * 0.56)));
  const words = String(text).split(/\s+/);
  const lines = [];
  let cur = '';
  for (const w of words) {
    const next = cur ? `${cur} ${w}` : w;
    if (next.length > max && cur) {
      lines.push(cur);
      cur = w;
    } else cur = next;
  }
  if (cur) lines.push(cur);
  return lines;
}

function hexA(hex, a) {
  const h = hex.replace('#', '');
  const n = parseInt(h, 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
}

/**
 * @param {object} L  saída de computeLayout
 * @param {{scale?: number}} [opts]
 */
export function renderPlanSVG(L, { scale = 15 } = {}) {
  const s = scale;
  const B = L.building.rect;
  const terr = L.expansion.find((e) => !e.inside);
  const yTop = Math.max(B.y1, terr ? terr.rect.y1 : B.y1);
  const ml = 70;
  const mt = 96;
  const planW = (B.x1 - B.x0) * s;
  const planH = (yTop - B.y0) * s;
  const legendW = 470;
  const W = Math.round(ml + planW + 40 + legendW + 30);
  const H = Math.round(mt + planH + 70);
  const X = (x) => f1(ml + (x - B.x0) * s);
  const Y = (y) => f1(mt + (yTop - y) * s);
  const R = (r) => ({ x: X(r.x0), y: Y(r.y1), w: f1((r.x1 - r.x0) * s), h: f1((r.y1 - r.y0) * s) });
  const out = [];
  const text = (x, y, str, { size = 12, weight = 400, fill = '#22262e', anchor = 'middle', italic = false } = {}) =>
    `<text x="${f1(x)}" y="${f1(y)}" font-size="${size}" font-weight="${weight}" fill="${fill}" text-anchor="${anchor}"${italic ? ' font-style="italic"' : ''}>${esc(str)}</text>`;
  const block = (cx, cy, lines, size, opts = {}) => {
    const lh = size * 1.18;
    const y0 = cy - ((lines.length - 1) * lh) / 2 + size * 0.35;
    return lines.map((ln, i) => text(cx, y0 + i * lh, ln.str ?? ln, { size: ln.size ?? size, weight: ln.weight ?? opts.weight ?? 400, fill: ln.fill ?? opts.fill, italic: ln.italic })).join('');
  };

  out.push(`<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" font-family="Inter, 'Segoe UI', 'Helvetica Neue', Arial, sans-serif">`);
  out.push(`<defs>
<pattern id="hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="8" stroke="#9aa3ad" stroke-width="1.2"/></pattern>
<pattern id="hatchLight" width="10" height="10" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="10" stroke="#c4c9cf" stroke-width="1"/></pattern>
<pattern id="mezz" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)"><line x1="0" y1="0" x2="0" y2="6" stroke="#d8b26a" stroke-width="0.8"/></pattern>
<pattern id="soon" width="9" height="9" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="9" stroke="rgba(255,255,255,0.75)" stroke-width="2.2"/></pattern>
</defs>`);
  out.push(`<rect width="${W}" height="${H}" fill="#f5f2ec"/>`);

  // título
  out.push(text(ml, 40, 'AI Office — planta da sede completa (proposta E4)', { size: 26, weight: 700, anchor: 'start' }));
  out.push(text(ml, 66, `Térreo + mezanino do coração · ${f1(L.building.width)} m × ${f1(L.building.depth)} m · ${fmt(L.building.area_total)} m² · gerada a partir do registro (${L.source.departments} departamentos, ${L.source.rooms} salas, ${L.source.desks} mesas)`, { size: 14, fill: '#4a505a', anchor: 'start' }));

  // terreno de expansão (fora do prédio)
  if (terr) {
    const r = R(terr.rect);
    out.push(`<rect x="${r.x}" y="${r.y}" width="${r.w}" height="${r.h}" fill="url(#hatchLight)" stroke="#8d96a0" stroke-width="1.5" stroke-dasharray="8 6"/>`);
    out.push(block(r.x + r.w / 2, r.y + r.h / 2, [{ str: 'TERRENO DE EXPANSÃO (fora do prédio)', weight: 700 }, 'o prédio cresce para o norte: uma faixa nova por departamento novo'], 13, { fill: '#59616b' }));
  }

  // prédio
  const br = R(B);
  out.push(`<rect x="${br.x}" y="${br.y}" width="${br.w}" height="${br.h}" fill="#ffffff" stroke="#1d2129" stroke-width="4"/>`);

  // circulação
  for (const c of L.circulation) {
    const r = R(c.rect);
    out.push(`<rect x="${r.x}" y="${r.y}" width="${r.w}" height="${r.h}" fill="${c.kind === 'alameda' ? '#e6dccb' : c.kind === 'eixo' ? '#ece4d6' : '#f0ebe2'}"/>`);
  }
  for (const c of L.circulation) {
    const r = R(c.rect);
    const label = c.kind === 'alameda' ? `ALAMEDA · eixo principal · ${c.width} m` : c.id === 'corredor-tecnologia' ? `Corredor da Tecnologia · ${c.width} m` : c.id === 'galeria-sul' ? `Galeria sul · ${c.width} m` : c.id === 'anel-norte' ? `Corredor norte · ${c.width} m` : null;
    if (label && r.w > r.h) {
      const cx = c.id === 'corredor-tecnologia' ? X(-24) : r.x + r.w / 2;
      out.push(text(cx, r.y + r.h / 2 + 4, label, { size: c.kind === 'alameda' ? 12 : 10.5, weight: c.kind === 'alameda' ? 700 : 500, fill: '#7a6a4f' }));
    }
    if (c.kind === 'eixo' && r.h > r.w && c.id.startsWith('anel')) {
      const cx = r.x + r.w / 2;
      const cy = Y(-1.5);
      out.push(`<text x="${f1(cx)}" y="${f1(cy)}" font-size="10.5" font-weight="600" fill="#7a6a4f" text-anchor="middle" transform="rotate(-90 ${f1(cx)} ${f1(cy)})">EIXO · ${c.width} m</text>`);
    }
  }

  // apoio
  for (const sp of L.support) {
    const r = R(sp.rect);
    out.push(`<rect x="${r.x}" y="${r.y}" width="${r.w}" height="${r.h}" fill="#e3e5e8" stroke="#a9b0b8" stroke-width="1"/>`);
    out.push(block(r.x + r.w / 2, r.y + r.h / 2, wrap(sp.name, r.w - 12, 11), 11, { fill: '#555c66' }));
  }

  // expansão interna
  for (const e of L.expansion.filter((ee) => ee.inside)) {
    const r = R(e.rect);
    const dep = e.for && L.zones.find((z) => z.department === e.for);
    out.push(`<rect x="${r.x}" y="${r.y}" width="${r.w}" height="${r.h}" fill="url(#hatch)" opacity="0.55"/>`);
    out.push(`<rect x="${r.x}" y="${r.y}" width="${r.w}" height="${r.h}" fill="none" stroke="${dep ? dep.color : '#7d8590'}" stroke-width="1.5" stroke-dasharray="6 4"/>`);
    const title = e.kind === 'reserva' ? 'Reserva' : 'Expansão';
    const lines = r.w > 70 ? [{ str: title, weight: 700 }, `~${e.desks_capacity} mesas`] : [{ str: title, weight: 700 }];
    if (r.w > 40) out.push(`<rect x="${f1(r.x + r.w / 2 - Math.min(r.w - 6, 64) / 2)}" y="${f1(r.y + r.h / 2 - 17)}" width="${f1(Math.min(r.w - 6, 64))}" height="34" rx="4" fill="rgba(255,255,255,0.85)"/>`);
    out.push(block(r.x + r.w / 2, r.y + r.h / 2, lines, 10.5, { fill: '#4b525c' }));
  }

  // salas (térreo, fora do coração)
  const roomLabel = (rm, r, inCore = false) => {
    const fs = r.w < 100 ? 10.5 : 12;
    const name = rm.kind === 'director' ? 'Sala do diretor' : rm.name;
    const lines = wrap(name, r.w - 10, fs).map((t) => ({ str: t, weight: 700, size: fs }));
    const sub = rm.aka ? `nome no trecho: "${rm.aka}"` : inCore && rm.label_today ? `hoje: "${rm.label_today}"` : null;
    if (sub) for (const t of wrap(sub, r.w - 8, 9.5)) lines.push({ str: t, size: 9.5, italic: true, fill: '#3a3f48' });
    if (rm.kind === 'team' || rm.kind === 'director') lines.push({ str: `${rm.desks} ${rm.desks === 1 ? 'mesa' : 'mesas'} · ${rm.people} ${rm.people === 1 ? 'pessoa' : 'pessoas'}`, size: fs - 1, fill: '#3a3f48' });
    if (rm.status !== 'active') lines.push({ str: 'em breve', size: 9.5, weight: 700, fill: '#6b5a2e' });
    if (rm.kind === 'team' && !inCore && rm.status === 'active' && rm.identity && r.w >= 130) for (const t of wrap(rm.identity, r.w - 14, 9.5)) lines.push({ str: t, size: 9.5, fill: '#3f5f95' });
    if (rm.kind === 'common' && rm.identity) for (const t of wrap(rm.identity, r.w - 14, 9.5)) lines.push({ str: t, size: 9.5, fill: '#5a616b' });
    return block(r.x + r.w / 2, r.y + r.h / 2, lines, fs);
  };
  for (const rm of L.rooms.filter((x) => !x.in_core)) {
    const r = R(rm.rect);
    const planned = rm.status !== 'active';
    out.push(`<rect x="${r.x}" y="${r.y}" width="${r.w}" height="${r.h}" fill="${hexA(rm.color, planned ? 0.16 : 0.32)}" stroke="${rm.color}" stroke-width="2.2"/>`);
    if (planned) out.push(`<rect x="${r.x}" y="${r.y}" width="${r.w}" height="${r.h}" fill="url(#soon)"/>`);
    out.push(roomLabel(rm, r));
  }

  // coração
  const C = L.core;
  const cr = R(C.rect);
  out.push(`<rect x="${cr.x}" y="${cr.y}" width="${cr.w}" height="${cr.h}" fill="#fff8ea"/>`);
  const poly = (pts) => pts.map(([x, y]) => `${X(x)},${Y(y)}`).join(' ');
  out.push(`<polygon points="${poly(C.mezzanine.polygon)}" fill="url(#mezz)" stroke="#c99a45" stroke-width="1.2" stroke-dasharray="5 3"/>`);
  for (const rm of L.rooms.filter((x) => x.in_core && x.floor === 'terreo')) {
    const r = R(rm.rect);
    out.push(`<rect x="${r.x}" y="${r.y}" width="${r.w}" height="${r.h}" rx="12" fill="${hexA(rm.color, 0.38)}" stroke="${rm.color}" stroke-width="2.4"/>`);
    out.push(roomLabel(rm, r, true));
  }
  for (const fz of C.free_rooms || []) {
    const r = R(fz.rect);
    out.push(`<rect x="${r.x}" y="${r.y}" width="${r.w}" height="${r.h}" rx="12" fill="#f1efe9" stroke="#9aa3ad" stroke-width="2" stroke-dasharray="6 4"/>`);
    out.push(block(r.x + r.w / 2, r.y + r.h / 2, [{ str: 'Sala livre do coração', weight: 700 }, `(hoje: "${fz.label_today}")`], 10.5));
  }
  for (const ft of C.features) {
    if (ft.kind === 'tree') {
      out.push(`<circle cx="${X(ft.x)}" cy="${Y(ft.y)}" r="${f1(ft.r * s)}" fill="#7fb07a" stroke="#4d7a49" stroke-width="2"/>`);
      out.push(`<circle cx="${X(ft.x)}" cy="${Y(ft.y)}" r="${f1(ft.r * s * 0.55)}" fill="#5e9659"/>`);
    } else if (ft.kind === 'stair') {
      out.push(`<polygon points="${poly(ft.polygon)}" fill="#d7c0a0" stroke="#6b5435" stroke-width="1.5"/>`);
      const [a, b, c, d] = ft.polygon;
      for (let i = 1; i < 21; i++) {
        const t = i / 21;
        const p = [a[0] + (d[0] - a[0]) * t, a[1] + (d[1] - a[1]) * t];
        const q = [b[0] + (c[0] - b[0]) * t, b[1] + (c[1] - b[1]) * t];
        out.push(`<line x1="${X(p[0])}" y1="${Y(p[1])}" x2="${X(q[0])}" y2="${Y(q[1])}" stroke="#8a6d45" stroke-width="0.7"/>`);
      }
    } else if (ft.kind === 'lounge' && ft.rect) {
      const r = R(ft.rect);
      out.push(`<rect x="${r.x}" y="${r.y}" width="${r.w}" height="${r.h}" rx="6" fill="#efe3cf" stroke="#b79868" stroke-width="1.2"/>`);
      out.push(block(r.x + r.w / 2, r.y + r.h / 2, ['Lounge', 'do átrio'], 10, { fill: '#6b5435' }));
    } else if (ft.kind === 'totem') {
      out.push(`<rect x="${f1(X(ft.x) - 9)}" y="${f1(Y(ft.y) - 4)}" width="18" height="8" fill="#2c3038"/>`);
      out.push(text(X(ft.x) + 13, Y(ft.y) + 4, 'Totem', { size: 10, weight: 600, anchor: 'start', fill: '#2c3038' }));
    }
  }
  const dir = L.rooms.find((x) => x.kind === 'board');
  if (dir) {
    const r = R(dir.rect);
    out.push(`<rect x="${r.x}" y="${r.y}" width="${r.w}" height="${r.h}" rx="10" fill="${hexA(dir.color, 0.6)}" stroke="#b07a1e" stroke-width="2.4"/>`);
    out.push(block(r.x + r.w / 2, r.y + r.h / 2, [{ str: 'DIREÇÃO', weight: 800, size: 13 }, { str: 'mezanino +4,2 m', size: 10 }, { str: `fundador + CoS · ${dir.people} pessoas`, size: 10 }], 12));
  }
  out.push(text(X(-0.4), Y(-1.5) + 4, 'Átrio', { size: 11, weight: 700, fill: '#ffffff' }));
  out.push(text(X(-9.5), Y(5.5), 'mezanino (estar)', { size: 10, italic: true, fill: '#9c7430' }));
  out.push(text(X(10.2), Y(6.5), 'mezanino', { size: 10, italic: true, fill: '#9c7430' }));
  out.push(text(X(4.6), Y(-0.2), 'escada', { size: 10, italic: true, fill: '#6b5435', anchor: 'start' }));
  out.push(`<rect x="${cr.x}" y="${cr.y}" width="${cr.w}" height="${cr.h}" fill="none" stroke="#d08a12" stroke-width="4" stroke-dasharray="14 7"/>`);
  out.push(`<rect x="${f1(cr.x + 8)}" y="${f1(cr.y + cr.h - 30)}" width="246" height="22" rx="11" fill="#d08a12"/>`);
  out.push(text(cr.x + 131, cr.y + cr.h - 15, 'CORAÇÃO · trecho atual preservado', { size: 11.5, weight: 700, fill: '#ffffff' }));

  // placas das zonas
  for (const z of L.zones) {
    const sx = X(z.sign.x);
    const sy = Y(z.sign.y);
    const label = `${z.name}${z.sign.hero ? ` · ${z.sign.sub}` : ''}`;
    const fs = z.sign.hero ? 15 : 11.5;
    const w = label.length * fs * 0.58 + 26 + (z.badge ? 64 : 0);
    const bx0 = X(B.x0) + 4;
    const bx1 = X(B.x1) - 4;
    const want = z.sign.hero ? sx - w / 2 : z.sign.x < 0 ? sx - w + 10 : sx - 10;
    const x0 = Math.min(Math.max(want, bx0), bx1 - w);
    const h = z.sign.hero ? 30 : 22;
    out.push(`<g><rect x="${f1(x0)}" y="${f1(sy - h / 2)}" width="${f1(w)}" height="${h}" rx="${h / 2}" fill="#1f232b" stroke="${z.color}" stroke-width="2"/>`);
    out.push(`<circle cx="${f1(x0 + 13)}" cy="${f1(sy)}" r="5" fill="${z.color}"/>`);
    out.push(text(x0 + 24, sy + fs * 0.36, label, { size: fs, weight: 700, fill: '#f4efe6', anchor: 'start' }));
    if (z.badge) {
      out.push(`<rect x="${f1(x0 + w - 70)}" y="${f1(sy - 8)}" width="60" height="16" rx="8" fill="#f2c66d"/>`);
      out.push(text(x0 + w - 40, sy + 4, z.badge, { size: 10, weight: 700, fill: '#3b2f10' }));
    }
    out.push('</g>');
  }

  // entradas
  for (const en of L.entrances) {
    const ex = X(en.x);
    const ey = Y(en.y);
    const d = en.x < 0 ? 1 : -1;
    out.push(`<polygon points="${f1(ex - d * 26)},${f1(ey - 11)} ${f1(ex - d * 26)},${f1(ey + 11)} ${f1(ex - d * 4)},${ey}" fill="#1d2129"/>`);
    out.push(text(ex + d * 8, ey + 4, en.x < 0 ? '← Entrada' : 'Entrada principal →', { size: 11, weight: 700, anchor: en.x < 0 ? 'start' : 'end' }));
  }

  // escala e norte
  const sbx = ml;
  const sby = mt + planH + 36;
  out.push(`<rect x="${sbx}" y="${sby}" width="${5 * s}" height="7" fill="#1d2129"/><rect x="${sbx + 5 * s}" y="${sby}" width="${5 * s}" height="7" fill="#ffffff" stroke="#1d2129"/>`);
  out.push(text(sbx, sby + 22, '0', { size: 11, anchor: 'start' }) + text(sbx + 5 * s, sby + 22, '5', { size: 11 }) + text(sbx + 10 * s, sby + 22, '10 m', { size: 11 }));
  const nx = ml + planW - 24;
  const ny = mt + 6;
  out.push(`<polygon points="${nx},${ny} ${nx - 10},${ny + 28} ${nx},${ny + 22} ${nx + 10},${ny + 28}" fill="#1d2129"/>`);
  out.push(text(nx, ny + 44, 'N', { size: 13, weight: 700 }));

  // legenda
  const lx = ml + planW + 40;
  let ly = mt + 8;
  out.push(`<rect x="${lx - 16}" y="${ly - 26}" width="${legendW}" height="${planH + 30}" rx="10" fill="#ffffff" stroke="#d9d4ca"/>`);
  const head = (t) => {
    out.push(text(lx, ly, t, { size: 15, weight: 700, anchor: 'start' }));
    ly += 22;
  };
  head('Departamentos (zona própria cada um)');
  for (const z of L.zones) {
    const nRooms = z.rooms.length + (z.core_rooms?.length || 0);
    out.push(`<rect x="${lx}" y="${ly - 11}" width="16" height="16" rx="3" fill="${hexA(z.color, z.badge ? 0.2 : 0.45)}" stroke="${z.color}" stroke-width="2"/>`);
    out.push(text(lx + 26, ly + 2, `${z.name}${z.badge ? ' · em breve' : ''}`, { size: 12.5, weight: 600, anchor: 'start' }));
    out.push(text(lx + 26, ly + 18, `${nRooms} salas · ${z.sign.sub}`, { size: 11, anchor: 'start', fill: '#5a616b' }));
    ly += 38;
  }
  ly += 4;
  head('Outras áreas');
  const keys = [
    ['#fff8ea', '#d08a12', 'Coração: o trecho atual (átrio, escada, mezanino, lounge)', true],
    [hexA('#f3b664', 0.6), '#b07a1e', 'Direção no mezanino (+4,2 m)'],
    [hexA('#c9b38c', 0.32), '#c9b38c', 'Áreas comuns (Criação, Reuniões, Projetos, Café & Lounge)'],
    ['#e6dccb', '#e6dccb', 'Circulação: alameda, eixos, corredores e ruas'],
    ['#e3e5e8', '#a9b0b8', 'Apoio: sanitários, copa, sala técnica, recepção'],
    ['url(#hatch)', '#7d8590', 'Reserva e expansão (com mesas que ainda cabem)', true],
  ];
  for (const [fill, stroke, label, dash] of keys) {
    out.push(`<rect x="${lx}" y="${ly - 11}" width="16" height="16" rx="3" fill="${fill}" stroke="${stroke}" stroke-width="2"${dash ? ' stroke-dasharray="4 2"' : ''}/>`);
    out.push(text(lx + 26, ly + 2, label, { size: 12, anchor: 'start' }));
    ly += 24;
  }
  ly += 10;
  head('Números');
  const b = L.building;
  const nums = [
    `Prédio: ${f1(b.width)} m × ${f1(b.depth)} m`,
    `Área: ${fmt(b.area_ground)} m² no térreo + ${fmt(b.area_mezzanine)} m² de mezanino`,
    `Pavimentos: térreo + mezanino do coração (sem 2º andar)`,
    `Pé-direito: átrio 8,4 m · salas 3,65 m livres`,
    `Corredores: alameda ${b.corridors.principal} m · eixos ${b.corridors.anel} m · ruas ${b.corridors.ruas} m`,
    `Salas: ${L.rooms.length} (as 25 da v3) · mesas hoje: ${b.desks_now}`,
    `Cabem mais ~${b.desks_room_to_grow} mesas nas reservas e expansões`,
  ];
  for (const n of nums) {
    out.push(text(lx, ly, n, { size: 12, anchor: 'start', fill: '#30353d' }));
    ly += 19;
  }
  ly += 10;
  head('Como ler');
  const notes = [
    'Cada sala mostra o nome, as mesas e as pessoas de hoje.',
    'Departamentos "em breve": zona pronta, luz mais baixa e selo.',
    'Sala que precisa de mais mesas cresce para a reserva da zona;',
    'sem reserva, a zona e o prédio crescem.',
    'Departamento novo no registro ganha uma faixa nova (norte).',
  ];
  for (const n of notes) {
    out.push(text(lx, ly, n, { size: 11.5, anchor: 'start', fill: '#4a505a' }));
    ly += 18;
  }
  ly += 14;
  head('Para o fundador decidir (nomes)');
  const anchoredRooms = L.rooms.filter((r) => r.core_slot);
  const decide = [
    ...anchoredRooms.map((r) => `• Sala de vidro ${r.core_slot === 'west' ? 'oeste' : 'leste'} do coração (hoje "${r.label_today}") vira "${r.aka || r.name}"${r.aka ? ` (sala ${r.name} da Tecnologia)` : ''}.`),
    '• O totem passa a ser gerado do registro: Direção, os 6 departamentos, Áreas comuns, Pessoas e salas.',
  ];
  for (const d of decide) for (const ln of wrap(d, legendW - 40, 11.5)) {
    out.push(text(lx, ly, ln, { size: 11.5, anchor: 'start', fill: '#7a4b00' }));
    ly += 17;
  }
  if (L.warnings?.length) {
    ly += 8;
    head('Avisos');
    for (const w of L.warnings) for (const ln of wrap(w, legendW - 30, 11)) {
      out.push(text(lx, ly, ln, { size: 11, anchor: 'start', fill: '#a03a2a' }));
      ly += 16;
    }
  }
  out.push('</svg>');
  return out.join('\n');
}
