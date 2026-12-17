import unittest

from avisos import db, dedup
from avisos.modelo import Aviso

TS = "2026-10-22 10:00:00"
DESCRIPCION = (
    "Empresa de seguridad privada con más de 20 años en el mercado busca guardia para turno "
    "de noche en centro de distribución. Requisitos: curso OS10 vigente, enseñanza media completa, "
    "disponibilidad para turnos 4x4. Ofrecemos contrato indefinido, uniforme y bono de asistencia."
)


def aviso(portal, id_, titulo, empresa="", ubicacion="", descripcion=""):
    return Aviso(portal, id_, f"https://{portal}/{id_}", titulo, empresa, ubicacion, descripcion=descripcion)


class TestDedup(unittest.TestCase):
    def setUp(self):
        self.conn = db.conectar(":memory:")
        self.addCleanup(self.conn.close)

    def registrar(self, a):
        return dedup.registrar(self.conn, a, "prueba", TS)

    def canonicos(self):
        return self.conn.execute("SELECT COUNT(*) FROM canonicos").fetchone()[0]

    def test_titulo_generico_no_hace_de_puente_entre_dos_avisos_distintos(self):
        self.registrar(aviso("computrabajo", "C1", "Desarrollador Full Stack", "BCTecnología", "Santiago"))
        self.assertEqual(
            self.registrar(aviso("getonboard", "java", "Desarrollador Full-Stack Java", "BC Tecnología", "Santiago, Chile")),
            dedup.SIMILAR,
        )
        # calza con el genérico, pero "React" vs "Java" dice que no es el mismo que el anterior
        r = self.registrar(aviso("getonboard", "react", "Desarrollador Full-Stack React", "BC Tecnología", "Santiago, Chile"))
        self.assertEqual(r, dedup.NUEVO)
        self.assertEqual(self.canonicos(), 2)

    def test_capa_a_mismo_aviso_en_otra_corrida(self):
        a = aviso("computrabajo", "X1", "Guardia de seguridad", "Securitas", "Maipú")
        self.assertEqual(self.registrar(a), dedup.NUEVO)
        self.assertEqual(self.registrar(a), dedup.CONOCIDO)
        self.assertEqual(self.canonicos(), 1)

    def test_capa_b_reposteo_con_id_nuevo(self):
        self.registrar(aviso("computrabajo", "X1", "Guardia de seguridad", "Securitas S.A.", "Maipú"))
        r = self.registrar(aviso("computrabajo", "X2", "URGENTE Guardia de Seguridad", "SECURITAS", "Maipu"))
        self.assertEqual(r, dedup.HUELLA)
        self.assertEqual(self.canonicos(), 1)

    def test_capa_c_mismo_aviso_en_otro_portal(self):
        self.registrar(aviso("chiletrabajos", "1", "Guardia de seguridad turno noche", "First Security", "Santiago"))
        r = self.registrar(aviso(
            "computrabajo", "A1", "Guardia de Seguridad Turno Noche (OS10)", "FIRST SECURITY SPA",
            "Santiago - Pudahuel, R.Metropolitana",
        ))
        self.assertEqual(r, dedup.SIMILAR)
        self.assertEqual(self.canonicos(), 1)

    def test_capa_c_confidencial_con_misma_descripcion(self):
        self.registrar(aviso("laborum", "1", "Guardia nocturno OS10", "", "Pudahuel", DESCRIPCION))
        r = self.registrar(aviso("chiletrabajos", "2", "Guardia nocturno OS10 turno 4x4", "Confidencial", "Santiago",
                                 DESCRIPCION[:160] + "…"))
        self.assertEqual(r, dedup.SIMILAR)

    def test_otra_empresa_no_se_une(self):
        self.registrar(aviso("computrabajo", "1", "Guardia de seguridad", "Securitas", "Maipú"))
        r = self.registrar(aviso("trabajando", "2", "Guardia de seguridad", "Prosegur", "Maipú"))
        self.assertEqual(r, dedup.NUEVO)
        self.assertEqual(self.canonicos(), 2)

    def test_empresas_que_solo_comparten_una_palabra_generica_no_se_unen(self):
        self.registrar(aviso("computrabajo", "1", "Jefe(a) de Proyectos", "DFV INGENIERIA", "Santiago - Las Condes"))
        r = self.registrar(aviso("chiletrabajos", "2", "Jefe(a) de Proyectos - Retail (Santiago)", "Drs ingeniería",
                                 "Santiago"))
        self.assertEqual(r, dedup.NUEVO)

    def test_misma_empresa_escrita_distinto_si_se_une(self):
        self.registrar(aviso("laborum", "1", "Jefe/a de Proyecto Implementación SAP Business One", "GRUPOEXPRO",
                             "Providencia, Región Metropolitana"))
        r = self.registrar(aviso("chiletrabajos", "2", "Jefe/a de Proyecto Implementación SAP business one",
                                 "Exprochile", "Santiago"))
        self.assertEqual(r, dedup.SIMILAR)
        self.registrar(aviso("computrabajo", "3", "Líder Técnico de Desarrollo Móvil y Web", "BCTecnología", "Santiago"))
        r = self.registrar(aviso("chiletrabajos", "4", "Líder Técnico de Desarrollo Móvil y Web", "Bc tecnologia",
                                 "Santiago"))
        self.assertIn(r, (dedup.HUELLA, dedup.SIMILAR))

    def test_otra_ciudad_no_se_une(self):
        self.registrar(aviso("trabajando", "1", "Vigilante Privado Iquique", "BancoEstado Express", "Iquique, Tarapacá"))
        r = self.registrar(aviso("trabajando", "2", "Vigilante Privado Arica", "BancoEstado Express", "Arica, Arica"))
        self.assertEqual(r, dedup.NUEVO)

    def test_misma_empresa_otra_sucursal_en_el_titulo_no_se_une(self):
        # Laborum solo da la región; la tienda viene en el título.
        self.registrar(aviso("laborum", "1", "Guardia Maipú, Formato Express de Lider", "WALMART CHILE S.A.",
                             "Región Metropolitana"))
        r = self.registrar(aviso("laborum", "2", "Guardia Reñaca, Formato Express de Lider", "WALMART CHILE S.A.",
                                 "Región V"))
        self.assertEqual(r, dedup.NUEVO)

    def test_otro_turno_o_jornada_no_se_une(self):
        self.registrar(aviso("chiletrabajos", "1", "GUARDIA DE SEGURIDAD 4X4-PUDAHUEL DIA", "Grupo patagonia", "Santiago"))
        r = self.registrar(aviso("chiletrabajos", "2", "GUARDIA DE SEGURIDAD 4X4-PUDAHUEL NOCHE", "Grupo patagonia",
                                 "Santiago"))
        self.assertEqual(r, dedup.NUEVO)
        self.registrar(aviso("laborum", "3", "Guardia de Seguridad Part Time Ripley Rancagua", "RIPLEY", "Rancagua"))
        r = self.registrar(aviso("laborum", "4", "Guardia Seguridad Full Time 4x3 Ripley Rancagua", "RIPLEY", "Rancagua"))
        self.assertEqual(r, dedup.NUEVO)

    def test_comuna_en_ubicacion_vs_otra_comuna_en_titulo_no_se_une(self):
        self.registrar(aviso("computrabajo", "1", "Guardias de seguridad Supermercados Talca", "Alianza Seguridad",
                             "Talca, Maule"))
        r = self.registrar(aviso("trabajando", "2", "Guardias de seguridad Supermercado Linares", "Alianza Seguridad",
                                 "Chile"))
        self.assertEqual(r, dedup.NUEVO)

    def test_mismo_portal_con_titulo_cambiado_queda_como_posible(self):
        self.registrar(aviso("computrabajo", "1", "Guardias 4x4 dia Mall Alto Las Condes", "ISEG Chile SpA", "Las Condes"))
        r = self.registrar(aviso("computrabajo", "2", "Guardias 4X4 dia HyM Mall Alto Las Condes", "ISEG Chile SpA",
                                 "Las Condes"))
        self.assertEqual(r, dedup.POSIBLE)

    def test_cadena_con_misma_descripcion_en_todas_sus_tiendas_no_se_une(self):
        self.registrar(aviso("laborum", "1", "Guardia Maipú, Formato Express de Lider", "Walmart Chile", "", DESCRIPCION))
        r = self.registrar(aviso("laborum", "2", "Guardia Recoleta, Formato Express de Lider", "Walmart Chile", "",
                                 DESCRIPCION))
        self.assertEqual(r, dedup.NUEVO)

    def test_plural_tipeo_y_espaciado_no_son_sustitucion(self):
        self.registrar(aviso("computrabajo", "1", "Guardia OS-10 Supermercados", "Alianza Seguridad", "Talca"))
        r = self.registrar(aviso("trabajando", "2", "Guardias OS10 Supermercado", "Alianza Seguridad", "Talca"))
        self.assertEqual(r, dedup.SIMILAR)

    def test_confidenciales_genericos_no_se_unen(self):
        self.registrar(aviso("computrabajo", "1", "Guardia de seguridad", "", "Maipú"))
        r = self.registrar(aviso("computrabajo", "2", "Guardia de seguridad", "", "Maipú"))
        self.assertEqual(r, dedup.NUEVO)
        self.assertEqual(self.canonicos(), 2)

    def test_zona_gris_queda_como_posible(self):
        self.registrar(aviso("computrabajo", "1", "Supervisor de guardias", "Securitas", "Maipú"))
        r = self.registrar(aviso("laborum", "2", "Supervisor de guardias y conserjes", "Securitas", "Maipú"))
        self.assertEqual(r, dedup.POSIBLE)
        posible_de = self.conn.execute("SELECT posible_de FROM canonicos ORDER BY id DESC").fetchone()[0]
        self.assertEqual(posible_de, 1)

    def test_unir_funde_dos_avisos(self):
        self.registrar(aviso("computrabajo", "1", "Supervisor de guardias", "Securitas", "Maipú"))
        self.registrar(aviso("laborum", "2", "Supervisor de guardias y conserjes", "Securitas", "Maipú"))
        self.assertEqual(dedup.unir(self.conn, 1, 2), 1)
        self.assertEqual(self.canonicos(), 1)
        with self.assertRaises(ValueError):
            dedup.unir(self.conn, 1, 99)


if __name__ == "__main__":
    unittest.main()
