// Prepara web/vendor/: empaqueta DuckDB-WASM con esbuild, copia los .wasm y los workers, y baja las
// extensiones parquet y httpfs para servirlas desde el mismo contenedor (sin depender de extensions.duckdb.org).
// Uso: node copiar-vendor.mjs   (también lo corre el Dockerfile)
import { copyFileSync, existsSync, mkdirSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { build } from 'esbuild';

// Versión de DuckDB dentro de @duckdb/duckdb-wasm 1.32.0 (SELECT version()). Si cambias el paquete, cámbiala.
export const DUCKDB_VERSION = 'v1.4.3';
const EXTENSIONES = ['parquet', 'httpfs'];
const PLATAFORMAS = ['wasm_eh', 'wasm_mvp'];

const aqui = dirname(fileURLToPath(import.meta.url));
const destino = join(aqui, 'web', 'vendor');
const dist = join(aqui, 'node_modules', '@duckdb', 'duckdb-wasm', 'dist');
mkdirSync(destino, { recursive: true });

await build({
  entryPoints: [join(aqui, 'src', 'duckdb.js')],
  outfile: join(destino, 'duckdb.mjs'),
  bundle: true,
  format: 'esm',
  platform: 'browser',
  target: 'es2022',
  minify: true,
  legalComments: 'external',
});

for (const f of ['duckdb-mvp.wasm', 'duckdb-eh.wasm', 'duckdb-browser-mvp.worker.js', 'duckdb-browser-eh.worker.js']) {
  copyFileSync(join(dist, f), join(destino, f));
}

// PDF.js para leer el CV en el navegador (se carga solo si la persona sube un PDF)
const pdfjs = join(aqui, 'node_modules', 'pdfjs-dist', 'build');
for (const f of ['pdf.min.mjs', 'pdf.worker.min.mjs']) copyFileSync(join(pdfjs, f), join(destino, f));

// Extensiones oficiales (firmadas) en la misma estructura que el repositorio de DuckDB: <versión>/<plataforma>/<nombre>
for (const p of PLATAFORMAS) {
  const dir = join(destino, 'extensions', DUCKDB_VERSION, p);
  mkdirSync(dir, { recursive: true });
  for (const e of EXTENSIONES) {
    const archivo = join(dir, `${e}.duckdb_extension.wasm`);
    if (existsSync(archivo)) continue;
    const url = `https://extensions.duckdb.org/${DUCKDB_VERSION}/${p}/${e}.duckdb_extension.wasm`;
    const res = await fetch(url);
    if (!res.ok) throw new Error(`No se pudo bajar ${url}: ${res.status}`);
    writeFileSync(archivo, Buffer.from(await res.arrayBuffer()));
    console.log('bajada', `${p}/${e}`);
  }
}
console.log('web/vendor listo');
