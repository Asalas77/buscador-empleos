"""Un módulo por portal. Cada uno expone NOMBRE y buscar(cliente, consulta, paginas, ahora).

buscar() devuelve Avisos en el formato común; el resto del programa no sabe de HTML ni JSON.
Cuando un portal cambie su sitio, solo hay que arreglar su módulo (y `python -m avisos probar`
avisa cuál se rompió).
"""

from . import bne, chiletrabajos, computrabajo, empleospublicos, getonboard, laborum, luk, poderjudicial, psgrupohunting, trabajando

PORTALES = {m.NOMBRE: m for m in (chiletrabajos, computrabajo, trabajando, laborum, bne, getonboard, luk, empleospublicos, psgrupohunting, poderjudicial)}
