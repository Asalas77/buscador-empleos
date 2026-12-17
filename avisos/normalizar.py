"""Normalización de texto para comparar avisos publicados en portales distintos."""

import hashlib
import html
import re
import unicodedata
from datetime import date, datetime, timedelta

_PALABRAS_VACIAS = {
    "a", "al", "con", "de", "del", "e", "el", "en", "la", "las", "los",
    "o", "para", "por", "u", "un", "una", "y",
}
# Palabras que los avisos agregan al título para llamar la atención y que no cambian el cargo.
_RUIDO_TITULO = {
    "urgente", "urgentes", "se", "necesita", "necesitan", "busca", "buscan", "buscamos",
    "buscando", "requiere", "requieren", "solicita", "solicitan", "contrata", "contratacion",
    "inmediata", "inmediato", "importante", "empresa", "oferta", "empleo", "vacante",
    "vacantes", "nuevo", "nueva", "hoy",
}
_FORMAS_LEGALES = {
    "s", "a", "p", "sa", "spa", "ltda", "limitada", "eirl", "cia", "sociedad", "anonima", "acciones",
}
_EMPRESA_ANONIMA = ("confidencial", "importante empresa", "empresa importante", "empresa del rubro")
# "Conductor/a", "Ejecutivo(a)", "Operarios/as" -> se queda solo la raíz.
_GENERO = re.compile(r"(?<=\w)\s*[/(]\s*(?:a|as|o|os|es)\s*\)?(?!\w)")
_MONTO = re.compile(r"(\d{1,3}(?:\.\d{3})+|\d{5,})")
_MESES = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7,
    "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12,
}
_COMUNAS_RM = {
    "santiago", "cerrillos", "cerro navia", "conchali", "el bosque", "estacion central",
    "huechuraba", "independencia", "la cisterna", "la florida", "la granja", "la pintana",
    "la reina", "las condes", "lo barnechea", "lo espejo", "lo prado", "macul", "maipu", "nunoa",
    "pedro aguirre cerda", "penalolen", "providencia", "pudahuel", "quilicura", "quinta normal",
    "recoleta", "renca", "san joaquin", "san miguel", "san ramon", "vitacura", "puente alto",
    "pirque", "san jose de maipo", "colina", "lampa", "tiltil", "san bernardo", "buin",
    "calera de tango", "paine", "melipilla", "alhue", "curacavi", "maria pinto", "san pedro",
    "talagante", "el monte", "isla de maipo", "padre hurtado", "penaflor",
}
_SIN_LUGAR = {"chile", "todo chile", "remoto", "teletrabajo", "100 remoto"}


def _plano(texto: str | None) -> str:
    """Minúsculas y sin acentos ('Ñuñoa' -> 'nunoa')."""
    return unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()


def norm(texto: str | None) -> str:
    """Solo letras y números en minúscula, separados por un espacio."""
    return re.sub(r"[^a-z0-9]+", " ", _plano(texto)).strip()


def texto_busqueda(texto: str | None) -> str:
    """Como norm() pero conserva '.', '#' y '+' para poder buscar '.net', 'c#' o 'c++'."""
    t = re.sub(r"[^a-z0-9.#+]+", " ", _GENERO.sub("", _plano(texto)))
    return " ".join(t.split())


def limpio(texto: str | None) -> str:
    """Texto plano: sin etiquetas HTML ni entidades ('&#x1f9be;', '&amp;') y con espacios simples."""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", texto or "")).split())


def slug(texto: str) -> str:
    return "-".join(norm(texto).split())


def comuna(ubicacion: str | None) -> str:
    """'Santiago - Pudahuel, R.Metropolitana' -> 'pudahuel'; 'Copiapó, Región III' -> 'copiapo'."""
    lugar = (ubicacion or "").split(",")[0]
    if " - " in lugar:
        lugar = lugar.split(" - ")[-1]
    # Laborum escribe "Santiago de Chile" y "Provincia de Antofagasta"
    c = re.sub(r"^provincia de |\s+de chile$", "", norm(lugar))
    if c.startswith("region metropolitana") or c in ("rm", "metropolitana", "r metropolitana"):
        return "santiago"
    if c.startswith("region "):
        return ""  # solo trae la región: no sirve para distinguir
    return c


def ubicaciones_compatibles(a: str, b: str) -> bool:
    """Compara comunas ya normalizadas. 'Santiago' a secas suele significar toda la RM."""
    if not a or not b or a == b or a in _SIN_LUGAR or b in _SIN_LUGAR:
        return True
    if "santiago" in (a, b):
        return a in _COMUNAS_RM and b in _COMUNAS_RM
    return False


def titulo_clave(titulo: str, comuna_norm: str = "") -> str:
    """Título reducido al cargo: sin ruido, sin marcas de género y sin la comuna."""
    palabras = [
        p for p in norm(_GENERO.sub("", _plano(titulo))).split()
        if p not in _PALABRAS_VACIAS and p not in _RUIDO_TITULO
    ]
    if comuna_norm:
        de_la_comuna = set(comuna_norm.split())
        sin_comuna = [p for p in palabras if p not in de_la_comuna]
        palabras = sin_comuna or palabras
    return " ".join(palabras) or norm(titulo)


def empresa_clave(empresa: str | None) -> str:
    """Nombre de empresa sin forma legal; '' si es confidencial o genérico."""
    e = norm(empresa)
    if not e or any(x in e for x in _EMPRESA_ANONIMA):
        return ""
    clave = " ".join(p for p in e.split() if p not in _FORMAS_LEGALES and p not in _PALABRAS_VACIAS)
    return "" if clave in ("", "empresa") else clave


_GENERICOS_EMPRESA = {
    "ingenieria", "consultores", "consultora", "consultoria", "consulting", "servicios", "group", "grupo",
    "chile", "tecnologia", "tecnologias", "technology", "technologies", "solutions", "soluciones",
    "informatica", "sistemas", "comercial", "inversiones", "empresas", "compania", "corporacion",
    "holding", "latam", "gestion", "y",
}


def empresa_distintiva(clave: str) -> str:
    """Lo que distingue a una empresa de otra: 'dfv ingenieria' -> 'dfv', 'grupoexpro' -> 'expro'.

    Sin esto, "DFV Ingeniería" y "DRS Ingeniería" se parecen un 86% por la palabra común.
    También despega las palabras genéricas pegadas al nombre ('bctecnologia' -> 'bc').
    """
    distintivas = []
    for palabra in clave.split():
        if palabra in _GENERICOS_EMPRESA:
            continue
        for g in _GENERICOS_EMPRESA:
            if len(g) >= 4 and len(palabra) - len(g) >= 2:
                if palabra.startswith(g):
                    palabra = palabra[len(g):]
                elif palabra.endswith(g):
                    palabra = palabra[:-len(g)]
        distintivas.append(palabra)
    return " ".join(distintivas) or clave


def huella(aviso) -> str:
    """Hash de título+empresa+comuna: idéntico cuando el mismo aviso se vuelve a publicar."""
    com = comuna(aviso.ubicacion)
    emp = empresa_clave(aviso.empresa)
    partes = [titulo_clave(aviso.titulo, com), emp, com]
    if not emp:
        # Sin empresa, "Guardia de seguridad / Santiago" calza con decenas de avisos distintos:
        # se agrega el inicio de la descripción y, si no hay, la huella queda única.
        inicio = " ".join(norm(aviso.descripcion).split()[:30])
        partes.append(inicio if len(inicio) >= 60 else f"{aviso.portal}:{aviso.external_id}")
    return hashlib.sha1("|".join(partes).encode()).hexdigest()


def parse_sueldo(texto: str | None) -> int | None:
    """'$ 800.000,00 (Mensual)' -> 800000. En un rango devuelve el mínimo. En dólares, None."""
    if re.search(r"(?i)\bus\$|\busd\b", texto or ""):
        return None  # Get on Board publica en dólares: no se mezcla con los montos en pesos
    m = _MONTO.search(texto or "")
    return int(m.group(1).replace(".", "")) if m else None


def parse_fecha(texto: str | None, ahora: datetime) -> str | None:
    """Convierte las fechas relativas y absolutas de los portales a 'AAAA-MM-DD'."""
    if not texto:
        return None
    t = re.sub(r"\bhace una? ", "hace 1 ", norm(texto))
    m = re.search(r"hace (?:mas de )?(\d+) (minuto|hora|dia|semana|mes)", t)
    if m:
        n = int(m.group(1))
        delta = {
            "minuto": timedelta(minutes=n), "hora": timedelta(hours=n), "dia": timedelta(days=n),
            "semana": timedelta(weeks=n), "mes": timedelta(days=30 * n),
        }[m.group(2)]
        return (ahora - delta).date().isoformat()
    if "ayer" in t:
        return (ahora - timedelta(days=1)).date().isoformat()
    if "hoy" in t or re.search(r"hace \d+ segundo", t):
        return ahora.date().isoformat()
    try:
        if m := re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", texto):
            return date(int(m[1]), int(m[2]), int(m[3])).isoformat()
        if m := re.search(r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})", texto):
            return date(int(m[3]), int(m[2]), int(m[1])).isoformat()
        if (m := re.search(r"(\d{1,2}) de ([a-z]+) de (\d{4})", t)) and m[2] in _MESES:
            return date(int(m[3]), _MESES[m[2]], int(m[1])).isoformat()
    except ValueError:
        pass
    return None
