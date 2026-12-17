# Avisos de empleo sin repetidos

Revisa **Chiletrabajos, Computrabajo, Trabajando.cl, Laborum, la BNE** (Bolsa Nacional de
Empleo), **Get on Board, Luk y Empleos Públicos** (convocatorias del Estado), guarda todo en una base SQLite
y te muestra solo los avisos que no habías visto, aunque el portal los vuelva a publicar con
otro número o el mismo aviso esté en varios portales.

## Instalar

Requiere Python 3.11 o superior.

```
python -m pip install -r requirements.txt
```

## Uso

1. Edita `config.toml`: tus búsquedas y, en `[perfil]`, los cargos, tecnologías y lugares
   que te interesan (ver «Afinidad con tu perfil» más abajo).
2. Consulta los portales:
   ```
   python -m avisos correr
   ```
3. Abre la bandeja de novedades:
   ```
   python -m avisos reporte --abrir
   ```

El reporte muestra solo lo nuevo desde el reporte anterior. Los reposteos quedan abajo, plegados.

| Comando | Qué hace |
|---|---|
| `correr [--busqueda X] [--portal Y] [--paginas N]` | Consulta los portales y guarda los avisos |
| `reporte [--abrir] [--dias N]` | Genera `reporte.html`; con `--dias` muestra los últimos N días sin marcar nada como visto |
| `ranking [--top N] [--dias N]` | Los avisos más afines a tu perfil, en la terminal |
| `stats` | Cuántos repetidos hubo y qué avisos se repostean más |
| `unir A B` | Indica a mano que el aviso #B es el mismo que el #A |
| `reprocesar` | Rehace la detección de repetidos con las reglas actuales, sin volver a descargar |
| `probar` | Verifica en vivo que cada portal se siga pudiendo leer |

## Laborum por área

La búsqueda por palabra de Laborum calza casi solo con el título: «power bi» trae 1 aviso
aunque el área de Tecnología tenga cerca de 600. Por eso `config.toml` trae una búsqueda
sin palabra clave que pide el área completa:

```toml
[[busqueda]]
nombre = "laborum-ti"
portales = ["laborum"]
paginas = 5
laborum = { area = "tecnologia-sistemas-y-telecomunicaciones" }
```

El valor de `area` es el slug de la URL del área en el sitio
(`laborum.cl/empleos-area-<slug>.html`). Para cargar el área entera una vez:
`python -m avisos correr --busqueda laborum-ti --paginas 30`.

## Afinidad con tu perfil

Si `config.toml` tiene una sección `[perfil]`, cada aviso recibe un puntaje de 0 a 100 y el
reporte los ordena de más a menos afín (verde: 60 o más; ámbar: 30 a 59). Bajo cada aviso
aparece qué términos calzaron.

| Grupo | Puntos |
|---|---|
| `cargos` | 50 si alguno está en el título (cuenta una vez) |
| `cargos_alternativos` | 30 si alguno está en el título y ninguno de `cargos` |
| cargos en la descripción | 8 cada uno, hasta 2 |
| `tecnologias` | 12 si está en el título (hasta 3), 4 en la descripción (hasta 5) |
| `lugares` | 12 si aparece alguno en la ubicación, el título o la descripción |
| `preferir` | +10 si aparece en el título (ej. "senior") |
| `evitar` | −40 si aparece en el título (el aviso no se oculta, va al fondo) |

Los términos calzan sin importar mayúsculas, acentos, plural ni "/a", y respetan símbolos:
`.net` calza con "ASP.NET" y `c#` no calza dentro de otra palabra. Computrabajo no muestra
la descripción en el listado, así que ahí el puntaje sale solo del título.

## Cómo detecta los repetidos

Cada aviso real es un *canónico*; cada vez que aparece en un portal es una *publicación*.
Una publicación nueva pasa por tres capas:

1. **Identidad**: mismo portal y mismo número de aviso → ya lo viste, no se muestra.
2. **Huella**: título, empresa y comuna coinciden después de normalizarlos (sin acentos,
   sin "URGENTE", sin "S.A."/"SpA", sin "/a") → es un reposteo.
3. **Similitud**: MinHash/LSH busca candidatos parecidos y RapidFuzz compara título, empresa,
   ubicación y descripción → el mismo aviso con variaciones, por ejemplo en otro portal.

En la duda, el sistema **prefiere no unir**: unir de más te escondería un aviso, mientras que
unir de menos solo te hace leer uno dos veces. Por eso:

- Si cada título tiene una palabra que el otro no tiene ("Maipú" vs "Reñaca", "día" vs
  "noche", "part time" vs "full time"), se tratan como avisos distintos. Las cadenas como
  Walmart o Ripley publican lo mismo para cada tienda.
- Si en un mismo portal el título cambió, el aviso queda marcado *¿Es el mismo que #N?* en el
  reporte, con el comando `unir` listo para copiar.
- Sin empresa (avisos confidenciales) solo se une si la descripción también coincide.
- Un aviso no se suma a un grupo si alguna publicación del grupo lo contradice (otra empresa,
  o cada título con una palabra propia). Así un título genérico como "Desarrollador Full
  Stack" no junta "… Full-Stack Java" con "… Full-Stack React".

## Correrlo solo (Programador de tareas de Windows)

`correr.bat` consulta los portales, regenera el reporte y deja un log en `logs\corridas.log`.
Para que corra cada 4 horas (cambia la ruta por la de esta carpeta):

```
schtasks /Create /SC HOURLY /MO 4 /TN "Avisos de empleo" /TR "\"C:\ruta\a\empleos\correr.bat\""
```

## Cuando un portal deja de funcionar

Los portales cambian su sitio cada cierto tiempo. `python -m avisos probar` dice cuál se
rompió (0 avisos, o avisos sin empresa ni fecha). Cada portal está aislado en su archivo de
`avisos/portales/`, así que solo hay que arreglar ese:

| Portal | Cómo se lee |
|---|---|
| Chiletrabajos | HTML del listado (30 por página) |
| Computrabajo | HTML del listado (20 por página, sin descripción) |
| Trabajando.cl | API JSON `/api/searchjob` |
| Laborum | API JSON `/api/avisos/searchV2`; está detrás de Cloudflare y exige un User-Agent de navegador |
| BNE | API JSON `bne.gob.cl/api/ofertas/busqueda` (50 por página). Ordena de lo más viejo a lo más nuevo, así que se leen las últimas páginas. No se usan sus "Ofertas externas": son avisos de Trabajando.cl y Computrabajo |
| Get on Board | API JSON pública `getonbrd.com/api/v0/search/jobs` (50 por página). Publica para toda Latinoamérica: se guardan solo los avisos de Chile y los remotos. El sueldo viene en dólares al mes y no se compara con los montos en pesos |
| Luk | HTML del listado `takealuk.com/job_offers?job_positions=…` (portal de Buk). Sin descripción: se usan las etiquetas de jornada, modalidad y años de experiencia. Se descartan los avisos de prueba internos del sitio |
| Empleos Públicos | API JSON `empleospublicos.cl/apiConvocatorias.ashx`. Hay unas 300 convocatorias abiertas a la vez, así que se leen todas en un pedido, en su propia búsqueda `empleos-publicos`, y el perfil ordena las de TI. El listado no trae descripción: se arma con el tipo de vacante, el ministerio y la fecha de cierre |

Por cortesía con los portales el programa pide pocas páginas (las más recientes) y espera
2 a 5 segundos entre pedidos al mismo sitio. Ambas cosas se ajustan en `config.toml`.

## Tests

```
python -m unittest discover -s tests -t .
```
