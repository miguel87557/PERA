"""Genera la entrega en un solo archivo por lenguaje a partir de los módulos de PERA_CPP y PERA_Python.

    python tools/generar_entrega.py
        ->  ../CPP/MG-MJ-JA.cpp      + ../CPP/data/
            ../Python/MG-MJ-JA.py    + ../Python/data/ + ../Python/requirements.txt

El código se edita en los módulos (PERA_CPP/src, PERA_Python/pera, PERA_Python/app.py y main.py);
los archivos de CPP/ y Python/ se vuelven a generar con este script, no se editan a mano.
"""
from __future__ import annotations

import ast
import re
import shutil
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent   # carpeta desarrollo/ (módulos, pruebas y este generador)
REPO = RAIZ.parent                              # raíz del repositorio: aquí quedan CPP/ y Python/
NOMBRE = "MG-MJ-JA"
AUTORES = "MG, MJ, JA"

# ------------------------------------------------------------------ C++

ENCABEZADOS = ["modelos", "csv", "tabla", "formato", "entrada", "estadistica", "grafo", "viaje", "datos", "crud",
               "seguimiento", "optimizador", "listados", "reportes", "ui_crud"]
IMPLEMENTACIONES = ["estadistica", "grafo", "viaje", "datos", "crud", "seguimiento", "optimizador", "listados",
                    "reportes", "ui_crud", "main"]

INCLUDE_LOCAL = re.compile(r'^\s*#\s*include\s+"[^"]+"\s*$')
INCLUDE_SISTEMA = re.compile(r"^\s*#\s*include\s+<([^>]+)>\s*$")


def generar_cpp() -> str:
    src = RAIZ / "PERA_CPP" / "src"
    archivos = [src / f"{n}.hpp" for n in ENCABEZADOS] + [src / f"{n}.cpp" for n in IMPLEMENTACIONES]
    sistema: set[str] = set()
    cuerpos: list[str] = []
    for ruta in archivos:
        lineas: list[str] = []
        profundidad = 0  # dentro de #ifdef ... #endif los include se dejan donde están
        for linea in ruta.read_text(encoding="utf-8").splitlines():
            t = linea.strip()
            if t.startswith(("#if", "#ifdef", "#ifndef")):
                profundidad += 1
            elif t.startswith("#endif"):
                profundidad -= 1
            if t == "#pragma once" or INCLUDE_LOCAL.match(linea):
                continue
            m = INCLUDE_SISTEMA.match(linea)
            if m and profundidad == 0:
                sistema.add(m.group(1))
                continue
            lineas.append(linea)
        while lineas and not lineas[0].strip():
            lineas.pop(0)
        cuerpos.append(f"// {'=' * 70}\n// Módulo: {ruta.name}\n// {'=' * 70}\n" + "\n".join(lineas).rstrip() + "\n")
    incluye = "\n".join(f"#include <{i}>" for i in sorted(sistema))
    cabecera = f"""// ============================================================================
// PERA - Programa Estadístico de Rutas de Automóviles
// Universidad Popular del Cesar - Estructura de datos - Parcial 3
// Autores: {AUTORES}
//
// Programa en C++ (versión C++17, sin librerías externas).
//   Compilar:  g++ -std=c++17 -O2 {NOMBRE}.cpp -o pera.exe
//   Ejecutar:  pera.exe            (pregunta si cargar los datos reales o iniciar vacío)
//              pera.exe A [carpeta_data]     datos reales      pera.exe B   sistema vacío
// Los datos se leen y se guardan en la carpeta data/ (archivos CSV).
// Este archivo reúne los módulos del proyecto en uno solo; se genera con tools/generar_entrega.py.
// ============================================================================
"""
    return cabecera + incluye + "\n\n" + "\n".join(cuerpos)


# ------------------------------------------------------------------ Python

MODULOS_PY = [("modelos", "pera/modelos.py"), ("tabla", "pera/tabla.py"), ("listados", "pera/listados.py"),
              ("grafo", "pera/grafo.py"), ("estadistica", "pera/estadistica.py"), ("viaje", "pera/viaje.py"),
              ("datos", "pera/datos.py"), ("crud", "pera/crud.py"), ("seguimiento", "pera/seguimiento.py"),
              ("optimizador", "pera/optimizador.py"), ("reportes", "pera/reportes.py"), ("mapa", "pera/mapa.py"),
              ("ui_crud", "pera/ui_crud.py"), ("main", "main.py")]
# Módulos usados con prefijo (por ejemplo seguimiento.posicion): se recrean como espacios de nombres.
CON_PREFIJO = ["tabla", "listados", "seguimiento", "crud"]
TERCEROS = {"streamlit", "pandas", "plotly", "folium", "streamlit_folium"}


def _es_interno(nodo: ast.stmt) -> bool:
    if isinstance(nodo, ast.ImportFrom):
        return nodo.level > 0 or (nodo.module or "").split(".")[0] in ("pera", "__future__")
    return False


def _raiz(nodo: ast.stmt) -> str:
    if isinstance(nodo, ast.ImportFrom):
        return (nodo.module or "").split(".")[0]
    return nodo.names[0].name.split(".")[0]  # type: ignore[attr-defined]


def procesar_py(ruta: Path, hoisted: list[str], terceros: list[str]) -> tuple[str, list[str]]:
    """Quita imports (los externos se devuelven aparte), docstring de módulo y bloques __main__.
    Devuelve el código restante y los nombres que define el módulo en el nivel superior."""
    texto = ruta.read_text(encoding="utf-8")
    lineas = texto.splitlines()
    arbol = ast.parse(texto)
    quitar: set[int] = set()
    nombres: list[str] = []
    for i, nodo in enumerate(arbol.body):
        rango = range(nodo.lineno, (nodo.end_lineno or nodo.lineno) + 1)
        if i == 0 and isinstance(nodo, ast.Expr) and isinstance(getattr(nodo, "value", None), ast.Constant) \
                and isinstance(nodo.value.value, str):
            quitar.update(rango)
        elif isinstance(nodo, (ast.Import, ast.ImportFrom)):
            quitar.update(rango)
            if _es_interno(nodo):
                continue
            fuente = "\n".join(lineas[nodo.lineno - 1:nodo.end_lineno])
            (terceros if _raiz(nodo) in TERCEROS else hoisted).append(fuente)
        elif isinstance(nodo, ast.If) and "__name__" in ast.unparse(nodo.test):
            quitar.update(rango)
        elif isinstance(nodo, (ast.FunctionDef, ast.ClassDef)):
            nombres.append(nodo.name)
        elif isinstance(nodo, ast.Assign):
            nombres += [t.id for t in nodo.targets if isinstance(t, ast.Name)]
    resto = [l for n, l in enumerate(lineas, start=1) if n not in quitar]
    while resto and not resto[0].strip():
        resto.pop(0)
    return "\n".join(resto).rstrip() + "\n", nombres


def generar_py() -> str:
    base = RAIZ / "PERA_Python"
    hoisted: list[str] = []
    cuerpos: list[str] = []
    nombres_por_modulo: dict[str, list[str]] = {}
    for nombre, rel in MODULOS_PY:
        terceros: list[str] = []
        codigo, nombres = procesar_py(base / rel, hoisted, terceros)
        nombres_por_modulo[nombre] = nombres
        if nombre == "mapa":  # folium es opcional: la consola funciona sin él
            codigo = ("try:\n    import folium\nexcept ImportError:  # sin folium solo falta el mapa del dashboard\n"
                      "    folium = None\n\n\n") + codigo
        cuerpos.append(f"# {'=' * 70}\n# Módulo: {nombre}\n# {'=' * 70}\n{codigo}")

    # Dashboard: app.py dentro de una función, con sus imports externos al inicio.
    terceros_app: list[str] = []
    codigo_app, _ = procesar_py(base / "app.py", hoisted, terceros_app)
    cuerpo_app = "\n".join(("    " + l) if l.strip() else l for l in codigo_app.splitlines())
    imports_app = "\n".join("    " + l for f in terceros_app for l in f.splitlines())
    dashboard = (f"# {'=' * 70}\n# Dashboard web (se abre con: streamlit run {NOMBRE}.py)\n# {'=' * 70}\n"
                 f"def dashboard() -> None:\n{imports_app}\n\n{cuerpo_app}\n")

    prefijos = "\n".join(
        f"{m} = types.SimpleNamespace(" + ", ".join(f"{n}={n}" for n in nombres_por_modulo[m] if not n.startswith('__')) + ")"
        for m in CON_PREFIJO)
    final = f'''# {'=' * 70}
# Módulos con prefijo (por ejemplo seguimiento.posicion) y punto de entrada
# {'=' * 70}
{prefijos}


def _en_streamlit() -> bool:
    try:
        from streamlit.runtime.scriptrunner import get_script_run_ctx
        return get_script_run_ctx() is not None
    except Exception:
        return False


if __name__ == "__main__":
    if _en_streamlit():
        dashboard()
    else:
        sys.exit(main(sys.argv[1:]))
'''
    imports = sorted(set(hoisted) | {"import types"}, key=lambda s: (not s.startswith("import "), s))
    cabecera = f'''"""PERA - Programa Estadístico de Rutas de Automóviles.
Universidad Popular del Cesar - Estructura de datos - Parcial 3
Autores: {AUTORES}

Programa en Python con dos formas de uso:
  python {NOMBRE}.py              menú de consola (pregunta si cargar los datos reales o iniciar vacío)
  streamlit run {NOMBRE}.py       dashboard web con estadísticas, histogramas, barras y mapa de Colombia (Folium)
El dashboard necesita:  pip install -r requirements.txt   (streamlit, plotly, folium, pandas)
Los datos se leen y se guardan en la carpeta data/ (archivos CSV), junto a este archivo.
Este archivo reúne los módulos del proyecto en uno solo; se genera con tools/generar_entrega.py.
"""
from __future__ import annotations

'''
    return cabecera + "\n".join(imports) + "\n\n\n" + "\n\n".join(cuerpos) + "\n\n" + dashboard + "\n\n" + final


CARPETA_CPP = REPO / "CPP"
CARPETA_PY = REPO / "Python"


def main() -> None:
    """Cada lenguaje queda en su propia carpeta, con su programa y su carpeta data/, para probarlos por separado."""
    for carpeta in (CARPETA_CPP, CARPETA_PY):
        if carpeta.exists():
            shutil.rmtree(carpeta)
        carpeta.mkdir(parents=True)
        shutil.copytree(RAIZ / "PERA_CPP" / "data", carpeta / "data",
                        ignore=shutil.ignore_patterns("favorita.txt", "identificacion_estudiantes.txt"))
    (CARPETA_CPP / f"{NOMBRE}.cpp").write_text(generar_cpp(), encoding="utf-8", newline="\n")
    (CARPETA_PY / f"{NOMBRE}.py").write_text(generar_py(), encoding="utf-8", newline="\n")
    (CARPETA_PY / "requirements.txt").write_text("streamlit>=1.67\nplotly\nfolium\npandas\n", encoding="utf-8", newline="\n")
    print(f"Generado en {REPO}")
    for f in (CARPETA_CPP / f"{NOMBRE}.cpp", CARPETA_PY / f"{NOMBRE}.py"):
        print(f"  {f.relative_to(REPO)}: {len(f.read_text(encoding='utf-8').splitlines())} líneas")


if __name__ == "__main__":
    sys.exit(main())
