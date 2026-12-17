from dataclasses import dataclass


@dataclass
class Aviso:
    """Un aviso tal como aparece en un portal (una *publicación*)."""

    portal: str
    external_id: str
    url: str
    titulo: str
    empresa: str = ""
    ubicacion: str = ""
    sueldo: str = ""
    descripcion: str = ""
    publicado: str | None = None  # fecha ISO 'AAAA-MM-DD' si se pudo interpretar
