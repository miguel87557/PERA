"""Pruebas de la entrega (archivos únicos MG-MJ-JA). Desde PERA_Python:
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
ENTREGA = RAIZ / "entrega"
sys.path.insert(0, str(RAIZ / "tools"))

import generar_entrega  # noqa: E402


class PruebasEntrega(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.datos = Path(self._tmp.name) / "data"
        shutil.copytree(ENTREGA / "data", self.datos)

    def tearDown(self):
        self._tmp.cleanup()

    def test_archivos_al_dia(self):
        """Si cambia el código de los módulos, hay que volver a correr tools/generar_entrega.py."""
        self.assertEqual((ENTREGA / "MG-MJ-JA.cpp").read_text(encoding="utf-8"), generar_entrega.generar_cpp())
        self.assertEqual((ENTREGA / "MG-MJ-JA.py").read_text(encoding="utf-8"), generar_entrega.generar_py())

    def test_python_consola(self):
        entrada = "1\nprimax\n2\nBAQ\nPSO\nCCC301\n0\n"
        r = subprocess.run([sys.executable, str(ENTREGA / "MG-MJ-JA.py"), "A", str(self.datos)], input=entrada,
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Más económica: Barranquilla -> Cartagena -> Montería -> Medellín -> Pereira -> Cali -> Popayán -> Pasto", r.stdout)
        self.assertIn("Recomendaciones:", r.stdout)

    def test_python_inicio_vacio_y_error(self):
        r = subprocess.run([sys.executable, str(ENTREGA / "MG-MJ-JA.py"), "B", str(self.datos)], input="0\n",
                           capture_output=True, text=True, encoding="utf-8")
        self.assertIn("Sistema iniciado vacío", r.stdout)
        r = subprocess.run([sys.executable, str(ENTREGA / "MG-MJ-JA.py"), "A", str(self.datos / "no_existe")],
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 1)

    def test_python_dashboard(self):
        from streamlit.testing.v1 import AppTest
        os.environ["PERA_DATA"] = str(self.datos)
        try:
            at = AppTest.from_file(str(ENTREGA / "MG-MJ-JA.py"), default_timeout=60).run()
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

    @unittest.skipUnless(shutil.which("g++"), "no hay g++")
    def test_cpp_compila_y_corre(self):
        exe = Path(self._tmp.name) / "pera.exe"
        c = subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", str(ENTREGA / "MG-MJ-JA.cpp"), "-o", str(exe)],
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
