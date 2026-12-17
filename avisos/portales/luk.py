"""takealuk.com (Luk, de Buk): HTML del listado, buscando por cargo (`job_positions`).

El listado no trae descripción; se arma con las etiquetas de la tarjeta (jornada, modalidad
y años de experiencia). Sin filtro de cargo el sitio muestra avisos de prueba internos
("…queue-baseline…"), que se descartan.
"""

import re

from bs4 import BeautifulSoup

from ..modelo import Aviso
from ..normalizar import limpio, parse_fecha

NOMBRE = "luk"
BASE = "https://www.takealuk.com"


def buscar(cliente, consulta, paginas, ahora):
    for n in range(1, paginas + 1):
        params = {"job_positions": consulta}
        if n > 1:
            params["page"] = n
        html = cliente.get(f"{BASE}/job_offers", params=params).text
        avisos = parsear_listado(html, ahora)
        yield from avisos
        if not avisos or f"page={n + 1}" not in html:
            break


def _texto(nodo, selector) -> str:
    e = nodo.select_one(selector)
    return limpio(e.get_text(" ")) if e else ""


def parsear_listado(html: str, ahora) -> list[Aviso]:
    avisos = []
    for card in BeautifulSoup(html, "lxml").select("div.job-offer-card"):
        slug = card.get("data-scroll-restore-slug") or ""
        titulo = _texto(card, ".job-offer-card__title")
        if not slug or not titulo or "queue-baseline" in slug:
            continue
        etiquetas = [limpio(t.get_text(" ")) for t in card.select(".tag-navy")]
        fecha = next((limpio(e.get_text(" ")) for e in card.select(".item-subtitle")
                      if re.search(r"(?i)\bhace\b|publicado|ayer|hoy", e.get_text())), "")
        avisos.append(Aviso(
            portal=NOMBRE,
            external_id=slug,
            url=f"{BASE}/job_offers/{slug}",
            titulo=titulo,
            empresa=_texto(card, ".job-offer-card__company"),
            ubicacion=_texto(card, ".job-offer-card__location"),
            descripcion=" · ".join(etiquetas),
            publicado=parse_fecha(re.sub(r"(?i)^publicado el\s+", "", fecha), ahora),
        ))
    return avisos
