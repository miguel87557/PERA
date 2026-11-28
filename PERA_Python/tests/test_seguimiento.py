"""Pruebas de seguimiento, ETA y optimizador. Desde PERA_Python:  python -m unittest discover -s tests -v"""
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pera import seguimiento  # noqa: E402
from pera.datos import cargar_datos  # noqa: E402
from pera.optimizador import analizar  # noqa: E402
from pera.viaje import GasolineraFavorita, buscar_vehiculo  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
T0 = datetime(2026, 11, 28, 12, 0)


class PruebasSeguimiento(unittest.TestCase):
    def setUp(self):
        self.d = cargar_datos(DATA, [])

    def c(self, id_):
        return next(x for x in self.d.conductores if x.id == id_)

    def test_eta(self):
        e = seguimiento.calcular_eta(self.d, self.c("D002"), "TJA", T0)   # BOG->TJA al 40% de 165 min
        self.assertTrue(e.ok)
        self.assertEqual(e.minutos, 99)
        self.assertEqual(e.llegada, T0 + timedelta(minutes=99))
        self.assertAlmostEqual(e.km, 90.0)
        e = seguimiento.calcular_eta(self.d, self.c("D002"), "BGA", T0)   # + TJA->BGA (390 min)
        self.assertEqual((e.minutos, e.ruta[0], e.ruta[-1]), (489, "TJA", "BGA"))
        self.assertEqual(seguimiento.calcular_eta(self.d, self.c("D005"), "CTG", T0).minutos, 90)
        self.assertEqual(seguimiento.calcular_eta(self.d, self.c("D001"), "TJA", T0).minutos, 165)
        self.assertFalse(seguimiento.calcular_eta(self.d, self.c("D001"), "XXX", T0).ok)
        self.assertEqual(seguimiento.calcular_eta(self.d, self.c("D007"), "BGA", T0).minutos, 54 + 270)

    def test_posicion(self):
        p = seguimiento.posicion(self.d, self.c("D001"))
        self.assertEqual(p.texto, "en Bogotá")
        p = seguimiento.posicion(self.d, self.c("D002"))
        self.assertEqual(p.texto, "Bogotá -> Tunja (40%)")
        self.assertTrue(4.711 < p.lat < 5.5353)

    def test_mas_cercanos(self):
        lista = seguimiento.mas_cercanos(self.d, "BOG", T0)
        self.assertEqual((lista[0].conductor.id, lista[0].eta.minutos), ("D001", 0))
        ids = {x.conductor.id for x in lista}
        self.assertFalse({"D006", "D008"} & ids)   # descanso y desactivado

    def test_simulacion(self):
        eventos = seguimiento.avanzar(self.d, 60)
        self.assertEqual(len(eventos), 1)
        self.assertIn("Cúcuta", eventos[0])
        d7 = self.c("D007")
        self.assertEqual((d7.ciudad_actual, d7.estado), ("CUC", "disponible"))
        self.assertAlmostEqual(self.c("D002").avance_pct, 40 + 60 / 165 * 100)
        self.assertAlmostEqual(self.c("D005").avance_pct, 75)
        self.assertEqual(seguimiento.avanzar(self.d, 0), [])
        self.assertEqual(len(seguimiento.avanzar(self.d, 1000)), 3)   # D002, D003 y D005

    def test_optimizador(self):
        fav = GasolineraFavorita()
        self.assertTrue(fav.elegir(self.d, "Primax"))
        v = buscar_vehiculo(self.d, "AAA101")
        a = analizar(self.d, "BOG", "PEI", v, fav)
        self.assertEqual((len(a.rapida.camino.nodos), len(a.economica.camino.nodos)), (2, 3))
        self.assertEqual((a.rapida.resumen.total, a.economica.resumen.total), (230533, 217950))
        self.assertTrue(a.alertas[0].startswith("Ahorro"))
        with self.assertRaises(ValueError):
            analizar(self.d, "BOG", "BOG", v, fav)
        with self.assertRaises(ValueError):
            analizar(self.d, "BOG", "PEI", v, GasolineraFavorita())   # sin favorita no se calcula combustible


if __name__ == "__main__":
    unittest.main()
