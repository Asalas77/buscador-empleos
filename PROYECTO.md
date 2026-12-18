# Buscador de empleos y panel de empresas por comuna

Documento de referencia: qué hace el proyecto, con qué está hecho y qué se ha construido hasta ahora (diciembre 2026).

## Qué es

Tiene dos partes que se alimentan entre sí:

1. **Buscador de avisos** (`avisos/`): recorre 9 portales de empleo chilenos, junta los avisos en una base SQLite, quita los duplicados entre portales, le pone a cada aviso un puntaje de afinidad con el perfil y genera un reporte HTML con los avisos nuevos.
2. **Panel de empresas** (`visor/`): una página web con las ~1 millón de empresas del SII, que se pueden filtrar por comuna, tamaño, rubro y presencia. Muestra junto a ellas los avisos del buscador y las empresas revisadas (dónde y cómo reclutan). Todo se consulta en el navegador, sin servidor de base de datos.

## Stack

| Capa | Tecnología | Para qué |
|---|---|---|
| Buscador | Python 3.13, `httpx`, `beautifulsoup4` + `lxml`, `rapidfuzz` | Descargar y leer los portales, comparar títulos y empresas para encontrar duplicados |
| Base del buscador | SQLite (`avisos.db`) | Tablas `canonicos`, `publicaciones`, `corridas` y `lsh` (índice para encontrar duplicados) |
| Configuración | `config.toml` | Búsquedas, portales y palabras del perfil para el puntaje |
| Datos de empresas | Datos abiertos del SII (año comercial 2025), DuckDB (Python) | `construir_base_sii.py` y `visor/preparar_datos.py` los transforman a Parquet (zstd) |
| Panel web | HTML, CSS y JavaScript sin framework, **DuckDB-WASM** 1.32 | Consultas SQL en el navegador sobre archivos Parquet leídos por partes (HTTP Range) |
| Servidor web | nginx dentro de Docker | Sirve la página y los Parquet; cabeceras de seguridad (CSP) en `visor/seguridad.inc` |
| Programador | `visor/buscador/programador.py` dentro del mismo contenedor | Corre el buscador todos los días a las 20:00 (hora de Chile) y regenera `avisos.parquet` |
| Publicación | VPS propio (Docker + Caddy con HTTPS) y Netlify (solo una redirección) | https://empresas.45-7-229-221.sslip.io |
| Analítica | Google Analytics 4 (Google tag) | Visitas al panel |
| Postulaciones | SQLite (`../postulaciones/postulaciones.db`) | Registro de cada postulación con sus preguntas y respuestas |

## Portales que recorre el buscador

Computrabajo, Laborum, Trabajando.com, Chiletrabajos, Get on Board, BNE, Empleos Públicos, Luk y PS Grupo Hunting. Cada portal es un módulo en `avisos/portales/` con la misma interfaz (`buscar(cliente, consulta, paginas, ahora)`). Hay 15 búsquedas configuradas: jefe de proyectos TI, SAP B1, full stack, .NET, desarrollador, desarrollador web y otras.

## Uso diario

```powershell
cd C:\app\empleos\empleos
python -m avisos correr                 # recorre los portales
python -m avisos reporte                # reporte.html con los avisos nuevos
python -m avisos reporte --busqueda jefe-proyectos --orden fecha --salida reporte_jefe_proyectos.html
```

## Lo realizado

### Buscador
- Se agregó el portal **PS Grupo Hunting**, con su propia búsqueda.
- Se agregaron las búsquedas «desarrollador» y «desarrollador web».
- Nueva opción `reporte --busqueda` para ver todos los avisos de una búsqueda (por ejemplo, los ~600 de jefe de proyectos TI) sin marcarlos como vistos.
- El reporte se puede ordenar por afinidad o por fecha, y filtrar por días.

### Postulaciones
- Base de datos de postulaciones (`postulaciones.py`): cargo, portal, preguntas, respuestas y estado (borrador o enviado).
- Ayuda para postular en Chrome: se completan los formularios a partir del CV. La persona revisa los datos personales, el sueldo y el envío.

### Panel de empresas
- Publicado en el VPS detrás de Caddy, con HTTPS y acceso público. La dirección de Netlify redirige ahí.
- Google Analytics para contar las visitas.
- Secciones nuevas:
  - **Tus avisos de empleo en todo Chile**: indicadores, avisos nuevos por día (30 días), avisos únicos por portal y avisos afines por portal.
  - **Comparar comunas**: empresas grandes, medianas y pequeñas, cada una con su número de trabajadores, y los avisos afines. Al hacer clic en una fila, el panel cambia a esa comuna.
  - **Empresas revisadas**: cómo reclutan las empresas (gráfico por plataforma) y una tabla con su sitio y su página de empleos.
- Pantalla de carga con avance, pensada para conexiones lentas.
- Santiago es la comuna por defecto.
- Búsqueda diaria a las 20:00 dentro del contenedor, con un **contador** en la página que muestra cuánto falta (`datos/estado.json`).

### Revisión automática de plataformas de reclutamiento
- `revision/detectar_plataformas.py` revisa las empresas con más trabajadores y anota en qué plataforma reclutan (Buk, Trabajando, Laborum, Computrabajo, HiringRoom, Empleos Públicos, etc.):
  1. **Cruce con los avisos** del buscador por RUT: dónde publica de verdad cada empresa. Es gratis y no se bloquea.
  2. **Búsqueda web** (Bing) para encontrar el sitio y la página de empleos. Valida que el sitio sea de la empresa y deriva a Empleos Públicos a los organismos públicos. Incluye una lista de marcas para las razones sociales que no se parecen a la marca (Hiper → Lider, Arcos Dorados → McDonald's).
  3. `--reusar` vuelve a hacer el cruce sin volver a buscar en la web.
- Resultado con las 100 empresas con más trabajadores: 50 con confianza alta, 7 media y 43 baja. Las de confianza alta y media se muestran en el panel, junto a las 50 revisadas a mano, con una columna que indica de dónde sale cada dato.

## Cómo desplegar el panel

1. Regenerar los datos si cambiaron: `python visor/preparar_datos.py` (o solo `python visor/revisadas_visor.py`).
2. Construir y probar en local:
   ```powershell
   docker build -f visor/Dockerfile -t visor-empresas:vps .
   docker run -d --name visor-prueba -p 8091:80 visor-empresas:vps
   ```
3. Subir la imagen al VPS (`docker save` + `scp`) y recrear solo el contenedor `visor-empresas`, sin reiniciar Caddy ni los otros servicios. Los avisos viven en el volumen `buscador-datos`.

## Pendientes e ideas

- Subir al VPS los últimos cambios probados en local.
- Revisar más empresas (hasta 1.000) sin costo: Bing en tandas nocturnas lentas, más el cruce con avisos, que mejora solo cada día.
- Subir el CV en el panel para que cada visitante vea su afinidad y los avisos de su zona, con todo el proceso en el navegador para no guardar datos personales.
- Aviso de cookies y privacidad (Ley 21.719) por Google Analytics.

## Qué no está en el repositorio

Las bases `.db`, los Parquet (`datos/` y `visor/web/datos/`, más de 200 MB) y los reportes HTML se regeneran con los scripts. Los datos personales (CV y postulaciones) están en la carpeta de arriba, `C:\app\empleos`, que no forma parte de este repositorio.
