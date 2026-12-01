"""Crea el ejecutable de PERA para el sistema donde se ejecute este script (Windows, macOS o Linux).

    pip install pyinstaller pillow folium pywebview
    python construir_exe.py

Resultado, en la carpeta dist/:
  Windows -> PERA.exe          (un solo archivo, doble clic)
  macOS   -> PERA.app          (doble clic; se comprime también en PERA-mac.zip)
  Linux   -> PERA              (ejecutable)
Un ejecutable solo funciona en el sistema donde se construyó: para tener los dos, ejecútalo en cada uno
(o deja que GitHub Actions los construya: .github/workflows/construir.yml).
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
EXCLUIR = ["streamlit", "plotly", "pandas", "matplotlib", "scipy", "IPython", "pytest"]
INCLUIR = ["folium", "branca", "xyzservices", "jinja2", "webview"]      # el mapa (Folium) y la ventana propia (pywebview) van dentro


def main() -> int:
    mac = sys.platform == "darwin"
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--name", "PERA",
           "--icon", str(AQUI / "recursos" / "icono.png"),
           "--add-data", f"{AQUI / 'data'}{os.pathsep}data",
           "--distpath", str(AQUI / "dist"), "--workpath", str(AQUI / "build"), "--specpath", str(AQUI / "build"),
           "--onedir" if mac else "--onefile"]
    for m in EXCLUIR:
        cmd += ["--exclude-module", m]
    for m in INCLUIR:
        cmd += ["--collect-all", m]
    cmd += ["--hidden-import", "webview.platforms.cocoa" if mac else ("webview.platforms.edgechromium" if sys.platform == "win32" else "webview.platforms.gtk")]
    cmd.append(str(AQUI / "MJ-MG-JA.py"))
    print(" ".join(cmd))
    if subprocess.call(cmd) != 0:
        return 1
    if mac:
        app = AQUI / "dist" / "PERA.app"
        subprocess.call(["ditto", "-c", "-k", "--keepParent", str(app), str(AQUI / "dist" / "PERA-mac.zip")])
    shutil.rmtree(AQUI / "build", ignore_errors=True)
    print("\nListo. El ejecutable está en:", AQUI / "dist")
    return 0


if __name__ == "__main__":
    sys.exit(main())
