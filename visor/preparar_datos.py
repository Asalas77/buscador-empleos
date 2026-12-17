"""Prepara los Parquet que lee el visor de empresas (DuckDB en el navegador).

Uso: python visor/preparar_datos.py   (después de construir_base_sii.py)

Lee datos/sii/ y escribe en visor/web/datos/:
  empresas.parquet    una fila por empresa vigente y comuna donde está (casa matriz o sucursal),
                      ordenada por comuna y trabajadores, en grupos de 10.000 filas
  sucursales.parquet  las sucursales vigentes, ordenadas por RUT (para la ficha de cada empresa)
  comunas.parquet     resumen por comuna: región y empresas por tamaño
  rubros.parquet      los rubros, para el filtro (así la página no recorre la tabla grande al abrir)
  indice.parquet      una fila por empresa (casa matriz), para filtrar y buscar en todo Chile en memoria
  avisos.parquet      los avisos de tu buscador con su puntaje, su comuna y la empresa del SII que los publica
  revisadas.parquet   las empresas revisadas a mano: sitio, página de empleos y plataforma de reclutamiento

Los avisos los arma avisos_visor.py directo desde avisos.db; las revisadas salen de datos/empresas_revisadas.parquet
(exportar_parquet.py).

El navegador lee estos archivos por partes (peticiones HTTP con Range): al elegir una comuna
DuckDB descarga solo los grupos de filas de esa comuna y solo las columnas que pide la consulta,
así que no hace falta bajar el millón de filas.
"""
import sys
from pathlib import Path

import duckdb

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parent))
sys.path.insert(0, str(AQUI))
from textos_sii import nombre_comuna, nombre_region, texto_sii  # noqa: E402

DATOS = AQUI.parent / "datos"
SII = DATOS / "sii"
OUT = AQUI / "web" / "datos"
OUT.mkdir(parents=True, exist_ok=True)

con = duckdb.connect()
for v in ("empresas_direccion", "presencia_comuna", "sucursales"):
    con.execute(f"CREATE VIEW {v} AS SELECT * FROM '{(SII / (v + '.parquet')).as_posix()}'")
for f in (nombre_comuna, texto_sii, nombre_region):
    con.create_function(f.__name__, f, ["VARCHAR"], "VARCHAR", side_effects=False)

# Los textos se limpian una vez por valor distinto (son pocos cientos), no por fila.
con.execute("""
CREATE TABLE t_comuna AS
  SELECT c AS sii, nombre_comuna(c) AS nombre FROM (
    SELECT DISTINCT comuna AS c FROM presencia_comuna UNION SELECT DISTINCT comuna FROM empresas_direccion
    UNION SELECT DISTINCT comuna_domicilio FROM empresas_direccion UNION SELECT DISTINCT comuna FROM sucursales)
  WHERE c IS NOT NULL""")
con.execute("""
CREATE TABLE t_texto AS
  SELECT t AS sii, texto_sii(t) AS nombre FROM (
    SELECT DISTINCT rubro AS t FROM empresas_direccion UNION SELECT DISTINCT subrubro FROM empresas_direccion
    UNION SELECT DISTINCT actividad FROM empresas_direccion UNION SELECT DISTINCT subtipo_contribuyente FROM empresas_direccion)
  WHERE t IS NOT NULL""")
con.execute("""
CREATE TABLE t_region AS
  SELECT r AS sii, nombre_region(r) AS nombre FROM (SELECT DISTINCT region AS r FROM empresas_direccion) WHERE r IS NOT NULL""")
# Región de cada comuna: la más frecuente entre sus casas matrices
con.execute("""
CREATE TABLE comuna_region AS
  SELECT comuna AS comuna_sii, mode(region) AS region_sii FROM empresas_direccion
  WHERE comuna IS NOT NULL AND comuna <> '' GROUP BY comuna""")

con.execute(f"""
COPY (
  WITH suc AS (  -- la sucursal vigente más reciente de cada empresa en cada comuna
    SELECT rut, comuna, arg_max(direccion, fecha) AS direccion, count(*) AS n
    FROM sucursales WHERE vigente GROUP BY rut, comuna)
  SELECT p.comuna AS comuna_sii, tc.nombre AS comuna, tr.nombre AS region,
         e.rut AS rut_num, e.rut_dv AS rut, e.razon_social, p.tipo AS presencia,
         tm.nombre AS casa_matriz,
         CASE WHEN p.tipo = 'Casa matriz' THEN e.direccion
              ELSE suc.direccion || CASE WHEN suc.n > 1 THEN ' (y ' || (suc.n - 1) || ' más)' ELSE '' END END AS direccion,
         CASE WHEN p.tipo = 'Sucursal' AND e.direccion IS NOT NULL THEN e.direccion || ', ' || coalesce(td.nombre, tm.nombre) END AS domicilio_matriz,
         coalesce(e.tamano, 'Sin información') AS tamano, split_part(e.tramo, ' (', 1) AS tramo, e.tramo_codigo,
         e.trabajadores, e.sucursales_vigentes AS sucursales, coalesce(suc.n, 0) AS sucursales_en_comuna,
         e.inicio_actividades AS inicio, ts.nombre AS tipo_sociedad, e.tramo_capital_positivo AS tramo_capital,
         tru.nombre AS rubro, tsu.nombre AS subrubro, ta.nombre AS actividad
  FROM presencia_comuna p
  JOIN empresas_direccion e USING (rut)
  LEFT JOIN suc ON suc.rut = p.rut AND suc.comuna = p.comuna
  LEFT JOIN t_comuna tc ON tc.sii = p.comuna
  LEFT JOIN t_comuna tm ON tm.sii = e.comuna
  LEFT JOIN t_comuna td ON td.sii = e.comuna_domicilio
  LEFT JOIN comuna_region cr ON cr.comuna_sii = p.comuna
  LEFT JOIN t_region tr ON tr.sii = cr.region_sii
  LEFT JOIN t_texto ts ON ts.sii = e.subtipo_contribuyente
  LEFT JOIN t_texto tru ON tru.sii = e.rubro
  LEFT JOIN t_texto tsu ON tsu.sii = e.subrubro
  LEFT JOIN t_texto ta ON ta.sii = e.actividad
  WHERE e.vigente AND p.comuna NOT IN ('', 'SIN COMUNA')
  ORDER BY p.comuna, e.trabajadores DESC NULLS LAST, e.tramo_codigo DESC NULLS LAST, e.razon_social
) TO '{(OUT / 'empresas.parquet').as_posix()}' (FORMAT parquet, COMPRESSION zstd, ROW_GROUP_SIZE 10000)""")

con.execute(f"""
COPY (
  SELECT s.rut AS rut_num, tc.nombre AS comuna, s.direccion, s.fecha
  FROM sucursales s JOIN empresas_direccion e USING (rut)
  LEFT JOIN t_comuna tc ON tc.sii = s.comuna
  WHERE s.vigente AND e.vigente
  ORDER BY s.rut, tc.nombre, s.direccion
) TO '{(OUT / 'sucursales.parquet').as_posix()}' (FORMAT parquet, COMPRESSION zstd, ROW_GROUP_SIZE 10000)""")

con.execute(f"""
COPY (
  SELECT comuna_sii, any_value(comuna) AS comuna, any_value(region) AS region,
         count(*) AS empresas,
         count(*) FILTER (WHERE presencia = 'Casa matriz') AS casas_matrices,
         count(*) FILTER (WHERE tamano = 'Grande') AS grandes,
         count(*) FILTER (WHERE tamano = 'Mediana') AS medianas,
         count(*) FILTER (WHERE tamano = 'Pequeña') AS pequenas,
         count(*) FILTER (WHERE tamano = 'Micro') AS micro,
         count(*) FILTER (WHERE tamano = 'Sin información') AS sin_informacion,
         coalesce(sum(trabajadores) FILTER (WHERE tamano = 'Grande'), 0) AS trab_grandes,
         coalesce(sum(trabajadores) FILTER (WHERE tamano = 'Mediana'), 0) AS trab_medianas,
         coalesce(sum(trabajadores) FILTER (WHERE tamano = 'Pequeña'), 0) AS trab_pequenas
  FROM '{(OUT / 'empresas.parquet').as_posix()}'
  GROUP BY comuna_sii ORDER BY region, comuna
) TO '{(OUT / 'comunas.parquet').as_posix()}' (FORMAT parquet, COMPRESSION zstd)""")

con.execute(f"""
COPY (SELECT rubro, count(*) AS empresas FROM '{(OUT / 'empresas.parquet').as_posix()}'
      WHERE rubro IS NOT NULL GROUP BY rubro ORDER BY rubro)
TO '{(OUT / 'rubros.parquet').as_posix()}' (FORMAT parquet, COMPRESSION zstd)""")

# Índice nacional: una fila por empresa (su casa matriz) con lo justo para filtrar, buscar y ordenar en todo Chile.
# La página lo baja entero una vez (una sola petición) y lo consulta en memoria; los detalles de las filas
# visibles los pide a empresas.parquet.
con.execute(f"""
COPY (
  SELECT rut_num::INTEGER AS rut_num, split_part(rut, '-', 2) AS dv, razon_social, comuna_sii, region, tamano,
         tramo_codigo::TINYINT AS tramo_codigo, trabajadores, inicio, rubro
  FROM '{(OUT / 'empresas.parquet').as_posix()}'
  WHERE presencia = 'Casa matriz'
  ORDER BY trabajadores DESC NULLS LAST, razon_social
) TO '{(OUT / 'indice.parquet').as_posix()}' (FORMAT parquet, COMPRESSION zstd, COMPRESSION_LEVEL 19, ROW_GROUP_SIZE 1000000)""")

# ---------- Cruce con lo recopilado antes: avisos del buscador y empresas revisadas ----------
# Los avisos salen directo de avisos.db (el mismo código que usa el programador diario del contenedor).
from avisos_visor import generar_avisos  # noqa: E402
n = generar_avisos(AQUI.parent / "avisos.db", AQUI.parent / "config.toml", OUT)
print(f"avisos: {n[0]}, con empresa del SII: {n[1]}, con comuna: {n[2]}")
# Revisadas a mano + revisadas automáticamente (revision/plataformas_top*.csv, confianza alta o media)
from revisadas_visor import generar_revisadas  # noqa: E402
print("revisadas:", generar_revisadas(DATOS / 'empresas_revisadas.parquet', OUT))

for f in sorted(OUT.glob("*.parquet")):
    n = con.execute(f"SELECT count(*) FROM '{f.as_posix()}'").fetchone()[0]
    g = con.execute(f"SELECT count(DISTINCT row_group_id) FROM parquet_metadata('{f.as_posix()}')").fetchone()[0]
    print(f"{f.name:20} {n:>9} filas  {g:>4} grupos  {f.stat().st_size / 1024 / 1024:6.1f} MB")
