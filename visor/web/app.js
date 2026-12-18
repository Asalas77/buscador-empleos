// Visor de empresas del SII. DuckDB corre en el navegador:
// - con una comuna elegida lee empresas.parquet por partes (HTTP Range): solo los grupos de filas de esa comuna;
// - en todo Chile usa indice.parquet (una fila por empresa), que baja entero una vez y consulta en memoria,
//   y pide a empresas.parquet solo los detalles de las filas visibles;
// - avisos.parquet (avisos de tu buscador cruzados con las empresas) y revisadas.parquet quedan en memoria.
// ?v= cambia cuando cambia vendor/ (nginx lo deja en caché 7 días)
import { iniciarDuckDB } from './vendor/duckdb.mjs?v=1.32.0-1';
import { extraerPerfil, puntuar, textoDePDF } from './perfil-cv.js';

// ---------- Modo claro / oscuro (se recuerda en este navegador) ----------
function aplicarTema(t) {
  document.documentElement.dataset.tema = t;
  const b = document.getElementById('b-tema');
  if (!b) return;
  b.setAttribute('aria-pressed', String(t === 'oscuro'));
  b.querySelector('span').textContent = t === 'oscuro' ? 'Modo claro' : 'Modo oscuro';
}
aplicarTema(localStorage.getItem('tema') === 'oscuro' ? 'oscuro' : 'claro');
document.getElementById('b-tema')?.addEventListener('click', () => {
  const t = document.documentElement.dataset.tema === 'oscuro' ? 'claro' : 'oscuro';
  localStorage.setItem('tema', t);
  aplicarTema(t);
});

const POR_PAGINA = 50;
const TOPE_CSV = 100000;
const ORDENES = { razon_social: 'razon_social', tramo_codigo: 'tramo_codigo', trabajadores: 'trabajadores', inicio: 'inicio', avisos: 'avisos' };
const TRAMOS = { 1: 'Sin ventas o sin información', 2: 'Micro 1', 3: 'Micro 2', 4: 'Micro 3', 5: 'Pequeña 1', 6: 'Pequeña 2',
  7: 'Pequeña 3', 8: 'Mediana 1', 9: 'Mediana 2', 10: 'Grande 1', 11: 'Grande 2', 12: 'Grande 3', 13: 'Grande 4' };
const $ = (id) => document.getElementById(id);
const fmt = new Intl.NumberFormat('es-CL');
const num = (v) => (v == null ? '' : fmt.format(v));
const urlDatos = (f) => new URL(`datos/${f}`, location.href).href;
const sqlTexto = (s) => `'${String(s).replace(/'/g, "''")}'`;

const estado = { region: '', comuna: 'SANTIAGO', tamano: '', presencia: '', rubro: '', texto: '', conAvisos: false,
                 puntaje: 60, orden: 'trabajadores', dir: 'DESC', pagina: 0 };
let db = null;
let conn = null;
let comunas = [];
let indiceListo = null; // promesa de la carga del índice nacional
let turno = 0; // descarta respuestas de consultas viejas si los filtros cambian rápido

// ---------- DuckDB ----------
const plano = (v) => (typeof v === 'bigint' ? Number(v) : v);
// Aviso «Cargando…» mientras hay consultas en curso; aparece solo si tardan más de 300 ms
let enCurso = 0, timerOcupado = null;
function ocupado(d) {
  enCurso += d;
  const aviso = document.getElementById('ocupado');
  if (!aviso) return;
  if (enCurso > 0 && !timerOcupado) timerOcupado = setTimeout(() => { aviso.hidden = false; }, 300);
  if (enCurso <= 0) { enCurso = 0; clearTimeout(timerOcupado); timerOcupado = null; aviso.hidden = true; }
}

async function consulta(sql, params = []) {
  ocupado(1);
  try { return await consultaCruda(sql, params); } finally { ocupado(-1); }
}

async function consultaCruda(sql, params = []) {
  const res = params.length ? await conn.prepare(sql).then(async (st) => {
    try { return await st.query(...params); } finally { await st.close(); }
  }) : await conn.query(sql);
  return res.toArray().map((r) => {
    const o = r.toJSON();
    for (const k in o) o[k] = plano(o[k]);
    return o;
  });
}

async function iniciar() {
  ({ db, conn } = await iniciarDuckDB(new URL('vendor/', location.href).href));
  // URL completas: la extensión httpfs las lee por rangos, solo los grupos de filas y columnas que pide cada consulta.
  await conn.query(`CREATE VIEW empresas AS SELECT * FROM read_parquet(${sqlTexto(urlDatos('empresas.parquet'))})`);
  await conn.query(`CREATE VIEW sucursales AS SELECT * FROM read_parquet(${sqlTexto(urlDatos('sucursales.parquet'))})`);
  await conn.query(`CREATE TABLE comunas AS SELECT * FROM read_parquet(${sqlTexto(urlDatos('comunas.parquet?v=2'))})`);
  // Cruce con lo recopilado antes: avisos del buscador (con su puntaje y empresa) y empresas revisadas a mano
  await conn.query(`CREATE TABLE avisos AS SELECT * FROM read_parquet(${sqlTexto(urlDatos('avisos.parquet'))})`);
  await conn.query(`CREATE TABLE revisadas AS SELECT * FROM read_parquet(${sqlTexto(urlDatos('revisadas.parquet?v=3'))})`);
  await conn.query(`CREATE TABLE avisos_empresa AS
    SELECT rut_num, count(*)::INTEGER AS avisos FROM avisos WHERE rut_num IS NOT NULL GROUP BY rut_num`);
}

// El índice nacional se baja en una sola petición y queda como tabla en memoria.
function cargarIndice() {
  if (!indiceListo) {
    indiceListo = (async () => {
      $('estado').textContent = 'Bajando el índice de todo Chile (16 MB, solo la primera vez)…';
      const res = await fetch(urlDatos('indice.parquet'));
      if (!res.ok) throw new Error(`No se pudo bajar el índice (${res.status})`);
      await db.registerFileBuffer('indice.parquet', new Uint8Array(await res.arrayBuffer()));
      await conn.query(`CREATE TABLE indice AS
        SELECT i.*, c.comuna, CAST(i.rut_num AS VARCHAR) || '-' || i.dv AS rut
        FROM read_parquet('indice.parquet') i LEFT JOIN comunas c USING (comuna_sii)`);
      await db.dropFile('indice.parquet');
    })();
    indiceListo.catch(() => { indiceListo = null; });
  }
  return indiceListo;
}

// ---------- Filtros ----------
const nacional = () => !estado.comuna;

function filtroSQL() {
  const c = [], p = [];
  const t = estado.texto.trim();
  if (nacional()) {
    if (estado.region) { c.push('region = ?'); p.push(estado.region); }
    if (t) { c.push('(razon_social ILIKE ? OR rut LIKE ?)'); p.push(`%${t}%`, `${t.replace(/\./g, '')}%`); }
  } else {
    c.push('comuna_sii = ?'); p.push(estado.comuna);
    if (estado.presencia) { c.push('presencia = ?'); p.push(estado.presencia); }
    if (t) {
      c.push('(razon_social ILIKE ? OR rut LIKE ? OR actividad ILIKE ?)');
      p.push(`%${t}%`, `${t.replace(/\./g, '')}%`, `%${t}%`);
    }
  }
  if (estado.tamano) { c.push('tamano = ?'); p.push(estado.tamano); }
  if (estado.rubro) { c.push('rubro = ?'); p.push(estado.rubro); }
  if (estado.conAvisos) c.push('rut_num IN (SELECT rut_num FROM avisos_empresa)');
  return { tabla: nacional() ? 'indice' : 'empresas', where: c.length ? 'WHERE ' + c.join(' AND ') : '', params: p };
}

function leerHash() {
  const h = new URLSearchParams(location.hash.slice(1));
  if ([...h.keys()].length) estado.comuna = '';
  for (const k of ['region', 'comuna', 'tamano', 'presencia', 'rubro', 'texto']) if (h.has(k)) estado[k] = h.get(k);
}
function escribirHash() {
  const h = new URLSearchParams();
  for (const k of ['region', 'comuna', 'tamano', 'presencia', 'rubro', 'texto']) if (estado[k]) h.set(k, estado[k]);
  if (!estado.comuna) h.set('comuna', '');
  history.replaceState(null, '', '#' + h.toString());
}

function opciones(sel, valores, primera) {
  sel.replaceChildren(new Option(primera, ''), ...valores.map(([v, t]) => new Option(t, v)));
}

function llenarComunas() {
  const lista = comunas.filter((c) => !estado.region || c.region === estado.region)
    .sort((a, b) => a.comuna.localeCompare(b.comuna, 'es'));
  opciones($('f-comuna'), lista.map((c) => [c.comuna_sii, c.comuna]), 'Todas las comunas');
  if (estado.comuna && !lista.some((c) => c.comuna_sii === estado.comuna)) estado.comuna = '';
  $('f-comuna').value = estado.comuna;
}

function sincronizarControles() {
  $('f-region').value = estado.region;
  $('f-comuna').value = estado.comuna;
  $('f-tamano').value = estado.tamano;
  $('f-presencia').value = estado.presencia;
  $('f-presencia').disabled = nacional();
  $('f-rubro').value = estado.rubro;
  $('f-texto').value = estado.texto;
  if (document.activeElement !== $('f-texto-lista')) $('f-texto-lista').value = estado.texto;
  $('f-con-avisos').checked = estado.conAvisos;
  $('f-texto').placeholder = nacional() ? 'Razón social o RUT' : 'Razón social, RUT o actividad';
  $('f-texto-lista').placeholder = nacional() ? 'Buscar en la lista: razón social o RUT' : 'Buscar en la lista: razón social, RUT o actividad';
  const c = comunas.find((x) => x.comuna_sii === estado.comuna);
  $('nota-alcance').textContent = c
    ? `Empresas vigentes con casa matriz o sucursal en ${c.comuna} (${c.region}).`
    : `Sin comuna elegida, cada empresa aparece una vez, en la comuna de su casa matriz${estado.region ? ` (${estado.region})` : ''}.`;
  document.querySelectorAll('th[data-orden]').forEach((th) =>
    th.setAttribute('aria-sort', th.dataset.orden === estado.orden ? (estado.dir === 'DESC' ? 'descending' : 'ascending') : 'none'));
}

// ---------- Dibujo ----------
function celda(tr, txt, cls) { const td = document.createElement('td'); if (cls) td.className = cls; td.textContent = txt ?? ''; tr.appendChild(td); return td; }
const fecha = (s) => (s ? s.slice(0, 10).split('-').reverse().join('-') : '');

function dibujarKpis(k) {
  $('k-total').textContent = num(k.total);
  $('k-grande').textContent = num(k.grande);
  $('k-mediana').textContent = num(k.mediana);
  $('k-pequena').textContent = num(k.pequena);
  $('k-micro').textContent = num(k.micro);
  $('k-trab').textContent = num(k.trabajadores);
}

// ---------- Gráficos (HTML y SVG simples, sin librerías) ----------
const COLORES_TAM = { Grande: '#7c4dff', Mediana: '#00b8d9', 'Pequeña': '#36c48f', Micro: '#ffb020', 'Sin información': '#c3c8d9' };
const ORDEN_TAM = ['Grande', 'Mediana', 'Pequeña', 'Micro', 'Sin información'];
const SVGNS = 'http://www.w3.org/2000/svg';
const el = (tag, cls, txt) => { const e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; };
const compacto = new Intl.NumberFormat('es-CL', { notation: 'compact', maximumFractionDigits: 1 });

function graficoBarras(cont, items, { color, etiqueta2 = 'Afines (60+)' } = {}) {
  cont.replaceChildren();
  if (!items.length) { cont.append(el('p', 'vacio', 'Sin datos con estos filtros.')); return; }
  const max = Math.max(...items.map((i) => i.v), 1);
  for (const i of items) {
    const fila = el('div', 'fila');
    const b = el('div', 'b'); b.style.width = `${(i.v / max) * 82}%`;
    if (i.color || color) b.style.background = i.color || color;
    b.title = `${i.t}: ${num(i.v)}`;
    // Segunda serie opcional (v2), dibujada como barra delgada encima, en la misma escala
    if (i.v2 != null) {
      const b2 = el('div', 'b2'); b2.style.width = `${i.v ? (i.v2 / i.v) * 100 : 0}%`;
      b.title = `${i.t}: ${num(i.v)} · ${etiqueta2}: ${num(i.v2)}`;
      b.append(b2);
    }
    fila.append(b, el('span', 'v', i.v2 != null ? `${num(i.v)} · ${num(i.v2)}` : num(i.v)));
    cont.append(el('div', 'et', i.t), fila);
  }
}

function graficoColumnas(cont, items) {
  cont.replaceChildren();
  if (!items.length) { cont.append(el('p', 'vacio', 'Sin datos con estos filtros.')); return; }
  const max = Math.max(...items.map((i) => i.v), 1);
  for (const i of items) {
    const c = el('div', 'col');
    const b = el('div', 'b'); b.style.height = `${(i.v / max) * 78}%`; b.title = `${i.t}: ${num(i.v)}`;
    c.append(el('span', 'v', i.v ? compacto.format(i.v) : ''), b, el('span', 'x', i.t));
    cont.append(c);
  }
}

function graficoDona(cont, items, centro) {
  cont.replaceChildren();
  const total = items.reduce((a, i) => a + i.v, 0);
  if (!total) { cont.append(el('p', 'vacio', 'Sin datos con estos filtros.')); return; }
  const svg = document.createElementNS(SVGNS, 'svg');
  svg.setAttribute('viewBox', '0 0 120 120'); svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', items.map((i) => `${i.t}: ${num(i.v)}`).join('; '));
  const r = 46, C = 2 * Math.PI * r;
  let acc = 0;
  for (const i of items) {
    if (!i.v) continue;
    const c = document.createElementNS(SVGNS, 'circle');
    c.setAttribute('cx', 60); c.setAttribute('cy', 60); c.setAttribute('r', r);
    c.setAttribute('fill', 'none'); c.setAttribute('stroke', i.color); c.setAttribute('stroke-width', 18);
    const largo = (i.v / total) * C;
    c.setAttribute('stroke-dasharray', `${Math.max(largo - 1.5, 0.5)} ${C}`);
    c.setAttribute('stroke-dashoffset', -acc);
    c.setAttribute('transform', 'rotate(-90 60 60)');
    const tt = document.createElementNS(SVGNS, 'title'); tt.textContent = `${i.t}: ${num(i.v)}`; c.appendChild(tt);
    svg.appendChild(c);
    acc += largo;
  }
  for (const [y, cls, txt] of [[62, 'centro-v', compacto.format(total)], [76, 'centro-t', centro]]) {
    const t = document.createElementNS(SVGNS, 'text');
    t.setAttribute('x', 60); t.setAttribute('y', y); t.setAttribute('text-anchor', 'middle'); t.setAttribute('class', cls);
    t.textContent = txt; svg.appendChild(t);
  }
  const ley = el('div', 'leyenda-g');
  for (const i of items) {
    const s = el('span'); const c = el('i'); c.style.background = i.color;
    s.append(c, document.createTextNode(i.t), el('b', null, `${num(i.v)} · ${Math.round((i.v / total) * 100)}%`));
    ley.append(s);
  }
  cont.append(svg, ley);
}

function dibujarGraficos(k, trab, inicio, zonas) {
  const tam = { Grande: k.grande, Mediana: k.mediana, 'Pequeña': k.pequena, Micro: k.micro,
                'Sin información': Math.max(0, k.total - k.grande - k.mediana - k.pequena - k.micro) };
  graficoDona($('g-tamano'), ORDEN_TAM.map((t) => ({ t, v: tam[t] || 0, color: COLORES_TAM[t] })), 'empresas');
  const pt = Object.fromEntries(trab.map((r) => [r.tamano, r.v]));
  graficoBarras($('g-trab'), ORDEN_TAM.map((t) => ({ t, v: pt[t] || 0, color: COLORES_TAM[t] })).filter((i) => i.v));
  graficoColumnas($('g-inicio'), inicio.map((r) => ({ t: r.q < 1990 ? 'antes' : `${r.q}`, v: r.n })));
  $('t-zonas').textContent = nacional() ? 'Comunas con más empresas' : 'Casa matriz o sucursal';
  graficoBarras($('g-zonas'), zonas.map((r) => ({ t: r.t ?? 'Sin dato', v: r.n })),
    { color: nacional() ? 'linear-gradient(90deg, #00b8d9, #6fe3f5)' : 'linear-gradient(90deg, #7c4dff, #b69cff)' });
}

function dibujarRubros(filas) {
  const g = $('g-rubros');
  g.replaceChildren();
  if (!filas.length) { g.textContent = 'Sin empresas con estos filtros.'; return; }
  const max = Math.max(...filas.map((f) => f.n));
  for (const f of filas) {
    const et = document.createElement('div'); et.className = 'et'; et.textContent = f.rubro ?? 'Sin rubro';
    const fila = document.createElement('div'); fila.className = 'fila';
    const b = document.createElement('div'); b.className = 'b'; b.style.width = `${(f.n / max) * 85}%`;
    const v = document.createElement('span'); v.className = 'v'; v.textContent = num(f.n);
    fila.append(b, v);
    g.append(et, fila);
  }
}

function dibujarTabla(filas, total) {
  const tb = $('cuerpo');
  tb.replaceChildren(...filas.map((r) => {
    const tr = document.createElement('tr');
    tr.tabIndex = 0;
    tr.dataset.rut = r.rut_num;
    const nom = celda(tr, r.razon_social);
    if (r.revisada) { const m = document.createElement('span'); m.className = 'marca'; m.textContent = 'Revisada'; nom.appendChild(m); }
    celda(tr, r.rut); celda(tr, r.comuna);
    celda(tr, r.presencia === 'Sucursal' ? `Sucursal (matriz en ${r.casa_matriz})` : 'Casa matriz');
    celda(tr, r.direccion).dataset.c = 'direccion';
    celda(tr, r.tramo ?? TRAMOS[r.tramo_codigo]); celda(tr, num(r.trabajadores), 'n'); celda(tr, fecha(r.inicio));
    celda(tr, r.avisos ? num(r.avisos) : '', 'n');
    celda(tr, r.actividad ?? r.rubro).dataset.c = 'actividad';
    const abrir = () => abrirFicha(r.rut_num, r.comuna_sii);
    tr.onclick = abrir;
    tr.onkeydown = (ev) => { if (ev.key === 'Enter') abrir(); };
    return tr;
  }));
  if (!filas.length) {
    const tr = document.createElement('tr'); const td = document.createElement('td');
    td.colSpan = 10; td.textContent = 'Ninguna empresa calza con estos filtros.'; tr.appendChild(td); tb.appendChild(tr);
  }
  const desde = total ? estado.pagina * POR_PAGINA + 1 : 0;
  const hasta = Math.min(total, (estado.pagina + 1) * POR_PAGINA);
  $('p-info').textContent = `${num(desde)}–${num(hasta)} de ${num(total)}`;
  $('t-info').textContent = 'Toca una empresa para ver su ficha.';
  $('b-ant').disabled = estado.pagina === 0;
  $('b-sig').disabled = hasta >= total;
}

// En todo Chile la tabla sale del índice; dirección y actividad llegan después desde empresas.parquet.
async function completarDetalles(filas, mio) {
  if (!filas.length) return;
  const cs = [...new Set(filas.map((f) => f.comuna_sii))];
  const det = await consulta(`SELECT rut_num, direccion, actividad FROM empresas
    WHERE presencia = 'Casa matriz' AND comuna_sii IN (${cs.map(() => '?').join(',')})
      AND rut_num IN (${filas.map(() => '?').join(',')})`, [...cs, ...filas.map((f) => f.rut_num)]);
  if (mio !== turno) return;
  const por = new Map(det.map((d) => [String(d.rut_num), d]));
  document.querySelectorAll('#cuerpo tr[data-rut]').forEach((tr) => {
    const d = por.get(tr.dataset.rut);
    if (!d) return;
    tr.querySelector('[data-c="direccion"]').textContent = d.direccion ?? '';
    tr.querySelector('[data-c="actividad"]').textContent = d.actividad ?? '';
  });
}

// ---------- Avisos de la zona ----------
function zonaAvisos() {
  if (estado.comuna) return { w: 'comuna_sii = ?', p: [estado.comuna] };
  if (estado.region) return { w: 'comuna_sii IN (SELECT comuna_sii FROM comunas WHERE region = ?)', p: [estado.region] };
  return { w: 'true', p: [] };
}

// Orden de la tabla de avisos de la zona: clic en el encabezado; otro clic invierte el sentido
const ordenAv = { col: 'puntaje', dir: 'DESC' };
const POR_PAG_AV = 100;
let pagAv = 0, mantenerPagAv = false;
const COLS_AV = { puntaje: 'puntaje', cargo: "nullif(lower(cargo), '')", empresa: "nullif(lower(empresa), '')", comuna: "nullif(lower(comuna), '')", portales: 'portales', visto: 'visto' };
function marcarOrdenAvisos() {
  document.querySelectorAll('th[data-orden-av]').forEach((th) =>
    th.setAttribute('aria-sort', th.dataset.ordenAv === ordenAv.col ? (ordenAv.dir === 'DESC' ? 'descending' : 'ascending') : 'none'));
}
function iniciarOrdenAvisos() {
  const ir = (d) => { pagAv = Math.max(0, pagAv + d); mantenerPagAv = true; refrescarAvisos(); };
  $('av-ant').onclick = () => ir(-1);
  $('av-sig').onclick = () => ir(1);
  document.querySelectorAll('th[data-orden-av]').forEach((th) => th.addEventListener('click', () => {
    const c = th.dataset.ordenAv;
    if (ordenAv.col === c) ordenAv.dir = ordenAv.dir === 'DESC' ? 'ASC' : 'DESC';
    else { ordenAv.col = c; ordenAv.dir = c === 'puntaje' || c === 'visto' ? 'DESC' : 'ASC'; }
    marcarOrdenAvisos();
    refrescarAvisos();
  }));
  marcarOrdenAvisos();
}

async function refrescarAvisos(mio = turno) {
  // Cualquier cambio de filtros u orden vuelve a la página 1; solo el paginador la mantiene
  if (!mantenerPagAv) pagAv = 0;
  mantenerPagAv = false;
  const z = zonaAvisos();
  const t = estado.texto.trim();
  const extra = t ? ' AND (cargo ILIKE ? OR empresa ILIKE ?)' : '';
  const pt = t ? [`%${t}%`, `%${t}%`] : [];
  const [tot] = await consulta(`SELECT count(*)::INTEGER AS n, count(*) FILTER (WHERE puntaje >= 60)::INTEGER AS afines,
      count(*) FILTER (WHERE coalesce(puntaje, 0) >= ?)::INTEGER AS filtrados
    FROM avisos WHERE ${z.w}${extra}`, [estado.puntaje, ...z.p, ...pt]);
  const filas = await consulta(`SELECT id, cargo, empresa, comuna, portales, puntaje, CAST(visto AS VARCHAR) AS visto, url,
      rut_num, comuna_matriz_sii
    FROM avisos WHERE ${z.w}${extra} AND coalesce(puntaje, 0) >= ?
    ORDER BY ${COLS_AV[ordenAv.col]} ${ordenAv.dir} NULLS LAST, puntaje DESC NULLS LAST, visto DESC LIMIT ${POR_PAG_AV} OFFSET ${pagAv * POR_PAG_AV}`, [...z.p, ...pt, estado.puntaje]);
  const portales = await consulta(`SELECT trim(p) AS t, count(*)::INTEGER AS n
    FROM (SELECT unnest(string_split(portales, ',')) AS p FROM avisos WHERE ${z.w}${extra}) GROUP BY 1 ORDER BY n DESC`, [...z.p, ...pt]);
  const puntajes = await consulta(`SELECT least(coalesce(puntaje, 0), 99) // 10 * 10 AS q, count(*)::INTEGER AS n
    FROM avisos WHERE ${z.w}${extra} GROUP BY q ORDER BY q`, [...z.p, ...pt]);
  if (mio !== turno) return;
  const NOMBRES = { chiletrabajos: 'Chiletrabajos', computrabajo: 'Computrabajo', trabajando: 'Trabajando.com', laborum: 'Laborum',
                    bne: 'BNE', getonboard: 'Get on Board', luk: 'Luk', empleospublicos: 'Empleos Públicos', poderjudicial: 'Poder Judicial', psgrupohunting: 'PS Grupo Hunting' };
  graficoBarras($('g-portales'), portales.map((r) => ({ t: NOMBRES[r.t] || r.t, v: r.n })),
    { color: 'linear-gradient(90deg, #ff8a5b, #ffc09f)' });
  const porQ = Object.fromEntries(puntajes.map((r) => [r.q, r.n]));
  graficoColumnas($('g-puntaje'), [0, 10, 20, 30, 40, 50, 60, 70, 80, 90].map((q) => ({ t: `${q}`, v: porQ[q] || 0 })));
  $('k-avisos').textContent = num(tot.n);
  $('k-afines').textContent = num(tot.afines);
  const desde = tot.filtrados ? pagAv * POR_PAG_AV + 1 : 0;
  const hasta = Math.min(tot.filtrados, (pagAv + 1) * POR_PAG_AV);
  $('av-info').textContent = `${num(desde)}–${num(hasta)} de ${num(tot.filtrados)}`;
  $('av-ant').disabled = pagAv === 0;
  $('av-sig').disabled = hasta >= tot.filtrados;
  $('avisos-info').textContent = `${num(tot.filtrados)} avisos con puntaje ${estado.puntaje} o más`
    + ' (la comuna sale de la ubicación del aviso; la empresa se cruza con el SII por su nombre).';
  dibujarAvisos($('cuerpo-avisos'), filas, true);
}

const seguro = (u) => (typeof u === 'string' && /^https?:\/\//i.test(u) ? u : null);
function pildora(td, v) {
  const s = document.createElement('span');
  s.className = 'pill ' + (v >= 60 ? 'alto' : v >= 30 ? 'medio' : '');
  s.textContent = v ?? '';
  td.appendChild(s);
}
function dibujarAvisos(tb, filas, conComuna) {
  tb.replaceChildren(...filas.map((a) => {
    const tr = document.createElement('tr');
    tr.style.cursor = 'default';
    pildora(celda(tr, '', 'n'), a.puntaje);
    const tc = celda(tr, '');
    const u = seguro(a.url);
    if (u) { const l = document.createElement('a'); l.href = u; l.target = '_blank'; l.rel = 'noopener'; l.textContent = a.cargo; tc.appendChild(l); }
    else tc.textContent = a.cargo;
    const te = celda(tr, '');
    if (a.rut_num && a.comuna_matriz_sii) {
      const b = document.createElement('button'); b.type = 'button'; b.className = 'enlace-empresa'; b.textContent = a.empresa;
      b.title = 'Ver la ficha de la empresa en el SII';
      b.onclick = () => abrirFicha(a.rut_num, a.comuna_matriz_sii);
      te.appendChild(b);
    } else te.textContent = a.empresa || 'Sin nombre';
    if (conComuna) celda(tr, a.comuna);
    celda(tr, a.portales); celda(tr, fecha(a.visto));
    return tr;
  }));
  if (!filas.length) {
    const tr = document.createElement('tr'); const td = document.createElement('td');
    td.colSpan = conComuna ? 6 : 5; td.className = 'nota'; td.textContent = 'Tu buscador no ha visto avisos con estos filtros.';
    tr.appendChild(td); tb.appendChild(tr);
  }
}

// ---------- Consultas ----------
async function refrescar({ todo = true } = {}) {
  const mio = ++turno;
  sincronizarControles();
  escribirHash();
  document.body.classList.add('cargando');
  const t0 = performance.now();
  try {
    if (nacional()) await cargarIndice();
    if (mio !== turno) return;
    const { tabla, where, params } = filtroSQL();
    const orden = ORDENES[estado.orden] || 'trabajadores';
    const dir = estado.dir === 'ASC' ? 'ASC' : 'DESC';
    const columnas = nacional()
      ? 'rut_num, rut, razon_social, comuna, comuna_sii, tramo_codigo, trabajadores, CAST(inicio AS VARCHAR) AS inicio, rubro'
      : `rut_num, rut, razon_social, comuna, comuna_sii, presencia, casa_matriz, direccion, tramo,
         trabajadores, CAST(inicio AS VARCHAR) AS inicio, actividad`;
    const pedidos = [consulta(`SELECT ${columnas}, coalesce(ae.avisos, 0) AS avisos, rv.revisada
      FROM ${tabla} LEFT JOIN avisos_empresa ae USING (rut_num)
      LEFT JOIN (SELECT rut_num, true AS revisada FROM revisadas) rv USING (rut_num)
      ${where}
      ORDER BY ${orden} ${dir} NULLS LAST, razon_social LIMIT ${POR_PAGINA} OFFSET ${estado.pagina * POR_PAGINA}`, params)];
    if (todo) {
      pedidos.push(consulta(`SELECT tamano, coalesce(sum(trabajadores), 0)::BIGINT AS v FROM ${tabla} ${where} GROUP BY tamano`, params));
      pedidos.push(consulta(`SELECT CASE WHEN year(inicio) < 1990 THEN 1985 ELSE year(inicio) // 5 * 5 END::INTEGER AS q,
              count(*)::INTEGER AS n FROM ${tabla} ${where} ${where ? 'AND' : 'WHERE'} inicio IS NOT NULL GROUP BY q ORDER BY q`, params));
      pedidos.push(consulta(nacional()
        ? `SELECT comuna AS t, count(*)::INTEGER AS n FROM ${tabla} ${where} GROUP BY comuna ORDER BY n DESC LIMIT 10`
        : `SELECT presencia AS t, count(*)::INTEGER AS n FROM ${tabla} ${where} GROUP BY presencia ORDER BY n DESC`, params));
      pedidos.push(consulta(`SELECT count(*)::INTEGER AS total,
                count(*) FILTER (WHERE tamano = 'Grande')::INTEGER AS grande,
                count(*) FILTER (WHERE tamano = 'Mediana')::INTEGER AS mediana,
                count(*) FILTER (WHERE tamano = 'Pequeña')::INTEGER AS pequena,
                count(*) FILTER (WHERE tamano = 'Micro')::INTEGER AS micro,
                coalesce(sum(trabajadores), 0)::BIGINT AS trabajadores
              FROM ${tabla} ${where}`, params));
      pedidos.push(consulta(`SELECT rubro, count(*)::INTEGER AS n FROM ${tabla} ${where}
              GROUP BY rubro ORDER BY n DESC LIMIT 10`, params));
    }
    const [filas, trab, inicio, zonas, kpis, rubros] = await Promise.all(pedidos);
    if (mio !== turno) return;
    if (todo) {
      dibujarKpis(kpis[0]); dibujarRubros(rubros); estado.total = kpis[0].total;
      dibujarGraficos(kpis[0], trab, inicio, zonas);
    }
    dibujarTabla(filas, estado.total ?? 0);
    $('estado').textContent = `Consulta: ${fmt.format(Math.round(performance.now() - t0))} ms`;
    if (todo) refrescarAvisos(mio).catch((e) => console.warn('avisos', e));
    if (nacional()) completarDetalles(filas, mio).catch((e) => console.warn('detalles', e));
  } catch (e) {
    if (mio !== turno) return;
    console.error(e);
    $('estado').textContent = 'Error en la consulta: ' + e.message;
  } finally {
    if (mio === turno) document.body.classList.remove('cargando');
  }
}

async function abrirFicha(rutNum, comunaSii) {
  const [r] = await consulta(`SELECT * EXCLUDE (inicio), CAST(inicio AS VARCHAR) AS inicio FROM empresas
                              WHERE comuna_sii = ? AND rut_num = ? LIMIT 1`, [comunaSii, rutNum]);
  if (!r) return;
  const suc = await consulta(`SELECT comuna, direccion, CAST(fecha AS VARCHAR) AS fecha FROM sucursales
                              WHERE rut_num = ? ORDER BY comuna, direccion LIMIT 300`, [rutNum]);
  $('ficha-titulo').textContent = r.razon_social;
  $('ficha-sub').textContent = `RUT ${r.rut} · ${r.tramo || r.tamano} · ${r.presencia === 'Casa matriz' ? 'casa matriz' : 'sucursal'} en ${r.comuna}`;
  const anios = r.inicio ? Math.floor((Date.now() - Date.parse(r.inicio)) / 31557600000) : null;
  const campos = [
    ['Tamaño según ventas (SII)', r.tramo && !r.tramo.startsWith('Sin') ? `${r.tramo} (${r.tamano})` : r.tramo || r.tamano],
    ['Trabajadores dependientes', r.trabajadores == null ? 'Sin información' : num(r.trabajadores)],
    ['Inicio de actividades', r.inicio ? `${fecha(r.inicio)} (${anios} años)` : ''],
    ['Tipo de sociedad', r.tipo_sociedad],
    ['Tramo de capital propio (código SII)', r.tramo_capital],
    ['Rubro', r.rubro], ['Subrubro', r.subrubro], ['Actividad económica', r.actividad],
    ['Dirección en la comuna', r.direccion],
    ['Casa matriz', r.presencia === 'Casa matriz' ? `En ${r.casa_matriz}` : (r.domicilio_matriz || r.casa_matriz)],
    ['Sucursales vigentes', num(r.sucursales)],
  ];
  $('ficha-datos').replaceChildren(...campos.filter(([, v]) => v != null && v !== '').map(([k, v]) => {
    const d = document.createElement('div');
    const dt = document.createElement('dt'); dt.textContent = k;
    const dd = document.createElement('dd'); dd.textContent = v;
    d.append(dt, dd); return d;
  }));
  const q = encodeURIComponent(r.razon_social);
  $('ficha-enlaces').replaceChildren(...[
    ['Buscar en Google', `https://www.google.com/search?q=${q}`],
    ['Buscar su página de empleos', `https://www.google.com/search?q=${q}%20trabaja%20con%20nosotros`],
    ['Buscar en LinkedIn', `https://www.linkedin.com/search/results/companies/?keywords=${q}`],
  ].map(([t, u]) => { const a = document.createElement('a'); a.href = u; a.target = '_blank'; a.rel = 'noopener'; a.textContent = t; return a; }));
  const [rev] = await consulta('SELECT * FROM revisadas WHERE rut_num = ?', [rutNum]);
  const fr = $('ficha-revision');
  fr.replaceChildren();
  if (rev) {
    const h = document.createElement('h3'); h.textContent = 'Revisión manual';
    const dl = document.createElement('dl');
    for (const [k, v] of [['Plataforma de reclutamiento', rev.plataforma], ['Sitio web', rev.sitio_web],
      ['Página de empleos', rev.pagina_empleos], ['Notas', rev.notas]]) {
      if (!v) continue;
      const d = document.createElement('div');
      const dt = document.createElement('dt'); dt.textContent = k;
      const dd = document.createElement('dd');
      const u = seguro(v);
      if (u) { const a = document.createElement('a'); a.href = u; a.target = '_blank'; a.rel = 'noopener'; a.textContent = v; dd.appendChild(a); }
      else dd.textContent = v.startsWith('mailto:') ? v.slice(7).split('?')[0] : v;
      d.append(dt, dd); dl.appendChild(d);
    }
    fr.append(h, dl);
  }
  const av = await consulta(`SELECT cargo, empresa, comuna, portales, puntaje, CAST(visto AS VARCHAR) AS visto, url
    FROM avisos WHERE rut_num = ? ORDER BY puntaje DESC NULLS LAST, visto DESC LIMIT 50`, [rutNum]);
  const fa = $('ficha-avisos');
  fa.replaceChildren();
  if (av.length) {
    const h = document.createElement('h3'); h.textContent = `Avisos vistos por tu buscador (${num(av.length)})`;
    const t = document.createElement('table');
    const tb = document.createElement('tbody');
    dibujarAvisos(tb, av, true);
    t.appendChild(tb);
    fa.append(h, t);
  }
  const cont = $('ficha-sucursales');
  if (!suc.length) cont.textContent = 'No tiene sucursales vigentes.';
  else {
    const t = document.createElement('table');
    const tb = document.createElement('tbody');
    for (const s of suc) { const tr = document.createElement('tr'); celda(tr, s.comuna); celda(tr, s.direccion); celda(tr, fecha(s.fecha)); tb.appendChild(tr); }
    t.appendChild(tb);
    cont.replaceChildren(t);
    if (r.sucursales > suc.length) { const p = document.createElement('p'); p.className = 'nota'; p.textContent = `Se muestran ${suc.length} de ${num(r.sucursales)}.`; cont.appendChild(p); }
  }
  $('ficha').showModal();
}

async function descargarCSV() {
  const { tabla, where, params } = filtroSQL();
  const b = $('b-csv'); b.disabled = true; b.textContent = 'Preparando…';
  try {
    // En todo Chile el CSV sale del índice (sin dirección ni actividad); por comuna trae todas las columnas.
    const columnas = nacional()
      ? 'rut, razon_social, comuna, region, tamano, tramo_codigo, trabajadores, CAST(inicio AS VARCHAR) AS inicio, rubro'
      : `rut, razon_social, comuna, region, presencia, casa_matriz, direccion, domicilio_matriz,
         tamano, tramo, trabajadores, sucursales, CAST(inicio AS VARCHAR) AS inicio, tipo_sociedad, rubro, subrubro, actividad`;
    const filas = await consulta(`SELECT ${columnas} FROM ${tabla} ${where}
      ORDER BY trabajadores DESC NULLS LAST, razon_social LIMIT ${TOPE_CSV}`, params);
    if (!filas.length) return;
    for (const f of filas) if ('tramo_codigo' in f) { f.tramo = TRAMOS[f.tramo_codigo]; delete f.tramo_codigo; }
    const cols = Object.keys(filas[0]);
    const esc = (v) => { const s = v == null ? '' : String(v); return /[";\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
    const csv = '﻿' + [cols.join(';'), ...filas.map((f) => cols.map((c) => esc(f[c])).join(';'))].join('\r\n');
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
    a.download = `empresas_${(estado.comuna || estado.region || 'chile').toLowerCase().replace(/\W+/g, '_')}.csv`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    if (filas.length === TOPE_CSV) $('estado').textContent = `El CSV trae las primeras ${num(TOPE_CSV)} empresas; usa los filtros para acotar.`;
  } catch (e) {
    $('estado').textContent = 'No se pudo armar el CSV: ' + e.message;
  } finally {
    b.disabled = false; b.textContent = 'Descargar CSV';
  }
}

// ---------- Eventos ----------
function cambiar(k, v) { estado[k] = v; estado.pagina = 0; refrescar(); }
let espera = null;

// ---------- Empleos de los portales (últimos 30 días, con filtros propios) ----------
const emp = { texto: '', dias: 30, portal: '', busqueda: '', puntaje: 0, comuna: '', sueldo: false, pagina: 0, total: 0 };
const NOMBRES_PORTAL = { chiletrabajos: 'Chiletrabajos', computrabajo: 'Computrabajo', trabajando: 'Trabajando.com', laborum: 'Laborum',
                         bne: 'BNE', getonboard: 'Get on Board', luk: 'Luk', empleospublicos: 'Empleos Públicos', poderjudicial: 'Poder Judicial', psgrupohunting: 'PS Grupo Hunting' };
let turnoEmp = 0;
const hoyISO = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };

function filtroEmpleos() {
  // La fecha de hoy va desde la página: current_date en DuckDB-WASM pide la extensión icu
  // «Publicados»: por la fecha en que el buscador vio el aviso por primera vez (visto_ultima es hoy para todo aviso aún vigente)
  const c = ['visto >= CAST(? AS DATE) - CAST(? AS INTEGER)'], p = [hoyISO(), emp.dias];
  const t = emp.texto.trim();
  if (t) { c.push('(cargo ILIKE ? OR empresa ILIKE ? OR ubicacion ILIKE ?)'); p.push(`%${t}%`, `%${t}%`, `%${t}%`); }
  if (emp.portal) { c.push("list_contains(string_split(portales, ', '), ?)"); p.push(emp.portal); }
  if (emp.busqueda) { c.push("list_contains(string_split(busquedas, ', '), ?)"); p.push(emp.busqueda); }
  if (emp.puntaje) { c.push('coalesce(puntaje, 0) >= ?'); p.push(emp.puntaje); }
  if (emp.comuna) { c.push('comuna_sii = ?'); p.push(emp.comuna); }
  if (emp.sueldo) c.push("coalesce(sueldo, '') <> ''");
  return { where: 'WHERE ' + c.join(' AND '), params: p };
}

// Orden de «Empleos de los portales» (paginada: se ordena en la consulta)
const ordenE = { col: 'visto', dir: 'DESC' };
const COLS_E = { puntaje: 'puntaje', cargo: "nullif(lower(cargo), '')", empresa: "nullif(lower(empresa), '')",
                 ubicacion: "nullif(lower(ubicacion), '')", sueldo: "nullif(sueldo, '')", portales: 'portales', visto: 'visto' };
function iniciarOrdenEmpleos() {
  const marcar = () => document.querySelectorAll('th[data-orden-e]').forEach((th) =>
    th.setAttribute('aria-sort', th.dataset.ordenE === ordenE.col ? (ordenE.dir === 'DESC' ? 'descending' : 'ascending') : 'none'));
  document.querySelectorAll('th[data-orden-e]').forEach((th) => th.addEventListener('click', () => {
    const c = th.dataset.ordenE;
    if (ordenE.col === c) ordenE.dir = ordenE.dir === 'DESC' ? 'ASC' : 'DESC';
    else { ordenE.col = c; ordenE.dir = c === 'puntaje' || c === 'visto' ? 'DESC' : 'ASC'; }
    emp.pagina = 0; marcar(); refrescarEmpleos({ contar: false });
  }));
  marcar();
}

// Orden en el navegador para tablas que ya tienen todas sus filas (CV, comparar comunas, revisadas).
// Números con puntos de miles y fechas dd-mm-aaaa se comparan como número y fecha.
function valorCelda(td) {
  const t = (td?.textContent || '').trim();
  if (/^\d{2}-\d{2}-\d{4}$/.test(t)) return t.split('-').reverse().join('');
  if (/^-?[\d.]+(,\d+)?$/.test(t)) return parseFloat(t.replace(/\./g, '').replace(',', '.'));
  return t.toLocaleLowerCase('es');
}
function ordenable(idCuerpo) {
  const tb = $(idCuerpo);
  const ths = [...tb.closest('table').querySelectorAll('thead th')];
  let col = -1, dir = 1, propio = false;
  const aplicar = () => {
    const filas = [...tb.rows];
    filas.sort((a, b) => {
      const x = valorCelda(a.cells[col]), y = valorCelda(b.cells[col]);
      if (x === '' || y === '') return x === '' ? (y === '' ? 0 : 1) : -1; // vacíos al final
      return (typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y), 'es')) * dir;
    });
    propio = true; tb.append(...filas);
  };
  ths.forEach((th, i) => {
    th.style.cursor = 'pointer';
    th.addEventListener('click', () => {
      if (col === i) dir = -dir;
      else { col = i; dir = th.classList.contains('num') ? -1 : 1; } // números de mayor a menor
      ths.forEach((h, j) => h.setAttribute('aria-sort', j === col ? (dir === 1 ? 'ascending' : 'descending') : 'none'));
      aplicar();
    });
  });
  // Si la tabla se vuelve a dibujar (otro filtro), se mantiene el orden elegido
  new MutationObserver(() => { if (propio) { propio = false; return; } if (col >= 0) aplicar(); }).observe(tb, { childList: true });
}

async function refrescarEmpleos({ contar = true } = {}) {
  const mio = ++turnoEmp;
  const { where, params } = filtroEmpleos();
  if (contar) {
    const [r] = await consulta(`SELECT count(*)::INTEGER AS n, count(*) FILTER (WHERE puntaje >= 60)::INTEGER AS afines,
        count(*) FILTER (WHERE coalesce(sueldo, '') <> '')::INTEGER AS con_sueldo,
        count(*) FILTER (WHERE visto >= CAST(? AS DATE) - 1)::INTEGER AS nuevos
      FROM avisos ${where}`, [hoyISO(), ...params]);
    if (mio !== turnoEmp) return;
    emp.total = r.n;
    $('e-resumen').replaceChildren(...[[r.n, 'empleos'], [r.afines, 'afines (60+)'], [r.nuevos, 'nuevos desde ayer'], [r.con_sueldo, 'con sueldo']]
      .map(([v, t]) => { const c = el('span', 'chip'); c.append(el('b', null, num(v)), document.createTextNode(' ' + t)); return c; }));
  }
  const filas = await consulta(`SELECT cargo, empresa, ubicacion, comuna, sueldo, portales, puntaje, url, rut_num, comuna_matriz_sii,
      CAST(visto AS VARCHAR) AS visto
    FROM avisos ${where}
    ORDER BY ${COLS_E[ordenE.col]} ${ordenE.dir} NULLS LAST, visto DESC, puntaje DESC NULLS LAST LIMIT ${POR_PAGINA} OFFSET ${emp.pagina * POR_PAGINA}`, params);
  if (mio !== turnoEmp) return;
  const tb = $('cuerpo-empleos');
  tb.replaceChildren(...filas.map((a) => {
    const tr = document.createElement('tr');
    tr.style.cursor = 'default';
    pildora(celda(tr, '', 'n'), a.puntaje);
    const tc = celda(tr, '');
    const u = seguro(a.url);
    if (u) { const l = document.createElement('a'); l.href = u; l.target = '_blank'; l.rel = 'noopener'; l.textContent = a.cargo; tc.appendChild(l); }
    else tc.textContent = a.cargo;
    const te = celda(tr, '');
    if (a.rut_num && a.comuna_matriz_sii) {
      const b = document.createElement('button'); b.type = 'button'; b.className = 'enlace-empresa'; b.textContent = a.empresa;
      b.title = 'Ver la ficha de la empresa en el SII'; b.onclick = () => abrirFicha(a.rut_num, a.comuna_matriz_sii);
      te.appendChild(b);
    } else te.textContent = a.empresa || 'Sin nombre';
    celda(tr, a.ubicacion || a.comuna); celda(tr, a.sueldo);
    celda(tr, (a.portales || '').split(', ').map((x) => NOMBRES_PORTAL[x] || x).join(', '));
    celda(tr, fecha(a.visto));
    return tr;
  }));
  if (!filas.length) {
    const tr = document.createElement('tr'); const td = document.createElement('td');
    td.colSpan = 7; td.className = 'nota'; td.textContent = 'Ningún empleo calza con estos filtros.'; tr.appendChild(td); tb.appendChild(tr);
  }
  const desde = emp.total ? emp.pagina * POR_PAGINA + 1 : 0;
  const hasta = Math.min(emp.total, (emp.pagina + 1) * POR_PAGINA);
  $('e-info').textContent = `${num(desde)}–${num(hasta)} de ${num(emp.total)}`;
  $('e-ant').disabled = emp.pagina === 0;
  $('e-sig').disabled = hasta >= emp.total;
}

async function iniciarEmpleos() {
  const portales = await consulta("SELECT DISTINCT unnest(string_split(portales, ', ')) AS p FROM avisos ORDER BY 1");
  opciones($('e-portal'), portales.map((r) => [r.p, NOMBRES_PORTAL[r.p] || r.p]), 'Todos');
  const busq = await consulta("SELECT DISTINCT unnest(string_split(busquedas, ', ')) AS b FROM avisos ORDER BY 1");
  opciones($('e-busqueda'), busq.map((r) => [r.b, r.b.replace(/-/g, ' ')]), 'Todas');
  const coms = await consulta(`SELECT comuna_sii, any_value(comuna) AS comuna, count(*)::INTEGER AS n FROM avisos
    WHERE comuna_sii IS NOT NULL GROUP BY comuna_sii ORDER BY comuna`);
  opciones($('e-comuna'), coms.map((r) => [r.comuna_sii, `${r.comuna} (${r.n})`]), 'Todas');
  const [u] = await consulta('SELECT CAST(max(visto_ultima) AS VARCHAR) AS f FROM avisos');
  $('empleos-actualizado').textContent = u.f ? `Última revisión de los portales: ${fecha(u.f)}` : '';
  const cambio = (k, v) => { emp[k] = v; emp.pagina = 0; refrescarEmpleos(); };
  let esperaE = null;
  $('e-texto').oninput = (e) => { clearTimeout(esperaE); esperaE = setTimeout(() => cambio('texto', e.target.value), 300); };
  $('e-dias').onchange = (e) => cambio('dias', +e.target.value);
  $('e-portal').onchange = (e) => cambio('portal', e.target.value);
  $('e-busqueda').onchange = (e) => cambio('busqueda', e.target.value);
  $('e-puntaje').onchange = (e) => cambio('puntaje', +e.target.value);
  $('e-comuna').onchange = (e) => cambio('comuna', e.target.value);
  $('e-sueldo').onchange = (e) => cambio('sueldo', e.target.checked);
  $('e-ant').onclick = () => { emp.pagina = Math.max(0, emp.pagina - 1); refrescarEmpleos({ contar: false }); };
  $('e-sig').onclick = () => { emp.pagina += 1; refrescarEmpleos({ contar: false }); };
  await refrescarEmpleos();
}

// --- Resumen de avisos, comparar comunas y empresas revisadas (las secciones del tablero) ---
const enlace = (href, txt) => { const a = el('a', null, txt); a.href = href; a.target = '_blank'; a.rel = 'noopener'; return a; };

async function dibujarResumenAvisos() {
  // Fechas calculadas en JS: current_date necesita la extensión icu, que no se sirve
  const hace = (n) => `DATE '${new Date(Date.now() - n * 864e5 - new Date().getTimezoneOffset() * 6e4).toISOString().slice(0, 10)}'`;
  const [t] = await consulta(`SELECT count(*)::INTEGER AS unicos,
      count(*) FILTER (WHERE visto >= ${hace(7)})::INTEGER AS nuevos7,
      count(*) FILTER (WHERE puntaje >= 60)::INTEGER AS afines,
      count(*) FILTER (WHERE portales LIKE '%,%')::INTEGER AS varios
    FROM avisos`);
  const k = $('ra-kpis'); k.replaceChildren();
  for (const [v, txt] of [[t.unicos, 'Avisos únicos'], [t.nuevos7, 'Nuevos (últimos 7 días)'],
                          [t.afines, 'Afines a tu perfil (60+)'], [t.varios, 'Publicados en 2 o más portales']]) {
    const d = el('div'); d.append(el('b', null, num(v)), el('span', null, txt)); k.append(d);
  }
  const dias = await consulta(`SELECT right(CAST(visto AS VARCHAR), 2) || '-' || substr(CAST(visto AS VARCHAR), 6, 2) AS t, count(*)::INTEGER AS v FROM avisos
    WHERE visto >= ${hace(30)} GROUP BY visto ORDER BY visto`);
  graficoColumnas($('g-dia'), dias);
  const uni = await consulta(`SELECT p AS t, count(*)::INTEGER AS v FROM
      (SELECT unnest(string_split(portales, ', ')) AS p FROM avisos) GROUP BY p ORDER BY v DESC`);
  const afinesPor = await consulta(`SELECT p AS t, count(*)::INTEGER AS v FROM
      (SELECT unnest(string_split(portales, ', ')) AS p FROM avisos WHERE puntaje >= 60) GROUP BY p`);
  const af = Object.fromEntries(afinesPor.map((r) => [r.t, r.v]));
  graficoBarras($('g-unicos-portal'), uni.map((r) => ({ t: NOMBRES_PORTAL[r.t] || r.t, v: r.v, v2: af[r.t] || 0 })));
  const por = await consulta(`SELECT p AS t, count(*)::INTEGER AS v FROM
      (SELECT unnest(string_split(portales, ', ')) AS p FROM avisos WHERE puntaje >= 60) GROUP BY p ORDER BY v DESC`);
  graficoBarras($('g-afines-portal'), por.map((r) => ({ t: NOMBRES_PORTAL[r.t] || r.t, v: r.v })),
    { color: 'linear-gradient(90deg, #36c48f, #8fe3bd)' });
}

let compTodas = false;
async function dibujarComparar() {
  const filas = await consulta(`SELECT c.comuna_sii, c.comuna, c.region, c.empresas::INTEGER AS empresas,
      c.grandes::INTEGER AS grandes, c.medianas::INTEGER AS medianas, c.pequenas::INTEGER AS pequenas,
      c.trab_grandes::INTEGER AS tg, c.trab_medianas::INTEGER AS tm, c.trab_pequenas::INTEGER AS tp, (c.grandes + c.medianas)::INTEGER AS mg,
      coalesce(a.n, 0)::INTEGER AS afines
    FROM comunas c LEFT JOIN (SELECT comuna_sii, count(*) AS n FROM avisos WHERE puntaje >= 60 GROUP BY 1) a USING (comuna_sii)
    ORDER BY mg DESC ${compTodas ? '' : 'LIMIT 25'}`);
  const tb = $('cuerpo-comparar'); tb.replaceChildren();
  for (const f of filas) {
    const tr = el('tr', 'clic'); tr.title = `Ver ${f.comuna}`;
    celda(tr, f.comuna); celda(tr, f.region);
    for (const v of [f.empresas, f.grandes, f.tg, f.medianas, f.tm, f.pequenas, f.tp, f.mg, f.afines]) celda(tr, num(v), 'num');
    tr.onclick = () => {
      estado.region = ''; $('f-region').value = ''; llenarComunas();
      $('f-comuna').value = f.comuna_sii; cambiar('comuna', f.comuna_sii);
      window.scrollTo({ top: 0, behavior: 'smooth' });
    };
    tb.append(tr);
  }
  $('b-comp-mas').textContent = compTodas ? 'Ver solo las 25 primeras' : 'Ver todas las comunas';
}

async function dibujarRevisadas() {
  const filas = await consulta(`SELECT r.razon_social, r.comuna,
      coalesce(nullif(r.plataforma, ''), 'No identificada') AS plataforma, r.sitio_web, r.pagina_empleos,
      r.fuente, r.confianza
    FROM revisadas r ORDER BY plataforma = 'No identificada', plataforma, r.razon_social`);
  const conteo = {};
  // Una empresa puede usar varias plataformas ("Indeed, Laborum"): se cuenta en cada una
  for (const f of filas) for (const p of f.plataforma.split(/,\s*/)) conteo[p] = (conteo[p] || 0) + 1;
  graficoBarras($('g-plataformas'), Object.entries(conteo).sort((a, b) => b[1] - a[1]).map(([t, v]) => ({ t, v })),
    { color: 'linear-gradient(90deg, #ffb020, #ffd27a)' });
  const con = filas.filter((f) => f.plataforma !== 'No identificada').length;
  const aMano = filas.filter((f) => f.fuente === 'A mano').length;
  $('rev-info').textContent = `${num(filas.length)} empresas revisadas (${num(aMano)} a mano y ${num(filas.length - aMano)} de forma automática entre las 100 con más trabajadores); ${num(con)} con plataforma identificada.`;
  const tb = $('cuerpo-revisadas'); tb.replaceChildren();
  for (const f of filas) {
    const tr = el('tr'); celda(tr, f.razon_social); celda(tr, f.comuna); celda(tr, f.plataforma);
    celda(tr, f.fuente === 'A mano' ? 'A mano' : `Automática · ${f.confianza}`);
    const td = celda(tr, '');
    const sitio = seguro(f.sitio_web && !/^https?:/i.test(f.sitio_web) ? `https://${f.sitio_web}` : f.sitio_web);
    const emp = seguro(f.pagina_empleos);
    if (sitio) td.append(enlace(sitio, 'Sitio'));
    if (emp) td.append(enlace(emp, 'Empleos'));
    tb.append(tr);
  }
}

async function iniciarTablero() {
  $('b-comp-mas').onclick = () => { compTodas = !compTodas; dibujarComparar(); };
  await Promise.all([dibujarResumenAvisos(), dibujarComparar(), dibujarRevisadas()]);
}

// ---------- Afinidad según el CV (todo en el navegador; el perfil queda en localStorage) ----------
const CLAVE_PERFIL = 'perfil-cv';
const lista = (s) => s.split(',').map((x) => x.trim()).filter(Boolean);

function mostrarPerfil(p) {
  $('cv-cargos').value = p.cargos.join(', ');
  $('cv-habilidades').value = p.habilidades.join(', ');
  $('cv-comuna').value = p.comuna || '';
  $('cv-alcance').value = p.alcance || 'region';
  $('cv-perfil').hidden = false;
}

async function leerCV(texto) {
  if (!texto.trim()) { $('cv-estado').textContent = 'No se encontró texto en el CV. Prueba pegándolo.'; return; }
  const p = extraerPerfil(texto, comunas);
  p.alcance = 'region';
  mostrarPerfil(p);
  $('cv-estado').textContent = `Encontramos ${p.cargos.length} cargos y ${p.habilidades.length} habilidades`
    + (p.anios ? `, ${p.anios} años de experiencia.` : '.');
  if (!p.cargos.length && !p.habilidades.length) $('cv-info').textContent = 'No reconocimos cargos ni habilidades: escríbelos tú en los campos de abajo.';
}

async function verMisAvisos() {
  const p = { cargos: lista($('cv-cargos').value), habilidades: lista($('cv-habilidades').value),
              comuna: $('cv-comuna').value, alcance: $('cv-alcance').value };
  p.region = comunas.find((c) => c.comuna_sii === p.comuna)?.region || '';
  try { localStorage.setItem(CLAVE_PERFIL, JSON.stringify(p)); } catch { /* modo privado: no se guarda */ }
  if (!p.cargos.length && !p.habilidades.length) { $('cv-info').textContent = 'Escribe al menos un cargo o una habilidad.'; return; }
  let filtro = 'true';
  if (p.alcance === 'comuna' && p.comuna) filtro = `a.comuna_sii = ${sqlTexto(p.comuna)}`;
  else if (p.alcance === 'region' && p.region) filtro = `c.region = ${sqlTexto(p.region)}`;
  $('cv-info').textContent = 'Buscando avisos…';
  const avisos = await consulta(`SELECT a.cargo, a.empresa, a.comuna, a.comuna_sii, c.region, a.portales, a.url, CAST(a.visto AS VARCHAR) AS visto
    FROM avisos a LEFT JOIN comunas c USING (comuna_sii) WHERE ${filtro}`);
  const filas = avisos.map((a) => ({ ...a, ...puntuar(p, a) })).filter((a) => a.puntaje >= 20)
    .sort((x, y) => y.puntaje - x.puntaje || String(y.visto).localeCompare(String(x.visto))).slice(0, 100);
  const donde = p.alcance === 'comuna' ? 'tu comuna' : p.alcance === 'region' ? (p.region ? `la región ${p.region}` : 'tu región') : 'todo Chile';
  $('cv-info').textContent = filas.length
    ? `${num(filas.length)} avisos afines en ${donde} (de ${num(avisos.length)} revisados; se muestran los 100 mejores).`
    : `No hay avisos afines en ${donde} entre ${num(avisos.length)} avisos. Prueba con «Todo Chile» o agrega cargos.`;
  const tb = $('cuerpo-cv'); tb.replaceChildren();
  for (const f of filas) {
    const tr = el('tr');
    pildora(celda(tr, '', 'num'), f.puntaje);
    const td = celda(tr, '');
    const u = seguro(f.url);
    if (u) td.append(enlace(u, f.cargo)); else td.textContent = f.cargo;
    celda(tr, f.empresa); celda(tr, f.comuna);
    celda(tr, String(f.portales || '').split(', ').map((x) => NOMBRES_PORTAL[x] || x).join(', '));
    celda(tr, fecha(f.visto));
    celda(tr, f.motivos.join(', '));
    tb.append(tr);
  }
  $('cv-resultado').hidden = !filas.length;
}

function iniciarCV() {
  opciones($('cv-comuna'), comunas.map((c) => [c.comuna_sii, c.comuna]).sort((a, b) => a[1].localeCompare(b[1], 'es')), 'Elige tu comuna');
  $('cv-subir').onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); $('cv-archivo').click(); } };
  $('cv-archivo').onchange = async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    $('cv-estado').textContent = 'Leyendo tu CV…';
    try {
      const texto = /\.pdf$/i.test(f.name) || f.type === 'application/pdf' ? await textoDePDF(f) : await f.text();
      await leerCV(texto);
    } catch (err) {
      console.error(err);
      $('cv-estado').textContent = 'No se pudo leer el archivo. Prueba pegando el texto del CV.';
    }
    e.target.value = '';
  };
  $('cv-leer').onclick = () => leerCV($('cv-texto').value);
  $('cv-perfil').onsubmit = (e) => { e.preventDefault(); verMisAvisos().catch((err) => { console.error(err); $('cv-info').textContent = 'Error al buscar avisos.'; }); };
  $('cv-borrar').onclick = () => {
    try { localStorage.removeItem(CLAVE_PERFIL); } catch { /* nada */ }
    $('cv-texto').value = ''; $('cv-perfil').hidden = true; $('cv-resultado').hidden = true;
    $('cv-info').textContent = ''; $('cv-estado').textContent = 'Perfil borrado de este navegador.';
  };
  let guardado = null;
  try { guardado = JSON.parse(localStorage.getItem(CLAVE_PERFIL) || 'null'); } catch { /* nada */ }
  if (guardado) { mostrarPerfil(guardado); $('cv-estado').textContent = 'Usando el perfil guardado en este navegador.'; verMisAvisos().catch(console.warn); }
}

// Cuenta regresiva hasta la próxima búsqueda diaria (datos/estado.json lo escribe el programador del contenedor)
let estadoBusqueda = null;
async function leerEstadoBusqueda() {
  try {
    const r = await fetch('datos/estado.json?t=' + Date.now(), { cache: 'no-store' });
    if (r.ok) estadoBusqueda = await r.json();
  } catch { /* sin estado no se muestra la cuenta */ }
  pintarCuenta();
}
function pintarCuenta() {
  const p = $('cuenta');
  if (!estadoBusqueda) { p.hidden = true; return; }
  p.hidden = false;
  const ultima = estadoBusqueda.ultima ? new Date(estadoBusqueda.ultima) : null;
  const txtUltima = ultima ? ` · Última: ${ultima.toLocaleString('es-CL', { dateStyle: 'short', timeStyle: 'short' })}` : '';
  if (estadoBusqueda.buscando || !estadoBusqueda.proxima) { p.textContent = 'Actualizando los avisos ahora…' + txtUltima; return; }
  const ms = new Date(estadoBusqueda.proxima) - Date.now();
  if (ms <= 0) { p.textContent = 'Actualizando los avisos ahora…' + txtUltima; return; }
  const s = Math.floor(ms / 1000), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), seg = s % 60;
  const dos = (n) => String(n).padStart(2, '0');
  p.textContent = `Próxima actualización de avisos en ${h} h ${dos(m)} min ${dos(seg)} s (todos los días a las 20:00)` + txtUltima;
}
function iniciarCuenta() {
  leerEstadoBusqueda();
  setInterval(pintarCuenta, 1000);
  setInterval(leerEstadoBusqueda, 60000);
}

// Pantalla de carga: muestra el paso actual hasta que la primera consulta termina
function carga(texto, avance) {
  $('carga-texto').textContent = texto;
  $('carga-avance').style.width = avance + '%';
}

async function main() {
  leerHash();
  carga('Descargando el motor de datos…', 15);
  try {
    await iniciar();
  } catch (e) {
    console.error(e);
    $('estado').textContent = 'No se pudo iniciar DuckDB: ' + e.message;
    carga('No se pudo cargar el panel. Revisa tu conexión y recarga la página.', 100);
    $('carga').classList.add('error');
    return;
  }
  carga('Leyendo comunas y rubros…', 70);
  comunas = await consulta('SELECT * FROM comunas');
  const regiones = [...new Set(comunas.map((c) => c.region).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'es'));
  opciones($('f-region'), regiones.map((r) => [r, r]), 'Todas');
  const rubros = await consulta(`SELECT rubro FROM read_parquet(${sqlTexto(urlDatos('rubros.parquet'))}) ORDER BY rubro`);
  opciones($('f-rubro'), rubros.map((r) => [r.rubro, r.rubro]), 'Todos');
  llenarComunas();
  carga('Buscando empresas…', 85);

  $('f-region').onchange = (e) => { estado.region = e.target.value; llenarComunas(); estado.comuna = $('f-comuna').value; cambiar('region', estado.region); };
  $('f-comuna').onchange = (e) => cambiar('comuna', e.target.value);
  $('f-tamano').onchange = (e) => cambiar('tamano', e.target.value);
  $('f-presencia').onchange = (e) => cambiar('presencia', e.target.value);
  $('f-rubro').onchange = (e) => cambiar('rubro', e.target.value);
  $('f-con-avisos').onchange = (e) => cambiar('conAvisos', e.target.checked);
  $('f-puntaje').onchange = (e) => { estado.puntaje = +e.target.value; refrescarAvisos(); };
  // Los dos buscadores (filtros y lista) comparten el mismo texto
  for (const id of ['f-texto', 'f-texto-lista']) $(id).oninput = (e) => { clearTimeout(espera); espera = setTimeout(() => cambiar('texto', e.target.value), 350); };
  $('b-ant').onclick = () => { estado.pagina = Math.max(0, estado.pagina - 1); refrescar({ todo: false }); };
  $('b-sig').onclick = () => { estado.pagina += 1; refrescar({ todo: false }); };
  $('b-csv').onclick = descargarCSV;
  $('ficha-cerrar').onclick = () => $('ficha').close();
  document.querySelectorAll('th[data-orden]').forEach((th) => th.addEventListener('click', () => {
    const o = th.dataset.orden;
    if (estado.orden === o) estado.dir = estado.dir === 'DESC' ? 'ASC' : 'DESC';
    else { estado.orden = o; estado.dir = o === 'razon_social' ? 'ASC' : 'DESC'; }
    estado.pagina = 0;
    refrescar({ todo: false });
  }));
  await refrescar();
  carga('Listo', 100);
  $('carga').classList.add('oculta');
  setTimeout(() => $('carga').remove(), 400);
  iniciarEmpleos().catch((e) => console.warn('empleos', e));
  iniciarCuenta();
  iniciarOrdenAvisos();
  iniciarOrdenEmpleos();
  for (const id of ['cuerpo-cv', 'cuerpo-comparar', 'cuerpo-revisadas']) ordenable(id);
  iniciarCV();
  iniciarTablero().catch((e) => console.warn('tablero', e));
}

main();
