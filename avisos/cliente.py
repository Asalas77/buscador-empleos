"""Cliente HTTP cortés: pausa entre pedidos al mismo sitio y reintenta errores transitorios."""

import random
import time
from urllib.parse import urlsplit

import httpx


class Bloqueado(Exception):
    """El portal rechazó el pedido (403): probablemente lo tomó por un bot."""


class Cliente:
    def __init__(self, user_agent: str, pausa=(2.0, 5.0), reintentos: int = 3, timeout: float = 25.0,
                 pausa_por_sitio: dict | None = None):
        self.pausa = pausa
        # pausas más largas para sitios sensibles, p. ej. {"cl.computrabajo.com": (6, 10)}
        self.pausa_por_sitio = pausa_por_sitio or {}
        self.reintentos = reintentos
        self._ultimo: dict[str, float] = {}
        self._http = httpx.Client(
            headers={"User-Agent": user_agent, "Accept-Language": "es-CL,es;q=0.9"},
            timeout=timeout,
            follow_redirects=True,
        )

    def get(self, url: str, **kw) -> httpx.Response:
        return self._pedir("GET", url, **kw)

    def post(self, url: str, **kw) -> httpx.Response:
        return self._pedir("POST", url, **kw)

    def cerrar(self):
        self._http.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.cerrar()

    def _esperar(self, host: str):
        previo = self._ultimo.get(host)
        if previo is not None:
            falta = random.uniform(*self.pausa_por_sitio.get(host, self.pausa)) - (time.monotonic() - previo)
            if falta > 0:
                time.sleep(falta)
        self._ultimo[host] = time.monotonic()

    def _pedir(self, metodo: str, url: str, **kw) -> httpx.Response:
        host = urlsplit(url).netloc
        for intento in range(1, self.reintentos + 1):
            self._esperar(host)
            espera = 5 * 2 ** (intento - 1)
            try:
                r = self._http.request(metodo, url, **kw)
            except httpx.TransportError as e:
                error: Exception = e
            else:
                if r.status_code == 403:
                    raise Bloqueado(f"{host} respondió 403 (bloqueo anti-bots)")
                if r.status_code not in (429, 500, 502, 503, 504):
                    r.raise_for_status()
                    return r
                error = httpx.HTTPStatusError(f"{r.status_code} en {url}", request=r.request, response=r)
                if (retry_after := r.headers.get("Retry-After", "")).isdigit():
                    espera = max(espera, int(retry_after))
            if intento < self.reintentos:
                time.sleep(espera)
        raise error
