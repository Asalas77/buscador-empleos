# Visor de empresas del SII

Página estática para explorar las 1,1 millones de empresas vigentes de la Nómina de personas jurídicas 2025
del SII, por comuna, cruzadas con los avisos de tu buscador y con las empresas revisadas a mano.
No tiene backend: DuckDB corre en el navegador (WebAssembly) y nginx solo sirve archivos.

## Cómo no se vuelve lento con un millón de filas

| Vista | Qué baja el navegador |
|---|---|
| Una comuna | Solo los grupos de filas de esa comuna dentro de `empresas.parquet` (42 MB), por peticiones HTTP Range. Lampa: unos 5 MB. |
| Todo Chile | `indice.parquet` (16 MB, una fila por empresa) en una sola petición, la primera vez; después filtra, busca y ordena en memoria. Los detalles de las 50 filas visibles se piden aparte. |
| Ficha | La fila de la empresa y sus sucursales (`sucursales.parquet`, ordenado por RUT). |
| Avisos y revisadas | `avisos.parquet` (0,3 MB) y `revisadas.parquet`, enteros. |

La lectura por rangos la hace la extensión `httpfs` de DuckDB. Las extensiones (`parquet` y `httpfs`) se
sirven desde el mismo contenedor (`vendor/extensions/`), así que la página no depende de extensions.duckdb.org.
DuckDB-WASM pide los rangos con `HEAD` + `Range`, y el servidor debe responder `206`: nginx lo hace.

## Datos

```
python construir_base_sii.py <carpeta con los .txt del SII>   # datos/sii/
python exportar_parquet.py <carpeta_sii> <empresas.xlsx>       # datos/avisos.parquet, empresas_revisadas.parquet
python generar_tablero.py                                      # datos/avisos_puntaje.parquet (puntaje de cada aviso)
python visor/preparar_datos.py                                 # visor/web/datos/*.parquet
```

`preparar_datos.py` cruza los avisos con las empresas por razón social normalizada (sin forma jurídica ni
tildes) y con la comuna que aparece en la ubicación del aviso. Los avisos confidenciales o de consultoras
quedan asociados a la consultora o sin empresa.

## Probar sin Docker

```
npm ci
npm run dev        # arma web/vendor/ y sirve en http://localhost:8080
```

## Contenedor (visor + buscador programado)

Un solo contenedor: nginx sirve la página y `buscador/programador.py` corre el buscador de portales una vez al
día (07:00 hora de Chile, cambiable con `HORA_BUSQUEDA`) y regenera `datos/avisos.parquet`. La base del
buscador queda en el volumen `buscador-datos`, así que sobrevive a reinicios y a reconstrucciones de la imagen.

Desde la carpeta `empleos/`:

```
python visor/preparar_datos.py
docker build -f visor/Dockerfile -t visor-empresas .
docker run -d --name visor-empresas --restart unless-stopped -p 8090:80 -v buscador-datos:/var/lib/buscador visor-empresas
docker logs -f visor-empresas        # ver las búsquedas
```

Al arrancar regenera los avisos desde el volumen y, si la última búsqueda tiene más de un día, busca de
inmediato. La construcción baja los paquetes de npm, las librerías de Python y las extensiones de DuckDB.
Si cambias `@duckdb/duckdb-wasm`, actualiza `DUCKDB_VERSION` en `copiar-vendor.mjs` y el `?v=` del import en `web/app.js`.
