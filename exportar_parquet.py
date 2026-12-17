"""Exporta lo recopilado a Parquet con DuckDB, para analizarlo o publicarlo en un tablero.

Uso: python exportar_parquet.py <carpeta_sii> <empresas.xlsx>
Genera en datos/:
  avisos.parquet             una fila por publicación (aviso en un portal), con su canónico
  corridas.parquet           cada consulta a un portal: leídos, nuevos, reposteos
  empresas_sii.parquet       medianas y grandes con casa matriz o sucursal en Lampa, Colina, Quilicura y Curicó
  empresas_revisadas.parquet las 50 empresas revisadas a mano (sitio, página de empleos, plataforma)
"""
import sys
from pathlib import Path

import duckdb

AQUI = Path(__file__).parent
SII, XLSX = Path(sys.argv[1]), Path(sys.argv[2])
OUT = AQUI / "datos"
OUT.mkdir(exist_ok=True)

con = duckdb.connect()
con.execute("INSTALL sqlite; LOAD sqlite;")
con.execute(f"ATTACH '{(AQUI / 'avisos.db').as_posix()}' AS a (TYPE sqlite, READ_ONLY)")

con.execute(f"""
COPY (
  SELECT p.id, p.canonico_id, p.portal, p.busqueda, p.titulo, p.empresa, p.ubicacion,
         p.sueldo, TRY_CAST(p.sueldo_clp AS BIGINT) AS sueldo_clp,
         TRY_CAST(p.publicado AS DATE) AS publicado,
         TRY_CAST(p.visto_primera AS TIMESTAMP) AS visto_primera,
         TRY_CAST(p.visto_ultima AS TIMESTAMP) AS visto_ultima,
         p.coincidencia, p.url,
         c.titulo AS titulo_canonico, c.empresa AS empresa_canonica,
         (SELECT count(*) FROM a.publicaciones q WHERE q.canonico_id = p.canonico_id) AS publicaciones_del_aviso
  FROM a.publicaciones p JOIN a.canonicos c ON c.id = p.canonico_id
) TO '{(OUT / 'avisos.parquet').as_posix()}' (FORMAT parquet, COMPRESSION zstd)
""")

con.execute(f"""
COPY (
  SELECT id, TRY_CAST(inicio AS TIMESTAMP) AS inicio, TRY_CAST(fin AS TIMESTAMP) AS fin,
         busqueda, portal, leidos, nuevos, reposteos, conocidos, error
  FROM a.corridas
) TO '{(OUT / 'corridas.parquet').as_posix()}' (FORMAT parquet, COMPRESSION zstd)
""")

csv = (SII / "empresas_filtradas.csv").as_posix()
con.execute(f"""
COPY (
  SELECT "RUT" AS rut, "Razón social" AS razon_social,
         "Comunas (matriz o sucursal)" AS comunas_zona, "Casa matriz" AS casa_matriz,
         CASE WHEN upper(strip_accents("Casa matriz")) IN ('LAMPA','COLINA','QUILICURA','CURICO')
              THEN 'Casa matriz en la zona' ELSE 'Sucursal en la zona' END AS presencia,
         "Tramo de ventas 2025 (SII)" AS tramo_ventas,
         split_part("Tramo de ventas 2025 (SII)", ' (', 1) AS tramo,
         CASE WHEN "Tramo de ventas 2025 (SII)" LIKE 'Grande%' THEN 'Grande' ELSE 'Mediana' END AS tamano,
         TRY_CAST("Trabajadores dependientes" AS INTEGER) AS trabajadores,
         "Rubro" AS rubro, "Actividad económica" AS actividad
  FROM read_csv('{csv}', header=true, all_varchar=true)
) TO '{(OUT / 'empresas_sii.parquet').as_posix()}' (FORMAT parquet, COMPRESSION zstd)
""")

# La hoja de empresas revisadas viene del Excel; DuckDB la lee con su extensión excel.
con.execute("INSTALL excel; LOAD excel;")
con.execute(f"""
COPY (
  SELECT "Razón social" AS razon_social, "RUT" AS rut, "Comuna(s) en la zona" AS comunas_zona,
         "Casa matriz" AS casa_matriz, "Giro (actividad SII)" AS actividad,
         "Tramo de ventas 2025 (SII)" AS tramo_ventas,
         TRY_CAST("Trabajadores dependientes (SII)" AS INTEGER) AS trabajadores,
         "Sitio web" AS sitio_web, "Página de empleos" AS pagina_empleos,
         "Plataforma de reclutamiento" AS plataforma,
         "Avisos vistos por tu buscador" AS avisos_vistos, "Notas" AS notas
  FROM read_xlsx('{XLSX.as_posix()}', sheet='Empresas investigadas', range='A4:L60', header=true)
  WHERE "Razón social" IS NOT NULL
) TO '{(OUT / 'empresas_revisadas.parquet').as_posix()}' (FORMAT parquet, COMPRESSION zstd)
""")

for f in sorted(OUT.glob("*.parquet")):
    n = con.execute(f"SELECT count(*) FROM '{f.as_posix()}'").fetchone()[0]
    print(f"{f.name:28} {n:>6} filas  {f.stat().st_size/1024:8.1f} KB")
