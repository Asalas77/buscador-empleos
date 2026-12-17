"""Prueba automática: busca el sitio, la página de empleos y la plataforma de reclutamiento de las empresas
con más trabajadores (SII), para ver cuánto acierta antes de hacerlo con 1.000.

Uso: python revision/detectar_plataformas.py [N] [--reusar]   (N por defecto 100)
  --reusar  no vuelve a buscar en la web: toma el resultado web del CSV anterior y solo rehace el cruce
Salida: revision/plataformas_top{N}.csv

Fuentes, en orden:
  1) cruce con los avisos de los portales (avisos.parquet, por RUT): dónde publica de verdad; gratis y sin bloqueos
  2) búsqueda web (Bing): sitio, página de empleos y plataforma, para completar lo que el cruce no cubre
"""
import base64
import csv
import re
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlparse

import duckdb
import httpx
from bs4 import BeautifulSoup

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
N = int(ARGS[0]) if ARGS else 100
REUSAR = "--reusar" in sys.argv
AQUI = Path(__file__).parent
INDICE = AQUI.parent / "visor/web/datos/indice.parquet"
AVISOS = AQUI.parent / "visor/web/datos/avisos.parquet"
SALIDA = AQUI / f"plataformas_top{N}.csv"
PAUSA = 2.5  # segundos entre consultas al buscador

# Dominio (o parte del HTML) -> plataforma
PLATAFORMAS = [
    ("buk.cl", "Buk"), ("bukhr.com", "Buk"), ("trabajando.com", "Trabajando.com"), ("trabajando.cl", "Trabajando.com"),
    ("laborum.cl", "Laborum"), ("computrabajo.com", "Computrabajo"), ("empleospublicos.cl", "Empleos Públicos"),
    ("getonbrd.com", "Get on Board"), ("hiringroom.com", "HiringRoom"), ("successfactors", "SAP SuccessFactors"),
    ("myworkdayjobs.com", "Workday"), ("workday.com", "Workday"), ("taleo.net", "Oracle Taleo"),
    ("oraclecloud.com/hcmUI", "Oracle HCM"), ("greenhouse.io", "Greenhouse"), ("lever.co", "Lever"),
    ("teamtailor.com", "Teamtailor"), ("smartrecruiters.com", "SmartRecruiters"), ("bne.cl", "BNE"),
    ("chiletrabajos.cl", "Chiletrabajos"), ("indeed.com", "Indeed"), ("hiringroom", "HiringRoom"),
    ("pandape", "Pandapé"), ("luk.cl", "Luk"), ("talana.com", "Talana"), ("rex.cl", "Rex+"),
    ("icims.com", "iCIMS"), ("jobvite.com", "Jobvite"), ("recruitee.com", "Recruitee"), ("breezy.hr", "Breezy"),
    ("forms.gle", "Formulario Google"), ("docs.google.com/forms", "Formulario Google"),
]
# Sitios que no son de la empresa
DIRECTORIOS = ("linkedin.", "wikipedia.", "facebook.", "instagram.", "twitter.", "x.com", "youtube.", "genealog",
               "boletaofactura", "empresite", "datosempresa", "chileempresas", "mercantil.com", "dnb.com", "rutificador",
               "registrodeempresasysociedades", "emol.", "latercera.", "biobiochile", "df.cl", "glassdoor", "indeed.",
               "computrabajo", "laborum", "trabajando", "bing.com", "msn.com", "infobel", "cylex", "paginasamarillas",
               "amarillas", "yelp", "google.", "duckduckgo", "chilecompra", "mercadopublico", "sii.cl", "bcn.cl",
               "reclamos.cl", "foursquare", "tripadvisor", "waze", "ciudad.cl", "opensanctions", "cmfchile", "bolsa")
PALABRAS_EMPLEO = re.compile(r"trabaja|empleo|carrera|postula|talento|careers?|jobs?|únete|unete|work with|recluta|vacante|oportunidades laborales", re.I)
SOBRAN = re.compile(r"\b(S\.?A\.?|SPA|S\.?P\.?A\.?|LIMITADA|LTDA\.?|E\.?I\.?R\.?L\.?|EMPRESA DE SERVICIOS TRANSITORIOS|EST|CHILE|Y CIA\.?|SOCIEDAD|ANONIMA|ANÓNIMA|COMERCIAL|INVERSIONES)\b\.?", re.I)

PUBLICO = re.compile(r"\b(SERVICIO (DE )?SALUD|MUNICIPALIDAD|MINISTERIO|DIRECCION GENERAL|DIRECCI[OÓ]N|GENDARMERIA|CARABINEROS|"
                     r"FUERZA AEREA|EJERCITO|ARMADA|JUNTA NACIONAL|CORP NACIONAL|PODER JUDICIAL|HOSPITAL|COMPLEJO ASISTENCIAL|"
                     r"SUBSECRETAR|INTENDENCIA|GOBIERNO REGIONAL|UNIVERSIDAD DE CHILE|UNIVERSIDAD DE (SANTIAGO|VALPARAISO|CONCEPCION)|"
                     r"POLICIA DE INVESTIGACIONES|DIVISI[OÓ]N DE PERSONAL|CORP MUNICIPAL)\b", re.I)
# Razón social -> marca con la que se busca (las que no se parecen)
MARCAS = {
    "ADMINISTRADORA DE SUPERMERCADOS HIPER": "Lider Walmart Chile", "ADMINISTRADORA DE SUPERMERCADOS EXPRES": "Lider Express Walmart Chile",
    "ADMINISTRADORA DE VENTAS AL DETALLE": "Walmart Chile", "ABARROTES ECONOMICOS": "Acuenta Walmart Chile",
    "KENTUCKY FOODS": "KFC Chile", "ARCOS DORADOS": "McDonald's Chile", "COMERCIAL ECCSA": "Ripley Chile",
    "RENDIC HERMANOS": "Unimarc", "HIPERMERCADOS TOTTUS": "Tottus", "SANTA ISABEL ADMINISTRADORA": "Santa Isabel Cencosud",
    "JUMBO SUPERMERCADOS": "Jumbo Cencosud", "FUNDACION EDUCACIONAL PARA EL DESAROLLO INTEGRAL": "Fundación Integra",
    "CORP NACIONAL DEL COBRE": "Codelco", "CORP NACIONAL FORESTAL": "Conaf", "JUNTA NACIONAL DE JARDINES": "Junji",
    "SOC DE SERVICIOS DE ALIMENTACION": "Sodexo Chile", "MARKETING Y PROMOCIONES": "Marketing y Promociones Chile",
    "ASOC CHILENA DE SEGURIDAD": "ACHS", "FUND INSTITUTO PROFESIONAL DUOC": "Duoc UC", "CORPORACION INSTITUTO PROFESIONAL INAC": "Inacap",
    "PONTIFICIA UNIVERSIDAD CATOLICA": "Pontificia Universidad Católica de Chile UC", "EMPRESAS CAROZZI": "Carozzi",
    "SALUD Y VIDA": "Salud y Vida Chile", "SODIMAC": "Sodimac", "BANCO DE CREDITO E INVERSIONES": "Banco BCI",
    "COMPLEJO ASISTENCIAL DR. SOTERO": "Hospital Sótero del Río",
}
# Palabras que no sirven para comprobar que un sitio es de la empresa
GENERICAS = {"chile", "empresa", "servicios", "servicio", "grupo", "sociedad", "corporacion", "corp", "administradora",
             "limitada", "spa", "est", "transitorios", "integrales", "generales", "de", "del", "la", "las", "los", "y", "s", "a",
             "banco", "constructora", "ingenieria", "construccion", "fundacion", "instituto", "industriales", "outsourcing"}

cli = httpx.Client(headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
                            "Accept-Language": "es-CL,es;q=0.9"}, follow_redirects=True, timeout=20)


def nombre_corto(razon):
    n = SOBRAN.sub(" ", razon.replace("�", ""))
    return re.sub(r"\s+", " ", n).strip(" .,-") or razon


def bing(q, intento=0):
    time.sleep(PAUSA)
    r = cli.get("https://www.bing.com/search", params={"q": q, "cc": "CL", "setlang": "es"})
    s = BeautifulSoup(r.text, "lxml")
    urls = []
    for a in s.select("li.b_algo h2 a"):
        h = a.get("href", "")
        if "bing.com/ck/" in h:  # el enlace real va en u=a1<base64>
            u = parse_qs(urlparse(h).query).get("u", [""])[0]
            if u.startswith("a1"):
                try:
                    h = base64.urlsafe_b64decode(u[2:] + "=" * (-len(u[2:]) % 4)).decode()
                except Exception:
                    continue
        urls.append(h)
    if not urls and intento < 2:  # Bing a veces responde vacío si se le pregunta seguido: esperar y reintentar
        time.sleep(15 * (intento + 1))
        return bing(q, intento + 1)
    return urls


def plataforma_en(texto):
    t = texto.lower()
    encontradas = []
    for clave, nombre in PLATAFORMAS:
        if clave in t and nombre not in encontradas:
            encontradas.append(nombre)
    return encontradas


def bajar(url):
    try:
        r = cli.get(url)
        return str(r.url), r.text if r.status_code < 400 else ""
    except Exception:
        return url, ""


def claves(nombre):
    import unicodedata
    t = unicodedata.normalize("NFKD", nombre.lower()).encode("ascii", "ignore").decode()
    return [w for w in re.findall(r"[a-z0-9']+", t) if len(w) > 2 and w not in GENERICAS]


def claves_todas(palabras):
    return palabras


def sitio_valido(url, palabras):
    """El dominio o el título/portada del sitio deben mencionar a la empresa."""
    dom = urlparse(url).netloc.lower().removeprefix("www.")
    junto = "".join(claves_todas(palabras))
    if any(d in dom for d in DIRECTORIOS):
        return False
    if not (dom.endswith(".cl") or any(p in dom for p in palabras)):
        return False  # un .com sin el nombre de la empresa casi siempre es ruido
    if any(p.replace("'", "") in dom for p in palabras) or (len(junto) > 5 and junto in dom.replace("-", "")):
        return True
    _, html = bajar(f"{urlparse(url).scheme}://{urlparse(url).netloc}")
    s = BeautifulSoup(html, "lxml") if html else None
    titulo = (s.title.get_text(" ", strip=True).lower() if s and s.title else "")
    return bool(palabras) and sum(p in titulo for p in palabras) >= max(1, len(palabras) // 2)


def revisar(razon):
    fila = {"sitio_web": "", "pagina_empleos": "", "plataforma": "", "confianza": "baja", "nota": ""}
    if PUBLICO.search(razon) and not any(k in razon.upper() for k in MARCAS):
        fila.update(sitio_web="https://www.empleospublicos.cl", pagina_empleos="https://www.empleospublicos.cl",
                    plataforma="Empleos Públicos", confianza="alta", nota="organismo público: postula por Empleos Públicos")
        return fila
    corto = nombre_corto(razon)
    palabras = claves(corto)
    if not palabras:  # nombres solo con palabras genéricas ("Banco de Chile"): se usan todas
        palabras = [w for w in re.findall(r"[a-z]+", corto.lower()) if w not in {"de", "del", "la", "las", "los", "y"}]
    # 1) sitio oficial: primer resultado que pase la validación
    resultados = bing(f"{corto} Chile")
    sitio = next((u for u in resultados[:6] if sitio_valido(u, palabras)), "")
    # 2) búsqueda de empleos: puede dar directo la página de empleos o la plataforma
    empleo = bing(f"{corto} Chile trabaja con nosotros postular")
    plats = []
    for u in empleo[:6]:
        p = plataforma_en(u)
        # solo cuenta si la URL de la plataforma menciona a la empresa
        if p and any(w in u.lower() for w in palabras):
            plats += [x for x in p if x not in plats]
            fila["pagina_empleos"] = fila["pagina_empleos"] or u
    if sitio:
        fila["sitio_web"] = f"{urlparse(sitio).scheme}://{urlparse(sitio).netloc}"
        base, html = bajar(fila["sitio_web"])
        if html:
            s = BeautifulSoup(html, "lxml")
            links = [(a.get_text(" ", strip=True), urljoin(base, a.get("href", ""))) for a in s.select("a[href]")]
            cand = [h for t, h in links if PALABRAS_EMPLEO.search(t) or PALABRAS_EMPLEO.search(h)]
            for h in cand[:3]:
                p = plataforma_en(h)
                if p:
                    plats += [x for x in p if x not in plats]
                    fila["pagina_empleos"] = fila["pagina_empleos"] or h
                    break
            else:
                if cand:
                    fila["pagina_empleos"] = fila["pagina_empleos"] or cand[0]
                    _, html2 = bajar(cand[0])
                    p = plataforma_en(html2)
                    plats += [x for x in p if x not in plats]
                    if not p and html2:
                        fila["nota"] = "página de empleos propia o sin plataforma reconocida"
        else:
            fila["nota"] = "el sitio no respondió"
    if plats:
        fila["plataforma"] = ", ".join(plats)
        fila["confianza"] = "alta" if fila["sitio_web"] and fila["pagina_empleos"] else "media"
    elif fila["pagina_empleos"]:
        fila["plataforma"] = "Formulario/página propia"
        fila["confianza"] = "media"
    return fila


NOMBRES_PORTAL = {"trabajando": "Trabajando.com", "laborum": "Laborum", "computrabajo": "Computrabajo", "bne": "BNE",
                  "chiletrabajos": "Chiletrabajos", "getonboard": "Get on Board", "empleospublicos": "Empleos Públicos",
                  "luk": "Luk", "psgrupohunting": "PS Grupo Hunting"}


def cruce_avisos():
    """rut_num -> (n avisos, [portales], url de un aviso) según los avisos ya vistos por el buscador."""
    filas = duckdb.sql(f"""SELECT rut_num, count(*) n, list(DISTINCT p ORDER BY p) ps, any_value(url) url FROM
        (SELECT rut_num, url, unnest(string_split(portales, ', ')) p FROM '{AVISOS.as_posix()}' WHERE rut_num IS NOT NULL)
        GROUP BY 1""").fetchall()
    return {r: (n, [NOMBRES_PORTAL.get(p, p) for p in ps], url) for r, n, ps, url in filas}


def combinar(fila, cruce):
    """Suma el cruce al resultado web: lo visto en avisos reales manda sobre «página propia» o sin dato."""
    if not cruce:
        fila["fuente"] = "web" if fila["plataforma"] else ""
        return fila
    n, portales, url = cruce
    web = [p for p in fila["plataforma"].split(", ") if p and p != "Formulario/página propia"]
    fila["avisos_portales"] = f"{n} avisos: {', '.join(portales)}"
    fila["plataforma"] = ", ".join(dict.fromkeys(portales + web))
    fila["pagina_empleos"] = fila["pagina_empleos"] or url
    fila["confianza"] = "alta"
    fila["fuente"] = "avisos + web" if web or fila["sitio_web"] else "avisos"
    return fila


def main():
    empresas = duckdb.sql(f"""SELECT rut_num, any_value(dv) dv, any_value(razon_social) razon_social, max(trabajadores) trabajadores
        FROM '{INDICE.as_posix()}' GROUP BY rut_num ORDER BY trabajadores DESC LIMIT {N}""").fetchall()
    cruce = cruce_avisos()
    previo = {}
    if REUSAR and SALIDA.exists():
        with SALIDA.open(encoding="utf-8-sig") as f:
            previo = {r["rut"]: r for r in csv.DictReader(f)}
    inicio = time.time()
    campos = ["rut", "razon_social", "trabajadores", "sitio_web", "pagina_empleos", "plataforma", "confianza", "fuente",
              "avisos_portales", "nota"]
    filas_salida = []
    for i, (rut, dv, razon, trab) in enumerate(empresas, 1):
        clave = f"{rut}-{dv}"
        if clave in previo:  # resultado web anterior, sin lo que agregó un cruce previo
            p = previo[clave]
            fila = {k: p.get(k, "") for k in ("sitio_web", "pagina_empleos", "plataforma", "confianza", "nota")}
            if p.get("fuente", "").startswith("avisos"):
                fila["plataforma"] = ", ".join(x for x in fila["plataforma"].split(", ") if x not in p.get("avisos_portales", ""))
                if p.get("pagina_empleos") and p["pagina_empleos"] in {v[2] for v in cruce.values()}:
                    fila["pagina_empleos"] = ""
        else:
            try:
                fila = revisar(razon)
            except Exception as e:
                fila = {"sitio_web": "", "pagina_empleos": "", "plataforma": "", "confianza": "baja", "nota": f"error: {e}"}
        fila = combinar(fila, cruce.get(rut))
        filas_salida.append({"rut": clave, "razon_social": razon, "trabajadores": trab, **fila})
        if clave not in previo:
            print(f"{i:>4}/{N} {time.time()-inicio:6.0f}s  {fila['confianza']:5}  {fila['plataforma'][:30]:30}  {razon[:50]}", flush=True)
    with SALIDA.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, campos, extrasaction="ignore")
        w.writeheader()
        w.writerows(filas_salida)
    print(f"listo en {time.time()-inicio:.0f} s -> {SALIDA}")


if __name__ == "__main__":
    main()
