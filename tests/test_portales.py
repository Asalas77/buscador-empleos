"""Parseo sin red, con fragmentos que imitan la estructura real de cada portal.

Si un portal cambia su sitio, `python -m avisos probar` lo detecta en vivo; estos tests
cuidan que el parseo no se rompa al tocar el código.
"""

import unittest
from datetime import datetime

from avisos.normalizar import parse_sueldo
from avisos.portales import bne, chiletrabajos, computrabajo, empleospublicos, getonboard, laborum, luk, trabajando

AHORA = datetime(2026, 10, 22, 10, 0)

CHILETRABAJOS = """
<div class="job-item with-thumb destacado no-hover">
  <h2 class="title overflow-hidden">
    <a class="font-weight-bold" href="https://www.chiletrabajos.cl/trabajo/guardia-de-seguridad-para-cadena-de-hotel-3492396">Guardia de Seguridad para cadena de…</a>
  </h2>
  <h3 class="meta">Mr hoteles &amp;amp; Cia, <a href="https://www.chiletrabajos.cl/ciudad/santiago.html">Santiago</a></h3>
  <h3 class="meta"><a href="#"><i class="far fa-calendar"></i> 22 de  Octubre de 2026</a></h3>
  <p class="description">Cadena hotelera con presencia en Providencia y Las Condes… <a class="ver-mas-btn" href="#">Ver más</a></p>
</div>
"""

COMPUTRABAJO = """
<article class="box_offer" data-id="2FB54D0DF53BED74">
  <h2 class="fs18 fwB prB"><a class="js-o-link fc_base" href="/ofertas-de-trabajo/oferta-de-trabajo-de-guardia-2FB54D0DF53BED74#lc=ListOffers-Score4-0">Guardia de Seguridad</a></h2>
  <p class="dFlex vm_fx fs16 fc_base mt5">
    <span class="fx_none mr10"><span class="fwB">4,0</span><span class="star"></span></span>
    <a class="fc_base t_ellipsis" href="https://cl.computrabajo.com/grupoeulen" offer-grid-article-company-url="">Grupo Eulen</a>
  </p>
  <p class="fs16 fc_base mt5"><span class="mr10">Colina, R.Metropolitana</span></p>
  <div class="fs13 mt15"><span class="dIB mr10"><span class="icon i_salary"></span>$ 600.000,00 (Mensual)</span></div>
  <p class="fs13 fc_aux mt15">Hace  56  minutos</p>
</article>
<article class="box_offer" data-id="AAAA">
  <h2><a href="/ofertas-de-trabajo/oferta-AAAA">Conserje</a></h2>
  <p class="fs16 fc_base mt5"><span class="mr10">Santiago - Providencia, R.Metropolitana</span></p>
  <p class="fs13 fc_aux mt15">Ayer</p>
</article>
"""

TRABAJANDO = {
    "cantidadPaginas": 17,
    "ofertas": [{
        "idOferta": 6140098, "nombreCargo": "Vigilante Privado Iquique", "nombreEmpresa": "BancoEstado Express",
        "descripcionOferta": "Bienvenido al nuevo portal de Ofertas...", "ubicacion": "Iquique, Tarapacá",
        "fechaPublicacion": "2026-10-22 17:08",
    }],
}

LABORUM = {
    "total": 2,
    "content": [
        {"id": 1118491964, "titulo": "Guardia de Seguridad - Copiapó", "empresa": "First Security",
         "confidencial": False, "localizacion": "Copiapó, Región III", "detalle": "Somos una empresa…",
         "fechaHoraPublicacion": "22-10-2026 11:27:10"},
        {"id": 5, "titulo": "Guardia", "empresa": "Nombre que no debe mostrarse", "confidencial": True,
         "localizacion": "Santiago", "fechaPublicacion": "21-10-2026"},
    ],
}


BNE = {
    "totalPages": 1,
    "content": [{
        "id": 1579530, "nombrePuesto": "Desarrollador/a .NET - Santiago",
        "empresario": {"idEmpresario": 1, "nombreComercial": "CCU "},
        "region": {"id": 378, "nombre": "Metropolitana"}, "comuna": {"id": 1143, "nombre": "Las Condes"},
        "rangoSalarial": {"id": 5, "nombre": "$910.001 - $1.060.000"},
        "fechaPublicacion": "2026-10-22", "descripcion": "Buscamos desarrollador\r\n\r\n.NET y SQL Server",
    }, {
        "id": 2, "nombrePuesto": "Analista", "empresario": None, "region": {"nombre": "Maule"}, "comuna": None,
        "rangoSalarial": None, "fechaPublicacion": "2026-10-21",
    }],
}


def _trabajo_gob(id_, titulo, paises, modalidad, ciudades=(), minimo=None, maximo=None):
    return {
        "id": id_, "type": "job", "links": {"public_url": f"https://www.getonbrd.com/jobs/{id_}"},
        "attributes": {
            "title": titulo, "countries": list(paises), "remote_modality": modalidad,
            "min_salary": minimo, "max_salary": maximo, "published_at": 1792076400,  # 15/10/2026 15:00 UTC: mediodía en Chile
            "functions": "<p>Liderar el equipo</p>", "description": "<ul><li>5 años en .NET</li></ul>", "desirable": "",
            "company": {"data": {"id": "bc", "type": "company", "attributes": {"name": "BC Tecnología"}}},
            "location_cities": {"data": [{"id": 1, "type": "location_city", "attributes": {"name": c}} for c in ciudades]},
            "modality": {"data": {"id": 1, "type": "modality", "attributes": {"name": "Full time"}}},
            "seniority": {"data": {"id": 4, "type": "seniority", "attributes": {"name": "Senior"}}},
        },
    }


GETONBOARD = {
    "meta": {"page": 1, "per_page": 50, "total_pages": 1},
    "data": [
        _trabajo_gob("jefe-de-proyectos-ti-bc-santiago", "Jefe de Proyectos TI", ["Chile"], "hybrid", ["Santiago"], 2500, 2600),
        _trabajo_gob("dev-net-remoto", "Desarrollador .NET", ["Remote"], "fully_remote"),
        _trabajo_gob("dev-net-lima", "Desarrollador .NET", ["Peru"], "hybrid", ["Lima"]),
    ],
}


class TestGetonboard(unittest.TestCase):
    def test_parsea_json_y_deja_solo_chile_y_remotos(self):
        a, b = getonboard.parsear_listado(GETONBOARD, AHORA)
        self.assertEqual(a.url, "https://www.getonbrd.com/jobs/jefe-de-proyectos-ti-bc-santiago")
        self.assertEqual(a.empresa, "BC Tecnología")
        self.assertEqual(a.ubicacion, "Santiago, Chile")
        self.assertEqual(a.sueldo, "US$2.500 - 2.600 al mes")
        self.assertEqual(a.descripcion, "Modalidad: híbrido · Full time · Senior. Liderar el equipo 5 años en .NET")
        self.assertEqual(a.publicado, "2026-10-15")
        self.assertEqual((b.ubicacion, b.sueldo), ("Remoto", ""))
        self.assertTrue(b.descripcion.startswith("Modalidad: remoto"))

    def test_sueldo_en_dolares_no_se_compara_como_pesos(self):
        self.assertIsNone(parse_sueldo("US$2.500 - 2.600 al mes"))
        self.assertEqual(parse_sueldo("$ 2.500.000 (Mensual)"), 2500000)


EMPLEOS_PUBLICOS = {
    "total": 2,
    "data": [{
        "Ministerio": "Ministerio de Educación", "Institución / Entidad": "Junta Nacional de Auxilio Escolar y Becas /  ",
        "Cargo": "Jefe(a) de Proyectos TI", "Región": "Región Metropolitana de Santiago", "Ciudad": "Santiago",
        "Tipo de Vacante": "Contrata", "Renta Bruta": "2769058,00", "Fecha Inicio": "11/11/2026 0:00:00",
        "Fecha Cierre Convocatoria": "23/11/2026 10:00:00", "Cargo Profesional": "Profesionales",
        "url": "https://www.empleospublicos.cl/pub/convocatorias/convpostularavisoTrabajo.aspx?i=144804&c=0&j=0&tipo=convpostularavisoTrabajo",
        "TipoTxt": "Empleos P&uacute;blicos",
    }, {
        "Ministerio": "Sin ministerio informado", "Institución / Entidad": "JUNJI", "Cargo": "TENS para Base de Datos",
        "Región": "Región de Valparaíso", "Ciudad": "San Antonio", "Renta Bruta": "1,00", "Fecha Inicio": "13/11/2026 0:00:00",
        "url": "https://www.empleospublicos.cl/pub/convocatorias/convpostularavisoTrabajo.aspx?i=99&c=0",
    }],
}


LUK = """
<div class="card job-offer-card relative" data-scroll-restore-slug="desarrollador-full-stack-afp-uno">
  <h2 class="card-title job-offer-card__title" title="Desarrollador Full Stack"> Desarrollador Full Stack </h2>
  <p class="item-title job-offer-card__company"> Administradora De Fondos De Pensiones Uno Sa </p>
  <div class="job-offer-card__location-row item-subtitle"><span class="job-offer-card__location">Santiago, Región Metropolitana, Chile</span></div>
  <div class="flex"><span class="tag-navy">Jornada Completa</span><span class="tag-navy">Híbrida</span><span class="tag-navy">3 años de experiencia</span></div>
  <div class="flex item-subtitle text-gray"><span>Publicado el 8 de Abril de 2026</span></div>
</div>
<div class="card job-offer-card relative" data-scroll-restore-slug="pde-luk-queue-baseline-20261111-133-luk-by-buk">
  <h2 class="job-offer-card__title">Prueba</h2>
</div>
"""


class TestLuk(unittest.TestCase):
    def test_parsea_y_descarta_avisos_de_prueba(self):
        (a,) = luk.parsear_listado(LUK, AHORA)
        self.assertEqual(a.url, "https://www.takealuk.com/job_offers/desarrollador-full-stack-afp-uno")
        self.assertEqual(a.empresa, "Administradora De Fondos De Pensiones Uno Sa")
        self.assertEqual(a.ubicacion, "Santiago, Región Metropolitana, Chile")
        self.assertEqual(a.descripcion, "Jornada Completa · Híbrida · 3 años de experiencia")
        self.assertEqual(a.publicado, "2026-04-08")


class TestEmpleosPublicos(unittest.TestCase):
    def test_parsea_json(self):
        a, b = empleospublicos.parsear_listado(EMPLEOS_PUBLICOS, AHORA)
        self.assertEqual(a.external_id, "144804")
        self.assertEqual(a.empresa, "Junta Nacional de Auxilio Escolar y Becas")
        self.assertEqual(a.ubicacion, "Santiago, Región Metropolitana de Santiago")
        self.assertEqual(a.sueldo, "$2.769.058 bruto")
        self.assertEqual(a.publicado, "2026-11-11")
        self.assertEqual(a.descripcion, "Contrata · Profesionales · Ministerio de Educación · Postulación hasta el 23/11/2026")
        self.assertEqual((b.sueldo, b.descripcion), ("", ""))  # renta 1 = no informada

    def test_no_entra_en_las_busquedas_por_palabra(self):
        self.assertTrue(empleospublicos.SOLO_BUSQUEDA_PROPIA)


class TestBne(unittest.TestCase):
    def test_parsea_json(self):
        a, b = bne.parsear_listado(BNE, AHORA)
        self.assertEqual(a.url, "https://www.bne.gob.cl/ofertas/1579530")
        self.assertEqual(a.empresa, "CCU")
        self.assertEqual(a.ubicacion, "Las Condes, Metropolitana")
        self.assertEqual(a.sueldo, "$910.001 - $1.060.000")
        self.assertEqual(a.descripcion, "Buscamos desarrollador .NET y SQL Server")
        self.assertEqual(a.publicado, "2026-10-22")
        self.assertEqual((b.empresa, b.ubicacion, b.sueldo), ("", "Maule", ""))

    def test_lee_las_ultimas_paginas_porque_la_api_ordena_de_vieja_a_nueva(self):
        self.assertEqual(bne.paginas_a_leer(5, 2), [4, 3])
        self.assertEqual(bne.paginas_a_leer(2, 2), [1, 0])
        self.assertEqual(bne.paginas_a_leer(1, 3), [0])
        self.assertEqual(bne.paginas_a_leer(0, 2), [])


class TestChiletrabajos(unittest.TestCase):
    def test_parsea_y_completa_titulo_cortado(self):
        (a,) = chiletrabajos.parsear_listado(CHILETRABAJOS, AHORA)
        self.assertEqual(a.external_id, "3492396")
        self.assertEqual(a.titulo, "Guardia de Seguridad para cadena de hotel")
        self.assertEqual(a.empresa, "Mr hoteles & Cia")  # el sitio escapa dos veces el '&'
        self.assertEqual(a.ubicacion, "Santiago")
        self.assertEqual(a.publicado, "2026-10-22")
        self.assertNotIn("Ver más", a.descripcion)


class TestComputrabajo(unittest.TestCase):
    def test_parsea_sin_confundir_la_nota_de_la_empresa_con_la_ubicacion(self):
        a, b = computrabajo.parsear_listado(COMPUTRABAJO, AHORA)
        self.assertEqual(a.empresa, "Grupo Eulen")
        self.assertEqual(a.ubicacion, "Colina, R.Metropolitana")
        self.assertEqual(a.sueldo, "$ 600.000,00 (Mensual)")
        self.assertEqual(a.url, "https://cl.computrabajo.com/ofertas-de-trabajo/oferta-de-trabajo-de-guardia-2FB54D0DF53BED74")
        self.assertEqual(a.publicado, "2026-10-22")
        self.assertEqual(b.empresa, "")
        self.assertEqual(b.ubicacion, "Santiago - Providencia, R.Metropolitana")
        self.assertEqual(b.publicado, "2026-10-21")


class TestTrabajando(unittest.TestCase):
    def test_parsea_json(self):
        (a,) = trabajando.parsear_listado(TRABAJANDO, AHORA)
        self.assertEqual(a.external_id, "6140098")
        self.assertEqual(a.url, "https://www.trabajando.cl/trabajo/6140098-vigilante-privado-iquique")
        self.assertEqual(a.empresa, "BancoEstado Express")
        self.assertEqual(a.publicado, "2026-10-22")


class TestLaborum(unittest.TestCase):
    def test_cuerpo_por_palabra_y_por_area(self):
        self.assertEqual(laborum.cuerpo_busqueda("power bi"), {"filtros": [], "query": "power bi"})
        self.assertEqual(
            laborum.cuerpo_busqueda("", "tecnologia-sistemas-y-telecomunicaciones"),
            {"filtros": [{"id": "area", "value": "tecnologia-sistemas-y-telecomunicaciones"}]},
        )

    def test_parsea_json_y_oculta_empresa_confidencial(self):
        a, b = laborum.parsear_listado(LABORUM, AHORA)
        self.assertEqual(a.url, "https://www.laborum.cl/empleos/guardia-de-seguridad-copiapo-1118491964.html")
        self.assertEqual(a.publicado, "2026-10-22")
        self.assertEqual(b.empresa, "")
        self.assertEqual(b.publicado, "2026-10-21")


if __name__ == "__main__":
    unittest.main()
