"""Pruebas del CRUD. Desde PERA_Python:  python -m unittest discover -s tests -v"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pera import crud  # noqa: E402
from pera.datos import cargar_datos, guardar_datos  # noqa: E402
from pera.modelos import Categoria, Ciudad, Conductor, Grupo, Investigador, Ruta, Vehiculo  # noqa: E402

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
        self.ok(crud.agregar_ciudad(d, Ciudad("TST", "Pruebaville", "Cauca", 2.4448, -76.6147)))
        self.ok(crud.editar_ciudad(d, Ciudad("TST", "Pruebaville", "Cauca (editado)", 2.4448, -76.6147)))
        self.assertEqual(d.ciudades[-1].departamento, "Cauca (editado)")

    def test_rutas_y_peajes(self):
        d = self.d
        self.ok(crud.agregar_ciudad(d, Ciudad("TST", "Pruebaville", "Cauca", 2.4448, -76.6147)))
        self.mal(crud.agregar_ruta(d, Ruta("TST", "TST", 10, 10, 0, 0)))
        self.mal(crud.agregar_ruta(d, Ruta("TST", "ZZZ", 10, 10, 0, 0)))
        self.mal(crud.agregar_ruta(d, Ruta("TST", "CLO", -5, 10, 0, 0)))
        self.mal(crud.agregar_ruta(d, Ruta("TST", "CLO", 140, 180, 2, 0)))        # peajes sin costo
        self.ok(crud.agregar_ruta(d, Ruta("TST", "CLO", 140, 180, 2, 20000)))
        self.mal(crud.agregar_ruta(d, Ruta("CLO", "TST", 140, 180, 2, 20000)))    # duplicada (orden inverso)
        self.mal(crud.editar_peajes(d, "TST", "CLO", 3, 0))
        self.ok(crud.editar_peajes(d, "CLO", "TST", 3, 27000))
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
        self.ok(crud.agregar_ciudad(d, Ciudad("TST", "Pruebaville", "Cauca", 2.4448, -76.6147)))
        self.ok(crud.agregar_ruta(d, Ruta("TST", "CLO", 140, 180, 2, 20000)))
        self.ok(crud.agregar_categoria(d, Categoria("MOTO", "Motocicleta", "I", 0.5)))
        self.ok(crud.agregar_vehiculo(d, Vehiculo("MMM111", "Honda", "CB", 2022, "MOTO", 90, "corriente")))

        def cond(**kw):
            base = dict(id="D009", nombre="Ana", documento="20000001", telefono="3001234567", placa="MMM111",
                        ciudad_actual="", tramo_origen="TST", tramo_destino="CLO", avance_pct=50, estado="en_ruta")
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
        self.mal(crud.estado_ruta(d, "TST", "CLO", False))
        self.mal(crud.estado_ciudad(d, "TST", False))
        self.ok(crud.estado_conductor(d, "D009", False))
        self.ok(crud.estado_ruta(d, "TST", "CLO", False))
        self.mal(crud.estado_conductor(d, "D009", True))                                # el tramo está desactivado
        self.ok(crud.estado_ruta(d, "TST", "CLO", True))
        self.ok(crud.estado_conductor(d, "D009", True))
        self.mal(crud.estado_categoria(d, "MOTO", False))
        self.mal(crud.estado_ruta(d, "TST", "CLO", True))                               # ya estaba activa

        self.mal(crud.eliminar_ciudad(d, "TST"))
        self.mal(crud.eliminar_categoria(d, "MOTO"))
        self.mal(crud.eliminar_vehiculo(d, "MMM111"))
        self.mal(crud.eliminar_ruta(d, "TST", "CLO"))
        self.ok(crud.eliminar_conductor(d, "D009"))
        self.ok(crud.eliminar_ruta(d, "CLO", "TST"))
        self.ok(crud.eliminar_vehiculo(d, "MMM111"))
        self.ok(crud.eliminar_categoria(d, "MOTO"))
        self.ok(crud.eliminar_ciudad(d, "TST"))
        self.mal(crud.eliminar_ciudad(d, "TST"))

    def test_grupos_e_investigadores(self):
        d = self.d
        self.mal(crud.agregar_grupo(d, Grupo("X1", "Otro", "Curso")))             # id mal formado
        self.mal(crud.agregar_grupo(d, Grupo("G01", "Otro", "Curso")))            # id repetido
        self.mal(crud.agregar_grupo(d, Grupo("G02", "Grupo MG-MJ-JA", "Curso")))  # nombre repetido
        self.ok(crud.agregar_grupo(d, Grupo("G02", "Grupo B", "Estructura de datos")))
        self.assertEqual(crud.siguiente_id_grupo(d), "G03")
        self.mal(crud.agregar_investigador(d, Investigador("I09", "Ana", "a", "G02")))   # iniciales en minúscula
        self.mal(crud.agregar_investigador(d, Investigador("I09", "Ana", "AN", "G99")))  # grupo inexistente
        self.mal(crud.agregar_investigador(d, Investigador("I09", "Ana", "MG", "G01")))  # iniciales repetidas en el grupo
        self.ok(crud.agregar_investigador(d, Investigador("I09", "Ana", "AN", "G02")))
        self.assertEqual(crud.siguiente_id_investigador(d), "I10")
        self.mal(crud.estado_grupo(d, "G02", False))                                     # tiene un investigador activo
        self.mal(crud.eliminar_grupo(d, "G02"))
        self.ok(crud.eliminar_investigador(d, "I09"))
        self.ok(crud.estado_grupo(d, "G02", False))
        self.mal(crud.agregar_investigador(d, Investigador("I09", "Ana", "AN", "G02")))  # grupo desactivado
        self.ok(crud.eliminar_grupo(d, "G02"))

    def test_guardar_y_recargar(self):
        with tempfile.TemporaryDirectory() as tmp:
            guardar_datos(self.d, tmp)
            avisos: list[str] = []
            d2 = cargar_datos(tmp, avisos)
        self.assertEqual(avisos, [])
        for campo in ("ciudades", "rutas", "gasolineras", "categorias", "vehiculos", "conductores", "grupos", "investigadores"):
            self.assertEqual(getattr(d2, campo), getattr(self.d, campo), campo)


if __name__ == "__main__":
    unittest.main()
