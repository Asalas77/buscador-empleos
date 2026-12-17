#!/bin/sh
# Arranque del contenedor: el programador del buscador en segundo plano y nginx al frente.
set -e
mkdir -p /var/lib/buscador
# Primera vez: la base del buscador parte con la copia que trae la imagen
[ -f /var/lib/buscador/avisos.db ] || cp /app/semilla/avisos.db /var/lib/buscador/avisos.db
python /app/programador.py &
exec nginx -g 'daemon off;'
