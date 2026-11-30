"""Pruebas de la interfaz de escritorio (Tkinter), sin mostrar cuadros de diálogo ni abrir el navegador.
Desde PERA_Python:  python -m unittest tests.test_gui -v
Se omiten si este Python no tiene Tkinter o no hay pantalla."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    import tkinter as tk
    _raiz = tk.Tk()
    _raiz.destroy()
    HAY_TK = True
except Exception:  # sin Tkinter o sin pantalla
    HAY_TK = False

DATA = Path(__file__).resolve().parent.parent / "data"


@unittest.skipUnless(HAY_TK, "no hay Tkinter o pantalla")
class PruebasInterfaz(unittest.TestCase):
    def setUp(self):
        from pera import gui
        from pera.datos import cargar_datos
        self.gui = gui
        self._tmp = tempfile.TemporaryDirectory()
        self.carpeta = Path(self._tmp.name) / "data"
        shutil.copytree(DATA, self.carpeta)
        (self.carpeta / "favorita.txt").unlink(missing_ok=True)
        self.app = gui.App(cargar_datos(self.carpeta, []), self.carpeta)
        self.errores: list[str] = []
        self.app.avisar = lambda texto, error=False: self.errores.append(texto) if error else None
        self.app.confirmar = lambda texto: True
        self.mapas: list = []
        self.app.abrir_mapa = lambda analisis=None, destino=None: self.mapas.append((analisis, destino))
        self.app.update_idletasks()

    def tearDown(self):
        self.app.destroy()
        self._tmp.cleanup()

    def pestana(self, titulo):
        return next(p for p in self.app.pestanas if p.titulo == titulo)

    def test_abre_con_todas_las_pestanas(self):
        titulos = [p.titulo for p in self.app.pestanas]
        self.assertEqual(titulos, ["Ciudades", "Rutas", "Peajes", "Categorías", "Vehículos", "Conductores", "Grupos",
                                   "Investigadores", "Rutas óptimas", "Conductores en ruta", "Estadísticas", "Mapa", "Persistencia"])
        self.assertEqual(len(self.pestana("Ciudades").tabla.get_children()), 27)
        self.assertEqual(len(self.pestana("Rutas").tabla.get_children()), 38)

    def test_crud_de_ciudades(self):
        p = self.pestana("Ciudades")
        p.poner({"id": "tst", "nombre": "Pruebaville", "departamento": "Cesar", "lat": "10.5", "lon": "-73.2"})
        p.crear()
        self.assertEqual(self.errores, [])
        self.assertTrue(any(c.id == "TST" for c in self.app.d.ciudades))
        self.assertTrue(self.app.modificado)
        # seleccionar la fila rellena el formulario
        p.tabla.selection_set("TST")
        self.app.update_idletasks()
        self.assertEqual(p.valores()["nombre"], "Pruebaville")
        # modificar
        p.poner({**p.valores(), "departamento": "Magdalena"})
        p.modificar()
        self.assertEqual(next(c for c in self.app.d.ciudades if c.id == "TST").departamento, "Magdalena")
        # desactivar y reactivar
        p.cambiar_estado()
        self.assertFalse(next(c for c in self.app.d.ciudades if c.id == "TST").activo)
        self.assertEqual(p.boton_estado.cget("text"), "Reactivar")
        p.cambiar_estado()
        self.assertTrue(next(c for c in self.app.d.ciudades if c.id == "TST").activo)
        # eliminar
        p.eliminar()
        self.assertFalse(any(c.id == "TST" for c in self.app.d.ciudades))
        self.assertEqual(self.errores, [])

    def test_validaciones_muestran_errores(self):
        p = self.pestana("Ciudades")
        p.poner({"id": "bog", "nombre": "X", "departamento": "Y", "lat": "4", "lon": "-74"})
        p.crear()                                           # id repetido
        p.poner({"id": "ZZZ", "nombre": "X", "departamento": "Y", "lat": "abc", "lon": "-74"})
        p.crear()                                           # latitud no numérica
        p.limpiar()
        p.modificar()                                       # nada seleccionado
        self.assertEqual(len(self.errores), 3)
        self.assertIn("Ya existe", self.errores[0])
        self.assertIn("número", self.errores[1])
        self.assertEqual(len(self.app.d.ciudades), 27)

    def test_rutas_y_peajes(self):
        r = self.pestana("Rutas")
        r.poner({"origen": "BOG", "destino": "PEI", "km": "321", "minutos": "400", "peajes": "3", "costo": "0"})
        r.crear()                                           # peajes sin costo
        self.assertEqual(len(self.errores), 1)
        r.poner({"origen": "BOG", "destino": "PEI", "km": "321", "minutos": "400", "peajes": "3", "costo": "99000"})
        r.crear()
        self.assertTrue(any({x.origen, x.destino} == {"BOG", "PEI"} for x in self.app.d.rutas))
        p = self.pestana("Peajes")
        p.tabla.selection_set("BOG|PEI")
        self.app.update_idletasks()
        p.poner({**p.valores(), "peajes": "4", "costo": "120000"})
        p.modificar()
        ruta = next(x for x in self.app.d.rutas if x.origen == "BOG" and x.destino == "PEI")
        self.assertEqual((ruta.peajes, ruta.costo_peajes), (4, 120000))

    def test_conductor_con_id_automatico_y_grupos(self):
        c = self.pestana("Conductores")
        c.poner({"nombre": "Ana Prueba", "documento": "20000001", "telefono": "3001234567", "placa": "AAA101",
                 "ciudad": "BOG", "estado": "descanso"})
        c.crear()                                           # AAA101 ya lo tiene D001
        self.assertTrue(self.errores)
        self.errores.clear()
        g = self.pestana("Grupos")
        g.poner({"nombre": "Grupo B", "curso": "Estructura de datos"})
        g.crear()
        self.assertEqual(self.errores, [])
        self.assertEqual([x.id for x in self.app.d.grupos], ["G01", "G02"])
        i = self.pestana("Investigadores")
        i.poner({"nombre": "Ana Prueba", "iniciales": "ap", "grupo": "G02"})
        i.crear()
        self.assertEqual(self.errores, [])
        self.assertEqual(self.app.d.investigadores[-1].iniciales, "AP")

    def test_ruta_optima_requiere_favorita(self):
        o = self.pestana("Rutas óptimas")
        o.calcular()
        self.assertIn("gasolinera favorita", self.errores[-1])
        self.app.var_fav.set("Primax")
        self.app.elegir_favorita()
        self.assertEqual(self.app.fav.marca, "Primax")
        self.assertEqual((self.carpeta / "favorita.txt").read_text(encoding="utf-8").strip(), "Primax")
        o.origen.set("BOG - Bogotá")
        o.destino.set("PEI - Pereira")
        o.calcular()
        self.assertEqual(len(o.tabla.get_children()), 3)
        filas = [o.tabla.item(i, "values") for i in o.tabla.get_children()]
        self.assertEqual([f[0] for f in filas], ["Más corta", "Más rápida", "Más económica"])
        self.assertIn("Manizales", filas[2][7])
        o.ver_mapa()
        self.assertEqual(len(self.mapas), 1)

    def test_seguimiento(self):
        s = self.pestana("Conductores en ruta")
        self.assertEqual(len(s.tabla.get_children()), 7)       # el desactivado no aparece
        s.destino.set("BGA - Bucaramanga")
        s.refrescar()
        filas = [s.tabla.item(i, "values") for i in s.tabla.get_children()]
        d002 = next(f for f in filas if f[0] == "D002")
        self.assertEqual(d002[7], "8 h 9 min")                 # 99 min del tramo + 390 min hasta Bucaramanga
        self.assertIn("Conductor más cercano", s.cercano.cget("text"))
        s.paso.delete(0, "end")
        s.paso.insert(0, "60")
        s.avanzar()
        d7 = next(c for c in self.app.d.conductores if c.id == "D007")
        self.assertEqual((d7.ciudad_actual, d7.estado), ("CUC", "disponible"))
        s.paso.delete(0, "end")
        s.paso.insert(0, "0")
        s.avanzar()
        self.assertTrue(any("1 y 1440" in e for e in self.errores))

    def test_estadisticas_y_graficos(self):
        e = self.pestana("Estadísticas")
        self.assertEqual(len(e.tabla.get_children()), 12)
        filas = {e.tabla.item(i, "values")[0]: e.tabla.item(i, "values") for i in e.tabla.get_children()}
        self.assertEqual(filas["Vehículo: año"][5], "2021")            # sin separador de miles
        self.assertEqual(filas["Ruta: costo de peajes (COP)"][7], "90,000")
        primera = e.tabla.item(e.tabla.get_children()[0], "values")
        self.assertEqual((primera[0], str(primera[1]), primera[5]), ("Ruta: distancia (km)", "38", "226"))
        self.app.cuaderno.select(e)
        self.app.update()
        e.dibujar()
        self.assertGreater(len(e.lienzo_hist.find_all()), 10)    # barras, ejes y rótulos
        self.assertGreater(len(e.lienzo_barras.find_all()), 10)
        e.var_barras.set("Conductores por estado")
        e.dibujar()
        textos = [e.lienzo_barras.itemcget(i, "text") for i in e.lienzo_barras.find_all() if e.lienzo_barras.type(i) == "text"]
        self.assertTrue(any("en_ruta" in t for t in textos))

    def test_mapa_se_sirve_por_http(self):
        """El mapa debe abrirse por http://127.0.0.1 (no file://) para que OpenStreetMap no bloquee las teselas."""
        import urllib.request
        from pera.mapa import construir_mapa
        url = self.gui.publicar_mapa(construir_mapa(self.app.d))
        self.assertTrue(url.startswith("http://127.0.0.1:"))
        with urllib.request.urlopen(url, timeout=10) as r:
            html = r.read().decode("utf-8")
        self.assertEqual(r.status, 200)
        self.assertIn("leaflet", html.lower())
        self.assertIn("Bogotá", html)
        self.assertEqual(self.gui.publicar_mapa(construir_mapa(self.app.d)), url)    # reutiliza el servidor

    def test_persistencia(self):
        p = self.pestana("Ciudades")
        p.poner({"id": "TST", "nombre": "Pruebaville", "departamento": "Cesar", "lat": "10.5", "lon": "-73.2"})
        p.crear()
        self.assertTrue(self.app.guardar())
        self.assertFalse(self.app.modificado)
        self.assertIn("TST,Pruebaville", (self.carpeta / "ciudades.csv").read_text(encoding="utf-8"))
        self.app.exportar()
        self.assertIn("MG", (self.carpeta / "identificacion_estudiantes.txt").read_text(encoding="utf-8"))
        self.assertTrue(self.app.cargar_desde(self.carpeta))
        self.assertEqual(len(self.app.d.ciudades), 28)
        self.assertFalse(self.app.cargar_desde(self.carpeta / "no_existe"))
        self.assertTrue(self.errores)


if __name__ == "__main__":
    unittest.main()
