"""Arma avisos.parquet del visor directo desde la base del buscador (avisos.db).

Una fila por aviso único con su puntaje de afinidad ([perfil] de config.toml), la comuna que nombra su
ubicación y la empresa del SII que lo publica (por razón social normalizada). Lo usan
visor/preparar_datos.py y el programador diario del contenedor (visor/buscador/actualizar.py).

Necesita, en la carpeta de datos del visor, comunas.parquet e indice.parquet (los arma preparar_datos.py).
"""
import os
import tomllib
from pathlib import Path

import duckdb

from avisos.perfil import Perfil

NOMBRE_BASE = r"""
CREATE OR REPLACE MACRO nombre_base(x) AS trim(regexp_replace(regexp_replace(regexp_replace(
  upper(strip_accents(coalesce(x, ''))), '[^A-Z0-9 ]', ' ', 'g'),
  '\b(S A|SA|SPA|S P A|LTDA|LIMITADA|EIRL|E I R L|SOCIEDAD|ANONIMA|CERRADA|ABIERTA|POR ACCIONES|CIA|COMPANIA|Y|DE|DEL|LA|EL|LOS|LAS|CHILE)\b',
  ' ', 'g'), '\s+', ' ', 'g'))"""


def generar_avisos(base_datos: Path, config: Path, datos: Path) -> tuple[int, int, int]:
    """Escribe datos/avisos.parquet (reemplazo atómico). Devuelve (avisos, con empresa, con comuna)."""
    base, datos = Path(base_datos), Path(datos)
    perfil = Perfil(tomllib.load(open(config, "rb")).get("perfil"))
    con = duckdb.connect()
    con.execute("INSTALL sqlite; LOAD sqlite;")
    con.execute(f"ATTACH '{base.as_posix()}' AS a (TYPE sqlite, READ_ONLY)")
    con.execute(NOMBRE_BASE)

    # Puntaje de afinidad de cada aviso único: el mismo de `python -m avisos ranking`
    filas = con.execute("""
      SELECT p.canonico_id, any_value(c.titulo), string_agg(DISTINCT coalesce(p.ubicacion, ''), ' '),
             string_agg(coalesce(p.descripcion, ''), ' ')
      FROM a.publicaciones p JOIN a.canonicos c ON c.id = p.canonico_id GROUP BY p.canonico_id""").fetchall()
    puntajes = []
    for cid, tit, ubi, desc in filas:
        pt, calza = perfil.evaluar(tit or "", desc or "", ubi or "")
        puntajes.append((cid, pt, ", ".join(calza)))
    con.execute("CREATE TABLE puntaje (canonico_id BIGINT, puntaje INTEGER, calza VARCHAR)")
    con.executemany("INSERT INTO puntaje VALUES (?, ?, ?)", puntajes)

    con.execute("""
      CREATE TABLE avisos_base AS
      SELECT p.canonico_id AS id, any_value(c.titulo) AS cargo, coalesce(any_value(c.empresa), any_value(p.empresa)) AS empresa,
             string_agg(DISTINCT p.portal, ', ' ORDER BY p.portal) AS portales,
             string_agg(DISTINCT p.busqueda, ', ' ORDER BY p.busqueda) AS busquedas,
             any_value(p.ubicacion) AS ubicacion,
             max(pu.puntaje) AS puntaje, any_value(pu.calza) AS calza, max(p.sueldo) AS sueldo,
             CAST(min(TRY_CAST(p.visto_primera AS TIMESTAMP)) AS DATE) AS visto,
             CAST(max(TRY_CAST(p.visto_ultima AS TIMESTAMP)) AS DATE) AS visto_ultima, min(p.url) AS url,
             ' ' || regexp_replace(upper(strip_accents(string_agg(DISTINCT coalesce(p.ubicacion, ''), ' '))), '[^A-Z ]', ' ', 'g') || ' ' AS u
      FROM a.publicaciones p JOIN a.canonicos c ON c.id = p.canonico_id
      LEFT JOIN puntaje pu ON pu.canonico_id = p.canonico_id
      GROUP BY p.canonico_id""")
    comunas = (datos / "comunas.parquet").as_posix()
    indice = (datos / "indice.parquet").as_posix()
    # Comuna del aviso: la comuna del SII que aparece como palabras completas en la ubicación (la más larga gana)
    con.execute(f"""
      CREATE TABLE aviso_comuna AS
      SELECT a.id, arg_max(c.comuna_sii, length(c.comuna_sii)) AS comuna_sii
      FROM avisos_base a JOIN '{comunas}' c ON contains(a.u, ' ' || c.comuna_sii || ' ')
      GROUP BY a.id""")
    # Empresa del SII con la misma razón social normalizada (si hay varias, la con más trabajadores)
    con.execute(f"""
      CREATE TABLE empresa_nombre AS
      SELECT nombre_base(razon_social) AS nb, arg_max(rut_num, coalesce(trabajadores, 0)) AS rut_num,
             arg_max(comuna_sii, coalesce(trabajadores, 0)) AS comuna_matriz_sii
      FROM '{indice}' GROUP BY 1 HAVING length(nb) >= 3""")

    tmp = datos / "avisos.tmp.parquet"
    con.execute(f"""
      COPY (
        SELECT a.id, a.cargo, a.empresa, a.portales, a.busquedas, a.ubicacion, a.puntaje, a.calza, a.sueldo,
               a.visto, a.visto_ultima, a.url, ac.comuna_sii, c.comuna, en.rut_num, en.comuna_matriz_sii
        FROM avisos_base a
        LEFT JOIN aviso_comuna ac USING (id)
        LEFT JOIN '{comunas}' c ON c.comuna_sii = ac.comuna_sii
        LEFT JOIN empresa_nombre en ON en.nb = nombre_base(a.empresa) AND a.empresa IS NOT NULL
        ORDER BY a.puntaje DESC NULLS LAST, a.visto DESC
      ) TO '{tmp.as_posix()}' (FORMAT parquet, COMPRESSION zstd)""")
    n = con.execute(f"SELECT count(*), count(rut_num), count(comuna_sii) FROM read_parquet('{tmp.as_posix()}')").fetchone()
    con.close()
    os.replace(tmp, datos / "avisos.parquet")  # nginx nunca sirve un archivo a medio escribir
    return n
