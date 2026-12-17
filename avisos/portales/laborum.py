"""laborum.cl (grupo Bumeran): la página es una SPA que consulta una API JSON, 20 por página.

Está detrás de Cloudflare: rechaza User-Agents que no parecen de navegador (ver config.toml).
"""

from ..modelo import Aviso
from ..normalizar import limpio, parse_fecha, slug

NOMBRE = "laborum"
BASE = "https://www.laborum.cl"
POR_PAGINA = 20


def cuerpo_busqueda(consulta: str, area: str | None = None) -> dict:
    """La búsqueda por palabra de Laborum calza casi solo con el título ("power bi" trae 1 aviso);
    el filtro por área ("tecnologia-sistemas-y-telecomunicaciones", el slug de la URL
    empleos-area-….html) trae todos los avisos del área, se llamen como se llamen."""
    cuerpo = {"filtros": [{"id": "area", "value": area}] if area else []}
    if consulta:
        cuerpo["query"] = consulta
    return cuerpo


def buscar(cliente, consulta, paginas, ahora, area: str | None = None):
    for n in range(paginas):
        r = cliente.post(
            f"{BASE}/api/avisos/searchV2",
            params={"pageSize": POR_PAGINA, "page": n, "sort": "RECIENTES"},
            json=cuerpo_busqueda(consulta, area),
            headers={"x-site-id": "BMCL", "Accept": "application/json", "Referer": f"{BASE}/empleos.html"},
        )
        datos = r.json()
        yield from parsear_listado(datos, ahora)
        if (n + 1) * POR_PAGINA >= (datos.get("total") or 0):
            break


def parsear_listado(datos: dict, ahora) -> list[Aviso]:
    avisos = []
    for o in datos.get("content") or []:
        if not o.get("id") or not o.get("titulo"):
            continue
        # La URL acepta cualquier slug: el portal redirige a la canónica usando el id final.
        avisos.append(Aviso(
            portal=NOMBRE,
            external_id=str(o["id"]),
            url=f"{BASE}/empleos/{slug(o['titulo'])}-{o['id']}.html",
            titulo=limpio(o["titulo"]),
            empresa="" if o.get("confidencial") else limpio(o.get("empresa")),
            ubicacion=limpio(o.get("localizacion")),
            descripcion=limpio(o.get("detalle")),
            publicado=parse_fecha(o.get("fechaHoraPublicacion") or o.get("fechaPublicacion"), ahora),
        ))
    return avisos
