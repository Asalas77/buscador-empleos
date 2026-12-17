import unittest

from avisos.perfil import Perfil

PERFIL = Perfil({
    "cargos": ["jefe de proyecto"],
    "cargos_alternativos": ["desarrollador", "full stack"],
    "tecnologias": [".net", "c#", "sql server", "node"],
    "lugares": ["santiago", "remoto"],
    "preferir": ["senior"],
    "evitar": ["practica", "junior", "semi senior"],
})


class TestPerfil(unittest.TestCase):
    def test_cargo_en_el_titulo_pesa_mas_que_en_la_descripcion(self):
        en_titulo, _ = PERFIL.evaluar("Jefe de Proyectos TI")
        en_texto, _ = PERFIL.evaluar("Analista", "reporta al jefe de proyectos")
        self.assertGreater(en_titulo, en_texto)

    def test_genero_plural_y_guiones(self):
        _, motivos = PERFIL.evaluar("Jefe/a de Proyectos - Full-Stack")
        self.assertEqual(motivos[:2], ["jefe de proyecto", "full stack"])

    def test_tecnologias_con_simbolos(self):
        _, motivos = PERFIL.evaluar("Desarrollador ASP.NET / C#", "Node.js y SQL Server")
        for termino in (".net", "c#", "node", "sql server"):
            self.assertIn(termino, motivos)

    def test_no_calza_dentro_de_otra_palabra(self):
        _, motivos = PERFIL.evaluar("Ingeniero de redes", "nodemailer, mac# , c#program")
        self.assertNotIn("node", motivos)
        self.assertNotIn("c#", motivos)

    def test_evitar_resta(self):
        normal, _ = PERFIL.evaluar("Desarrollador .NET", ubicacion="Santiago")
        practica, motivos = PERFIL.evaluar("Práctica Desarrollador .NET", ubicacion="Santiago")
        self.assertLess(practica, normal)
        self.assertIn("−practica", motivos)

    def test_cargo_principal_pesa_mas_que_alternativo_aunque_calcen_dos(self):
        principal, _ = PERFIL.evaluar("Jefe de Proyectos TI", ubicacion="Santiago")
        alternativo, _ = PERFIL.evaluar("Desarrollador Full Stack", ubicacion="Santiago")
        self.assertGreater(principal, alternativo)

    def test_senior_suma_y_semi_senior_resta(self):
        senior, _ = PERFIL.evaluar("Desarrollador .NET Senior")
        normal, _ = PERFIL.evaluar("Desarrollador .NET")
        semi, motivos = PERFIL.evaluar("Desarrollador .NET Semi Senior")
        self.assertGreater(senior, normal)
        self.assertGreater(normal, semi)
        self.assertIn("−semi senior", motivos)

    def test_puntaje_entre_0_y_100(self):
        alto, _ = PERFIL.evaluar("Jefe de Proyecto Senior .NET C# Node SQL Server", "full stack", "Santiago")
        bajo, _ = PERFIL.evaluar("Práctica Junior Bodega")
        self.assertEqual(alto, 100)
        self.assertEqual(bajo, 0)

    def test_perfil_vacio_es_falso(self):
        self.assertFalse(Perfil({}))
        self.assertFalse(Perfil(None))


if __name__ == "__main__":
    unittest.main()
