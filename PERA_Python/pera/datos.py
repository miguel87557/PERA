"""Carga de datos desde CSV (opción A) o inicio vacío (opción B)."""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Callable

from .modelos import (Categoria, Ciudad, Conductor, Datos, Gasolinera, Ruta,
                      Vehiculo)


def datos_vacios() -> Datos:
    return Datos()


def _leer(ruta: Path) -> list[list[str]]:
    """Ignora líneas vacías y las que empiezan con '#'; descarta el encabezado."""
    if not ruta.is_file():
        raise FileNotFoundError(f"No se pudo abrir {ruta}")
    with ruta.open(encoding="utf-8-sig", newline="") as f:
        lineas = [l for l in f if l.strip() and not l.lstrip().startswith("#")]
    filas = list(csv.reader(lineas))
    return [[c.strip() for c in fila] for fila in filas[1:]]


def _cargar(carpeta: Path, archivo: str, columnas: int, avisos: list[str],
            convertir: Callable[[list[str]], object]) -> list:
    resultado = []
    for n, fila in enumerate(_leer(carpeta / archivo), start=1):
        if len(fila) < columnas:
            avisos.append(f"{archivo} fila {n}: faltan columnas")
            continue
        try:
            resultado.append(convertir(fila))
        except ValueError as e:
            avisos.append(f"{archivo} fila {n}: {e}")
    return resultado


def _ruta(f: list[str]) -> Ruta:
    r = Ruta(f[0], f[1], float(f[2]), int(f[3]), int(f[4]), int(f[5]), f[6] == "1")
    if r.km <= 0 or r.minutos <= 0 or r.peajes < 0 or r.costo_peajes < 0:
        raise ValueError(f"valores fuera de rango en {r.origen}-{r.destino}")
    return r


def cargar_datos(carpeta: str | Path, avisos: list[str]) -> Datos:
    """Lee los CSV de `carpeta`. Las filas con error se omiten y quedan en `avisos`.
    Lanza FileNotFoundError si falta algún archivo."""
    c = Path(carpeta)
    d = Datos()
    d.ciudades = _cargar(c, "ciudades.csv", 6, avisos, lambda f: Ciudad(
        f[0], f[1], f[2], float(f[3]), float(f[4]), f[5] == "1"))
    d.rutas = _cargar(c, "rutas.csv", 7, avisos, _ruta)
    d.gasolineras = _cargar(c, "gasolineras.csv", 5, avisos, lambda f: Gasolinera(
        f[0], int(f[1]), int(f[2]), int(f[3]), f[4] == "1"))
    d.categorias = _cargar(c, "categorias.csv", 5, avisos, lambda f: Categoria(
        f[0], f[1], f[2], float(f[3]), f[4] == "1"))
    d.vehiculos = _cargar(c, "vehiculos.csv", 8, avisos, lambda f: Vehiculo(
        f[0], f[1], f[2], int(f[3]), f[4], float(f[5]), f[6], f[7] == "1"))
    d.conductores = _cargar(c, "conductores.csv", 11, avisos, lambda f: Conductor(
        f[0], f[1], f[2], f[3], f[4], f[5], f[6], f[7], float(f[8]), f[9], f[10] == "1"))
    validar_referencias(d, avisos)
    return d


def validar_referencias(d: Datos, avisos: list[str]) -> None:
    ciudades = {x.id for x in d.ciudades}
    categorias = {x.nombre for x in d.categorias}
    placas = {x.placa for x in d.vehiculos}
    for r in d.rutas:
        if r.origen not in ciudades:
            avisos.append(f"rutas: ciudad origen desconocida '{r.origen}'")
        if r.destino not in ciudades:
            avisos.append(f"rutas: ciudad destino desconocida '{r.destino}'")
    for v in d.vehiculos:
        if v.categoria not in categorias:
            avisos.append(f"vehiculos: categoría desconocida '{v.categoria}' en {v.placa}")
    for x in d.conductores:
        if x.placa not in placas:
            avisos.append(f"conductores: placa desconocida '{x.placa}' en {x.id}")
        if x.ciudad_actual and x.ciudad_actual not in ciudades:
            avisos.append(f"conductores: ciudad desconocida '{x.ciudad_actual}' en {x.id}")
