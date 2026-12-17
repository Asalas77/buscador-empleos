"""Nombres del SII para mostrar: el SII los publica en mayúsculas y casi siempre sin tildes.

nombre_comuna('PENALOLEN') -> 'Peñalolén'; texto_sii('CONSTRUCCION') -> 'Construcción';
nombre_region('XIII REGION METROPOLITANA') -> 'Metropolitana'.
Los usan generar_tablero.py y visor/preparar_datos.py.
"""
import re
import unicodedata

TILDES = {w: w2 for w2 in """
  curicó concepción viña ñuñoa peñalolén maipú conchalí estación joaquín ramón valparaíso chillán copiapó ángeles
  peñaflor josé concón quilpué pucón cañete alhué curacaví maría maullín chaitén vicuña tomé hualpén purén toltén
  pitrufquén vilcún unión río aysén ibáñez olmué quillón ñuble ñiquén combarbalá chañaral máfil licantén hualañé
  vichuquén longaví bárbara tirúa álamos mulchén traiguén vélez puqueldón queilén quellón hualaihué futaleufú
  antártica camiña ollagüe puchuncaví fernández doñihue machalí requínoa chépica colbún biobío bío ránquil fabián
  nicolás curacautín región atención órganos científicas técnicas pública ganadería vehículos enseñanza
  ingeniería tecnología logística química farmacéuticos plásticos metálicos eléctricos electrónicos
  hidráulicas mecánicos minería agrícola agrícolas pecuaria periódicos médicos odontológicos clínicas veterinarios
  públicos públicas jurídicas automóviles válvulas cálculo análisis teléfonos tráfico vía básicos básica
  económicas económicos tránsito artículos geológica crédito crédito gráficos aéreo aérea marítimo químicos
  cerámica lácteos depósito depósitos pólizas código artísticas artísticos móvil móviles crédito
  compañías anónima anónimas autónomo jurídica""".split() for w in [unicodedata.normalize('NFKD', w2).encode('ascii', 'ignore').decode()]}
MENORES = {"de", "del", "la", "las", "los", "el", "y", "e", "en", "a", "al", "o", "u", "por", "para", "con", "sin"}
ESPECIALES = {"EST CENTRAL": "Estación Central", "LLAILLAY": "Llay-Llay", "SIN COMUNA": "Sin comuna"}


def _palabra(w):
    base = TILDES.get(w)
    if base:
        return base
    return re.sub(r"(?<=..)ion$", "ión", w)


def nombre_comuna(c):
    if not c:
        return c
    if c in ESPECIALES:
        return ESPECIALES[c]
    ws = [_palabra(w) for w in c.lower().split()]
    return " ".join(w if i and w in MENORES else w[:1].upper() + w[1:] for i, w in enumerate(ws))


def texto_sii(t):
    """Rubro o actividad en minúsculas con mayúscula inicial y tildes."""
    if not t:
        return t
    if t == "Valor por Defecto":
        return "Sin rubro informado"
    s = re.sub(r"[a-zñ]+", lambda m: _palabra(m.group()), t.lower()).replace(" osfl", " OSFL")
    return s[:1].upper() + s[1:]


REGIONES = {
    "I": "Tarapacá", "II": "Antofagasta", "III": "Atacama", "IV": "Coquimbo", "V": "Valparaíso",
    "VI": "O'Higgins", "VII": "Maule", "VIII": "Biobío", "IX": "La Araucanía", "X": "Los Lagos",
    "XI": "Aysén", "XII": "Magallanes", "XIII": "Metropolitana", "XIV": "Los Ríos", "XV": "Arica y Parinacota",
    "XVI": "Ñuble"}


def nombre_region(r):
    if not r:
        return r
    return REGIONES.get(r.split(" ")[0], "Sin información")
