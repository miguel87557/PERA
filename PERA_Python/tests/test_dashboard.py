"""Pruebas de estadística, mapa, favorita persistente y del dashboard (sin abrir el navegador).
Necesitan las librerías de requirements.txt.  Desde PERA_Python:  python -m unittest discover -s tests -v"""
import math
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pera import estadistica as est  # noqa: E402
from pera.datos import cargar_datos  # noqa: E402
from pera.reportes import categorias, tabla_descriptiva  # noqa: E402
from pera.viaje import GasolineraFavorita, cargar_favorita, guardar_favorita  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
DATA = RAIZ / "data"


class PruebasEstadistica(unittest.TestCase):
    def test_datos_clasicos(self):
        d = est.describir([9, 4, 5, 2, 4, 7, 5, 4])
        self.assertEqual((d.n, d.suma, d.min, d.max, d.rango), (8, 40, 2, 9, 7))
        self.assertAlmostEqual(d.media, 5)
        self.assertAlmostEqual(d.mediana, 4.5)
        self.assertAlmostEqual(d.q1, 4)
        self.assertAlmostEqual(d.q3, 5.5)
        self.assertAlmostEqual(d.varianza, 32 / 7)
        self.assertAlmostEqual(d.desviacion, math.sqrt(32 / 7))
        self.assertAlmostEqual(d.cv, math.sqrt(32 / 7) / 5 * 100)
        self.assertTrue(d.hay_moda)
        self.assertEqual(d.moda, 4)

    def test_casos_limite(self):
        d = est.describir([10, 30, 20])
        self.assertEqual((d.mediana, d.hay_moda, d.q1, d.q3), (20, False, 15, 25))
        self.assertEqual(est.describir([3, 3, 1, 1, 2]).moda, 1)        # empate: gana el menor
        self.assertEqual(est.describir([]).n, 0)
        d = est.describir([7])
        self.assertEqual((d.media, d.desviacion, d.hay_moda), (7, 0, False))
        self.assertEqual(est.describir([0, 0]).cv, 0)

    def test_histograma_y_frecuencias(self):
        h = est.histograma(list(range(1, 11)), 3)
        self.assertEqual(sum(i.cuenta for i in h), 10)
        self.assertEqual((h[0].desde, h[-1].hasta), (1, 10))
        self.assertEqual([(i.cuenta) for i in est.histograma([5, 5, 5], 4)], [3])
        self.assertEqual(est.histograma([], 3), [])
        f = est.frecuencias(["b", "a", "b", "c", "a", "b"])
        self.assertEqual([(x.valor, x.cuenta) for x in f], [("b", 3), ("a", 2), ("c", 1)])
        self.assertEqual(est.frecuencias(["y", "x"])[0].valor, "x")     # empate: alfabético

    def test_coincide_con_cpp_en_datos_reales(self):
        filas = {f["Variable"]: f for f in tabla_descriptiva(cargar_datos(DATA, []))}
        km = filas["Ruta: distancia (km)"]
        self.assertEqual((km["n"], round(km["Mediana"]), round(km["Media"]), round(km["Desv."], 1)), (22, 225, 259, 124.2))
        self.assertEqual(categorias(cargar_datos(DATA, []))["Conductores por estado"].count("en_ruta"), 4)


class PruebasFavorita(unittest.TestCase):
    def test_guardar_y_cargar(self):
        d = cargar_datos(DATA, [])
        fav = GasolineraFavorita()
        fav.elegir(d, "Primax")
        with tempfile.TemporaryDirectory() as tmp:
            guardar_favorita(fav, tmp)
            otra = GasolineraFavorita()
            cargar_favorita(d, otra, tmp)
            self.assertEqual(otra.marca, "Primax")
            (Path(tmp) / "favorita.txt").write_text("NoExiste\n", encoding="utf-8")
            vacia = GasolineraFavorita()
            cargar_favorita(d, vacia, tmp)
            self.assertFalse(vacia.hay())
        sin_archivo = GasolineraFavorita()
        cargar_favorita(d, sin_archivo, "carpeta_que_no_existe")
        self.assertFalse(sin_archivo.hay())


class PruebasMapa(unittest.TestCase):
    def test_mapa_con_rutas_y_conductores(self):
        from pera.mapa import construir_mapa
        from pera.optimizador import analizar
        from pera.viaje import buscar_vehiculo
        d = cargar_datos(DATA, [])
        fav = GasolineraFavorita()
        fav.elegir(d, "Primax")
        a = analizar(d, "BOG", "PEI", buscar_vehiculo(d, "AAA101"), fav)
        html = construir_mapa(d, a, destino="BGA").get_root().render()
        for texto in ("Bogotá", "Pereira", "Laura Mejía", "Más económica", "#00D4AA", "Llega a BGA"):
            self.assertIn(texto, html)
        self.assertNotIn("Diana Quintero", html)           # D008 está desactivado
        vacio = construir_mapa(cargar_datos(DATA, [])).get_root().render()
        self.assertNotIn("Más económica", vacio)


class PruebasApp(unittest.TestCase):
    def setUp(self):
        # El dashboard guarda la favorita en su carpeta de datos: se usa una copia temporal.
        self._tmp = tempfile.TemporaryDirectory()
        shutil.copytree(DATA, self._tmp.name, dirs_exist_ok=True)
        (Path(self._tmp.name) / "favorita.txt").unlink(missing_ok=True)
        os.environ["PERA_DATA"] = self._tmp.name

    def tearDown(self):
        os.environ.pop("PERA_DATA", None)
        self._tmp.cleanup()

    def test_app_arranca_sin_errores(self):
        from streamlit.testing.v1 import AppTest
        at = AppTest.from_file(str(RAIZ / "app.py"), default_timeout=60).run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertEqual(len(at.button), 2)   # pantalla de inicio: datos reales o vacío

    def test_flujo_completo_con_datos_reales(self):
        from streamlit.testing.v1 import AppTest
        at = AppTest.from_file(str(RAIZ / "app.py"), default_timeout=60).run()
        at.button[0].click().run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertEqual(at.metric[0].value, "16")                       # 16 ciudades
        at.radio(key="seccion").set_value("Rutas óptimas").run()
        # Sin favorita, la sección de rutas pide elegirla
        self.assertTrue(any("gasolinera favorita" in w.value for w in at.warning))
        at.sidebar.selectbox[0].select("Primax").run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        textos = " ".join(m.value for m in at.markdown)
        self.assertIn("Ahorro", textos)                                  # recomendaciones del optimizador
        self.assertEqual(len(at.dataframe[0].value), 3)                 # corta, rápida y económica

    def test_inicio_vacio(self):
        from streamlit.testing.v1 import AppTest
        at = AppTest.from_file(str(RAIZ / "app.py"), default_timeout=60).run()
        at.button[1].click().run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertTrue(any("vacío" in i.value for i in at.info))


if __name__ == "__main__":
    unittest.main()
