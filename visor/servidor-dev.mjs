// Servidor estático para probar el visor sin Docker. Soporta Range (también en HEAD, que DuckDB usa para leer por partes).
// Uso: node servidor-dev.mjs [puerto]   ->  http://localhost:8080
import { createReadStream, statSync } from 'node:fs';
import { createServer } from 'node:http';
import { dirname, extname, join, normalize, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const raiz = join(dirname(fileURLToPath(import.meta.url)), 'web');
const puerto = Number(process.argv[2] || 8080);
const tipos = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.mjs': 'text/javascript',
                '.css': 'text/css', '.wasm': 'application/wasm', '.parquet': 'application/octet-stream' };

createServer((req, res) => {
  let ruta;
  try { ruta = decodeURIComponent(new URL(req.url, 'http://x').pathname); } catch { res.writeHead(400).end(); return; }
  const archivo = normalize(join(raiz, ruta === '/' ? 'index.html' : ruta));
  if (archivo !== raiz && !archivo.startsWith(raiz + sep)) { res.writeHead(403).end(); return; }
  let st;
  try { st = statSync(archivo); if (!st.isFile()) throw new Error(); } catch { res.writeHead(404).end(); return; }
  const cab = { 'Content-Type': tipos[extname(archivo)] || 'application/octet-stream', 'Accept-Ranges': 'bytes', 'Cache-Control': 'no-cache' };
  const m = /^bytes=(\d+)-(\d*)$/.exec(req.headers.range || '');
  let ini = 0, fin = st.size - 1, codigo = 200;
  if (m) {
    ini = Number(m[1]); fin = m[2] ? Math.min(Number(m[2]), st.size - 1) : st.size - 1;
    if (ini > fin) { res.writeHead(416, { 'Content-Range': `bytes */${st.size}` }).end(); return; }
    codigo = 206; cab['Content-Range'] = `bytes ${ini}-${fin}/${st.size}`;
  }
  cab['Content-Length'] = fin - ini + 1;
  res.writeHead(codigo, cab);
  if (req.method === 'HEAD') { res.end(); return; }
  createReadStream(archivo, { start: ini, end: fin }).pipe(res);
}).listen(puerto, () => console.log(`Visor en http://localhost:${puerto}`));
