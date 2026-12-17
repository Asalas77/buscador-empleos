"""psgrupohunting.cl (PS Grupo Hunting, headhunter): todas las vacantes vienen en una sola página.

Son pocas (unas 20), así que se leen completas una vez, igual que empleospublicos, y el
puntaje de [perfil] sube las de TI. Tiene su propia [[busqueda]] en config.toml.
"""

import re

from bs4 import BeautifulSoup

from ..modelo import Aviso
from ..normalizar import limpio

NOMBRE = "psgrupohunting"
BASE = "https://www.psgrupohunting.cl"
SOLO_BUSQUEDA_PROPIA = True


def buscar(cliente, consulta, paginas, ahora, **_):
    return parsear_listado(cliente.get(f"{BASE}/empleos/").text, ahora)


def _texto(nodo, selector) -> str:
    e = nodo.select_one(selector)
    return limpio(e.get_text(" ")) if e else ""


def parsear_listado(html: str, ahora=None) -> list[Aviso]:
    avisos = []
    for card in BeautifulSoup(html, "lxml").select("article.job-card"):
        a = card.select_one("a.stretch[href]")
        titulo = _texto(card, "h2")
        if not a or not titulo:
            continue
        href = a["href"]
        m = re.search(r"/empleos/(\d+)-", href)
        lugar = [limpio(s.get_text(" ")) for s in card.select(".job-where span") if "dot" not in (s.get("class") or [])]
        etiquetas = [limpio(t.get_text(" ")) for t in card.select(".job-tag")]
        t = card.select_one("time[datetime]")
        avisos.append(Aviso(
            portal=NOMBRE,
            external_id=m[1] if m else href,
            url=BASE + href if href.startswith("/") else href,
            titulo=titulo,
            empresa=_texto(card, ".job-company") or "PS Grupo Hunting",
            ubicacion=" · ".join(x for x in lugar if x) or _texto(card, ".job-country .name"),
            descripcion=" · ".join([_texto(card, ".excerpt"), *etiquetas]).strip(" ·"),
            publicado=(t["datetime"][:10] if t else None),
        ))
    return avisos
