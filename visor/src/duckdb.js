// Punto de entrada que esbuild empaqueta en web/vendor/duckdb.mjs (DuckDB-WASM + Apache Arrow en un solo archivo).
import * as duckdb from '@duckdb/duckdb-wasm';

// Arranca DuckDB en un worker y deja cargadas las extensiones parquet y httpfs desde `base`extensions/.
// httpfs es la que lee los Parquet remotos por rangos (HTTP Range) en vez de bajarlos enteros.
export async function iniciarDuckDB(base) {
  const bundles = {
    mvp: { mainModule: base + 'duckdb-mvp.wasm', mainWorker: base + 'duckdb-browser-mvp.worker.js' },
    eh: { mainModule: base + 'duckdb-eh.wasm', mainWorker: base + 'duckdb-browser-eh.worker.js' },
  };
  const bundle = await duckdb.selectBundle(bundles);
  const worker = new Worker(bundle.mainWorker);
  const db = new duckdb.AsyncDuckDB(new duckdb.ConsoleLogger(duckdb.LogLevel.WARNING), worker);
  await db.instantiate(bundle.mainModule);
  const conn = await db.connect();
  const repo = (base + 'extensions').replace(/'/g, "''");
  await conn.query(`SET custom_extension_repository = '${repo}'`);
  await conn.query('LOAD parquet');
  await conn.query('LOAD httpfs');
  return { db, conn };
}
