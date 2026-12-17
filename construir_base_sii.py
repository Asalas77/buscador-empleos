"""Cruza la Nómina de empresas 2025 del SII con su Nómina de direcciones y guarda una base en Parquet.

Uso: python construir_base_sii.py <carpeta con PUB_EMPRESAS_PJ_2025.txt, PUB_NOM_DOMICILIO.txt y PUB_NOM_SUCURSAL.txt>
     (los .txt salen de descomprimir PUB_EMPRESAS_PJ_2025.zip y PUB_NOM_DIRECCIONES.zip de
      https://www.sii.cl/sobre_el_sii/nominapersonasjuridicas.html)

Escribe en datos/sii/:
  empresas.parquet           una fila por empresa (año comercial 2025), con tramo, tamaño y vigencia
  domicilios.parquet         todas las direcciones de casa matriz (vigentes y no vigentes)
  sucursales.parquet         todas las sucursales (vigentes y no vigentes)
  empresas_direccion.parquet empresas con su domicilio vigente más reciente y cuántas sucursales vigentes tienen
  presencia_comuna.parquet   una fila por empresa y comuna donde está (casa matriz o sucursal vigente)
y sii.duckdb, con vistas sobre esos archivos para consultarlos directo.
"""
import sys
from pathlib import Path

import duckdb

RAW = Path(sys.argv[1])
OUT = Path(__file__).parent / "datos" / "sii"
OUT.mkdir(parents=True, exist_ok=True)
con = duckdb.connect()


def txt(nombre):
    return f"read_csv('{(RAW / nombre).as_posix()}', delim='\t', quote='', header=true, all_varchar=true)"


def copia(nombre, sql):
    con.execute(f"COPY ({sql}) TO '{(OUT / nombre).as_posix()}' (FORMAT parquet, COMPRESSION zstd)")


NORM = "upper(strip_accents(trim({})))"

# Tramos de ventas del SII (UF al año)
con.execute("""
CREATE TABLE tramos AS SELECT * FROM (VALUES
  (1, 'Sin ventas o sin información', 'Sin información'),
  (2, 'Micro 1 (0,01-200 UF)', 'Micro'), (3, 'Micro 2 (200-600 UF)', 'Micro'), (4, 'Micro 3 (600-2.400 UF)', 'Micro'),
  (5, 'Pequeña 1 (2.400-5.000 UF)', 'Pequeña'), (6, 'Pequeña 2 (5.000-10.000 UF)', 'Pequeña'), (7, 'Pequeña 3 (10.000-25.000 UF)', 'Pequeña'),
  (8, 'Mediana 1 (25.000-50.000 UF)', 'Mediana'), (9, 'Mediana 2 (50.000-100.000 UF)', 'Mediana'),
  (10, 'Grande 1 (100.000-200.000 UF)', 'Grande'), (11, 'Grande 2 (200.000-600.000 UF)', 'Grande'),
  (12, 'Grande 3 (600.000-1.000.000 UF)', 'Grande'), (13, 'Grande 4 (más de 1.000.000 UF)', 'Grande')
) t(tramo_codigo, tramo, tamano)""")

copia("empresas.parquet", f"""
  SELECT TRY_CAST(e."RUT" AS BIGINT) AS rut, e."DV" AS dv,
         e."RUT" || '-' || e."DV" AS rut_dv,
         trim(e."Razón social") AS razon_social,
         TRY_CAST(e."Tramo según ventas" AS INTEGER) AS tramo_codigo, t.tramo, t.tamano,
         TRY_CAST(e."Número de trabajadores dependie" AS INTEGER) AS trabajadores,
         TRY_CAST(e."Fecha inicio de actividades vige" AS DATE) AS inicio_actividades,
         TRY_CAST(nullif(trim(e."Fecha término de giro"), '') AS DATE) AS termino_giro,
         nullif(trim(e."Fecha término de giro"), '') IS NULL AS vigente,
         e."Tipo de contribuyente" AS tipo_contribuyente, e."Subtipo de contribuyente" AS subtipo_contribuyente,
         e."Tramo capital propio positivo" AS tramo_capital_positivo,
         trim(e."Rubro económico") AS rubro, trim(e."Subrubro económico") AS subrubro,
         trim(e."Actividad económica") AS actividad,
         trim(e."Región") AS region, trim(e."Provincia") AS provincia,
         {NORM.format('e."Comuna"')} AS comuna,
         e."R_PRESUNTA" AS regimen
  FROM {txt('PUB_EMPRESAS_PJ_2025.txt')} e
  LEFT JOIN tramos t ON t.tramo_codigo = TRY_CAST(e."Tramo según ventas" AS INTEGER)""")

for nombre, archivo in (("domicilios.parquet", "PUB_NOM_DOMICILIO.txt"), ("sucursales.parquet", "PUB_NOM_SUCURSAL.txt")):
    copia(nombre, f"""
      SELECT TRY_CAST("RUT" AS BIGINT) AS rut, "DV" AS dv, "VIGENCIA" = 'S' AS vigente,
             TRY_CAST("FECHA" AS DATE) AS fecha, "TIPO_DIRECCION" AS tipo_direccion,
             trim(concat_ws(' ', nullif(trim("CALLE"), ''), nullif(trim("NUMERO"), ''),
                  CASE WHEN nullif(trim("BLOQUE"), '') IS NOT NULL THEN 'bloque ' || trim("BLOQUE") END,
                  CASE WHEN nullif(trim("DEPARTAMENTO"), '') IS NOT NULL THEN 'of./depto. ' || trim("DEPARTAMENTO") END)) AS direccion,
             nullif(trim("VILLA_POBLACION"), '') AS villa_poblacion, nullif(trim("CIUDAD"), '') AS ciudad,
             {NORM.format('"COMUNA"')} AS comuna, trim("REGION") AS region
      FROM {txt(archivo)}""")

con.execute(f"CREATE VIEW empresas AS SELECT * FROM '{(OUT / 'empresas.parquet').as_posix()}'")
con.execute(f"CREATE VIEW domicilios AS SELECT * FROM '{(OUT / 'domicilios.parquet').as_posix()}'")
con.execute(f"CREATE VIEW sucursales AS SELECT * FROM '{(OUT / 'sucursales.parquet').as_posix()}'")

copia("empresas_direccion.parquet", """
  WITH dom AS (
    SELECT rut, direccion, villa_poblacion, ciudad, comuna AS comuna_domicilio, fecha AS fecha_domicilio
    FROM domicilios WHERE vigente
    QUALIFY row_number() OVER (PARTITION BY rut ORDER BY fecha DESC NULLS LAST) = 1),
  suc AS (
    SELECT rut, count(*) AS sucursales_vigentes, string_agg(DISTINCT comuna, ', ' ORDER BY comuna) AS comunas_sucursales
    FROM sucursales WHERE vigente GROUP BY rut)
  SELECT e.*, dom.direccion, dom.villa_poblacion, dom.ciudad, dom.comuna_domicilio, dom.fecha_domicilio,
         coalesce(suc.sucursales_vigentes, 0) AS sucursales_vigentes, suc.comunas_sucursales
  FROM empresas e LEFT JOIN dom USING (rut) LEFT JOIN suc USING (rut)""")

# Presencia por comuna: la casa matriz manda sobre las sucursales de la misma comuna.
con.execute(f"""COPY (
  SELECT rut, comuna,
         CASE WHEN bool_or(tipo = 'Casa matriz') THEN 'Casa matriz' ELSE 'Sucursal' END AS tipo,
         count(*) FILTER (WHERE tipo = 'Sucursal') AS sucursales_en_comuna
  FROM (
    SELECT rut, coalesce(nullif(comuna, ''), 'SIN COMUNA') AS comuna, 'Casa matriz' AS tipo FROM empresas WHERE vigente
    UNION ALL
    SELECT s.rut, s.comuna, 'Sucursal' FROM sucursales s JOIN empresas e USING (rut) WHERE s.vigente AND e.vigente)
  GROUP BY rut, comuna) TO '{(OUT / 'presencia_comuna.parquet').as_posix()}' (FORMAT parquet, COMPRESSION zstd)""")

# Base DuckDB con vistas, para consultar directo: duckdb datos/sii/sii.duckdb
db = duckdb.connect(str(OUT / "sii.duckdb"))
for v in ("empresas", "domicilios", "sucursales", "empresas_direccion", "presencia_comuna"):
    db.execute(f"CREATE OR REPLACE VIEW {v} AS SELECT * FROM '{(OUT / (v + '.parquet')).as_posix()}'")
db.close()

for f in sorted(OUT.glob("*.parquet")):
    n = con.execute(f"SELECT count(*) FROM '{f.as_posix()}'").fetchone()[0]
    print(f"{f.name:28} {n:>9} filas  {f.stat().st_size/1024/1024:7.1f} MB")
