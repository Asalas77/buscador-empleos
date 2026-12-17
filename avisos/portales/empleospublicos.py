"""empleospublicos.cl (Servicio Civil): convocatorias del Estado, por una API JSON propia.

Hay pocas convocatorias abiertas a la vez (unas 300), así que se leen todas en un solo pedido
y el puntaje de [perfil] ordena las que interesan. Por eso este portal no participa en las
búsquedas por palabra: tiene su propia [[busqueda]] en config.toml. Su buscador además busca
en todo el texto del aviso y trae resultados poco relacionados.
"""

import html
import re
from datetime import datetime

from ..modelo import Aviso
from ..normalizar import limpio

NOMBRE = "empleospublicos"
BASE = "https://www.empleospublicos.cl"
# Las búsquedas que no dicen `portales` no lo incluyen: se lee completo una sola vez.
SOLO_BUSQUEDA_PROPIA = True
POR_PAGINA = 1000


def buscar(cliente, consulta, paginas, ahora, todas=True):
    params = {"status": "Abierta", "page": 1, "pageSize": POR_PAGINA, "sort": "recent"}
    if consulta and not todas:
        params["q"] = consulta
    datos = cliente.get(f"{BASE}/apiConvocatorias.ashx", params=params, headers={"Accept": "application/json"}).json()
    return parsear_listado(datos, ahora)


def _campo(o: dict, *nombres) -> str:
    for n in nombres:
        if o.get(n) not in (None, ""):
            return str(o[n])
    return ""


def _fecha(texto: str) -> str | None:
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", texto or "")
    return f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}" if m else None


def _renta(texto: str) -> str:
    try:
        monto = int(float((texto or "").replace(".", "").replace(",", ".")))
    except ValueError:
        return ""
    return f"${monto:,} bruto".replace(",", ".") if monto >= 100_000 else ""  # 0 o 1 = no informada


def parsear_listado(datos: dict, ahora) -> list[Aviso]:
    avisos = []
    for o in datos.get("data") or []:
        titulo, url = _campo(o, "Cargo"), _campo(o, "url", "URL", "Url")
        if not titulo or not url:
            continue
        m = re.search(r"[?&]i=(\d+)", url)
        institucion = re.sub(r"\s*/\s*$", "", _campo(o, "Institución / Entidad", "Institucion / Entidad", "Institucion"))
        ministerio = _campo(o, "Ministerio")
        cierre = _fecha(_campo(o, "Fecha Cierre Convocatoria"))
        detalle = [
            _campo(o, "Tipo de Vacante"), _campo(o, "Cargo Profesional"),
            ministerio if ministerio and ministerio != "Sin ministerio informado" else "",
            f"Postulación hasta el {datetime.strptime(cierre, '%Y-%m-%d'):%d/%m/%Y}" if cierre else "",
        ]
        avisos.append(Aviso(
            portal=NOMBRE,
            external_id=m[1] if m else url,
            url=url,
            titulo=limpio(titulo),
            empresa=limpio(html.unescape(institucion)),
            ubicacion=", ".join(x for x in (_campo(o, "Ciudad"), _campo(o, "Región", "Region")) if x),
            sueldo=_renta(_campo(o, "Renta Bruta")),
            descripcion=limpio(" · ".join(x for x in detalle if x)),
            publicado=_fecha(_campo(o, "Fecha Inicio")),
        ))
    return avisos
