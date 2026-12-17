"""Deduplicación de avisos en tres capas.

A. Identidad: el par (portal, id del aviso) ya se vio -> solo se actualiza la fecha.
B. Huella: título, empresa y comuna normalizados coinciden -> reposteo del mismo aviso.
C. Similitud: MinHash/LSH propone candidatos parecidos y RapidFuzz decide si es el mismo
   aviso con variaciones (otro portal, título reescrito, empresa escrita distinto).

Lo que queda en zona gris se guarda como aviso nuevo marcado "posible duplicado de #N";
si lo es, se une a mano con `python -m avisos unir`.
"""

import random
import zlib

from rapidfuzz import fuzz

from .modelo import Aviso
from .normalizar import (
    comuna, empresa_clave, empresa_distintiva, huella, norm, parse_sueldo, titulo_clave,
    ubicaciones_compatibles,
)

# Resultado de registrar una publicación.
CONOCIDO, NUEVO, HUELLA, SIMILAR, POSIBLE = "conocido", "nuevo", "huella", "similar", "posible"
# Veredicto de comparar dos avisos.
MISMO, DISTINTO = "mismo", "distinto"

NUM_PERM, BANDAS = 64, 16  # 16 bandas de 4 filas: candidato desde ~50% de similitud Jaccard
_FILAS = NUM_PERM // BANDAS
_PRIMO = (1 << 61) - 1
_rng = random.Random(20261022)  # semilla fija: las firmas ya guardadas deben seguir valiendo
_PERMS = [(_rng.randrange(1, _PRIMO), _rng.randrange(_PRIMO)) for _ in range(NUM_PERM)]
MAX_CANDIDATOS = 300


def firma(aviso: Aviso) -> list[int]:
    """Firma MinHash de trigramas de 'cargo + empresa'."""
    texto = f"{titulo_clave(aviso.titulo, comuna(aviso.ubicacion))} {empresa_clave(aviso.empresa)}".strip()
    trigramas = {texto[i:i + 3] for i in range(max(1, len(texto) - 2))}
    hashes = [zlib.crc32(t.encode()) for t in trigramas]
    return [min((a * h + b) % _PRIMO for h in hashes) for a, b in _PERMS]


def bandas(sig: list[int]) -> list[tuple[int, int]]:
    return [(i, zlib.crc32(repr(sig[i * _FILAS:(i + 1) * _FILAS]).encode())) for i in range(BANDAS)]


def _sim_titulo(a: str, b: str) -> float:
    # token_set solo da 100 si un título contiene al otro ("guardia" vs "guardia nocturno os10");
    # promediar con token_sort castiga esa diferencia. La comparación sin espacios rescata
    # títulos casi idénticos letra a letra ("Guardia OS-10" vs "Guardias OS10").
    por_palabras = (fuzz.token_set_ratio(a, b) + fuzz.token_sort_ratio(a, b)) / 2
    return max(por_palabras, fuzz.ratio(a.replace(" ", ""), b.replace(" ", "")))


def _hay_sustitucion(ta: str, tb: str) -> bool:
    """True si cada título tiene palabras que el otro no ('día' vs 'noche', 'Maipú' vs 'Reñaca').

    Eso suele indicar vacantes distintas aunque el resto del título calce. Que un título solo
    *agregue* palabras ('… (OS10)') no cuenta, ni las diferencias de plural, tipeo o espaciado.
    """
    pa, pb = ta.split(), tb.split()
    solo_a, solo_b = set(pa) - set(pb), set(pb) - set(pa)
    for x in sorted(solo_a):  # plural o tipeo: 'supermercado(s)', 'Qu(i)licura'
        if par := next((y for y in sorted(solo_b) if fuzz.ratio(x, y) >= 85), None):
            solo_a.discard(x)
            solo_b.discard(par)
    if not solo_a or not solo_b:
        return False
    # espaciado: 'os 10' vs 'os10'
    return "".join(p for p in pa if p in solo_a) != "".join(p for p in pb if p in solo_b)


def _trigramas_palabras(texto: str) -> set[str]:
    p = norm(texto[:3000]).split()
    return {" ".join(p[i:i + 3]) for i in range(len(p) - 2)}


def similitud_descripcion(a: str, b: str) -> float | None:
    """% del texto más corto contenido en el otro; None si alguno es muy corto para opinar.

    Se usa contención y no Jaccard porque algunos portales solo muestran un extracto.
    """
    ta, tb = _trigramas_palabras(a or ""), _trigramas_palabras(b or "")
    if min(len(ta), len(tb)) < 10:
        return None
    return 100 * len(ta & tb) / min(len(ta), len(tb))


def comparar(a: Aviso, b: Aviso) -> tuple[str, float]:
    """Devuelve (MISMO | POSIBLE | DISTINTO, puntaje 0-100)."""
    ca, cb = comuna(a.ubicacion), comuna(b.ubicacion)
    if not ubicaciones_compatibles(ca, cb):
        return DISTINTO, 0.0
    ka, kb = titulo_clave(a.titulo, ca), titulo_clave(b.titulo, cb)
    t = _sim_titulo(ka, kb)
    ea, eb = empresa_clave(a.empresa), empresa_clave(b.empresa)
    e = fuzz.token_set_ratio(empresa_distintiva(ea), empresa_distintiva(eb)) if ea and eb else None
    d = similitud_descripcion(a.descripcion, b.descripcion)
    puntaje = round((t + (t if e is None else e) + (t if d is None else d)) / 3, 1)

    if e is not None and e < 70:
        return DISTINTO, puntaje  # otra empresa
    # Con la comuna incluida: si un aviso dice "Talca" en la ubicación y el otro "Linares" en
    # el título, quitarla de un solo lado escondería la diferencia.
    if _hay_sustitucion(titulo_clave(a.titulo), titulo_clave(b.titulo)):
        # Misma empresa, otra sucursal/turno/jornada. Las cadenas usan la misma descripción
        # en todas sus tiendas, así que un texto idéntico no prueba que sea el mismo aviso.
        return DISTINTO, puntaje
    if e is None and (d is None or d < 40):
        return DISTINTO, puntaje  # sin empresa, solo el texto puede confirmar que es el mismo

    if e is not None and t >= 90 and e >= 85:
        veredicto = MISMO if d is None or d >= 40 else POSIBLE
    elif d is not None and d >= 85 and t >= 85:
        veredicto = MISMO
    elif t >= 85:
        veredicto = POSIBLE
    else:
        veredicto = DISTINTO
    if veredicto == MISMO and a.portal == b.portal and ka != kb:
        # En un mismo portal el reposteo suele repetir el título (eso lo resuelve la huella).
        # Si el título cambió ("… HyM Mall Alto Las Condes"), mejor que lo confirme una persona:
        # unir de más esconde un aviso; unir de menos solo cuesta leerlo.
        veredicto = POSIBLE
    return veredicto, puntaje


_RANGO = {MISMO: 2, POSIBLE: 1, DISTINTO: 0}


def _se_contradicen(a: Aviso, b: Aviso) -> bool:
    """Prueba fuerte de que son dos avisos: otra empresa, o cada título con una palabra propia.

    La ubicación no cuenta: los portales escriben distinto la del mismo aviso (Laborum
    "Providencia", Computrabajo "Las Condes").
    """
    ea, eb = empresa_clave(a.empresa), empresa_clave(b.empresa)
    if ea and eb and fuzz.token_set_ratio(empresa_distintiva(ea), empresa_distintiva(eb)) < 70:
        return True
    return _hay_sustitucion(titulo_clave(a.titulo), titulo_clave(b.titulo))


def _comparar_canonico(conn, aviso: Aviso, canonico: int) -> tuple[str, float]:
    """Vale la mejor comparación con las publicaciones del canónico, salvo que alguna lo contradiga.

    Si no, un título genérico hace de puente: "Desarrollador Full Stack" (Computrabajo) calza
    con "… Full-Stack Java" y también con "… Full-Stack React" (Get on Board), y los tres
    terminarían en un solo aviso aunque Java vs React dice que son dos.
    """
    mejor = (DISTINTO, 0.0)
    for f in conn.execute(
        """SELECT portal, external_id, url, titulo, empresa, ubicacion, descripcion
           FROM publicaciones WHERE canonico_id = ?""",
        (canonico,),
    ):
        otro = Aviso(
            portal=f["portal"], external_id=f["external_id"], url=f["url"], titulo=f["titulo"],
            empresa=f["empresa"] or "", ubicacion=f["ubicacion"] or "", descripcion=f["descripcion"] or "",
        )
        if _se_contradicen(aviso, otro):
            return DISTINTO, 0.0
        veredicto, puntaje = comparar(aviso, otro)
        if (_RANGO[veredicto], puntaje) > (_RANGO[mejor[0]], mejor[1]):
            mejor = (veredicto, puntaje)
    return mejor


def _buscar_similar(conn, aviso: Aviso, claves) -> tuple[int | None, str, float]:
    filtro = " OR ".join(["(l.banda = ? AND l.clave = ?)"] * len(claves))
    filas = conn.execute(
        f"""SELECT DISTINCT p.id, p.canonico_id
            FROM lsh l JOIN publicaciones p ON p.id = l.publicacion_id
            WHERE {filtro}
            ORDER BY p.id DESC LIMIT {MAX_CANDIDATOS}""",
        [x for banda_clave in claves for x in banda_clave],
    ).fetchall()

    mejor_veredicto, mejor_puntaje, mejor_canonico = DISTINTO, 0.0, None
    for canonico in dict.fromkeys(f["canonico_id"] for f in filas):
        veredicto, puntaje = _comparar_canonico(conn, aviso, canonico)
        if (_RANGO[veredicto], puntaje) > (_RANGO[mejor_veredicto], mejor_puntaje):
            mejor_veredicto, mejor_puntaje, mejor_canonico = veredicto, puntaje, canonico

    if mejor_veredicto == DISTINTO:
        return None, NUEVO, 0.0
    return mejor_canonico, (SIMILAR if mejor_veredicto == MISMO else POSIBLE), mejor_puntaje


def registrar(conn, aviso: Aviso, busqueda: str, ts: str) -> str:
    """Guarda la publicación, la asocia a su aviso canónico y devuelve qué capa la resolvió."""
    fila = conn.execute(
        "SELECT id FROM publicaciones WHERE portal = ? AND external_id = ?",
        (aviso.portal, aviso.external_id),
    ).fetchone()
    if fila:
        conn.execute("UPDATE publicaciones SET visto_ultima = ? WHERE id = ?", (ts, fila["id"]))
        return CONOCIDO

    h = huella(aviso)
    claves = bandas(firma(aviso))
    fila = conn.execute(
        "SELECT canonico_id FROM publicaciones WHERE huella = ? ORDER BY id DESC LIMIT 1", (h,)
    ).fetchone()
    if fila:
        canonico, tipo, puntaje = fila["canonico_id"], HUELLA, 100.0
    else:
        canonico, tipo, puntaje = _buscar_similar(conn, aviso, claves)

    if tipo in (NUEVO, POSIBLE):
        canonico = conn.execute(
            "INSERT INTO canonicos (titulo, empresa, ubicacion, creado, actualizado, posible_de)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (aviso.titulo, aviso.empresa, aviso.ubicacion, ts, ts, canonico if tipo == POSIBLE else None),
        ).lastrowid
    else:
        conn.execute("UPDATE canonicos SET actualizado = ? WHERE id = ?", (ts, canonico))

    pub = conn.execute(
        """INSERT INTO publicaciones
           (canonico_id, portal, external_id, url, titulo, empresa, ubicacion, sueldo, sueldo_clp,
            descripcion, publicado, huella, coincidencia, puntaje, busqueda, visto_primera, visto_ultima)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            canonico, aviso.portal, aviso.external_id, aviso.url, aviso.titulo, aviso.empresa,
            aviso.ubicacion, aviso.sueldo, parse_sueldo(aviso.sueldo), aviso.descripcion,
            aviso.publicado, h, tipo, puntaje if tipo != NUEVO else None, busqueda, ts, ts,
        ),
    ).lastrowid
    conn.executemany(
        "INSERT OR IGNORE INTO lsh (banda, clave, publicacion_id) VALUES (?, ?, ?)",
        [(banda, clave, pub) for banda, clave in claves],
    )
    return tipo


def unir(conn, destino: int, origen: int) -> int:
    """Funde el canónico `origen` dentro de `destino`. Devuelve cuántas publicaciones movió."""
    for cid in (destino, origen):
        if not conn.execute("SELECT 1 FROM canonicos WHERE id = ?", (cid,)).fetchone():
            raise ValueError(f"no existe el aviso #{cid}")
    if destino == origen:
        raise ValueError("no se puede unir un aviso consigo mismo")
    movidas = conn.execute(
        "UPDATE publicaciones SET canonico_id = ?, coincidencia = 'similar' WHERE canonico_id = ?",
        (destino, origen),
    ).rowcount
    conn.execute("UPDATE canonicos SET posible_de = NULL WHERE posible_de = ?", (origen,))
    conn.execute("DELETE FROM canonicos WHERE id = ?", (origen,))
    return movidas
