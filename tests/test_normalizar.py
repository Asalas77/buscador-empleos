import unittest
from datetime import datetime

from avisos.modelo import Aviso
from avisos.normalizar import (
    comuna, empresa_clave, empresa_distintiva, huella, limpio, norm, parse_fecha, parse_sueldo, titulo_clave,
    ubicaciones_compatibles,
)

AHORA = datetime(2026, 10, 22, 10, 0)


class TestTexto(unittest.TestCase):
    def test_norm_quita_acentos_y_puntuacion(self):
        self.assertEqual(norm("Técnico Eléctrico, Ñuñoa!"), "tecnico electrico nunoa")

    def test_limpio_decodifica_entidades_y_quita_etiquetas(self):
        self.assertEqual(limpio("Mall Arauco &#x1f9be;<br>¿Por qué  trabajar\n en Ripley? &amp; más"),
                         "Mall Arauco \U0001f9be ¿Por qué trabajar en Ripley? & más")

    def test_titulo_sin_ruido_ni_genero(self):
        self.assertEqual(titulo_clave("URGENTE: Conductor/a de Vehículo Liviano"), "conductor vehiculo liviano")
        self.assertEqual(titulo_clave("Se necesita Ejecutivo(a) de ventas"), "ejecutivo ventas")

    def test_titulo_sin_la_comuna(self):
        self.assertEqual(titulo_clave("Guardia de Seguridad - Copiapó", "copiapo"), "guardia seguridad")

    def test_empresa_sin_forma_legal(self):
        self.assertEqual(empresa_clave("INGESVIAL SpA"), "ingesvial")
        self.assertEqual(empresa_clave("Securitas S.A."), "securitas")
        self.assertEqual(empresa_clave("Transportes Pérez Ltda."), "transportes perez")

    def test_empresa_distintiva(self):
        self.assertEqual(empresa_distintiva("dfv ingenieria gestion"), "dfv")
        self.assertEqual(empresa_distintiva("grupoexpro"), "expro")
        self.assertEqual(empresa_distintiva("exprochile"), "expro")
        self.assertEqual(empresa_distintiva("bctecnologia"), "bc")
        self.assertEqual(empresa_distintiva("ingenieria informatica kibernum"), "kibernum")
        self.assertEqual(empresa_distintiva("servicios"), "servicios")  # si todo es genérico, se deja

    def test_empresa_confidencial_queda_vacia(self):
        for nombre in ("Empresa Confidencial", "Importante empresa del rubro", "", None):
            self.assertEqual(empresa_clave(nombre), "", nombre)


class TestUbicacion(unittest.TestCase):
    def test_comuna(self):
        self.assertEqual(comuna("Santiago - Pudahuel, R.Metropolitana"), "pudahuel")
        self.assertEqual(comuna("Copiapó, Región III"), "copiapo")
        self.assertEqual(comuna("Región Metropolitana de Santiago"), "santiago")
        self.assertEqual(comuna("Región de Antofagasta"), "")
        self.assertEqual(comuna("Santiago de Chile, Región Metropolitana"), "santiago")
        self.assertEqual(comuna("Provincia de Antofagasta, Región II"), "antofagasta")

    def test_compatibles(self):
        self.assertTrue(ubicaciones_compatibles("santiago", "pudahuel"))
        self.assertTrue(ubicaciones_compatibles("", "arica"))
        self.assertTrue(ubicaciones_compatibles("remoto", "arica"))
        self.assertFalse(ubicaciones_compatibles("santiago", "antofagasta"))
        self.assertFalse(ubicaciones_compatibles("iquique", "arica"))


class TestSueldoYFecha(unittest.TestCase):
    def test_sueldo(self):
        self.assertEqual(parse_sueldo("$ 800.000,00 (Mensual)"), 800000)
        self.assertEqual(parse_sueldo("Entre $600.000 y $700.000"), 600000)
        self.assertIsNone(parse_sueldo("A convenir"))

    def test_fechas_relativas(self):
        self.assertEqual(parse_fecha("Hace  18  minutos", AHORA), "2026-10-22")
        self.assertEqual(parse_fecha("Hace 2 días", AHORA), "2026-10-20")
        self.assertEqual(parse_fecha("Hace un mes", AHORA), "2026-09-22")
        self.assertEqual(parse_fecha("Ayer", AHORA), "2026-10-21")
        self.assertEqual(parse_fecha("Publicada hoy", AHORA), "2026-10-22")
        self.assertEqual(parse_fecha("Hace 1 hora", datetime(2026, 10, 22, 0, 30)), "2026-10-21")

    def test_fechas_absolutas(self):
        self.assertEqual(parse_fecha("22 de  Octubre de 2026", AHORA), "2026-10-22")
        self.assertEqual(parse_fecha("22-10-2026 11:27:10", AHORA), "2026-10-22")
        self.assertEqual(parse_fecha("2026-10-22 17:08", AHORA), "2026-10-22")
        self.assertIsNone(parse_fecha("31-02-2026", AHORA))
        self.assertIsNone(parse_fecha("cualquier cosa", AHORA))


class TestHuella(unittest.TestCase):
    def test_reposteo_con_adornos_tiene_la_misma_huella(self):
        a = Aviso("computrabajo", "1", "u", "Guardia de Seguridad", "Securitas S.A.", "Maipú, R.Metropolitana")
        b = Aviso("computrabajo", "2", "u", "URGENTE guardia de seguridad", "SECURITAS", "Maipu")
        self.assertEqual(huella(a), huella(b))

    def test_otra_comuna_cambia_la_huella(self):
        a = Aviso("computrabajo", "1", "u", "Guardia de Seguridad", "Securitas", "Maipú")
        b = Aviso("computrabajo", "2", "u", "Guardia de Seguridad", "Securitas", "Renca")
        self.assertNotEqual(huella(a), huella(b))

    def test_confidencial_sin_descripcion_no_choca(self):
        a = Aviso("computrabajo", "1", "u", "Guardia de Seguridad", "", "Maipú")
        b = Aviso("computrabajo", "2", "u", "Guardia de Seguridad", "", "Maipú")
        self.assertNotEqual(huella(a), huella(b))


if __name__ == "__main__":
    unittest.main()
