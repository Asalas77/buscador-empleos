# Visor de empresas del SII + buscador de empleos programado, en un solo contenedor.
# - nginx sirve la página y los Parquet (DuckDB corre en el navegador).
# - programador.py corre el buscador de portales una vez al día y regenera los avisos del visor.
#
# Se construye desde la carpeta empleos/ (necesita el paquete avisos/ y config.toml):
#   python visor/preparar_datos.py
#   docker build -f visor/Dockerfile -t visor-empresas .
#   docker run -d --name visor-empresas -p 8090:80 -v buscador-datos:/var/lib/buscador visor-empresas

# 1) Empaqueta DuckDB-WASM con esbuild y baja las extensiones parquet y httpfs a web/vendor/
FROM node:24-alpine AS vendor
WORKDIR /app
COPY visor/package.json visor/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY visor/src/ src/
COPY visor/copiar-vendor.mjs ./
RUN node copiar-vendor.mjs

# 2) Python (buscador) + nginx (página)
FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 TZ=America/Santiago HORA_BUSQUEDA=20:00
RUN apt-get update && apt-get install -y --no-install-recommends nginx \
    && rm -rf /var/lib/apt/lists/* /etc/nginx/sites-enabled/default
WORKDIR /app
# duckdb 1.5.x: la 2.x exige AVX2 y se cae ("Illegal instruction") en la CPU del VPS (Xeon E7 v2)
RUN pip install --no-cache-dir httpx==0.28.1 beautifulsoup4==4.15.0 lxml==6.1.0 rapidfuzz==3.14.6 duckdb==1.5.6 tzdata \
    && python -c "import duckdb; duckdb.sql('INSTALL sqlite')"
COPY avisos/ avisos/
COPY config.toml ./
# La base del buscador vive en el volumen, no en la imagen
RUN sed -i 's#^base_datos = .*#base_datos = "/var/lib/buscador/avisos.db"#' config.toml
COPY avisos.db semilla/avisos.db
COPY visor/avisos_visor.py visor/buscador/programador.py visor/buscador/entrypoint.sh ./
RUN sed -i 's/\r$//' entrypoint.sh && chmod +x entrypoint.sh

COPY visor/nginx.conf /etc/nginx/conf.d/visor.conf
COPY visor/seguridad.inc /etc/nginx/seguridad.inc
COPY visor/web/index.html visor/web/app.js visor/web/estilo.css visor/web/ga.js visor/web/perfil-cv.js /usr/share/nginx/html/
COPY visor/web/datos/ /usr/share/nginx/html/datos/
COPY --from=vendor /app/web/vendor/ /usr/share/nginx/html/vendor/

VOLUME /var/lib/buscador
EXPOSE 80
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1/')" || exit 1
ENTRYPOINT ["/app/entrypoint.sh"]
