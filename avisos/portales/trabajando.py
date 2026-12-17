"""trabajando.cl: la página carga los avisos desde una API JSON propia, 15 por página."""

from ..modelo import Aviso
from ..normalizar import limpio, parse_fecha, slug

NOMBRE = "trabajando"
BASE = "https://www.trabajando.cl"


def buscar(cliente, consulta, paginas, ahora):
    for n in range(1, paginas + 1):
        # Con orden=FECHA_PUBLICACION el portal calza cualquier palabra suelta ("seguridad" trae
        # "Mutual de Seguridad") y 2 de cada 3 avisos quedan fuera de tema. RANKING solo trae
        # relevantes y igual viene ordenado de lo más nuevo a lo más viejo.
        r = cliente.get(
            f"{BASE}/api/searchjob",
            params={"palabraClave": consulta, "pagina": n, "orden": "RANKING", "tipoOrden": "DESC"},
            headers={"Accept": "application/json", "Referer": f"{BASE}/trabajo-empleo/{slug(consulta)}"},
        )
        datos = r.json()
        yield from parsear_listado(datos, ahora)
        if n >= (datos.get("cantidadPaginas") or 0):
            break


def parsear_listado(datos: dict, ahora) -> list[Aviso]:
    avisos = []
    for o in datos.get("ofertas") or []:
        if not o.get("idOferta") or not o.get("nombreCargo"):
            continue
        avisos.append(Aviso(
            portal=NOMBRE,
            external_id=str(o["idOferta"]),
            url=f"{BASE}/trabajo/{o['idOferta']}-{slug(o['nombreCargo'])}",
            titulo=limpio(o["nombreCargo"]),
            empresa=limpio(o.get("nombreEmpresa")),
            ubicacion=limpio(o.get("ubicacion")),
            descripcion=limpio(o.get("descripcionOferta")),
            publicado=parse_fecha(o.get("fechaPublicacion") or o.get("publicadoHace"), ahora),
        ))
    return avisos
