"""postulaciones.pjud.cl: concursos abiertos del Poder Judicial (Corte Suprema, Cortes de Apelaciones,
tribunales y Corporación Administrativa).

La página es GeneXus: la tabla viene como JSON en el campo oculto GridContainerDataV. Una sola
búsqueda (POST con 500 filas por página) trae todos los concursos en postulación (~150), así que
se leen completos y el puntaje de [perfil] sube los de TI. Tiene su propia [[busqueda]].
No hay página pública por concurso: el enlace va al listado, donde se postula con Clave/RUT.
"""

import html as _html
import json
import re

from bs4 import BeautifulSoup

from ..modelo import Aviso
from ..normalizar import limpio

NOMBRE = "poderjudicial"
URL = "https://postulaciones.pjud.cl/concursos/servlet/com.postulaciones.concursosenpostulacion"
SOLO_BUSQUEDA_PROPIA = True


def _estado(texto: str) -> dict:
    nodo = BeautifulSoup(texto, "lxml").select_one('input[name="GXState"]')
    return json.loads(nodo["value"]) if nodo else {}


def _filas(texto: str) -> list[list]:
    m = re.search(r'name="GridContainerDataV"\s+value=\'(.*?)\'', texto, re.S)
    return json.loads(_html.unescape(m[1])) if m else []


def _iso(fecha: str):
    m = re.match(r"(\d{2})/(\d{2})/(\d{4})", fecha or "")
    return f"{m[3]}-{m[2]}-{m[1]}" if m else None


def buscar(cliente, consulta, paginas, ahora, **_):
    st = _estado(cliente.get(URL).text)
    st.update({"_EventName": "E'BTNBUSCAR'.", "GRID_Rows": 500, "GRIDPAGINATIONBAR_Rowsperpageselectedvalue": 500})
    r = cliente.post(URL, data={"GXState": json.dumps(st), "vF_PL_GRUCOD": "0", "vF_PL_DESCAR": "",
                                "vSELFICFOL": "", "BTNBUSCAR": "Buscar"})
    return parsear_filas(_filas(r.text))


def parsear_filas(filas: list[list]) -> list[Aviso]:
    avisos = []
    for x in filas:
        if len(x) < 15 or not x[10]:
            continue
        jurisdiccion = limpio(x[11]).removeprefix("ICA ").title()
        tribunal = limpio(x[12])
        avisos.append(Aviso(
            portal=NOMBRE,
            external_id=str(x[7]),
            url=f"{URL}#concurso-{x[7]}",
            titulo=limpio(x[10]).capitalize(),
            empresa=f"Poder Judicial · {tribunal.title()}",
            ubicacion=jurisdiccion,
            descripcion=f"Concurso {x[7]} · {tribunal} · {limpio(x[18])} · postulación hasta {x[14]}",
            publicado=_iso(x[13]),
        ))
    return avisos
