"""cl.computrabajo.com: HTML generado en el servidor, 20 avisos por página, sin descripción."""

from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..modelo import Aviso
from ..normalizar import parse_fecha, slug

NOMBRE = "computrabajo"
BASE = "https://cl.computrabajo.com"


def buscar(cliente, consulta, paginas, ahora):
    vistos = set()
    for n in range(1, paginas + 1):
        r = cliente.get(f"{BASE}/trabajo-de-{slug(consulta)}", params={"p": n} if n > 1 else None)
        nuevos = [a for a in parsear_listado(r.content, ahora) if a.external_id not in vistos]
        if not nuevos:  # pasada la última página el portal repite la anterior
            break
        vistos.update(a.external_id for a in nuevos)
        yield from nuevos


def parsear_listado(html, ahora) -> list[Aviso]:
    avisos = []
    for art in BeautifulSoup(html, "lxml").select("article.box_offer"):
        enlace = art.select_one("h2 a")
        if not enlace or not art.get("data-id"):
            continue

        empresa_el = art.select_one("a[offer-grid-article-company-url]")
        ubicacion = ""
        for p in art.select("p.fs16"):
            # el párrafo de la empresa también trae span.mr10 cuando muestra su nota ("4,0 ★")
            if p.select_one("[offer-grid-article-company-url], .star"):
                continue
            if span := p.select_one("span.mr10"):
                ubicacion = span.get_text(" ", strip=True)
                break
        sueldo_el = art.select_one(".i_salary")
        fecha_el = art.select_one("p.fc_aux")

        avisos.append(Aviso(
            portal=NOMBRE,
            external_id=art["data-id"],
            url=urljoin(BASE, enlace["href"].split("#")[0]),
            titulo=enlace.get_text(" ", strip=True),
            empresa=empresa_el.get_text(" ", strip=True) if empresa_el else "",
            ubicacion=ubicacion,
            sueldo=sueldo_el.parent.get_text(" ", strip=True) if sueldo_el else "",
            publicado=parse_fecha(fecha_el.get_text(" ", strip=True), ahora) if fecha_el else None,
        ))
    return avisos
