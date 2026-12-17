"""chiletrabajos.cl: HTML generado en el servidor, 30 avisos por página."""

import re

from bs4 import BeautifulSoup

from ..modelo import Aviso
from ..normalizar import limpio, norm, parse_fecha

NOMBRE = "chiletrabajos"
BASE = "https://www.chiletrabajos.cl"
POR_PAGINA = 30
_ID = re.compile(r"-(\d+)/?$")


def buscar(cliente, consulta, paginas, ahora):
    for n in range(paginas):
        ruta = "/encuentra-un-empleo" + (f"/{n * POR_PAGINA}" if n else "")
        avisos = parsear_listado(cliente.get(BASE + ruta, params={"2": consulta}).content, ahora)
        yield from avisos
        if len(avisos) < POR_PAGINA:
            break


def _completar_titulo(visible: str, url: str) -> str:
    """El listado corta los títulos largos con '…'; el slug de la URL trae el título completo."""
    palabras_slug = url.rstrip("/").rsplit("/", 1)[-1].split("-")[:-1]  # el último trozo es el id
    visibles = visible.rstrip("…").split()[:-1]  # la última palabra visible puede venir cortada
    resto = palabras_slug[len(norm(" ".join(visibles)).split()):]
    return " ".join(visibles + resto) or visible


def parsear_listado(html, ahora) -> list[Aviso]:
    avisos = []
    for item in BeautifulSoup(html, "lxml").select("div.job-item"):
        enlace = item.select_one("h2.title a")
        if not enlace or not (m := _ID.search(enlace.get("href", ""))):
            continue
        url = enlace["href"]
        # el sitio escapa dos veces algunos caracteres ("S&amp;amp;m"): limpio() deshace el segundo
        titulo = limpio(enlace.get_text(" ", strip=True))
        if titulo.endswith("…"):
            titulo = _completar_titulo(titulo, url)

        empresa = ubicacion = publicado = ""
        metas = item.select("h3.meta")
        if metas:  # "Empresa, <a>Ciudad</a>"
            ciudad = metas[0].find("a")
            ubicacion = ciudad.get_text(strip=True) if ciudad else ""
            texto = metas[0].get_text(" ", strip=True)
            empresa = limpio(texto.removesuffix(ubicacion).strip().rstrip(",").strip())
        if len(metas) > 1:
            publicado = parse_fecha(metas[1].get_text(" ", strip=True), ahora)

        descripcion = ""
        if p := item.select_one("p.description"):
            for boton in p.select("a.ver-mas-btn"):
                boton.decompose()
            descripcion = limpio(p.get_text(" ", strip=True))

        avisos.append(Aviso(
            portal=NOMBRE, external_id=m.group(1), url=url, titulo=titulo, empresa=empresa,
            ubicacion=ubicacion, descripcion=descripcion, publicado=publicado or None,
        ))
    return avisos
