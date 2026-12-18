"""Línea de comandos: python -m avisos {correr, reporte, ranking, stats, unir, reprocesar, probar}."""

import argparse
import sys
import tomllib
import webbrowser
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from . import db, dedup, reporte
from .cliente import Bloqueado, Cliente
from .modelo import Aviso
from .normalizar import norm
from .perfil import Perfil
from .portales import PORTALES

UA_POR_DEFECTO = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/130.0 Safari/537.36"
)


def _ahora() -> datetime:
    return datetime.now().replace(microsecond=0)


def cargar_config(ruta: Path) -> dict:
    if not ruta.exists():
        sys.exit(f"No encuentro {ruta}. Copia config.toml junto a este proyecto o usa --config.")
    with open(ruta, "rb") as f:
        crudo = tomllib.load(f)
    general = crudo.get("general", {})
    carpeta = ruta.resolve().parent
    cfg = {
        "carpeta": carpeta,
        "base_datos": carpeta / general.get("base_datos", "avisos.db"),
        "reporte": carpeta / general.get("reporte", "reporte.html"),
        "paginas": int(general.get("paginas", 2)),
        "pausa": tuple(general.get("pausa_segundos", (2.0, 5.0))),
        # Portales sensibles a los bots: pausa y páginas propias (ver [general] en config.toml)
        "pausa_portal": {p: tuple(v) for p, v in general.get("pausa_por_portal", {}).items()},
        "paginas_portal": {p: int(v) for p, v in general.get("paginas_por_portal", {}).items()},
        "horas_bloqueo": float(general.get("horas_pausa_si_bloquea", 24)),
        "user_agent": general.get("user_agent", UA_POR_DEFECTO),
        "busquedas": crudo.get("busqueda", []),
        "perfil": Perfil(crudo.get("perfil")),
    }
    for b in cfg["busquedas"]:
        b.setdefault("consulta", "")
        # sin `portales`: todos, menos los que se leen completos en su propia búsqueda
        b.setdefault("portales", [p for p, m in PORTALES.items() if not getattr(m, "SOLO_BUSQUEDA_PROPIA", False)])
        # opciones propias de un portal, p. ej. laborum = { area = "..." }
        if not b["consulta"] and not all(isinstance(b.get(p), dict) for p in b["portales"]):
            sys.exit(f"Una [[busqueda]] de {ruta} no tiene 'consulta' (solo se puede omitir si cada "
                     "portal de la búsqueda trae sus propias opciones, como laborum = {{ area = \"...\" }}).")
        b.setdefault("nombre", b["consulta"])
        if desconocidos := [p for p in b["portales"] if p not in PORTALES]:
            sys.exit(f"Portal desconocido en '{b['nombre']}': {', '.join(desconocidos)}. "
                     f"Válidos: {', '.join(PORTALES)}")
    return cfg


def pasa_filtros(aviso, incluir, excluir) -> bool:
    texto = f" {norm(aviso.titulo + ' ' + aviso.descripcion)} "
    if any(f" {norm(p)} " in texto for p in excluir):
        return False
    return not incluir or any(f" {norm(p)} " in texto for p in incluir)


def cmd_correr(args, cfg) -> int:
    busquedas = [b for b in cfg["busquedas"] if not args.busqueda or b["nombre"] == args.busqueda]
    if not busquedas:
        print("No hay búsquedas que correr (revisa [[busqueda]] en config.toml o --busqueda).")
        return 1
    ahora = _ahora()
    ts = ahora.isoformat(sep=" ")
    paginas = args.paginas or cfg["paginas"]
    conn = db.conectar(cfg["base_datos"])
    total, errores = Counter(), 0
    pausa_sitio = {urlsplit(PORTALES[p].BASE).netloc: v for p, v in cfg["pausa_portal"].items()
                   if p in PORTALES and hasattr(PORTALES[p], "BASE")}
    # Un portal que respondió 403 hace poco se deja descansar: insistir alarga el bloqueo
    pausados = {} if getattr(args, "forzar", False) else portales_bloqueados(conn, ahora, cfg["horas_bloqueo"])
    for portal, hasta in pausados.items():
        print(f"{portal}: bloqueó al buscador; en pausa hasta {hasta:%d-%m %H:%M} (usa --forzar para intentar igual)")
    with Cliente(cfg["user_agent"], pausa=cfg["pausa"], pausa_por_sitio=pausa_sitio) as cliente:
        for b in busquedas:
            paginas_b = args.paginas or int(b.get("paginas", paginas))
            for portal in b["portales"]:
                if args.portal and portal != args.portal:
                    continue
                if portal in pausados:
                    continue
                paginas_p = min(paginas_b, cfg["paginas_portal"].get(portal, paginas_b))
                conteo, error, inicio = Counter(), None, _ahora().isoformat(sep=" ")
                try:
                    opciones = b.get(portal) if isinstance(b.get(portal), dict) else {}
                    for aviso in PORTALES[portal].buscar(cliente, b["consulta"], paginas_p, ahora, **opciones):
                        conteo["leidos"] += 1
                        if not pasa_filtros(aviso, b.get("incluir", []), b.get("excluir", [])):
                            conteo["filtrados"] += 1
                            continue
                        conteo[dedup.registrar(conn, aviso, b["nombre"], ts)] += 1
                except Bloqueado as e:  # no se sigue pidiendo a ese portal en esta corrida ni en las próximas horas
                    error = f"Bloqueado: {e}"
                    errores += 1
                    pausados[portal] = ahora + timedelta(hours=cfg["horas_bloqueo"])
                except Exception as e:  # un portal caído no debe tumbar a los demás
                    error = f"{type(e).__name__}: {e}"
                    errores += 1
                db.guardar_corrida(conn, inicio, _ahora().isoformat(sep=" "), b["nombre"], portal, conteo, error)
                conn.commit()
                total += conteo
                print(_linea(f"{portal:<14}{b['nombre'][:16]:<17}", conteo, error))
    conn.close()
    print("-" * 78)
    print(_linea(f"{'TOTAL':<31}", total, None))
    if total["nuevo"] + total["posible"]:
        print("\nPara ver los nuevos: python -m avisos reporte --abrir")
    return 1 if errores else 0


def portales_bloqueados(conn, ahora, horas) -> dict:
    """Portales cuya última corrida terminó en 403 hace menos de `horas`: {portal: hasta cuándo descansa}."""
    pausados = {}
    for portal, inicio, error in conn.execute(
        "SELECT portal, inicio, error FROM corridas c WHERE id = (SELECT max(id) FROM corridas WHERE portal = c.portal)"
    ):
        if error and error.startswith("Bloqueado"):
            hasta = datetime.fromisoformat(inicio).replace(tzinfo=ahora.tzinfo) + timedelta(hours=horas)
            if hasta > ahora:
                pausados[portal] = hasta
    return pausados


def _linea(prefijo, c, error) -> str:
    partes = [
        f"leídos {c['leidos']:>3}",
        f"nuevos {c['nuevo'] + c['posible']:>3}",
        f"reposteos {c['huella'] + c['similar']:>3}",
        f"ya vistos {c['conocido']:>3}",
    ]
    if c["filtrados"]:
        partes.append(f"filtrados {c['filtrados']}")
    if c["posible"]:
        partes.append(f"posibles dup. {c['posible']}")
    linea = prefijo + " · ".join(partes)
    return f"{linea}\n{'':<14}ERROR {error}" if error else linea


def cmd_reporte(args, cfg) -> int:
    conn = db.conectar(cfg["base_datos"])
    nuevos, reposteos = reporte.datos(conn, args.dias, cfg["perfil"], args.orden, args.busqueda)
    destino = Path(args.salida) if args.salida else cfg["reporte"]
    destino.write_text(reporte.html(nuevos, reposteos, _ahora()), encoding="utf-8")
    if args.dias is None and not args.busqueda:
        reporte.marcar_reportado(conn)
        conn.commit()
    conn.close()
    print(f"{len(nuevos)} avisos nuevos, {len(reposteos)} reposteos -> {destino}")
    if args.abrir:
        webbrowser.open(destino.resolve().as_uri())
    return 0


def cmd_ranking(args, cfg) -> int:
    """Los avisos guardados más afines a tu perfil, en la terminal."""
    if not cfg["perfil"]:
        print("Configura la sección [perfil] de config.toml para usar el ranking.")
        return 1
    conn = db.conectar(cfg["base_datos"])
    nuevos, _ = reporte.datos(conn, args.dias, cfg["perfil"])
    conn.close()
    for c, pubs, (puntaje, motivos) in nuevos[: args.top]:
        portales = ", ".join(sorted({p["portal"] for p in pubs}))
        print(f"{puntaje:>3}  #{c['id']:<5} {c['titulo'][:55]:<55} | {(c['empresa'] or 'confidencial')[:24]:<24} | "
              f"{(c['ubicacion'] or '')[:24]}")
        print(f"{'':11}{portales} · calza: {', '.join(motivos) or '—'}")
        print(f"{'':11}{pubs[-1]['url']}")
    return 0


def cmd_stats(args, cfg) -> int:
    conn = db.conectar(cfg["base_datos"])
    uno = lambda sql: conn.execute(sql).fetchone()[0]  # noqa: E731
    canonicos, pubs = uno("SELECT COUNT(*) FROM canonicos"), uno("SELECT COUNT(*) FROM publicaciones")
    print(f"Avisos distintos: {canonicos}   Publicaciones vistas: {pubs}")
    if pubs:
        print(f"Publicaciones que eran repetidas: {pubs - canonicos} ({100 * (pubs - canonicos) / pubs:.0f}%)\n")
    print("Por portal y cómo se resolvió:")
    filas = conn.execute(
        "SELECT portal, coincidencia, COUNT(*) n FROM publicaciones GROUP BY 1, 2 ORDER BY 1, 2"
    ).fetchall()
    for f in filas:
        print(f"  {f['portal']:<14}{f['coincidencia']:<10}{f['n']:>6}")
    print("\nAvisos más reposteados:")
    for f in conn.execute(
        """SELECT c.id, c.titulo, c.empresa, COUNT(*) n, COUNT(DISTINCT p.portal) portales,
                  MIN(p.visto_primera) desde
           FROM canonicos c JOIN publicaciones p ON p.canonico_id = c.id
           GROUP BY c.id HAVING n > 1 ORDER BY n DESC, c.id DESC LIMIT ?""",
        (args.top,),
    ):
        print(f"  #{f['id']:<6}{f['n']:>3}× en {f['portales']} portal(es) desde {f['desde'][:10]}  "
              f"{f['titulo'][:50]} — {f['empresa'] or 'confidencial'}")
    conn.close()
    return 0


def cmd_unir(args, cfg) -> int:
    conn = db.conectar(cfg["base_datos"])
    try:
        movidas = dedup.unir(conn, args.destino, args.origen)
    except ValueError as e:
        print(f"No se pudo unir: {e}")
        return 1
    conn.commit()
    conn.close()
    print(f"Aviso #{args.origen} unido a #{args.destino} ({movidas} publicaciones movidas).")
    return 0


def cmd_reprocesar(args, cfg) -> int:
    """Rehace la deduplicación con las reglas actuales, sin volver a descargar nada."""
    conn = db.conectar(cfg["base_datos"])
    filas = conn.execute("SELECT * FROM publicaciones ORDER BY id").fetchall()
    conn.executescript("DELETE FROM lsh; DELETE FROM publicaciones; DELETE FROM canonicos;")
    conteo = Counter()
    for p in filas:
        aviso = Aviso(
            p["portal"], p["external_id"], p["url"], p["titulo"], p["empresa"] or "", p["ubicacion"] or "",
            p["sueldo"] or "", p["descripcion"] or "", p["publicado"],
        )
        conteo[dedup.registrar(conn, aviso, p["busqueda"], p["visto_primera"])] += 1
        conn.execute(
            "UPDATE publicaciones SET visto_ultima = ?, reportado = ? WHERE portal = ? AND external_id = ?",
            (p["visto_ultima"], p["reportado"], p["portal"], p["external_id"]),
        )
    # Ya viste el aviso si viste cualquiera de sus publicaciones; las demás salen como reposteos.
    conn.execute(
        "UPDATE canonicos SET reportado = 1"
        " WHERE id IN (SELECT canonico_id FROM publicaciones WHERE reportado = 1)"
    )
    conn.commit()
    conn.close()
    print(f"{len(filas)} publicaciones -> {conteo['nuevo'] + conteo['posible']} avisos distintos "
          f"({conteo['huella'] + conteo['similar']} unidos, {conteo['posible']} posibles duplicados)")
    return 0


def cmd_probar(args, cfg) -> int:
    """Chequeo en vivo: cada portal debe devolver avisos con sus campos básicos."""
    consulta = args.consulta or (cfg["busquedas"][0]["consulta"] if cfg["busquedas"] else "vendedor")
    print(f"Probando con la búsqueda «{consulta}», 1 página por portal\n")
    fallas = 0
    ahora = _ahora()
    with Cliente(cfg["user_agent"], pausa=cfg["pausa"]) as cliente:
        for nombre, modulo in PORTALES.items():
            try:
                avisos = list(modulo.buscar(cliente, consulta, 1, ahora))
            except Exception as e:
                print(f"FALLA {nombre:<14}{type(e).__name__}: {e}")
                fallas += 1
                continue
            problemas = []
            if not avisos:
                problemas.append("0 avisos (¿cambió el sitio?)")
            if incompletos := sum(1 for a in avisos if not (a.titulo and a.url and a.external_id)):
                problemas.append(f"{incompletos} sin título/url/id")
            for campo in ("empresa", "ubicacion", "publicado"):
                con_dato = sum(1 for a in avisos if getattr(a, campo))
                if avisos and con_dato < len(avisos) / 2:
                    problemas.append(f"solo {con_dato}/{len(avisos)} traen {campo}")
            estado = "FALLA" if problemas else "OK   "
            fallas += bool(problemas)
            ejemplo = f"ej.: {avisos[0].titulo[:45]} — {avisos[0].empresa[:25]}" if avisos else ""
            print(f"{estado} {nombre:<14}{len(avisos):>3} avisos  {'; '.join(problemas) or ejemplo}")
    return 1 if fallas else 0


def main(argv=None) -> int:
    for flujo in (sys.stdout, sys.stderr):
        flujo.reconfigure(encoding="utf-8", errors="replace")

    p = argparse.ArgumentParser(prog="python -m avisos", description="Avisos de empleo sin repetidos.")
    p.add_argument("--config", default="config.toml", help="archivo de configuración (por defecto config.toml)")
    sub = p.add_subparsers(dest="comando", required=True)

    s = sub.add_parser("correr", help="consulta los portales y guarda los avisos")
    s.add_argument("--busqueda", help="solo la búsqueda con este nombre")
    s.add_argument("--portal", choices=list(PORTALES), help="solo este portal")
    s.add_argument("--paginas", type=int, help="páginas por búsqueda y portal")
    s.add_argument("--forzar", action="store_true", help="consulta también los portales en pausa por un bloqueo reciente")
    s.set_defaults(func=cmd_correr)

    s = sub.add_parser("reporte", help="genera la bandeja HTML con los avisos nuevos")
    s.add_argument("--abrir", action="store_true", help="abre el reporte en el navegador")
    s.add_argument("--dias", type=int, help="muestra lo de los últimos N días (no marca nada como visto)")
    s.add_argument("--salida", help="ruta del HTML (por defecto reporte.html)")
    s.add_argument("--orden", choices=["afinidad", "fecha"], default="afinidad",
                   help="afinidad (por defecto): los más afines primero; fecha: los más recientes primero")
    s.add_argument("--busqueda", help="todos los avisos que trajo esa [[busqueda]] (por su nombre en config.toml); no marca nada como visto")
    s.set_defaults(func=cmd_reporte)

    s = sub.add_parser("ranking", help="los avisos más afines a tu [perfil], en la terminal")
    s.add_argument("--top", type=int, default=20)
    s.add_argument("--dias", type=int, default=30, help="avisos vistos en los últimos N días (por defecto 30)")
    s.set_defaults(func=cmd_ranking)

    s = sub.add_parser("stats", help="cuántos repetidos hay y cuáles se repostean más")
    s.add_argument("--top", type=int, default=10)
    s.set_defaults(func=cmd_stats)

    s = sub.add_parser("unir", help="marca a mano que dos avisos son el mismo")
    s.add_argument("destino", type=int, help="#id del aviso que se queda")
    s.add_argument("origen", type=int, help="#id del aviso que se funde en el otro")
    s.set_defaults(func=cmd_unir)

    s = sub.add_parser("reprocesar", help="rehace la deduplicación con las reglas actuales (sin descargar)")
    s.set_defaults(func=cmd_reprocesar)

    s = sub.add_parser("probar", help="verifica en vivo que cada portal se sigue pudiendo leer")
    s.add_argument("--consulta", help="búsqueda de prueba")
    s.set_defaults(func=cmd_probar)

    args = p.parse_args(argv)
    return args.func(args, cargar_config(Path(args.config)))
