"""Calcula con DuckDB, sobre los Parquet de datos/, las tablas del tablero de búsqueda de empleo.

Uso: python generar_tablero.py   (después de exportar_parquet.py)
Escribe datos/tablero/<id>.json como {rows, meta}; meta lleva este mismo código y la consulta.
"""
import json
import sys
import tomllib
from datetime import date, datetime
from pathlib import Path

import duckdb

AQUI = Path(__file__).parent
sys.path.insert(0, str(AQUI))
from avisos.perfil import Perfil  # noqa: E402  (el mismo puntaje que usa `python -m avisos ranking`)

D = AQUI / "datos"
OUT = D / "tablero"
OUT.mkdir(exist_ok=True)
CODIGO = Path(__file__).read_text(encoding="utf-8")
con = duckdb.connect()

# Puntaje de afinidad con tu perfil (config.toml) para cada aviso único.
perfil = Perfil(tomllib.load(open(AQUI / "config.toml", "rb")).get("perfil"))
filas = con.execute(f"""
  SELECT canonico_id, any_value(titulo_canonico), string_agg(DISTINCT coalesce(ubicacion, ''), ' '),
         string_agg(DISTINCT coalesce(sueldo, ''), ' ')
  FROM '{(D / 'avisos.parquet').as_posix()}' GROUP BY canonico_id
""").fetchall()
con.execute("INSTALL sqlite; LOAD sqlite;")
desc = dict(con.execute(f"""SELECT canonico_id, string_agg(coalesce(descripcion,''), ' ')
  FROM sqlite_scan('{(AQUI / 'avisos.db').as_posix()}', 'publicaciones') GROUP BY canonico_id""").fetchall())
puntajes = []
for cid, tit, ubi, _ in filas:
    pt, calza = perfil.evaluar(tit or "", desc.get(cid, ""), ubi or "")
    puntajes.append((cid, pt, ", ".join(calza)))
con.execute("CREATE TABLE puntaje (canonico_id BIGINT, puntaje INTEGER, calza VARCHAR)")
con.executemany("INSERT INTO puntaje VALUES (?, ?, ?)", puntajes)
# El visor de empresas (visor/preparar_datos.py) usa este mismo puntaje para cruzar avisos con empresas.
con.execute(f"COPY puntaje TO '{(D / 'avisos_puntaje.parquet').as_posix()}' (FORMAT parquet, COMPRESSION zstd)")
con.execute(f"CREATE VIEW avisos AS SELECT a.*, p.puntaje, p.calza FROM '{(D / 'avisos.parquet').as_posix()}' a JOIN puntaje p USING (canonico_id)")
SII = D / "sii"
for v in ("empresas", "empresas_direccion", "presencia_comuna", "sucursales"):
    con.execute(f"CREATE VIEW {v} AS SELECT * FROM '{(SII / (v + '.parquet')).as_posix()}'")
from textos_sii import nombre_comuna, nombre_region, texto_sii  # noqa: E402

for f in (nombre_comuna, texto_sii, nombre_region):
    con.create_function(f.__name__, f, ["VARCHAR"], "VARCHAR", side_effects=False)
# Comuna de cada aviso: la comuna del SII que aparece como palabras completas en su ubicación (la más larga gana)
con.execute("""CREATE TABLE comuna_aviso AS
  SELECT canonico_id, arg_max(c.comuna, length(c.comuna)) AS comuna
  FROM (SELECT canonico_id, ' ' || regexp_replace(upper(strip_accents(string_agg(DISTINCT coalesce(ubicacion, ''), ' '))), '[^A-Z ]', ' ', 'g') || ' ' AS u
        FROM avisos GROUP BY canonico_id) a
  JOIN (SELECT DISTINCT comuna FROM empresas WHERE comuna <> '') c ON contains(a.u, ' ' || c.comuna || ' ')
  GROUP BY canonico_id""")
con.execute(f"CREATE VIEW revisadas AS SELECT * FROM '{(D / 'empresas_revisadas.parquet').as_posix()}'")
con.execute(f"CREATE VIEW corridas AS SELECT * FROM '{(D / 'corridas.parquet').as_posix()}'")

CONSULTAS = {
    "avisos_portal": """
      SELECT portal,
             count(*) AS publicaciones,
             count(DISTINCT canonico_id) AS avisos_unicos,
             count(DISTINCT canonico_id) FILTER (WHERE visto_primera >= current_date - INTERVAL 7 DAY) AS nuevos_7_dias,
             count(DISTINCT canonico_id) FILTER (WHERE puntaje >= 60) AS afines_60
      FROM avisos GROUP BY portal ORDER BY avisos_unicos DESC""",
    "avisos_dia": """
      SELECT strftime(CAST(min_visto AS DATE), '%Y-%m-%d') AS fecha, count(*) AS avisos_nuevos,
             count(*) FILTER (WHERE puntaje >= 60) AS afines_60
      FROM (SELECT canonico_id, min(visto_primera) AS min_visto, max(puntaje) AS puntaje FROM avisos GROUP BY canonico_id)
      WHERE min_visto >= current_date - INTERVAL 60 DAY
      GROUP BY 1 ORDER BY 1""",
    "avisos_totales": """
      SELECT count(DISTINCT canonico_id) AS avisos_unicos,
             count(*) AS publicaciones,
             count(*) - count(DISTINCT canonico_id) AS repetidos_detectados,
             count(DISTINCT canonico_id) FILTER (WHERE visto_primera >= current_date - INTERVAL 7 DAY) AS nuevos_7_dias,
             count(DISTINCT canonico_id) FILTER (WHERE puntaje >= 60) AS afines_60,
             strftime(max(visto_ultima), '%Y-%m-%d %H:%M') AS ultima_revision
      FROM avisos""",
    "mejores_avisos": """
      SELECT canonico_id AS id, max(puntaje) AS puntaje, any_value(titulo_canonico) AS cargo,
             any_value(empresa_canonica) AS empresa, any_value(ubicacion) AS ubicacion,
             string_agg(DISTINCT portal, ', ') AS portales, max(sueldo) AS sueldo,
             strftime(CAST(min(visto_primera) AS DATE), '%Y-%m-%d') AS visto, min(url) AS url, any_value(calza) AS calza
      FROM avisos WHERE visto_primera >= current_date - INTERVAL 30 DAY
      GROUP BY canonico_id HAVING max(puntaje) >= 50
      ORDER BY puntaje DESC, visto DESC LIMIT 60""",
    "avisos_comuna": """
      SELECT a.canonico_id AS id, any_value(a.titulo_canonico) AS cargo, any_value(a.empresa) AS empresa,
             ca.comuna AS comuna_sii, nombre_comuna(ca.comuna) AS comuna,
             string_agg(DISTINCT a.portal, ', ') AS portales, max(a.puntaje) AS puntaje,
             strftime(CAST(min(a.visto_primera) AS DATE), '%Y-%m-%d') AS visto, min(a.url) AS url
      FROM avisos a JOIN comuna_aviso ca USING (canonico_id)
      GROUP BY a.canonico_id, ca.comuna ORDER BY puntaje DESC, visto DESC""",
    "comunas": """
      SELECT e.comuna AS comuna_sii, nombre_comuna(e.comuna) AS comuna, nombre_region(any_value(e.region)) AS region,
             count(*) AS empresas,
             count(*) FILTER (WHERE tamano = 'Grande') AS grandes,
             count(*) FILTER (WHERE tamano = 'Mediana') AS medianas,
             count(*) FILTER (WHERE tamano = 'Pequeña') AS pequenas,
             count(*) FILTER (WHERE tamano = 'Micro') AS micro,
             count(*) FILTER (WHERE tamano = 'Sin información') AS sin_informacion,
             coalesce(sum(trabajadores), 0) AS trabajadores,
             coalesce(sum(trabajadores) FILTER (WHERE tamano IN ('Mediana','Grande')), 0) AS trabajadores_medianas_grandes,
             any_value(s.con_sucursal) AS medianas_grandes_con_sucursal
      FROM empresas e
      LEFT JOIN (SELECT p.comuna, count(*) AS con_sucursal FROM presencia_comuna p JOIN empresas x USING (rut)
                 WHERE p.tipo = 'Sucursal' AND x.tamano IN ('Mediana','Grande') GROUP BY p.comuna) s ON s.comuna = e.comuna
      WHERE e.vigente AND e.comuna <> ''
      GROUP BY e.comuna ORDER BY empresas DESC""",
    "comuna_rubro": """
      SELECT comuna AS comuna_sii, texto_sii(rubro) AS rubro, count(*) AS empresas,
             count(*) FILTER (WHERE tamano IN ('Mediana','Grande')) AS medianas_grandes,
             coalesce(sum(trabajadores), 0) AS trabajadores
      FROM empresas WHERE vigente AND comuna <> '' AND rubro IS NOT NULL
      GROUP BY comuna, 2 ORDER BY comuna, empresas DESC""",
    "comuna_empresas": """
      -- Lampa, Colina, Quilicura y Curicó: todas las empresas vigentes (casa matriz o sucursal), de todo tamaño.
      -- Las demás comunas: las 50 medianas y grandes con más trabajadores.
      WITH suc AS (  -- la sucursal vigente más reciente de cada empresa en cada comuna
        SELECT rut, comuna, arg_max(direccion, fecha) AS direccion, count(*) AS n
        FROM sucursales WHERE vigente GROUP BY rut, comuna),
      base AS (
        SELECT p.comuna AS comuna_sii, e.rut_dv AS rut, e.razon_social, p.tipo AS presencia,
               nombre_comuna(e.comuna) AS casa_matriz,
               CASE WHEN p.tipo = 'Casa matriz' THEN e.direccion
                    ELSE suc.direccion || CASE WHEN suc.n > 1 THEN ' (y ' || (suc.n - 1) || ' más)' ELSE '' END END AS direccion,
               CASE WHEN p.tipo = 'Sucursal' AND e.direccion IS NOT NULL THEN e.direccion || ', ' || nombre_comuna(e.comuna_domicilio) END AS domicilio_matriz,
               e.tamano, split_part(e.tramo, ' (', 1) AS tramo, e.trabajadores, e.sucursales_vigentes AS sucursales,
               strftime(e.inicio_actividades, '%Y-%m-%d') AS inicio,
               texto_sii(e.subtipo_contribuyente) AS tipo_sociedad, e.tramo_capital_positivo AS tramo_capital,
               texto_sii(e.rubro) AS rubro, texto_sii(e.subrubro) AS subrubro, texto_sii(e.actividad) AS actividad,
               CASE WHEN e.comunas_sucursales IS NOT NULL THEN
                 array_to_string(list_transform(string_split(e.comunas_sucursales, ', ')[1:20], lambda x: nombre_comuna(x)), ', ')
                 || CASE WHEN len(string_split(e.comunas_sucursales, ', ')) > 20
                         THEN ' y ' || (len(string_split(e.comunas_sucursales, ', ')) - 20) || ' más' ELSE '' END END AS comunas_sucursales,
               row_number() OVER (PARTITION BY p.comuna ORDER BY e.trabajadores DESC NULLS LAST, e.tramo_codigo DESC NULLS LAST, e.razon_social) AS orden
        FROM presencia_comuna p JOIN empresas_direccion e USING (rut)
        LEFT JOIN suc ON suc.rut = p.rut AND suc.comuna = p.comuna
        WHERE e.vigente AND p.comuna NOT IN ('', 'SIN COMUNA')
          AND (p.comuna IN ('LAMPA', 'COLINA', 'QUILICURA', 'CURICO') OR e.tamano IN ('Mediana', 'Grande')))
      SELECT * EXCLUDE (orden) FROM base
      WHERE comuna_sii IN ('LAMPA', 'COLINA', 'QUILICURA', 'CURICO') OR orden <= 50
      ORDER BY comuna_sii, orden""",
    "revision_totales": """
      SELECT count(*) AS revisadas, count(*) FILTER (WHERE plataforma <> 'No identificada') AS con_plataforma FROM revisadas""",
    "plataformas": """
      SELECT plataforma, count(*) AS empresas
      FROM (SELECT trim(unnest(string_split(regexp_replace(plataforma, 'Buk / Luk', 'Buk'), ','))) AS plataforma FROM revisadas)
      GROUP BY plataforma ORDER BY empresas DESC, plataforma""",
    "empresas_revisadas": """
      SELECT razon_social, casa_matriz, comunas_zona, actividad, tramo_ventas, trabajadores,
             plataforma, pagina_empleos, sitio_web, avisos_vistos, notas
      FROM revisadas ORDER BY trabajadores DESC""",
}

# Datasets grandes: estas columnas se guardan como índice a una lista de textos.
COMPACTOS = {"comuna_empresas": ["comuna_sii", "presencia", "casa_matriz", "tamano", "tramo", "tipo_sociedad",
                                 "tramo_capital", "rubro", "subrubro", "actividad", "domicilio_matriz", "comunas_sucursales"]}


def limpio(v):
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


for nombre, sql in CONSULTAS.items():
    res = con.execute(sql)
    cols = [c[0] for c in res.description]
    rows = [{c: limpio(v) for c, v in zip(cols, r)} for r in res.fetchall()]
    meta = [
        {"label": "generar_tablero.py", "value": CODIGO, "type": "code", "lang": "python"},
        {"label": "Consulta DuckDB", "value": sql.strip(), "type": "code", "lang": "sql"},
        {"label": "Entrada", "value": "avisos.parquet y empresas_revisadas.parquet (exportar_parquet.py); sii/empresas.parquet, sii/empresas_direccion.parquet, sii/presencia_comuna.parquet y sii/sucursales.parquet (construir_base_sii.py, SII año comercial 2025)"},
        {"label": "Generado", "value": datetime.now().strftime("%Y-%m-%d %H:%M")},
    ]
    if nombre in COMPACTOS:
        dicc, data = {}, []
        for c in COMPACTOS[nombre]:
            dicc[c] = sorted({r[c] for r in rows if r[c] is not None})
        idx = {c: {v: i for i, v in enumerate(vs)} for c, vs in dicc.items()}
        data = [[(idx[c][r[c]] if c in idx and r[c] is not None else r[c]) for c in cols] for r in rows]
        meta.append({"label": "Formato", "value": "Las columnas de dicts guardan un índice a su lista de textos; el loader del tablero lo convierte en filas."})
        cuerpo = {"columns": cols, "dicts": dicc, "data": data, "meta": meta}
    else:
        cuerpo = {"rows": rows, "columns": cols, "meta": meta}
    (OUT / f"{nombre}.json").write_text(json.dumps(cuerpo, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{nombre:20} {len(rows):5} filas  {(OUT / f'{nombre}.json').stat().st_size/1024:8.1f} KB")
