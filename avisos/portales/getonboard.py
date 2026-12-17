"""getonbrd.com (Get on Board): portal de empleos de tecnología con API JSON pública.

Publica avisos de toda Latinoamérica, así que solo se guardan los de Chile y los remotos.
Los sueldos vienen en dólares al mes; por eso se escriben como "US$" y no se usan para
comparar con los sueldos en pesos de los otros portales.
"""

from datetime import datetime

from ..modelo import Aviso
from ..normalizar import limpio

NOMBRE = "getonboard"
BASE = "https://www.getonbrd.com"
POR_PAGINA = 50
_EXPANDIR = '["company","location_cities","modality","seniority"]'
_MODALIDAD = {"fully_remote": "remoto", "remote_local": "remoto", "hybrid": "híbrido", "no_remote": "presencial"}


def buscar(cliente, consulta, paginas, ahora):
    for n in range(1, paginas + 1):
        datos = cliente.get(
            f"{BASE}/api/v0/search/jobs",
            params={"query": consulta, "per_page": POR_PAGINA, "page": n, "expand": _EXPANDIR},
            headers={"Accept": "application/json"},
        ).json()
        yield from parsear_listado(datos, ahora)
        if n >= ((datos.get("meta") or {}).get("total_pages") or 0):
            break


def _nombre(relacion) -> str:
    return (((relacion or {}).get("data") or {}).get("attributes") or {}).get("name") or ""


def _sueldo(minimo, maximo) -> str:
    montos = [f"{m:,}".replace(",", ".") for m in (minimo, maximo) if m]
    return f"US${' - '.join(dict.fromkeys(montos))} al mes" if montos else ""


def parsear_listado(datos: dict, ahora) -> list[Aviso]:
    avisos = []
    for j in datos.get("data") or []:
        a = j.get("attributes") or {}
        paises = a.get("countries") or []
        if not j.get("id") or not a.get("title") or not ({"Chile", "Remote"} & set(paises)):
            continue  # avisos solo para otros países (Perú, México…)
        modalidad = _MODALIDAD.get(a.get("remote_modality"), "")
        if "Chile" in paises:
            ciudades = [c.get("attributes", {}).get("name") for c in (a.get("location_cities") or {}).get("data") or []]
            ubicacion = ", ".join([c for c in ciudades if c][:1] + ["Chile"])
        else:
            ubicacion = "Remoto"
        detalle = " · ".join(x for x in (
            f"Modalidad: {modalidad}" if modalidad else "", _nombre(a.get("modality")), _nombre(a.get("seniority"))) if x)
        texto = " ".join(a.get(k) or "" for k in ("functions", "description", "desirable"))
        publicado = a.get("published_at")
        avisos.append(Aviso(
            portal=NOMBRE,
            external_id=j["id"],
            url=(j.get("links") or {}).get("public_url") or f"{BASE}/jobs/{j['id']}",
            titulo=limpio(a["title"]),
            empresa=limpio(_nombre(a.get("company"))),
            ubicacion=ubicacion,
            sueldo=_sueldo(a.get("min_salary"), a.get("max_salary")),
            descripcion=limpio(f"{detalle}. {texto}" if detalle else texto),
            publicado=datetime.fromtimestamp(publicado).date().isoformat() if publicado else None,
        ))
    return avisos
