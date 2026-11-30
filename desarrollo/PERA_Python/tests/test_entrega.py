"""Pruebas de la entrega (archivos únicos MJ-MG-JA). Desde PERA_Python:
    python -m unittest tests.test_entrega -v
Necesitan streamlit (dashboard) y g++ (C++); sin g++ la prueba de C++ se omite."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent.parent
REPO = RAIZ.parent                      # raíz del repositorio
ENTREGA_CPP = REPO / "CPP"
ENTREGA_PY = REPO / "Python"
sys.path.insert(0, str(RAIZ / "tools"))

import generar_entrega  # noqa: E402


class PruebasEntrega(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.datos = Path(self._tmp.name) / "data"
        shutil.copytree(ENTREGA_PY / "data", self.datos)

    def tearDown(self):
        self._tmp.cleanup()

    def test_archivos_al_dia(self):
        """Si cambia el código de los módulos, hay que volver a correr tools/generar_entrega.py."""
        self.assertEqual((ENTREGA_CPP / "MJ-MG-JA.cpp").read_text(encoding="utf-8"), generar_entrega.generar_cpp())
        self.assertEqual((ENTREGA_PY / "MJ-MG-JA.py").read_text(encoding="utf-8"), generar_entrega.generar_py())

    def test_carpetas_autosuficientes(self):
        """Cada lenguaje se prueba por separado: su programa y su data/ completos."""
        archivos = {"categorias", "ciudades", "conductores", "gasolineras", "grupos", "investigadores", "rutas", "vehiculos"}
        for carpeta in (ENTREGA_CPP, ENTREGA_PY):
            self.assertEqual({f.stem for f in (carpeta / "data").glob("*.csv")}, archivos)
        self.assertTrue((ENTREGA_PY / "requirements.txt").is_file())
        self.assertFalse((ENTREGA_CPP / "requirements.txt").exists())
        carpetas = {f.name for f in REPO.iterdir() if f.is_dir() and not f.name.startswith(".")}
        self.assertEqual(carpetas, {"CPP", "Python", "desarrollo"})   # lo único visible en la raíz

    def test_python_consola(self):
        entrada = "1\nprimax\n2\nBAQ\nPSO\nCCC301\n0\n"
        r = subprocess.run([sys.executable, str(ENTREGA_PY / "MJ-MG-JA.py"), "--consola", "A", str(self.datos)], input=entrada,
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Más económica: Barranquilla -> Cartagena -> Montería -> Medellín -> Pereira -> Cali -> Popayán -> Pasto", r.stdout)
        self.assertIn("Recomendaciones:", r.stdout)

    def test_python_inicio_vacio_y_error(self):
        r = subprocess.run([sys.executable, str(ENTREGA_PY / "MJ-MG-JA.py"), "--consola", "B", str(self.datos)], input="0\n",
                           capture_output=True, text=True, encoding="utf-8")
        self.assertIn("Sistema iniciado vacío", r.stdout)
        r = subprocess.run([sys.executable, str(ENTREGA_PY / "MJ-MG-JA.py"), "--consola", "A", str(self.datos / "no_existe")],
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 1)

    def test_python_dashboard(self):
        from streamlit.testing.v1 import AppTest
        os.environ["PERA_DATA"] = str(self.datos)
        try:
            at = AppTest.from_file(str(ENTREGA_PY / "MJ-MG-JA.py"), default_timeout=60).run()
            self.assertFalse(at.exception, [e.value for e in at.exception])
            at.button[0].click().run()
            self.assertEqual(at.metric[0].value, "27")
            at.sidebar.selectbox[0].select("Primax").run()
            at.radio(key="seccion").set_value("Rutas óptimas").run()
            self.assertFalse(at.exception, [e.value for e in at.exception])
            self.assertIn("Ahorro", " ".join(m.value for m in at.markdown))
            at.radio(key="seccion").set_value("Gestionar datos").run()
            self.assertFalse(at.exception, [e.value for e in at.exception])
        finally:
            os.environ.pop("PERA_DATA", None)

    def test_python_abre_la_ventana(self):
        """El archivo único crea la ventana (sin mainloop), con sus pestañas y los datos cargados."""
        import importlib.util
        try:
            import tkinter
            tkinter.Tk().destroy()
        except Exception:
            self.skipTest("no hay Tkinter o pantalla")
        spec = importlib.util.spec_from_file_location("pera_entrega_py", ENTREGA_PY / "MJ-MG-JA.py")
        modulo = importlib.util.module_from_spec(spec)
        sys.modules["pera_entrega_py"] = modulo     # los dataclasses lo necesitan registrado
        spec.loader.exec_module(modulo)
        app = modulo.App(modulo.cargar_datos(self.datos, []), self.datos)
        try:
            app.update_idletasks()
            self.assertEqual(len(app.pestanas), 13)
            self.assertEqual(len(app.pestanas[0].tabla.get_children()), 27)
        finally:
            app.destroy()

    @unittest.skipUnless(shutil.which("g++"), "no hay g++")
    def test_cpp_compila_y_corre(self):
        exe = Path(self._tmp.name) / "pera.exe"
        c = subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", str(ENTREGA_CPP / "MJ-MG-JA.cpp"), "-o", str(exe)],
                           capture_output=True, text=True)
        self.assertEqual(c.returncode, 0, c.stderr)
        self.assertEqual(c.stderr, "")                                        # sin advertencias
        entrada = "1\nprimax\n2\nBAQ\nPSO\nCCC301\n4\n1\n0\n8\n0\n"
        r = subprocess.run([str(exe), "A", str(self.datos)], input=entrada, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0)
        self.assertIn("Más económica: Barranquilla -> Cartagena -> Montería -> Medellín -> Pereira -> Cali -> Popayán -> Pasto", r.stdout)
        self.assertIn("Estadísticas descriptivas", r.stdout)
        self.assertTrue((self.datos / "identificacion_estudiantes.txt").is_file())


if __name__ == "__main__":
    unittest.main()
