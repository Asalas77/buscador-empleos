"""Afinidad entre un aviso y tu perfil (sección [perfil] de config.toml), de 0 a 100.

Pesa más lo que aparece en el título que en la descripción: "Jefe de Proyectos TI" en el
título dice más que una mención a "jefe de proyectos" en los requisitos.
"""

import re

from .normalizar import texto_busqueda

_GRUPOS = ("cargos", "cargos_alternativos", "tecnologias", "lugares", "preferir", "evitar")
# Un cargo en el título vale una vez (si no, "Desarrollador Full Stack" sumaría dos cargos).
_CARGO_TITULO, _ALTERNATIVO_TITULO = 50, 30
# (puntos por coincidencia, máximo de coincidencias que suman)
_CARGO_TEXTO, _TEC_TITULO, _TEC_TEXTO = (8, 2), (12, 3), (4, 5)
_LUGAR, _PREFERIR, _EVITAR = 12, 10, -40


def _patron(termino: str) -> re.Pattern:
    t = texto_busqueda(termino)
    cuerpo = r"\s+".join(re.escape(p) for p in t.split())
    izquierda = r"(?<![a-z0-9])" if t[:1].isalnum() else ""
    # "jefe de proyecto" calza con "jefe de proyectos"; "desarrollador" con "desarrolladores"
    plural = r"(?:e?s)?" if t[-1:].isalnum() else ""
    return re.compile(izquierda + cuerpo + plural + r"(?![a-z0-9])")


class Perfil:
    def __init__(self, config: dict | None):
        config = config or {}
        self.terminos = {g: [(t, _patron(t)) for t in config.get(g, []) if texto_busqueda(t)] for g in _GRUPOS}

    def __bool__(self) -> bool:
        return any(self.terminos[g] for g in ("cargos", "cargos_alternativos", "tecnologias"))

    def _calzan(self, grupo: str, texto: str, excepto=()) -> list[str]:
        return [t for t, p in self.terminos[grupo] if t not in excepto and p.search(texto)]

    def evaluar(self, titulo: str, descripcion: str = "", ubicacion: str = "") -> tuple[int, list[str]]:
        """Devuelve (puntaje 0-100, términos que calzaron). Los términos a evitar van con '−'."""
        tt, td = texto_busqueda(titulo), texto_busqueda(descripcion)
        todo = f"{tt} {td} {texto_busqueda(ubicacion)}"

        cargos_t = self._calzan("cargos", tt)
        alternativos_t = self._calzan("cargos_alternativos", tt)
        cargos_d = self._calzan("cargos", td, cargos_t) + self._calzan("cargos_alternativos", td, alternativos_t)
        tec_t = self._calzan("tecnologias", tt)
        tec_d = self._calzan("tecnologias", td, tec_t)
        lugares = self._calzan("lugares", todo)
        preferir = self._calzan("preferir", tt)
        evitar = self._calzan("evitar", tt)

        puntos = _CARGO_TITULO if cargos_t else _ALTERNATIVO_TITULO if alternativos_t else 0
        puntos += sum(
            peso * min(len(calzan), tope)
            for (peso, tope), calzan in ((_CARGO_TEXTO, cargos_d), (_TEC_TITULO, tec_t), (_TEC_TEXTO, tec_d))
        )
        puntos += (_LUGAR if lugares else 0) + (_PREFERIR if preferir else 0) + (_EVITAR if evitar else 0)
        motivos = (
            cargos_t + alternativos_t + cargos_d + tec_t + tec_d + lugares[:1] + preferir[:1]
            + [f"−{t}" for t in evitar]
        )
        # un término puede estar en dos grupos (p. ej. "sap business one" es cargo y tecnología)
        return max(0, min(100, puntos)), list(dict.fromkeys(motivos))
