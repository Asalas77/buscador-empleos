"""Arma web/datos/revisadas.parquet: las empresas revisadas a mano más las revisadas automáticamente
(revision/plataformas_top*.csv, solo las de confianza alta o media). Lo usa preparar_datos.py."""
from pathlib import Path

import duckdb

AQUI = Path(__file__).resolve().parent


def generar_revisadas(manual: Path, out: Path, revision: Path = AQUI.parent / "revision"):
    con = duckdb.connect()
    csvs = sorted(revision.glob("plataformas_top*.csv"))
    csvs = [c for c in csvs if not c.stem.endswith("_v1")]
    auto = "SELECT NULL::INTEGER rut_num, NULL razon_social, NULL sitio_web, NULL pagina_empleos, NULL plataforma, NULL avisos_vistos, NULL notas, NULL fuente, NULL confianza WHERE false"
    if csvs:
        lista = ", ".join(f"'{c.as_posix()}'" for c in csvs)
        auto = f"""SELECT TRY_CAST(split_part(rut, '-', 1) AS INTEGER) rut_num, razon_social,
              CASE WHEN sitio_web LIKE '%empleospublicos%' THEN NULL ELSE sitio_web END sitio_web, pagina_empleos, plataforma,
              avisos_portales avisos_vistos, nota notas,
              'Automática (' || coalesce(nullif(fuente, ''), 'web') || ')' fuente, confianza
            FROM read_csv([{lista}], all_varchar=true, union_by_name=true)
            WHERE confianza IN ('alta', 'media')"""
    indice = (out / "indice.parquet").as_posix()
    comunas = (out / "comunas.parquet").as_posix()
    con.execute(f"""
    COPY (
      WITH a_mano AS (
        SELECT TRY_CAST(replace(split_part(r.rut, '-', 1), '.', '') AS INTEGER) AS rut_num, r.razon_social,
               r.sitio_web, r.pagina_empleos, r.plataforma, r.avisos_vistos, r.notas, 'A mano' fuente, 'alta' confianza
        FROM '{manual.as_posix()}' r),
      auto AS ({auto}),
      todas AS (SELECT * FROM a_mano UNION ALL BY NAME
                SELECT * FROM auto WHERE rut_num NOT IN (SELECT rut_num FROM a_mano WHERE rut_num IS NOT NULL)
                QUALIFY row_number() OVER (PARTITION BY rut_num) = 1)
      SELECT t.*, c.comuna FROM todas t
      LEFT JOIN (SELECT rut_num, any_value(comuna_sii) AS comuna_sii FROM '{indice}' GROUP BY 1) i USING (rut_num)
      LEFT JOIN '{comunas}' c ON c.comuna_sii = i.comuna_sii  -- comuna de la casa matriz
    ) TO '{(out / "revisadas.tmp.parquet").as_posix()}' (FORMAT parquet, COMPRESSION zstd)""")
    (out / "revisadas.tmp.parquet").replace(out / "revisadas.parquet")
    return con.execute(f"SELECT fuente, count(*) FROM '{(out / 'revisadas.parquet').as_posix()}' GROUP BY 1").fetchall()


if __name__ == "__main__":
    print(generar_revisadas(AQUI.parent / "datos" / "empresas_revisadas.parquet", AQUI / "web" / "datos"))
