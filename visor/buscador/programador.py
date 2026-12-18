"""Programador del buscador dentro del contenedor: corre los portales una vez al día y actualiza los avisos del visor.

Variables de entorno:
  HORA_BUSQUEDA   hora diaria de la búsqueda, HH:MM en hora de Chile (por defecto 20:00)
  BASE_DATOS      base del buscador, en el volumen (por defecto /var/lib/buscador/avisos.db)
  DATOS_VISOR     carpeta que sirve nginx (por defecto /usr/share/nginx/html/datos)
  BUSCAR_AL_INICIAR  0 para no buscar al arrancar (pruebas locales: evita pedir a los portales en cada reinicio)

Al arrancar regenera avisos.parquet desde la base del volumen (así el visor muestra lo último aunque la
imagen sea más vieja) y, si la última búsqueda tiene más de un día, busca de inmediato.
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, "/app")
from avisos_visor import generar_avisos  # noqa: E402

ZONA = ZoneInfo("America/Santiago")
HORA = os.environ.get("HORA_BUSQUEDA", "20:00")
BASE = Path(os.environ.get("BASE_DATOS", "/var/lib/buscador/avisos.db"))
DATOS = Path(os.environ.get("DATOS_VISOR", "/usr/share/nginx/html/datos"))
CONFIG = Path("/app/config.toml")
MARCA = BASE.with_name("ultima_busqueda.txt")
BUSCAR_AL_INICIAR = os.environ.get("BUSCAR_AL_INICIAR", "1") != "0"


def log(msg):
    print(f"[buscador {datetime.now(ZONA):%Y-%m-%d %H:%M}] {msg}", flush=True)


def regenerar():
    n = generar_avisos(BASE, CONFIG, DATOS)
    log(f"avisos del visor: {n[0]} (con empresa del SII: {n[1]}, con comuna: {n[2]})")


def buscar():
    log("buscando en los portales…")
    publicar_estado(None, buscando=True)
    r = subprocess.run([sys.executable, "-m", "avisos", "--config", str(CONFIG), "correr"], cwd="/app")
    if r.returncode != 0:
        log(f"la búsqueda terminó con error ({r.returncode}); se regeneran igual los avisos ya guardados")
    MARCA.write_text(datetime.now(ZONA).isoformat())
    regenerar()


def publicar_estado(proxima_busqueda, buscando=False):
    """Escribe datos/estado.json para que la página muestre cuánto falta para la próxima búsqueda."""
    try:
        ultima = MARCA.read_text().strip()
    except OSError:
        ultima = None
    datos = {"ultima": ultima, "proxima": proxima_busqueda.isoformat() if proxima_busqueda else None, "buscando": buscando}
    tmp = DATOS / "estado.json.tmp"
    tmp.write_text(json.dumps(datos))
    tmp.replace(DATOS / "estado.json")


def proxima(ahora):
    h, m = (int(x) for x in HORA.split(":"))
    t = ahora.replace(hour=h, minute=m, second=0, microsecond=0)
    return t if t > ahora else t + timedelta(days=1)


def main():
    try:
        regenerar()
    except Exception as e:  # sin esto el visor igual funciona con los avisos de la imagen
        log(f"no se pudieron regenerar los avisos al iniciar: {e}")
    try:
        ultima = datetime.fromisoformat(MARCA.read_text().strip())
    except (OSError, ValueError):
        ultima = None
    if BUSCAR_AL_INICIAR and (ultima is None or datetime.now(ZONA) - ultima > timedelta(hours=24)):
        buscar()
    while True:
        t = proxima(datetime.now(ZONA))
        log(f"próxima búsqueda: {t:%Y-%m-%d %H:%M}")
        publicar_estado(t)
        time.sleep(max(1, (t - datetime.now(ZONA)).total_seconds()))
        try:
            buscar()
        except Exception as e:
            log(f"error en la búsqueda diaria: {e}")


if __name__ == "__main__":
    main()
