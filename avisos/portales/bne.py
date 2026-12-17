"""bne.gob.cl (Bolsa Nacional de Empleo, del Estado): la página consulta una API JSON propia.

La API entrega los avisos del más antiguo al más nuevo y no acepta ordenar por fecha, así
que se leen las últimas páginas. Solo se usan las ofertas propias de la BNE: la pestaña
"Ofertas externas" repite avisos de Trabajando.cl y Computrabajo, que ya se leen directo.
"""

from ..modelo import Aviso
from ..normalizar import limpio, parse_fecha

NOMBRE = "bne"
BASE = "https://bne.gob.cl"
POR_PAGINA = 50
_HEADERS = {"Accept": "application/json", "Referer": f"{BASE}/buscar-empleo", "Origin": BASE}


def _pagina(cliente, consulta: str, n: int) -> dict:
    r = cliente.post(
        f"{BASE}/api/ofertas/busqueda",
        params={"page": n, "size": POR_PAGINA},
        json={"textoBusqueda": consulta},
        headers=_HEADERS,
    )
    return r.json()


def paginas_a_leer(total: int, paginas: int) -> list[int]:
    """Las `paginas` últimas, de la más nueva a la más vieja: total=5, paginas=2 -> [4, 3]."""
    return list(range(total - 1, max(total - paginas, 0) - 1, -1))


def buscar(cliente, consulta, paginas, ahora):
    primera = _pagina(cliente, consulta, 0)  # también dice cuántas páginas hay
    for n in paginas_a_leer(primera.get("totalPages") or 0, paginas):
        datos = primera if n == 0 else _pagina(cliente, consulta, n)
        yield from reversed(parsear_listado(datos, ahora))


def parsear_listado(datos: dict, ahora) -> list[Aviso]:
    avisos = []
    for o in datos.get("content") or []:
        if not o.get("id") or not o.get("nombrePuesto"):
            continue
        comuna = (o.get("comuna") or {}).get("nombre") or ""
        region = (o.get("region") or {}).get("nombre") or ""
        avisos.append(Aviso(
            portal=NOMBRE,
            external_id=str(o["id"]),
            url=f"https://www.bne.gob.cl/ofertas/{o['id']}",
            titulo=limpio(o["nombrePuesto"]),
            empresa=limpio((o.get("empresario") or {}).get("nombreComercial")),
            ubicacion=", ".join(x for x in (comuna, region) if x),
            sueldo=limpio((o.get("rangoSalarial") or {}).get("nombre")),
            descripcion=limpio(o.get("descripcion")),
            publicado=parse_fecha(o.get("fechaPublicacion"), ahora),
        ))
    return avisos
