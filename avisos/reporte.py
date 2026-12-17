"""Bandeja de novedades en HTML: solo avisos nuevos; los reposteos van aparte y plegados."""

from datetime import datetime
from html import escape


ALTA, MEDIA = 60, 30  # cortes de afinidad con el perfil


def datos(conn, dias: int | None = None, perfil=None, orden: str = "afinidad", busqueda: str | None = None):
    """Avisos nuevos y reposteos pendientes de reportar (o de los últimos `dias`, si se indica).

    Cada aviso nuevo viene como (canónico, publicaciones, afinidad); afinidad es
    (puntaje, términos que calzaron) o None si no hay [perfil] configurado. Con perfil, los
    más afines van primero; sin perfil, los más recientes.
    """
    if busqueda:  # todo lo que trajo esa búsqueda (en los últimos `dias`, si se indica); no hay reposteos aparte
        filtro_c = "c.id IN (SELECT canonico_id FROM publicaciones WHERE busqueda = ?)"
        params = (busqueda,)
        if dias is not None:
            filtro_c += " AND c.creado >= datetime('now', 'localtime', ?)"
            params += (f"-{dias} days",)
        filtro_r = "0"
    elif dias is None:
        filtro_c = "c.reportado = 0"
        # un reposteo de un aviso que también es nuevo en esta tanda ya sale en su tarjeta
        filtro_r = "p.reportado = 0 AND c.reportado = 1"
        params = ()
    else:
        filtro_c = "c.creado >= datetime('now', 'localtime', ?)"
        filtro_r = "p.visto_primera >= datetime('now', 'localtime', ?) AND c.creado < p.visto_primera"
        params = (f"-{dias} days",)

    canonicos = conn.execute(
        f"""SELECT c.*, o.titulo AS posible_titulo FROM canonicos c
            LEFT JOIN canonicos o ON o.id = c.posible_de
            WHERE {filtro_c}""",
        params,
    ).fetchall()
    pubs: dict[int, list] = {}
    if canonicos:
        ids = [c["id"] for c in canonicos]
        for p in conn.execute(
            f"SELECT * FROM publicaciones WHERE canonico_id IN ({','.join('?' * len(ids))}) ORDER BY id", ids
        ):
            pubs.setdefault(p["canonico_id"], []).append(p)

    def afinidad(publicaciones):
        if not perfil:
            return None
        return max(
            (perfil.evaluar(p["titulo"], p["descripcion"] or "", p["ubicacion"] or "") for p in publicaciones),
            key=lambda puntaje_motivos: puntaje_motivos[0],
            default=(0, []),
        )

    nuevos = [(c, pubs.get(c["id"], []), afinidad(pubs.get(c["id"], []))) for c in canonicos]
    def fecha(n):
        return max((p["publicado"] or "" for p in n[1]), default="") or (n[0]["creado"] or "")

    def puntaje(n):
        return n[2][0] if n[2] else 0

    if orden == "fecha":  # más recientes primero; dentro del mismo día, los más afines
        nuevos.sort(key=lambda n: (fecha(n)[:10], puntaje(n), n[0]["id"]), reverse=True)
    else:
        nuevos.sort(key=lambda n: (puntaje(n), fecha(n), n[0]["id"]), reverse=True)

    reposteos = conn.execute(
        f"""SELECT p.*, c.creado AS visto_desde,
                   (SELECT COUNT(*) FROM publicaciones x WHERE x.canonico_id = p.canonico_id) AS veces
            FROM publicaciones p JOIN canonicos c ON c.id = p.canonico_id
            WHERE {filtro_r} AND p.coincidencia IN ('huella', 'similar')
            ORDER BY p.id DESC""",
        () if busqueda else params,
    ).fetchall()
    return nuevos, reposteos


def marcar_reportado(conn):
    conn.execute("UPDATE canonicos SET reportado = 1 WHERE reportado = 0")
    conn.execute("UPDATE publicaciones SET reportado = 1 WHERE reportado = 0")


def _fecha(iso: str | None) -> str:
    return f"{iso[8:10]}/{iso[5:7]}" if iso and len(iso) >= 10 else ""


def _nivel(puntaje: int) -> str:
    return "alta" if puntaje >= ALTA else "media" if puntaje >= MEDIA else "baja"


def _tarjeta(c, pubs, afinidad=None) -> str:
    principal = pubs[-1] if pubs else None
    url = principal["url"] if principal else "#"
    sueldo = next((p["sueldo"] for p in pubs if p["sueldo"]), "")
    descripcion = next((p["descripcion"] for p in reversed(pubs) if p["descripcion"]), "")
    fecha = _fecha(max((p["publicado"] or "" for p in pubs), default=""))
    meta = " · ".join(escape(x) for x in (c["empresa"] or "Empresa confidencial", c["ubicacion"], sueldo) if x)
    portales = " ".join(
        f'<a class="portal" href="{escape(p["url"])}" target="_blank" rel="noopener">{escape(p["portal"])}</a>'
        for p in pubs
    )
    extra = ""
    if len(pubs) > 1:
        n_portales = len({p["portal"] for p in pubs})
        extra = f'<span class="veces">{len(pubs)} publicaciones en {n_portales} portal{"es" if n_portales > 1 else ""}</span>'
    nota = ""
    if c["posible_de"]:
        nota = (
            f'<p class="nota">¿Es el mismo que <a href="#c{c["posible_de"]}">#{c["posible_de"]}</a> '
            f'«{escape(c["posible_titulo"] or "")}»? Si lo es: '
            f'<code>python -m avisos unir {c["posible_de"]} {c["id"]}</code></p>'
        )
    desc = escape(descripcion[:280]) + ("…" if len(descripcion) > 280 else "")
    insignia = calza = ""
    if afinidad is not None:
        puntaje, motivos = afinidad
        insignia = f'<span class="afinidad {_nivel(puntaje)}" title="Afinidad con tu perfil">{puntaje}</span>'
        if motivos:
            calza = f'<p class="calza">Calza: {escape(" · ".join(motivos))}</p>'
    return f"""
    <article class="aviso" id="c{c['id']}">
      <h2>{insignia}<a href="{escape(url)}" target="_blank" rel="noopener">{escape(c['titulo'])}</a></h2>
      <p class="meta">{meta}</p>
      <p class="fila">{portales} {extra} <span class="fecha">{fecha}</span> <span class="id">#{c['id']}</span></p>
      {calza}
      {nota}
      {f'<p class="desc">{desc}</p>' if desc else ''}
    </article>"""


def _fila_reposteo(p) -> str:
    return f"""
      <tr>
        <td><a href="{escape(p['url'])}" target="_blank" rel="noopener">{escape(p['titulo'])}</a></td>
        <td>{escape(p['empresa'] or '—')}</td>
        <td>{escape(p['portal'])}</td>
        <td>visto desde {_fecha(p['visto_desde'])}</td>
        <td class="num">{p['veces']}×</td>
      </tr>"""


def html(nuevos, reposteos, generado: datetime) -> str:
    tarjetas = "".join(_tarjeta(c, pubs, af) for c, pubs, af in nuevos) or '<p class="vacio">No hay avisos nuevos.</p>'
    filas = "".join(_fila_reposteo(p) for p in reposteos)
    afines = ""
    if any(af is not None for _, _, af in nuevos):
        n_altos = sum(1 for _, _, af in nuevos if af[0] >= ALTA)
        afines = f" · {n_altos} muy {'afín' if n_altos == 1 else 'afines'} a tu perfil (puntaje {ALTA} o más)"
    bloque_reposteos = f"""
    <details>
      <summary>Reposteos de avisos que ya habías visto ({len(reposteos)})</summary>
      <table>
        <thead><tr><th>Aviso</th><th>Empresa</th><th>Portal</th><th>Primera vez</th><th class="num">Veces</th></tr></thead>
        <tbody>{filas}</tbody>
      </table>
    </details>""" if reposteos else ""
    return f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Avisos nuevos</title>
<style>
  :root {{
    --fondo: #f6f5f2; --superficie: #ffffff; --texto: #1d1d1b; --suave: #6b6a65;
    --borde: #e3e1db; --acento: #1f5fbf; --nota: #fff4d6; --nota-borde: #e8c766;
    --alta: #1d7a46; --alta-fondo: #ddf3e6; --media: #8a5a00; --media-fondo: #fbeccb;
  }}
  @media (prefers-color-scheme: dark) {{
    :root {{
      --fondo: #161615; --superficie: #1f1f1d; --texto: #ecebe7; --suave: #9c9b95;
      --borde: #34332f; --acento: #7aa7ff; --nota: #3a3220; --nota-borde: #7a6528;
      --alta: #7fd8a3; --alta-fondo: #18392a; --media: #f0c060; --media-fondo: #3a3020;
    }}
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: var(--fondo); color: var(--texto);
         font: 15px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }}
  main {{ max-width: 860px; margin: 0 auto; padding: 32px 16px 64px; }}
  header h1 {{ font-size: 24px; margin: 0 0 4px; }}
  header p {{ margin: 0 0 24px; color: var(--suave); }}
  .aviso {{ background: var(--superficie); border: 1px solid var(--borde); border-radius: 10px;
           padding: 14px 16px; margin-bottom: 10px; }}
  .aviso h2 {{ font-size: 16px; margin: 0 0 2px; }}
  .aviso h2 a {{ color: var(--texto); text-decoration: none; }}
  .aviso h2 a:hover {{ color: var(--acento); text-decoration: underline; }}
  .meta {{ margin: 0; color: var(--suave); }}
  .fila {{ margin: 8px 0 0; display: flex; flex-wrap: wrap; gap: 6px; align-items: center; font-size: 13px; }}
  .portal {{ border: 1px solid var(--borde); border-radius: 999px; padding: 1px 10px;
            color: var(--acento); text-decoration: none; }}
  .portal:hover {{ border-color: var(--acento); }}
  .veces, .fecha, .id {{ color: var(--suave); }}
  .id {{ margin-left: auto; font-variant-numeric: tabular-nums; }}
  .desc {{ margin: 8px 0 0; color: var(--suave); font-size: 13px; }}
  .afinidad {{ display: inline-block; min-width: 30px; margin-right: 8px; padding: 0 6px; border-radius: 6px;
              text-align: center; font-size: 13px; font-variant-numeric: tabular-nums; vertical-align: 1px;
              color: var(--suave); border: 1px solid var(--borde); }}
  .afinidad.alta {{ color: var(--alta); background: var(--alta-fondo); border-color: transparent; }}
  .afinidad.media {{ color: var(--media); background: var(--media-fondo); border-color: transparent; }}
  .calza {{ margin: 6px 0 0; font-size: 13px; color: var(--suave); }}
  .nota {{ margin: 8px 0 0; padding: 6px 10px; border-radius: 6px; font-size: 13px;
          background: var(--nota); border: 1px solid var(--nota-borde); }}
  .nota a {{ color: var(--acento); }}
  code {{ font-size: 12px; }}
  details {{ margin-top: 28px; }}
  summary {{ cursor: pointer; color: var(--suave); }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 13px; }}
  th, td {{ text-align: left; padding: 6px 8px; border-bottom: 1px solid var(--borde); vertical-align: top; }}
  th {{ color: var(--suave); font-weight: 500; }}
  td a {{ color: var(--acento); }}
  .num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .vacio {{ color: var(--suave); }}
  @media (max-width: 600px) {{ th:nth-child(4), td:nth-child(4) {{ display: none; }} }}
</style>
</head>
<body>
<main>
  <header>
    <h1>{len(nuevos)} aviso{'s' if len(nuevos) != 1 else ''} nuevo{'s' if len(nuevos) != 1 else ''}</h1>
    <p>Generado el {generado:%d/%m/%Y %H:%M} · {len(reposteos)} reposteo{'s' if len(reposteos) != 1 else ''} descartado{'s' if len(reposteos) != 1 else ''}{afines}</p>
  </header>
  {tarjetas}
  {bloque_reposteos}
</main>
</body>
</html>
"""
