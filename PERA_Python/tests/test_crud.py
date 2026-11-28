"""Pruebas del CRUD. Desde PERA_Python:  python -m unittest discover -s tests -v"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pera import crud  # noqa: E402
from pera.datos import cargar_datos, guardar_datos  # noqa: E402
from pera.modelos import Categoria, Ciudad, Conductor, Ruta, Vehiculo  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"


class PruebasCrud(unittest.TestCase):
    def setUp(self):
        self.avisos: list[str] = []
        self.d = cargar_datos(DATA, self.avisos)

    def ok(self, err):
        self.assertEqual(err, "")

    def mal(self, err):
        self.assertNotEqual(err, "")

    def test_carga_sin_avisos(self):
        self.assertEqual(self.avisos, [])

    def test_ciudades(self):
        d = self.d
        self.mal(crud.agregar_ciudad(d, Ciudad("bog", "X", "Y", 4, -74)))        # id en minúsculas
        self.mal(crud.agregar_ciudad(d, Ciudad("BOG", "Otra", "Y", 4, -74)))     # id repetido
        self.mal(crud.agregar_ciudad(d, Ciudad("XXX", "Bogotá", "Y", 4, -74)))   # nombre repetido
        self.mal(crud.agregar_ciudad(d, Ciudad("XXX", "Nueva", "Y", 40, -74)))   # latitud fuera de Colombia
        self.ok(crud.agregar_ciudad(d, Ciudad("POP", "Popayán", "Cauca", 2.4448, -76.6147)))
        self.ok(crud.editar_ciudad(d, Ciudad("POP", "Popayán", "Cauca (editado)", 2.4448, -76.6147)))
        self.assertEqual(d.ciudades[-1].departamento, "Cauca (editado)")

    def test_rutas_y_peajes(self):
        d = self.d
        self.ok(crud.agregar_ciudad(d, Ciudad("POP", "Popayán", "Cauca", 2.4448, -76.6147)))
        self.mal(crud.agregar_ruta(d, Ruta("POP", "POP", 10, 10, 0, 0)))
        self.mal(crud.agregar_ruta(d, Ruta("POP", "ZZZ", 10, 10, 0, 0)))
        self.mal(crud.agregar_ruta(d, Ruta("POP", "CLO", -5, 10, 0, 0)))
        self.mal(crud.agregar_ruta(d, Ruta("POP", "CLO", 140, 180, 2, 0)))        # peajes sin costo
        self.ok(crud.agregar_ruta(d, Ruta("POP", "CLO", 140, 180, 2, 20000)))
        self.mal(crud.agregar_ruta(d, Ruta("CLO", "POP", 140, 180, 2, 20000)))    # duplicada (orden inverso)
        self.mal(crud.editar_peajes(d, "POP", "CLO", 3, 0))
        self.ok(crud.editar_peajes(d, "CLO", "POP", 3, 27000))
        self.assertEqual((d.rutas[-1].peajes, d.rutas[-1].costo_peajes), (3, 27000))

    def test_categorias_y_vehiculos(self):
        d = self.d
        self.mal(crud.agregar_categoria(d, Categoria("moto", "Moto", "I", 0.5)))
        self.mal(crud.agregar_categoria(d, Categoria("MOTO", "Moto", "IX", 0.5)))
        self.ok(crud.agregar_categoria(d, Categoria("MOTO", "Motocicleta", "I", 0.5)))
        self.mal(crud.agregar_vehiculo(d, Vehiculo("AB123", "Honda", "CB", 2022, "MOTO", 90, "corriente")))
        self.mal(crud.agregar_vehiculo(d, Vehiculo("MMM111", "Honda", "CB", 2022, "NOEXISTE", 90, "corriente")))
        self.mal(crud.agregar_vehiculo(d, Vehiculo("MMM111", "Honda", "CB", 2022, "MOTO", 90, "diesel")))
        self.mal(crud.agregar_vehiculo(d, Vehiculo("MMM111", "Honda", "CB", 1950, "MOTO", 90, "corriente")))
        self.ok(crud.agregar_vehiculo(d, Vehiculo("MMM111", "Honda", "CB", 2022, "MOTO", 90, "corriente")))
        self.mal(crud.agregar_vehiculo(d, Vehiculo("MMM111", "Honda", "CB", 2022, "MOTO", 90, "corriente")))

    def test_conductores_dependencias_y_eliminar(self):
        d = self.d
        self.ok(crud.agregar_ciudad(d, Ciudad("POP", "Popayán", "Cauca", 2.4448, -76.6147)))
        self.ok(crud.agregar_ruta(d, Ruta("POP", "CLO", 140, 180, 2, 20000)))
        self.ok(crud.agregar_categoria(d, Categoria("MOTO", "Motocicleta", "I", 0.5)))
        self.ok(crud.agregar_vehiculo(d, Vehiculo("MMM111", "Honda", "CB", 2022, "MOTO", 90, "corriente")))

        def cond(**kw):
            base = dict(id="D009", nombre="Ana", documento="20000001", telefono="3001234567", placa="MMM111",
                        ciudad_actual="", tramo_origen="POP", tramo_destino="CLO", avance_pct=50, estado="en_ruta")
            base.update(kw)
            return Conductor(**base)

        self.mal(crud.agregar_conductor(d, cond(documento="123")))
        self.mal(crud.agregar_conductor(d, cond(telefono="2001234567")))
        self.mal(crud.agregar_conductor(d, cond(placa="AAA101")))                       # placa de otro conductor
        self.mal(crud.agregar_conductor(d, cond(ciudad_actual="BOG", tramo_origen="", tramo_destino="")))  # en ciudad y en_ruta
        self.mal(crud.agregar_conductor(d, cond(tramo_origen="BOG", tramo_destino="CLO")))                 # tramo inexistente
        self.assertEqual(crud.siguiente_id_conductor(d), "D009")
        self.ok(crud.agregar_conductor(d, cond()))

        self.mal(crud.estado_vehiculo(d, "MMM111", False))
        self.mal(crud.estado_ruta(d, "POP", "CLO", False))
        self.mal(crud.estado_ciudad(d, "POP", False))
        self.ok(crud.estado_conductor(d, "D009", False))
        self.ok(crud.estado_ruta(d, "POP", "CLO", False))
        self.mal(crud.estado_conductor(d, "D009", True))                                # el tramo está desactivado
        self.ok(crud.estado_ruta(d, "POP", "CLO", True))
        self.ok(crud.estado_conductor(d, "D009", True))
        self.mal(crud.estado_categoria(d, "MOTO", False))
        self.mal(crud.estado_ruta(d, "POP", "CLO", True))                               # ya estaba activa

        self.mal(crud.eliminar_ciudad(d, "POP"))
        self.mal(crud.eliminar_categoria(d, "MOTO"))
        self.mal(crud.eliminar_vehiculo(d, "MMM111"))
        self.mal(crud.eliminar_ruta(d, "POP", "CLO"))
        self.ok(crud.eliminar_conductor(d, "D009"))
        self.ok(crud.eliminar_ruta(d, "CLO", "POP"))
        self.ok(crud.eliminar_vehiculo(d, "MMM111"))
        self.ok(crud.eliminar_categoria(d, "MOTO"))
        self.ok(crud.eliminar_ciudad(d, "POP"))
        self.mal(crud.eliminar_ciudad(d, "POP"))

    def test_guardar_y_recargar(self):
        with tempfile.TemporaryDirectory() as tmp:
            guardar_datos(self.d, tmp)
            avisos: list[str] = []
            d2 = cargar_datos(tmp, avisos)
        self.assertEqual(avisos, [])
        for campo in ("ciudades", "rutas", "gasolineras", "categorias", "vehiculos", "conductores"):
            self.assertEqual(getattr(d2, campo), getattr(self.d, campo), campo)


if __name__ == "__main__":
    unittest.main()
