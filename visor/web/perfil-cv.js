// Perfil a partir de un CV y afinidad de cada aviso con ese perfil. Todo corre en el navegador:
// el CV no sale del equipo de la persona.
//
// Es una versión simple de avisos/perfil.py: aquí solo hay título y ubicación del aviso (la
// descripción no está en avisos.parquet), así que el puntaje sale del cargo y las habilidades
// que aparecen en el título, más la cercanía.

// Cargos frecuentes en Chile, de varios rubros. Se buscan en el CV y en el título del aviso.
export const CARGOS = [
  // TI
  'jefe de proyecto', 'project manager', 'jefe de desarrollo', 'jefe de ti', 'jefe de informatica', 'jefe de sistemas',
  'gerente de ti', 'subgerente de ti', 'desarrollador', 'programador', 'full stack', 'frontend', 'backend',
  'analista programador', 'analista de sistemas', 'analista de desarrollo', 'ingeniero de software', 'arquitecto de software',
  'administrador de sistemas', 'administrador de base de datos', 'dba', 'devops', 'soporte tecnico', 'soporte ti',
  'tecnico en informatica', 'analista qa', 'qa', 'tester', 'scrum master', 'product owner', 'analista de datos',
  'data scientist', 'data engineer', 'ingeniero de datos', 'consultor sap', 'analista funcional', 'lider tecnico', 'tech lead',
  // administración y finanzas
  'contador', 'asistente contable', 'analista contable', 'auditor', 'tesorero', 'analista financiero', 'controller',
  'asistente administrativo', 'administrativo', 'secretaria', 'recepcionista', 'analista de remuneraciones',
  'recursos humanos', 'reclutador', 'analista de personas', 'abogado', 'procurador',
  // comercial y atención
  'ejecutivo comercial', 'ejecutivo de ventas', 'vendedor', 'key account manager', 'ejecutivo de cuentas',
  'ejecutivo de atencion al cliente', 'teleoperador', 'cajero', 'community manager', 'disenador grafico', 'periodista',
  'analista de marketing', 'comprador', 'jefe de compras',
  // operaciones, logística y oficios
  'reponedor', 'bodeguero', 'jefe de bodega', 'operario', 'operador de grua horquilla', 'conductor', 'chofer',
  'despachador', 'supervisor', 'jefe de turno', 'prevencionista de riesgos', 'guardia de seguridad', 'electricista',
  'mecanico', 'soldador', 'gasfiter', 'tecnico electrico', 'maestro', 'jefe de obra', 'administrador de obra',
  'arquitecto', 'dibujante', 'topografo', 'ingeniero civil', 'ingeniero comercial', 'ingeniero industrial',
  // salud, educación y alimentación
  'enfermera', 'tecnico en enfermeria', 'tens', 'medico', 'kinesiologo', 'psicologo', 'nutricionista', 'quimico farmaceutico',
  'profesor', 'educadora de parvulos', 'asistente de parvulos', 'cocinero', 'ayudante de cocina', 'garzon', 'barista',
];

// Habilidades, herramientas y certificaciones.
export const HABILIDADES = [
  'sap', 'sap b1', 'sap business one', 'sap hana', 'abap', 'erp', 'crm', 'salesforce', 'excel', 'power bi', 'tableau',
  'sql', 'sql server', 'oracle', 'mysql', 'postgresql', 'mongodb', 'python', 'java', 'javascript', 'typescript',
  'react', 'angular', 'vue', 'node', 'nestjs', 'next.js', '.net', 'c#', 'php', 'laravel', 'django', 'html', 'css',
  'kotlin', 'swift', 'flutter', 'android', 'ios', 'go', 'aws', 'azure', 'gcp', 'docker', 'kubernetes', 'git', 'linux',
  'windows server', 'redes', 'scrum', 'agile', 'jira', 'itil', 'pmp', 'ms project', 'rpa', 'uipath', 'power apps',
  'autocad', 'revit', 'office', 'contabilidad', 'remuneraciones', 'tributaria', 'cobranza', 'facturacion', 'inventario',
  'logistica', 'wms', 'atencion al cliente', 'ventas', 'licencia clase b', 'licencia a2', 'licencia a4', 'licencia a5',
  'grua horquilla', 'os10', 'ingles', 'primeros auxilios', 'soldadura', 'electricidad', 'iso 9001', 'haccp',
  'manipulacion de alimentos', 'google ads', 'seo', 'photoshop', 'illustrator', 'figma',
];

// minúsculas, sin acentos, "/a" y signos sueltos fuera (igual que texto_busqueda en Python)
export function normalizar(t) {
  return String(t || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '')
    .replace(/\/(a|as|o|os)\b/g, '').replace(/[^a-z0-9.#+]+/g, ' ').replace(/\s+/g, ' ').trim();
}

const escapar = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const cachePatrones = new Map();
// "jefe de proyecto" calza con "jefe de proyectos"; "desarrollador" con "desarrolladora"
export function patron(termino) {
  const t = normalizar(termino);
  if (!cachePatrones.has(t)) {
    const cuerpo = t.split(' ').map(escapar).join('\\s+');
    // femenino y plural: desarrollador(a/es/as), abogado(a/s/as)
    const plural = /or$/.test(t) ? '(?:a|as|es)?' : /o$/.test(t) ? '(?:a|as|s)?' : /[a-z0-9]$/.test(t) ? '(?:e?s)?' : '';
    cachePatrones.set(t, new RegExp(`(?<![a-z0-9])${cuerpo}${plural}(?![a-z0-9])`, 'g'));
  }
  return cachePatrones.get(t);
}
const veces = (texto, termino) => (texto.match(patron(termino)) || []).length;

// Quita los términos contenidos en otro que también calzó ("sap" si ya está "sap business one")
function sinContenidos(lista) {
  return lista.filter((t) => !lista.some((o) => o !== t && o.includes(t)));
}

// Lee el CV (texto plano) y propone cargos, habilidades y comuna. La persona los corrige antes de usarlos.
export function extraerPerfil(textoCV, comunas) {
  const t = normalizar(textoCV);
  const contar = (lista) => lista.map((x) => [x, veces(t, x)]).filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1]).map(([x]) => x);
  const cargos = sinContenidos(contar(CARGOS)).slice(0, 5);
  const habilidades = sinContenidos(contar(HABILIDADES)).slice(0, 20);
  // La comuna que aparece antes en el CV suele ser la de la dirección (está en el encabezado)
  let comuna = '', pos = Infinity;
  for (const c of comunas) {
    const re = patron(c.comuna); re.lastIndex = 0;
    const m = re.exec(t);
    if (m && m.index < pos) { pos = m.index; comuna = c.comuna_sii; }
  }
  const anios = [...t.matchAll(/(\d{1,2})\s*(?:\+\s*)?anos? de experiencia/g)].map((m) => +m[1]).filter((n) => n < 50);
  return { cargos, habilidades, comuna, anios: anios.length ? Math.max(...anios) : null };
}

// Puntaje 0-100 de un aviso: cargo en el título 50, cada habilidad en el título 12 (hasta 3),
// misma comuna 15 o misma región 8. Devuelve también los motivos para mostrarlos.
export function puntuar(perfil, aviso) {
  const titulo = normalizar(aviso.cargo);
  const motivos = [];
  let puntos = 0;
  const cargo = perfil.cargos.find((c) => { const re = patron(c); re.lastIndex = 0; return re.test(titulo); });
  if (cargo) { puntos += 50; motivos.push(cargo); }
  const habs = perfil.habilidades.filter((h) => { const re = patron(h); re.lastIndex = 0; return re.test(titulo); });
  puntos += 12 * Math.min(habs.length, 3);
  motivos.push(...habs);
  if (perfil.comuna && aviso.comuna_sii === perfil.comuna) { puntos += 15; motivos.push('en tu comuna'); }
  else if (perfil.region && aviso.region === perfil.region) { puntos += 8; motivos.push('en tu región'); }
  return { puntaje: Math.min(100, puntos), motivos };
}

// Texto de un PDF con PDF.js, que se descarga solo cuando la persona elige un archivo.
export async function textoDePDF(archivo) {
  const pdfjs = await import('./vendor/pdf.min.mjs');
  pdfjs.GlobalWorkerOptions.workerSrc = new URL('vendor/pdf.worker.min.mjs', location.href).href;
  const doc = await pdfjs.getDocument({ data: new Uint8Array(await archivo.arrayBuffer()), isEvalSupported: false }).promise;
  const partes = [];
  for (let i = 1; i <= Math.min(doc.numPages, 10); i++) {
    const pagina = await doc.getPage(i);
    const c = await pagina.getTextContent();
    partes.push(c.items.map((x) => x.str).join(' '));
  }
  return partes.join('\n');
}
