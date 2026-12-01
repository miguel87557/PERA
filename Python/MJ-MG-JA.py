"""PERA - Programa Estadístico de Rutas de Automóviles.
Universidad Popular del Cesar - Estructura de datos - Parcial 3
Autores: MJ, MG, JA

Programa en Python. Al ejecutarlo se abre una ventana propia con el mapa de Folium integrado:
  python MJ-MG-JA.py                   ventana: pregunta si cargar los datos reales o iniciar vacío
  python MJ-MG-JA.py A                 ventana con los datos reales (B = sistema vacío)
  python MJ-MG-JA.py --clasica         interfaz anterior (Tkinter, sin instalar nada)
  python MJ-MG-JA.py --consola         menú de consola, sin ventana
  streamlit run MJ-MG-JA.py            dashboard web opcional
La ventana necesita:  pip install -r requirements.txt   (folium y pywebview). Sin pywebview se abre en el navegador.
Los datos se leen y se guardan en la carpeta data/ (archivos CSV), junto a este archivo.
Este archivo reúne los módulos del proyecto en uno solo; se genera con tools/generar_entrega.py.
"""
from __future__ import annotations

import csv
import functools
import dataclasses
import urllib.parse
import json
import itertools
import heapq
import http.server
import math
import os
import re
import shutil
import socketserver
import sys
import tempfile
import threading
import time
import types
import webbrowser
from collections import Counter
from dataclasses import asdict
from dataclasses import dataclass, field
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, TypeVar


# ======================================================================
# Módulo: modelos
# ======================================================================
@dataclass
class Ciudad:
    id: str
    nombre: str
    departamento: str
    lat: float
    lon: float
    activo: bool = True


@dataclass
class Ruta:
    """Un tramo vale en ambos sentidos. costo_peajes es COP para categoría I."""
    origen: str
    destino: str
    km: float
    minutos: int
    peajes: int
    costo_peajes: int
    activo: bool = True


@dataclass
class Gasolinera:
    marca: str
    corriente: int  # COP por galón
    extra: int
    acpm: int
    activo: bool = True


@dataclass
class Categoria:
    nombre: str
    descripcion: str
    categoria_peaje: str
    factor_peaje: float
    activo: bool = True


@dataclass
class Vehiculo:
    placa: str
    marca: str
    modelo: str
    anio: int
    categoria: str
    km_por_galon: float
    combustible: str  # corriente | extra | acpm
    activo: bool = True


@dataclass
class Conductor:
    id: str
    nombre: str
    documento: str
    telefono: str
    placa: str
    ciudad_actual: str  # vacío si va en un tramo
    tramo_origen: str
    tramo_destino: str
    avance_pct: float
    estado: str  # disponible | en_ruta | descanso
    activo: bool = True


@dataclass
class Grupo:
    id: str
    nombre: str
    curso: str
    activo: bool = True


@dataclass
class Investigador:
    id: str
    nombre: str
    iniciales: str
    grupo: str  # id del grupo al que pertenece
    activo: bool = True


@dataclass
class Datos:
    ciudades: list[Ciudad] = field(default_factory=list)
    rutas: list[Ruta] = field(default_factory=list)
    gasolineras: list[Gasolinera] = field(default_factory=list)
    categorias: list[Categoria] = field(default_factory=list)
    vehiculos: list[Vehiculo] = field(default_factory=list)
    conductores: list[Conductor] = field(default_factory=list)
    grupos: list[Grupo] = field(default_factory=list)
    investigadores: list[Investigador] = field(default_factory=list)

    def vacio(self) -> bool:
        return not any((self.ciudades, self.rutas, self.gasolineras, self.categorias, self.vehiculos,
                        self.conductores, self.grupos, self.investigadores))


# ======================================================================
# Módulo: tabla
# ======================================================================
def imprimir(titulo: str, cabecera: list[str], filas: list[list[str]]) -> None:
    anchos = [len(c) for c in cabecera]
    for f in filas:
        for i, celda in enumerate(f):
            anchos[i] = max(anchos[i], len(celda))
    linea = "+" + "+".join("-" * (w + 2) for w in anchos) + "+"

    def fila(celdas: list[str]) -> str:
        return "|" + "|".join(f" {c.ljust(w)} " for c, w in zip(celdas, anchos)) + "|"

    print(f"\n{titulo}")
    print(linea)
    print(fila(cabecera))
    print(linea)
    for f in filas:
        print(fila(f))
    print(linea)


# ======================================================================
# Módulo: listados
# ======================================================================
def pesos(v: int) -> str:
    """Miles con punto, estilo colombiano: 1234567 -> $1.234.567"""
    return "$" + f"{v:,}".replace(",", ".")


def horas(minutos: int) -> str:
    return f"{minutos // 60} h {minutos % 60} min"


def estado(activo: bool) -> str:
    return "activo" if activo else "inactivo"


def listar_resumen(d: Datos) -> None:
    def fila(nombre: str, lista: list) -> list[str]:
        return [nombre, str(len(lista)), str(sum(1 for x in lista if x.activo))]

    tabla.imprimir("Resumen de datos", ["Entidad", "Registros", "Activos"], [
        fila("Ciudades", d.ciudades), fila("Rutas", d.rutas), fila("Gasolineras", d.gasolineras),
        fila("Categorías", d.categorias), fila("Vehículos", d.vehiculos), fila("Conductores", d.conductores),
        fila("Grupos", d.grupos), fila("Investigadores", d.investigadores)])


def listar_ciudades(d: Datos) -> None:
    tabla.imprimir("Ciudades", ["Id", "Ciudad", "Departamento", "Lat", "Lon", "Estado"],
                   [[c.id, c.nombre, c.departamento, f"{c.lat:.4f}", f"{c.lon:.4f}", estado(c.activo)]
                    for c in d.ciudades])


def listar_rutas(d: Datos) -> None:
    tabla.imprimir("Rutas (peajes cat. I)", ["Tramo", "Km", "Tiempo", "Peajes", "Costo peajes", "Estado"],
                   [[f"{r.origen} <-> {r.destino}", f"{r.km:.0f}", horas(r.minutos), str(r.peajes),
                     pesos(r.costo_peajes), estado(r.activo)] for r in d.rutas])


def listar_peajes(d: Datos) -> None:
    tabla.imprimir("Peajes por tramo (cat. I)", ["Tramo", "Peajes", "Costo total", "Estado"],
                   [[f"{r.origen} <-> {r.destino}", str(r.peajes), pesos(r.costo_peajes), estado(r.activo)]
                    for r in d.rutas])


def listar_gasolineras(d: Datos) -> None:
    tabla.imprimir("Gasolineras (COP por galón)", ["Marca", "Corriente", "Extra", "ACPM", "Estado"],
                   [[g.marca, pesos(g.corriente), pesos(g.extra), pesos(g.acpm), estado(g.activo)]
                    for g in d.gasolineras])


def listar_categorias(d: Datos) -> None:
    tabla.imprimir("Categorías de vehículo", ["Categoría", "Descripción", "Peaje", "Factor", "Estado"],
                   [[c.nombre, c.descripcion, c.categoria_peaje, f"{c.factor_peaje:.2f}", estado(c.activo)]
                    for c in d.categorias])


def listar_vehiculos(d: Datos) -> None:
    tabla.imprimir("Vehículos", ["Placa", "Vehículo", "Año", "Categoría", "Km/gal", "Combustible", "Estado"],
                   [[v.placa, f"{v.marca} {v.modelo}", str(v.anio), v.categoria, f"{v.km_por_galon:.1f}",
                     v.combustible, estado(v.activo)] for v in d.vehiculos])


def listar_conductores(d: Datos) -> None:
    filas = []
    for c in d.conductores:
        ubic = (f"en {c.ciudad_actual}" if c.ciudad_actual
                else f"{c.tramo_origen}->{c.tramo_destino} ({c.avance_pct:.0f}%)")
        filas.append([c.id, c.nombre, c.documento, c.telefono, c.placa, ubic, c.estado, estado(c.activo)])
    tabla.imprimir("Conductores",
                   ["Id", "Nombre", "Documento", "Teléfono", "Placa", "Ubicación", "Estado", "Registro"], filas)


def listar_grupos(d: Datos) -> None:
    tabla.imprimir("Grupos", ["Id", "Nombre", "Curso", "Estado"],
                   [[g.id, g.nombre, g.curso, estado(g.activo)] for g in d.grupos])


def listar_investigadores(d: Datos) -> None:
    tabla.imprimir("Investigadores", ["Id", "Nombre", "Iniciales", "Grupo", "Estado"],
                   [[i.id, i.nombre, i.iniciales, i.grupo, estado(i.activo)] for i in d.investigadores])


def listar_todo(d: Datos) -> None:
    listar_resumen(d)
    listar_ciudades(d)
    listar_rutas(d)
    listar_gasolineras(d)
    listar_categorias(d)
    listar_vehiculos(d)
    listar_conductores(d)
    listar_grupos(d)
    listar_investigadores(d)


# ======================================================================
# Módulo: grafo
# ======================================================================
class Grafo:
    def __init__(self, nombre: str = "") -> None:
        self.nombre = nombre
        self.ady: dict[str, list[tuple[str, float]]] = {}

    def agregar_nodo(self, id_: str) -> None:
        self.ady.setdefault(id_, [])

    def agregar_arista(self, a: str, b: str, peso: float, bidireccional: bool = True) -> None:
        self.agregar_nodo(a)
        self.agregar_nodo(b)
        self.ady[a].append((b, peso))
        if bidireccional:
            self.ady[b].append((a, peso))

    @property
    def nodos(self) -> int:
        return len(self.ady)

    @property
    def aristas(self) -> int:
        """Aristas dirigidas."""
        return sum(len(v) for v in self.ady.values())


@dataclass
class Camino:
    existe: bool = False
    nodos: list[str] = field(default_factory=list)  # ids de ciudades, de origen a destino
    total: float = 0.0


def dijkstra(g: Grafo, origen: str, destino: str) -> Camino:
    """Ruta de menor peso. Si origen o destino no existen, `existe` queda en False."""
    if origen not in g.ady or destino not in g.ady:
        return Camino()
    dist = {origen: 0.0}
    previo: dict[str, str] = {}
    cola = [(0.0, origen)]
    while cola:
        d, u = heapq.heappop(cola)
        if d > dist.get(u, float("inf")):
            continue
        if u == destino:
            break
        for v, peso in g.ady[u]:
            nd = d + peso
            if nd < dist.get(v, float("inf")):
                dist[v] = nd
                previo[v] = u
                heapq.heappush(cola, (nd, v))
    if destino not in dist:
        return Camino()
    nodos = [destino]
    while nodos[-1] != origen:
        nodos.append(previo[nodos[-1]])
    nodos.reverse()
    return Camino(True, nodos, dist[destino])


def construir_grafo(d: Datos, nombre: str, peso: Callable[[Ruta], float]) -> Grafo:
    """Grafo con las ciudades y rutas activas. `peso` decide qué mide cada tramo."""
    g = Grafo(nombre)
    activas = {c.id for c in d.ciudades if c.activo}
    for c in d.ciudades:
        if c.activo:
            g.agregar_nodo(c.id)
    for r in d.rutas:
        if r.activo and r.origen in activas and r.destino in activas:
            g.agregar_arista(r.origen, r.destino, peso(r))
    return g


def grafo_distancia(d: Datos) -> Grafo:
    return construir_grafo(d, "Distancia (km)", lambda r: r.km)


def grafo_tiempo(d: Datos) -> Grafo:
    return construir_grafo(d, "Tiempo (min)", lambda r: float(r.minutos))


def grafo_peajes(d: Datos, factor_peaje: float = 1.0) -> Grafo:
    return construir_grafo(d, "Peajes (COP)", lambda r: r.costo_peajes * factor_peaje)


# ======================================================================
# Módulo: estadistica
# ======================================================================
@dataclass
class Descriptivas:
    n: int = 0
    suma: float = 0.0
    min: float = 0.0
    max: float = 0.0
    rango: float = 0.0
    media: float = 0.0
    mediana: float = 0.0
    q1: float = 0.0
    q3: float = 0.0
    varianza: float = 0.0
    desviacion: float = 0.0
    cv: float = 0.0            # coeficiente de variación, en %
    hay_moda: bool = False     # False si ningún valor se repite
    moda: float = 0.0          # si hay empate, el menor


@dataclass
class Intervalo:
    desde: float
    hasta: float               # [desde, hasta); el último intervalo incluye el máximo
    cuenta: int


@dataclass
class Frecuencia:
    valor: str
    cuenta: int
    porcentaje: float


def _percentil(v: list[float], p: float) -> float:
    pos = (len(v) - 1) * p
    i = math.floor(pos)
    f = pos - i
    return v[i] + f * (v[i + 1] - v[i]) if i + 1 < len(v) else v[i]


def describir(valores: list[float]) -> Descriptivas:
    v = sorted(valores)
    d = Descriptivas(n=len(v))
    if not v:
        return d
    d.suma = float(sum(v))
    d.min, d.max = v[0], v[-1]
    d.rango = d.max - d.min
    d.media = d.suma / d.n
    d.mediana, d.q1, d.q3 = _percentil(v, 0.5), _percentil(v, 0.25), _percentil(v, 0.75)
    if d.n > 1:
        d.varianza = sum((x - d.media) ** 2 for x in v) / (d.n - 1)
        d.desviacion = math.sqrt(d.varianza)
    d.cv = d.desviacion / abs(d.media) * 100.0 if d.media != 0 else 0.0
    cuentas = Counter(v)
    mejor = max(cuentas.values())
    if mejor > 1:
        d.hay_moda = True
        d.moda = min(x for x, c in cuentas.items() if c == mejor)
    return d


def histograma(valores: list[float], intervalos: int) -> list[Intervalo]:
    """Intervalos de igual ancho entre el mínimo y el máximo. Si todos son iguales: uno solo."""
    if not valores or intervalos < 1:
        return []
    mn, mx = min(valores), max(valores)
    if mn == mx:
        return [Intervalo(mn, mx, len(valores))]
    ancho = (mx - mn) / intervalos
    res = [Intervalo(mn + i * ancho, mn + (i + 1) * ancho, 0) for i in range(intervalos)]
    for x in valores:
        res[min(int((x - mn) / ancho), intervalos - 1)].cuenta += 1
    return res


def frecuencias(valores: list[str]) -> list[Frecuencia]:
    """Ordenada por mayor cuenta y, en empate, alfabéticamente."""
    cuentas = Counter(valores)
    res = [Frecuencia(v, c, 100.0 * c / len(valores)) for v, c in sorted(cuentas.items())]
    res.sort(key=lambda f: -f.cuenta)  # estable: conserva el orden alfabético en empates
    return res


# ======================================================================
# Módulo: viaje
# ======================================================================
class GasolineraFavorita:
    def __init__(self) -> None:
        self.marca: str | None = None

    def elegir(self, d: Datos, marca: str) -> bool:
        """False si la marca no existe o está desactivada."""
        for g in d.gasolineras:
            if g.activo and g.marca.lower() == marca.strip().lower():
                self.marca = g.marca
                return True
        return False

    def hay(self) -> bool:
        return self.marca is not None

    def precio_galon(self, d: Datos, v: Vehiculo) -> int:
        """COP por galón del combustible del vehículo en la estación favorita."""
        if self.marca is None:
            raise ValueError("Elige tu gasolinera favorita antes de calcular combustible")
        for g in d.gasolineras:
            if g.marca == self.marca and g.activo:
                p = {"extra": g.extra, "acpm": g.acpm}.get(v.combustible, g.corriente)
                if p <= 0:
                    raise ValueError(f"{g.marca} no tiene precio de {v.combustible}")
                return p
        raise ValueError(f"La gasolinera favorita '{self.marca}' ya no está activa")


def guardar_favorita(fav: GasolineraFavorita, carpeta: str | Path) -> None:
    """La favorita se guarda en `carpeta`/favorita.txt (el mismo archivo que usa PERA_CPP)."""
    if fav.marca is None:
        return
    c = Path(carpeta)
    c.mkdir(parents=True, exist_ok=True)
    (c / "favorita.txt").write_text(fav.marca + "\n", encoding="utf-8")


def cargar_favorita(d: Datos, fav: GasolineraFavorita, carpeta: str | Path) -> None:
    """Sin archivo no hace nada; si la marca ya no existe, queda sin elegir."""
    f = Path(carpeta) / "favorita.txt"
    if f.is_file():
        fav.elegir(d, f.read_text(encoding="utf-8").strip())


def buscar_vehiculo(d: Datos, placa: str) -> Vehiculo | None:
    return next((v for v in d.vehiculos if v.activo and v.placa == placa), None)


def buscar_ruta(d: Datos, a: str, b: str) -> Ruta | None:
    return next((r for r in d.rutas if r.activo and {r.origen, r.destino} == {a, b}), None)


def factor_peaje(d: Datos, v: Vehiculo) -> float:
    return next((c.factor_peaje for c in d.categorias if c.nombre == v.categoria), 1.0)


def grafo_economico(d: Datos, v: Vehiculo, fav: GasolineraFavorita) -> Grafo:
    """Peajes (con factor de categoría) + combustible a precio de la favorita, en COP."""
    if v.km_por_galon <= 0:
        raise ValueError(f"El vehículo {v.placa} no tiene rendimiento km/galón")
    precio = fav.precio_galon(d, v)
    factor = factor_peaje(d, v)
    return construir_grafo(d, "Económico (COP)",
                           lambda r: r.costo_peajes * factor + r.km / v.km_por_galon * precio)


@dataclass
class Resumen:
    km: float = 0.0
    minutos: int = 0
    peajes: int = 0
    costo_peajes: int = 0
    galones: float = 0.0
    costo_combustible: int = 0

    @property
    def total(self) -> int:
        return self.costo_peajes + self.costo_combustible


def evaluar(d: Datos, camino: Camino, v: Vehiculo, fav: GasolineraFavorita) -> Resumen:
    """Suma los tramos de `camino` (lista de ids de ciudades)."""
    if v.km_por_galon <= 0:
        raise ValueError(f"El vehículo {v.placa} no tiene rendimiento km/galón")
    res = Resumen()
    factor = factor_peaje(d, v)
    peajes = 0.0
    for a, b in zip(camino.nodos, camino.nodos[1:]):
        r = buscar_ruta(d, a, b)
        if r is None:
            raise ValueError(f"Tramo inexistente {a}-{b}")
        res.km += r.km
        res.minutos += r.minutos
        res.peajes += r.peajes
        peajes += r.costo_peajes * factor
    res.costo_peajes = int(peajes + 0.5)  # mitad hacia arriba, igual que en C++
    res.galones = res.km / v.km_por_galon
    res.costo_combustible = int(res.galones * fav.precio_galon(d, v) + 0.5)
    return res


# ======================================================================
# Módulo: datos
# ======================================================================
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
    d.grupos = _cargar(c, "grupos.csv", 4, avisos, lambda f: Grupo(f[0], f[1], f[2], f[3] == "1"))
    d.investigadores = _cargar(c, "investigadores.csv", 5, avisos, lambda f: Investigador(
        f[0], f[1], f[2], f[3], f[4] == "1"))
    validar_referencias(d, avisos)
    return d


def guardar_datos(d: Datos, carpeta: str | Path) -> None:
    """Escribe los 8 CSV en `carpeta` (la crea si no existe). Lanza OSError si no puede escribir."""
    c = Path(carpeta)
    c.mkdir(parents=True, exist_ok=True)

    def b(v: bool) -> str:
        return "1" if v else "0"

    def n(v: float) -> str:
        return f"{v:.10g}"

    def escribir(archivo: str, cabecera: str, filas: list[list[str]]) -> None:
        with (c / archivo).open("w", encoding="utf-8", newline="\n") as f:
            f.write("# Archivo generado por PERA\n" + cabecera + "\n")
            for fila in filas:
                f.write(",".join(fila) + "\n")

    escribir("ciudades.csv", "id,nombre,departamento,lat,lon,activo",
             [[x.id, x.nombre, x.departamento, n(x.lat), n(x.lon), b(x.activo)] for x in d.ciudades])
    escribir("rutas.csv", "origen,destino,km,minutos,peajes,costo_peajes_cop,activo",
             [[x.origen, x.destino, n(x.km), str(x.minutos), str(x.peajes), str(x.costo_peajes), b(x.activo)]
              for x in d.rutas])
    escribir("gasolineras.csv", "marca,corriente_cop_gal,extra_cop_gal,acpm_cop_gal,activo",
             [[x.marca, str(x.corriente), str(x.extra), str(x.acpm), b(x.activo)] for x in d.gasolineras])
    escribir("categorias.csv", "categoria,descripcion,categoria_peaje,factor_peaje,activo",
             [[x.nombre, x.descripcion, x.categoria_peaje, n(x.factor_peaje), b(x.activo)] for x in d.categorias])
    escribir("vehiculos.csv", "placa,marca,modelo,anio,categoria,km_por_galon,combustible,activo",
             [[x.placa, x.marca, x.modelo, str(x.anio), x.categoria, n(x.km_por_galon), x.combustible, b(x.activo)]
              for x in d.vehiculos])
    escribir("conductores.csv",
             "id,nombre,documento,telefono,placa,ciudad_actual,tramo_origen,tramo_destino,avance_pct,estado,activo",
             [[x.id, x.nombre, x.documento, x.telefono, x.placa, x.ciudad_actual, x.tramo_origen,
               x.tramo_destino, n(x.avance_pct), x.estado, b(x.activo)] for x in d.conductores])
    escribir("grupos.csv", "id,nombre,curso,activo", [[x.id, x.nombre, x.curso, b(x.activo)] for x in d.grupos])
    escribir("investigadores.csv", "id,nombre,iniciales,grupo,activo",
             [[x.id, x.nombre, x.iniciales, x.grupo, b(x.activo)] for x in d.investigadores])


def texto_identificacion(d: Datos) -> str:
    """Texto con la identificación de los estudiantes (grupos e investigadores activos)."""
    lineas = ["PERA - Programa Estadístico de Rutas de Automóviles",
              "Universidad Popular del Cesar - Estructura de datos - Parcial 3", ""]
    for g in d.grupos:
        if not g.activo:
            continue
        lineas.append(f"{g.nombre} ({g.id}) - {g.curso}")
        lineas += [f"  {i.iniciales} - {i.nombre} ({i.id})" for i in d.investigadores if i.activo and i.grupo == g.id]
        lineas.append("")
    return "\n".join(lineas) + "\n"


def exportar_identificacion(d: Datos, ruta: str | Path) -> None:
    """Escribe el texto de identificación en `ruta`. Lanza OSError si no puede escribir."""
    Path(ruta).write_text(texto_identificacion(d), encoding="utf-8", newline="\n")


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
    grupos = {g.id for g in d.grupos}
    for i in d.investigadores:
        if i.grupo not in grupos:
            avisos.append(f"investigadores: grupo desconocido '{i.grupo}' en {i.id}")
    for x in d.conductores:
        if x.placa not in placas:
            avisos.append(f"conductores: placa desconocida '{x.placa}' en {x.id}")
        if x.ciudad_actual and x.ciudad_actual not in ciudades:
            avisos.append(f"conductores: ciudad desconocida '{x.ciudad_actual}' en {x.id}")


# ======================================================================
# Módulo: crud
# ======================================================================
E = TypeVar("E")
Error = str


def _mismo_tramo(r: Ruta, a: str, b: str) -> bool:
    return {r.origen, r.destino} == {a, b}


def _en_tramo(c: Conductor, a: str, b: str) -> bool:
    return not c.ciudad_actual and {c.tramo_origen, c.tramo_destino} == {a, b}


def _ciudad_activa(d: Datos, id_: str) -> bool:
    return any(c.id == id_ and c.activo for c in d.ciudades)


def _tramo_activo(d: Datos, a: str, b: str) -> bool:
    return any(r.activo and _mismo_tramo(r, a, b) for r in d.rutas)


# ---------- Validadores: `nuevo` = True al agregar (revisa que la clave no exista) ----------

def _val_ciudad(d: Datos, c: Ciudad, nuevo: bool) -> Error:
    if not re.fullmatch(r"[A-Z]{2,4}", c.id):
        return "El id de la ciudad son de 2 a 4 letras mayúsculas (ejemplo: BOG)"
    if not c.nombre:
        return "Escribe el nombre de la ciudad"
    if not c.departamento:
        return "Escribe el departamento"
    if not -4.3 <= c.lat <= 13.5:
        return "La latitud debe estar entre -4.3 y 13.5 (Colombia)"
    if not -79.1 <= c.lon <= -66.8:
        return "La longitud debe estar entre -79.1 y -66.8 (Colombia)"
    if nuevo and any(x.id == c.id for x in d.ciudades):
        return f"Ya existe una ciudad con id {c.id}"
    if any(x.id != c.id and x.nombre == c.nombre for x in d.ciudades):
        return f"Ya existe una ciudad llamada {c.nombre}"
    return ""


def _val_ruta(d: Datos, r: Ruta, nuevo: bool) -> Error:
    if r.origen == r.destino:
        return "El origen y el destino deben ser distintos"
    if not _ciudad_activa(d, r.origen):
        return f"La ciudad origen no existe o está desactivada: {r.origen}"
    if not _ciudad_activa(d, r.destino):
        return f"La ciudad destino no existe o está desactivada: {r.destino}"
    if not 0 < r.km <= 3000:
        return "Los km deben ser mayores que 0 y no pasar de 3000"
    if not 0 < r.minutos <= 7200:
        return "El tiempo debe ser de 1 a 7200 minutos"
    if not 0 <= r.peajes <= 50:
        return "Los peajes deben ser de 0 a 50"
    if r.costo_peajes < 0:
        return "El costo de peajes no puede ser negativo"
    if (r.peajes == 0) != (r.costo_peajes == 0):
        return "Si hay peajes el costo debe ser mayor que 0, y si no hay peajes el costo debe ser 0"
    if nuevo and any(_mismo_tramo(x, r.origen, r.destino) for x in d.rutas):
        return f"Ya existe una ruta entre {r.origen} y {r.destino}"
    return ""


def _val_categoria(d: Datos, c: Categoria, nuevo: bool) -> Error:
    if not re.fullmatch(r"[A-Z0-9_]{3,20}", c.nombre):
        return "El nombre de la categoría son de 3 a 20 letras mayúsculas, números o _ (ejemplo: CAMION_2E)"
    if not c.descripcion:
        return "Escribe la descripción de la categoría"
    if c.categoria_peaje not in ("I", "II", "III", "IV", "V", "VI", "VII"):
        return "La categoría de peaje debe ser I, II, III, IV, V, VI o VII"
    if not 0 < c.factor_peaje <= 10:
        return "El factor de peaje debe ser mayor que 0 y no pasar de 10"
    if nuevo and any(x.nombre == c.nombre for x in d.categorias):
        return f"Ya existe la categoría {c.nombre}"
    return ""


def _val_vehiculo(d: Datos, v: Vehiculo, nuevo: bool) -> Error:
    if not re.fullmatch(r"[A-Z]{3}[0-9]{2}[A-Z0-9]", v.placa):
        return "La placa son 3 letras mayúsculas y 3 números (ejemplo: ABC123)"
    if not v.marca or not v.modelo:
        return "Escribe la marca y el modelo"
    if not 1980 <= v.anio <= 2027:
        return "El año debe estar entre 1980 y 2027"
    if not 1 <= v.km_por_galon <= 100:
        return "El rendimiento debe estar entre 1 y 100 km por galón"
    if v.combustible not in ("corriente", "extra", "acpm"):
        return "El combustible debe ser corriente, extra o acpm"
    if not any(c.nombre == v.categoria and (c.activo or not v.activo) for c in d.categorias):
        return f"La categoría no existe o está desactivada: {v.categoria}"
    if nuevo and any(x.placa == v.placa for x in d.vehiculos):
        return f"Ya existe un vehículo con placa {v.placa}"
    return ""


def _val_conductor(d: Datos, c: Conductor, nuevo: bool) -> Error:
    if not re.fullmatch(r"[A-Z][0-9]{3}", c.id):
        return "El id del conductor es una letra y 3 números (ejemplo: D009)"
    if not c.nombre:
        return "Escribe el nombre del conductor"
    if not re.fullmatch(r"[0-9]{6,10}", c.documento):
        return "El documento son de 6 a 10 números"
    if not re.fullmatch(r"3[0-9]{9}", c.telefono):
        return "El teléfono son 10 números y empieza por 3"
    if c.estado not in ("disponible", "en_ruta", "descanso"):
        return "El estado debe ser disponible, en_ruta o descanso"
    if nuevo and any(x.id == c.id for x in d.conductores):
        return f"Ya existe un conductor con id {c.id}"
    if any(x.id != c.id and x.documento == c.documento for x in d.conductores):
        return f"Ya hay un conductor con el documento {c.documento}"
    if not any(v.placa == c.placa and (v.activo or not c.activo) for v in d.vehiculos):
        return f"El vehículo no existe o está desactivado: {c.placa}"
    if c.activo and any(x.id != c.id and x.activo and x.placa == c.placa for x in d.conductores):
        return f"El vehículo {c.placa} ya lo tiene otro conductor activo"
    if c.ciudad_actual:
        if c.tramo_origen or c.tramo_destino:
            return "Elige una ciudad o un tramo, no los dos"
        if not _ciudad_activa(d, c.ciudad_actual):
            return f"La ciudad actual no existe o está desactivada: {c.ciudad_actual}"
        if c.avance_pct != 0:
            return "Un conductor detenido en una ciudad tiene avance 0"
        if c.estado == "en_ruta":
            return "Un conductor en ciudad no puede estar en_ruta"
    else:
        if not _tramo_activo(d, c.tramo_origen, c.tramo_destino):
            return f"No hay una ruta activa entre {c.tramo_origen} y {c.tramo_destino}"
        if not 0 <= c.avance_pct <= 100:
            return "El avance debe estar entre 0 y 100"
        if c.estado != "en_ruta":
            return "Un conductor en un tramo debe estar en_ruta"
    return ""


def _val_grupo(d: Datos, g: Grupo, nuevo: bool) -> Error:
    if not re.fullmatch(r"G[0-9]{2,3}", g.id):
        return "El id del grupo es una G y 2 o 3 números (ejemplo: G01)"
    if not g.nombre:
        return "Escribe el nombre del grupo"
    if not g.curso:
        return "Escribe el curso del grupo"
    if nuevo and any(x.id == g.id for x in d.grupos):
        return f"Ya existe un grupo con id {g.id}"
    if any(x.id != g.id and x.nombre == g.nombre for x in d.grupos):
        return f"Ya existe un grupo llamado {g.nombre}"
    return ""


def _val_investigador(d: Datos, i: Investigador, nuevo: bool) -> Error:
    if not re.fullmatch(r"I[0-9]{2,3}", i.id):
        return "El id del investigador es una I y 2 o 3 números (ejemplo: I01)"
    if not i.nombre:
        return "Escribe el nombre del investigador"
    if not re.fullmatch(r"[A-Z]{2,3}", i.iniciales):
        return "Las iniciales son 2 o 3 letras mayúsculas (ejemplo: MG)"
    if not any(g.id == i.grupo and (g.activo or not i.activo) for g in d.grupos):
        return f"El grupo no existe o está desactivado: {i.grupo}"
    if nuevo and any(x.id == i.id for x in d.investigadores):
        return f"Ya existe un investigador con id {i.id}"
    if any(x.id != i.id and x.grupo == i.grupo and x.iniciales == i.iniciales for x in d.investigadores):
        return f"Ya hay un integrante con las iniciales {i.iniciales} en ese grupo"
    return ""


# ---------- Operaciones genéricas ----------

Validador = Callable[[Datos, E, bool], Error]


def _agregar(d: Datos, lista: list, e, val: Validador) -> Error:
    if err := val(d, e, True):
        return err
    lista.append(e)
    return ""


def _editar(d: Datos, lista: list, nuevo, mismo: Callable, val: Validador) -> Error:
    i = next((k for k, x in enumerate(lista) if mismo(x)), None)
    if i is None:
        return "No existe ese registro"
    nuevo = replace(nuevo, activo=lista[i].activo)
    if err := val(d, nuevo, False):
        return err
    lista[i] = nuevo
    return ""


def _estado(d: Datos, lista: list, mismo: Callable, activo: bool, val: Validador,
            dependencias: Callable[[Datos, object], Error]) -> Error:
    x = next((x for x in lista if mismo(x)), None)
    if x is None:
        return "No existe ese registro"
    if x.activo == activo:
        return "Ya está activo" if activo else "Ya está desactivado"
    if activo:
        if err := val(d, replace(x, activo=True), False):  # las referencias deben seguir vigentes
            return err
    elif err := dependencias(d, x):
        return err
    x.activo = activo
    return ""


def _eliminar(d: Datos, lista: list, mismo: Callable, referencias: Callable[[Datos, object], Error]) -> Error:
    x = next((x for x in lista if mismo(x)), None)
    if x is None:
        return "No existe ese registro"
    if err := referencias(d, x):
        return err + ". Desactívalo en vez de eliminarlo"
    lista.remove(x)
    return ""


def _sin_dependencias(_d: Datos, _x: object) -> Error:
    return ""


# ---------- Ciudades ----------

def agregar_ciudad(d: Datos, c: Ciudad) -> Error:
    return _agregar(d, d.ciudades, c, _val_ciudad)


def editar_ciudad(d: Datos, c: Ciudad) -> Error:
    return _editar(d, d.ciudades, c, lambda x: x.id == c.id, _val_ciudad)


def _conductores_en_ciudad(d: Datos, c: Ciudad, solo_activos: bool) -> bool:
    return any((k.activo or not solo_activos) and c.id in (k.ciudad_actual, k.tramo_origen, k.tramo_destino)
               for k in d.conductores)


def estado_ciudad(d: Datos, id_: str, activo: bool) -> Error:
    def dep(dd: Datos, c: Ciudad) -> Error:
        return f"Hay conductores activos en {c.nombre}" if _conductores_en_ciudad(dd, c, True) else ""
    return _estado(d, d.ciudades, lambda x: x.id == id_, activo, _val_ciudad, dep)


def eliminar_ciudad(d: Datos, id_: str) -> Error:
    def ref(dd: Datos, c: Ciudad) -> Error:
        if any(c.id in (r.origen, r.destino) for r in dd.rutas):
            return f"{c.nombre} tiene rutas"
        if _conductores_en_ciudad(dd, c, False):
            return f"{c.nombre} tiene conductores"
        return ""
    return _eliminar(d, d.ciudades, lambda x: x.id == id_, ref)


# ---------- Rutas ----------

def agregar_ruta(d: Datos, r: Ruta) -> Error:
    return _agregar(d, d.rutas, r, _val_ruta)


def editar_ruta(d: Datos, r: Ruta) -> Error:
    return _editar(d, d.rutas, r, lambda x: _mismo_tramo(x, r.origen, r.destino), _val_ruta)


def estado_ruta(d: Datos, a: str, b: str, activo: bool) -> Error:
    def dep(dd: Datos, r: Ruta) -> Error:
        if any(k.activo and _en_tramo(k, r.origen, r.destino) for k in dd.conductores):
            return "Hay conductores activos en ese tramo"
        return ""
    return _estado(d, d.rutas, lambda x: _mismo_tramo(x, a, b), activo, _val_ruta, dep)


def eliminar_ruta(d: Datos, a: str, b: str) -> Error:
    def ref(dd: Datos, r: Ruta) -> Error:
        return "Hay conductores en ese tramo" if any(_en_tramo(k, r.origen, r.destino) for k in dd.conductores) else ""
    return _eliminar(d, d.rutas, lambda x: _mismo_tramo(x, a, b), ref)


def editar_peajes(d: Datos, a: str, b: str, peajes: int, costo: int) -> Error:
    r = next((x for x in d.rutas if _mismo_tramo(x, a, b)), None)
    if r is None:
        return "No existe esa ruta"
    return editar_ruta(d, replace(r, peajes=peajes, costo_peajes=costo))


# ---------- Categorías ----------

def agregar_categoria(d: Datos, c: Categoria) -> Error:
    return _agregar(d, d.categorias, c, _val_categoria)


def editar_categoria(d: Datos, c: Categoria) -> Error:
    return _editar(d, d.categorias, c, lambda x: x.nombre == c.nombre, _val_categoria)


def estado_categoria(d: Datos, nombre: str, activo: bool) -> Error:
    def dep(dd: Datos, c: Categoria) -> Error:
        if any(v.activo and v.categoria == c.nombre for v in dd.vehiculos):
            return f"Hay vehículos activos en la categoría {c.nombre}"
        return ""
    return _estado(d, d.categorias, lambda x: x.nombre == nombre, activo, _val_categoria, dep)


def eliminar_categoria(d: Datos, nombre: str) -> Error:
    def ref(dd: Datos, c: Categoria) -> Error:
        return f"Hay vehículos en la categoría {c.nombre}" if any(v.categoria == c.nombre for v in dd.vehiculos) else ""
    return _eliminar(d, d.categorias, lambda x: x.nombre == nombre, ref)


# ---------- Vehículos ----------

def agregar_vehiculo(d: Datos, v: Vehiculo) -> Error:
    return _agregar(d, d.vehiculos, v, _val_vehiculo)


def editar_vehiculo(d: Datos, v: Vehiculo) -> Error:
    return _editar(d, d.vehiculos, v, lambda x: x.placa == v.placa, _val_vehiculo)


def estado_vehiculo(d: Datos, placa: str, activo: bool) -> Error:
    def dep(dd: Datos, v: Vehiculo) -> Error:
        if any(c.activo and c.placa == v.placa for c in dd.conductores):
            return f"El vehículo {v.placa} lo usa un conductor activo"
        return ""
    return _estado(d, d.vehiculos, lambda x: x.placa == placa, activo, _val_vehiculo, dep)


def eliminar_vehiculo(d: Datos, placa: str) -> Error:
    def ref(dd: Datos, v: Vehiculo) -> Error:
        return f"El vehículo {v.placa} está asignado a un conductor" if any(c.placa == v.placa for c in dd.conductores) else ""
    return _eliminar(d, d.vehiculos, lambda x: x.placa == placa, ref)


# ---------- Conductores ----------

def agregar_conductor(d: Datos, c: Conductor) -> Error:
    return _agregar(d, d.conductores, c, _val_conductor)


def editar_conductor(d: Datos, c: Conductor) -> Error:
    return _editar(d, d.conductores, c, lambda x: x.id == c.id, _val_conductor)


def estado_conductor(d: Datos, id_: str, activo: bool) -> Error:
    return _estado(d, d.conductores, lambda x: x.id == id_, activo, _val_conductor, _sin_dependencias)


def eliminar_conductor(d: Datos, id_: str) -> Error:
    return _eliminar(d, d.conductores, lambda x: x.id == id_, _sin_dependencias)


# ---------- Grupos e investigadores ----------

def agregar_grupo(d: Datos, g: Grupo) -> Error:
    return _agregar(d, d.grupos, g, _val_grupo)


def editar_grupo(d: Datos, g: Grupo) -> Error:
    return _editar(d, d.grupos, g, lambda x: x.id == g.id, _val_grupo)


def estado_grupo(d: Datos, id_: str, activo: bool) -> Error:
    def dep(dd: Datos, g: Grupo) -> Error:
        return f"El grupo {g.id} tiene investigadores activos" if any(i.activo and i.grupo == g.id for i in dd.investigadores) else ""
    return _estado(d, d.grupos, lambda x: x.id == id_, activo, _val_grupo, dep)


def eliminar_grupo(d: Datos, id_: str) -> Error:
    def ref(dd: Datos, g: Grupo) -> Error:
        return f"El grupo {g.id} tiene investigadores" if any(i.grupo == g.id for i in dd.investigadores) else ""
    return _eliminar(d, d.grupos, lambda x: x.id == id_, ref)


def agregar_investigador(d: Datos, i: Investigador) -> Error:
    return _agregar(d, d.investigadores, i, _val_investigador)


def editar_investigador(d: Datos, i: Investigador) -> Error:
    return _editar(d, d.investigadores, i, lambda x: x.id == i.id, _val_investigador)


def estado_investigador(d: Datos, id_: str, activo: bool) -> Error:
    return _estado(d, d.investigadores, lambda x: x.id == id_, activo, _val_investigador, _sin_dependencias)


def eliminar_investigador(d: Datos, id_: str) -> Error:
    return _eliminar(d, d.investigadores, lambda x: x.id == id_, _sin_dependencias)


def _siguiente(letra: str, ids: list[str], digitos: int = 2) -> str:
    numeros = [int(i[1:]) for i in ids if re.fullmatch(letra + r"[0-9]+", i)]
    return f"{letra}{max(numeros, default=0) + 1:0{digitos}d}"


def siguiente_id_grupo(d: Datos) -> str:
    return _siguiente("G", [g.id for g in d.grupos])


def siguiente_id_investigador(d: Datos) -> str:
    return _siguiente("I", [i.id for i in d.investigadores])


def siguiente_id_conductor(d: Datos) -> str:
    mayor = max((int(c.id[1:]) for c in d.conductores if re.fullmatch(r"D[0-9]{3}", c.id)), default=0)
    return f"D{mayor + 1:03d}"


# ======================================================================
# Módulo: seguimiento
# ======================================================================
@dataclass
class Posicion:
    ok: bool = False
    lat: float = 0.0
    lon: float = 0.0
    texto: str = ""  # "en Bogotá" o "Bogotá -> Tunja (40%)"


@dataclass
class Eta:
    ok: bool = False
    error: str = ""
    minutos: int = 0                                # minutos restantes, redondeados al minuto
    km: float = 0.0                                 # km restantes
    ruta: list[str] = field(default_factory=list)   # ids de ciudades desde la siguiente parada al destino
    llegada: datetime | None = None


@dataclass
class Candidato:
    conductor: Conductor
    eta: Eta


def _ciudad(d: Datos, id_: str):
    return next((c for c in d.ciudades if c.id == id_), None)


def _redondear(minutos: float) -> int:
    return math.floor(minutos + 0.5)  # mitad hacia arriba, igual que en C++


def posicion(d: Datos, c: Conductor) -> Posicion:
    """En una ciudad, o en un tramo (línea recta entre las dos ciudades, aproximada)."""
    if c.ciudad_actual:
        x = _ciudad(d, c.ciudad_actual)
        return Posicion(True, x.lat, x.lon, f"en {x.nombre}") if x else Posicion()
    a, b = _ciudad(d, c.tramo_origen), _ciudad(d, c.tramo_destino)
    if not a or not b:
        return Posicion()
    f = c.avance_pct / 100.0
    return Posicion(True, a.lat + (b.lat - a.lat) * f, a.lon + (b.lon - a.lon) * f,
                    f"{a.nombre} -> {b.nombre} ({c.avance_pct:.0f}%)")


def calcular_eta(d: Datos, c: Conductor, destino: str, ahora: datetime) -> Eta:
    """ETA por la ruta más rápida desde donde está el conductor."""
    fin = _ciudad(d, destino)
    if fin is None or not fin.activo:
        return Eta(error=f"El destino no existe o está desactivado: {destino}")
    minutos = km = 0.0
    inicio = c.ciudad_actual
    if not inicio:
        r = buscar_ruta(d, c.tramo_origen, c.tramo_destino)
        if r is None:
            return Eta(error="El tramo actual del conductor no existe o está desactivado")
        falta = 1.0 - c.avance_pct / 100.0
        minutos, km = r.minutos * falta, r.km * falta
        inicio = c.tramo_destino
    cam = dijkstra(grafo_tiempo(d), inicio, destino)
    if not cam.existe:
        return Eta(error=f"No hay ruta hacia {destino} desde {inicio}")
    for a, b in zip(cam.nodos, cam.nodos[1:]):
        r = buscar_ruta(d, a, b)
        if r:
            km += r.km
    total = _redondear(minutos + cam.total)
    return Eta(True, "", total, km, cam.nodos, ahora + timedelta(minutes=total))


def avanzar(d: Datos, minutos: int) -> list[str]:
    """Los conductores en_ruta avanzan por su tramo; al completarlo quedan disponibles en la ciudad de llegada."""
    eventos: list[str] = []
    if minutos <= 0:
        return eventos
    for c in d.conductores:
        if not c.activo or c.ciudad_actual or c.estado != "en_ruta":
            continue
        r = buscar_ruta(d, c.tramo_origen, c.tramo_destino)
        if r is None:
            continue
        c.avance_pct += minutos / r.minutos * 100.0
        if c.avance_pct >= 100.0 - 1e-9:
            x = _ciudad(d, c.tramo_destino)
            eventos.append(f"{c.nombre} ({c.id}) llegó a {x.nombre if x else c.tramo_destino}")
            c.ciudad_actual, c.tramo_origen, c.tramo_destino = c.tramo_destino, "", ""
            c.avance_pct = 0.0
            c.estado = "disponible"
    return eventos


def mas_cercanos(d: Datos, origen: str, ahora: datetime) -> list[Candidato]:
    """Conductores activos (sin los que están en descanso) ordenados por menor ETA hacia `origen`."""
    lista = []
    for c in d.conductores:
        if not c.activo or c.estado == "descanso":
            continue
        e = calcular_eta(d, c, origen, ahora)
        if e.ok:
            lista.append(Candidato(c, e))
    lista.sort(key=lambda x: x.eta.minutos)  # estable
    return lista


def formato_hora(t: datetime) -> str:
    return t.strftime("%d/%m %H:%M")


# ======================================================================
# Módulo: optimizador
# ======================================================================
@dataclass
class Opcion:
    criterio: str
    camino: Camino
    resumen: Resumen


@dataclass
class Analisis:
    corta: Opcion
    rapida: Opcion
    economica: Opcion
    alertas: list[str] = field(default_factory=list)


def _resolver(d: Datos, g, criterio: str, o: str, t: str, v: Vehiculo, fav: GasolineraFavorita) -> Opcion:
    cam = dijkstra(g, o, t)
    if not cam.existe:
        raise ValueError(f"No hay ruta entre {o} y {t} (o una ciudad no existe)")
    return Opcion(criterio, cam, evaluar(d, cam, v, fav))


def _redondear(x: float) -> int:
    return int(x + 0.5)  # mitad hacia arriba, igual que en C++ (valores positivos)


def analizar(d: Datos, origen: str, destino: str, v: Vehiculo, fav: GasolineraFavorita) -> Analisis:
    """Lanza ValueError si no hay ruta, si falta la favorita o si el vehículo no tiene rendimiento."""
    if origen == destino:
        raise ValueError("El origen y el destino son la misma ciudad")
    eco = _resolver(d, grafo_economico(d, v, fav), "Más económica", origen, destino, v, fav)
    cor = _resolver(d, grafo_distancia(d), "Más corta", origen, destino, v, fav)
    rap = _resolver(d, grafo_tiempo(d), "Más rápida", origen, destino, v, fav)
    a = Analisis(cor, rap, eco)
    re_, rr = eco.resumen, rap.resumen

    # 1. Ahorro de la ruta económica frente a la rápida.
    if eco.camino.nodos != rap.camino.nodos and re_.total < rr.total:
        ahorro = rr.total - re_.total
        pct = _redondear(100.0 * ahorro / rr.total)
        a.alertas.append(f"Ahorro: la ruta más económica cuesta {pesos(ahorro)} menos ({pct}%) que la más rápida, "
                         f"y tarda {horas(re_.minutos - rr.minutos)} más.")
    else:
        a.alertas.append("La ruta más rápida ya es la más económica para este vehículo: no hay ahorro por cambiar de ruta.")
    # 2. Peso de los peajes.
    peso = 100.0 * rr.costo_peajes / rr.total if rr.total > 0 else 0.0
    if peso >= 40:
        a.alertas.append(f"Los peajes son el {peso:.0f}% del costo de la ruta más rápida ({pesos(rr.costo_peajes)}). "
                         "Revisa si una ruta con menos peajes te conviene.")
    factor = factor_peaje(d, v)
    if factor >= 2:
        a.alertas.append(f"La categoría {v.categoria} paga {factor:.1f} veces la tarifa de peajes de un automóvil: "
                         "confirma las tarifas antes de salir.")
    # 3. Descanso del conductor.
    if rr.minutos > 480:
        a.alertas.append(f"Viaje de {horas(rr.minutos)}: planea pasar la noche en una ciudad del camino o llevar un conductor de relevo.")
    elif rr.minutos > 300:
        a.alertas.append(f"Viaje de {horas(rr.minutos)}: haz una parada de descanso cada 4 horas de manejo.")
    # 4. Costo por kilómetro de la ruta económica.
    if re_.km > 0:
        a.alertas.append(f"Costo de la ruta económica: {pesos(_redondear(re_.total / re_.km))} por km, con "
                         f"{re_.galones:.1f} galones de {v.combustible} a precio de {fav.marca}.")
    return a


# ======================================================================
# Módulo: reportes
# ======================================================================
@dataclass
class Variable:
    nombre: str
    valores: list[float]
    decimales: int = 0


def variables(d: Datos) -> list[Variable]:
    rutas = [r for r in d.rutas if r.activo]
    veh = [v for v in d.vehiculos if v.activo]
    gas = [g for g in d.gasolineras if g.activo]
    en_ruta = [c for c in d.conductores if c.activo and not c.ciudad_actual]
    return [
        Variable("Ruta: distancia (km)", [r.km for r in rutas]),
        Variable("Ruta: tiempo (min)", [float(r.minutos) for r in rutas]),
        Variable("Ruta: velocidad media (km/h)", [r.km / (r.minutos / 60) for r in rutas], 1),
        Variable("Ruta: peajes (cantidad)", [float(r.peajes) for r in rutas], 1),
        Variable("Ruta: costo de peajes (COP)", [float(r.costo_peajes) for r in rutas]),
        Variable("Ruta: peajes por km (COP/km)", [r.costo_peajes / r.km for r in rutas]),
        Variable("Vehículo: rendimiento (km/gal)", [v.km_por_galon for v in veh], 1),
        Variable("Vehículo: año", [float(v.anio) for v in veh]),
        Variable("Gasolina corriente (COP/gal)", [float(g.corriente) for g in gas]),
        Variable("Gasolina extra (COP/gal)", [float(g.extra) for g in gas]),
        Variable("ACPM (COP/gal)", [float(g.acpm) for g in gas]),
        Variable("Conductores en ruta: avance (%)", [c.avance_pct for c in en_ruta], 1),
    ]


def tabla_descriptiva(d: Datos) -> list[dict]:
    """Una fila por variable con las estadísticas descriptivas; filas vacías si no hay datos."""
    filas = []
    for v in variables(d):
        s = describir(v.valores)
        filas.append({"Variable": v.nombre, "n": s.n, "Mín": s.min, "Q1": s.q1, "Mediana": s.mediana,
                      "Media": s.media, "Q3": s.q3, "Máx": s.max, "Desv.": s.desviacion, "CV %": s.cv,
                      "Moda": s.moda if s.hay_moda else None})
    return filas


def categorias(d: Datos) -> dict[str, list[str]]:
    """Variables categóricas para tablas de frecuencia y gráficos de barras."""
    return {
        "Vehículos por categoría": [v.categoria for v in d.vehiculos if v.activo],
        "Vehículos por combustible": [v.combustible for v in d.vehiculos if v.activo],
        "Conductores por estado": [c.estado for c in d.conductores if c.activo],
        "Rutas por cantidad de peajes": [f"{r.peajes} peaje{'' if r.peajes == 1 else 's'}" for r in d.rutas if r.activo],
    }


# ======================================================================
# Módulo: mapa
# ======================================================================
try:
    import folium
except ImportError:  # sin folium todo funciona menos el mapa
    folium = None


COLOR_CORTA, COLOR_RAPIDA, COLOR_ECONOMICA = "#38BDF8", "#F59E0B", "#00D4AA"   # azul ruta, ámbar vial, esmeralda
COLOR_ESTADO = {"en_ruta": "blue", "disponible": "green", "descanso": "gray"}
CENTRO_COLOMBIA = (6.0, -74.3)
ZOOM_COLOMBIA = 5.5


def _coords(d: Datos, ids: list[str]) -> list[tuple[float, float]]:
    por_id = {c.id: c for c in d.ciudades}
    return [(por_id[i].lat, por_id[i].lon) for i in ids if i in por_id]


def _leyenda(analisis: Analisis | None) -> str:
    filas = ""
    if analisis:
        for op, color, grosor in ((analisis.corta, COLOR_CORTA, 8), (analisis.rapida, COLOR_RAPIDA, 5),
                                  (analisis.economica, COLOR_ECONOMICA, 3)):
            filas += (f'<div><span style="display:inline-block;width:22px;height:{grosor}px;background:{color};'
                      f'vertical-align:middle;margin-right:6px"></span>{op.criterio}</div>')
    filas += '<div><i class="fa fa-car" style="margin-right:6px"></i>Conductor</div>'
    return ('<div style="position:fixed;bottom:24px;left:24px;z-index:9999;background:#161B26;color:#F1F5F9;'
            'padding:8px 12px;border:1px solid #243044;border-radius:6px;font:12px/1.6 system-ui,sans-serif">'
            f'{filas}</div>')


def construir_mapa(d: Datos, analisis: Analisis | None = None, ahora: datetime | None = None,
                   destino: str | None = None) -> folium.Map:
    """Si se pasa `analisis`, dibuja las tres rutas óptimas. Si se pasa `destino`, el popup de cada
    conductor incluye su ETA hacia esa ciudad."""
    if folium is None:
        raise RuntimeError("Falta instalar folium para ver el mapa:  pip install folium")
    ahora = ahora or datetime.now()
    m = folium.Map(location=CENTRO_COLOMBIA, zoom_start=ZOOM_COLOMBIA, zoom_snap=0.5, min_zoom=4, tiles="OpenStreetMap",
                   control_scale=True)
    activas = {c.id for c in d.ciudades if c.activo}

    # Red de rutas: líneas grises y delgadas, para que las rutas óptimas resalten.
    for r in d.rutas:
        if r.activo and r.origen in activas and r.destino in activas:
            folium.PolyLine(_coords(d, [r.origen, r.destino]), color="#64748B", weight=2, opacity=0.8,
                            tooltip=f"{r.origen} - {r.destino}: {r.km:.0f} km, {horas(r.minutos)}").add_to(m)

    # Rutas óptimas: de la más gruesa a la más fina, para que se vean aunque coincidan.
    if analisis:
        for op, color, peso in ((analisis.corta, COLOR_CORTA, 11), (analisis.rapida, COLOR_RAPIDA, 7),
                                (analisis.economica, COLOR_ECONOMICA, 3)):
            folium.PolyLine(_coords(d, op.camino.nodos), color=color, weight=peso, opacity=0.95,
                            tooltip=f"{op.criterio}: {op.resumen.km:.0f} km, {horas(op.resumen.minutos)}").add_to(m)

    for c in d.ciudades:
        if c.activo:
            folium.CircleMarker((c.lat, c.lon), radius=5, color="#94A3B8", weight=2, fill=True,
                                fill_color="#0E1117", fill_opacity=1, tooltip=f"{c.nombre} ({c.departamento})").add_to(m)

    for c in d.conductores:
        if not c.activo:
            continue
        p = seguimiento.posicion(d, c)
        if not p.ok:
            continue
        lineas = [f"<b>{c.nombre}</b> ({c.id})", f"Placa {c.placa} · {c.estado}", p.texto]
        if destino:
            e = seguimiento.calcular_eta(d, c, destino, ahora)
            lineas.append(f"Llega a {destino} el {seguimiento.formato_hora(e.llegada)} (en {horas(e.minutos)})"
                          if e.ok else f"ETA: {e.error}")
        folium.Marker((p.lat, p.lon), tooltip=f"{c.nombre}: {p.texto}", popup=folium.Popup("<br>".join(lineas), max_width=260),
                      icon=folium.Icon(color=COLOR_ESTADO.get(c.estado, "gray"), icon="car", prefix="fa")).add_to(m)

    m.get_root().header.add_child(folium.Element(
        "<style>.leaflet-tile-pane{filter:invert(1) hue-rotate(180deg) brightness(.85) contrast(.9) saturate(.5);}"
        ".leaflet-container{background:#0E1117;}</style>"))
    m.get_root().html.add_child(folium.Element(_leyenda(analisis)))
    # Si el contenedor cambia de tamaño después de cargar (pestañas, columnas), Leaflet queda descentrado:
    # al conocer el tamaño real se recalcula y se fija la vista una sola vez; después el usuario mueve el mapa libremente.
    m.get_root().script.add_child(folium.Element(
        "(function(){var mapa=%s,el=document.getElementById('%s'),fijado=false;"
        "function ajustar(){mapa.invalidateSize();if(!fijado&&el.clientWidth>0){mapa.setView([%s,%s],%s,{animate:false});fijado=true;}}"
        "if(window.ResizeObserver){new ResizeObserver(ajustar).observe(el);}window.addEventListener('load',ajustar);setTimeout(ajustar,300);})();"
        % (m.get_name(), m.get_name(), CENTRO_COLOMBIA[0], CENTRO_COLOMBIA[1], ZOOM_COLOMBIA)))
    return m


# ======================================================================
# Módulo: ui_crud
# ======================================================================
def leer(pregunta: str) -> str:
    try:
        return input(pregunta).strip()
    except EOFError:
        return ""


def campo(etiqueta: str, actual: str = "") -> str:
    """Pide un texto. Si ya hay un valor actual (editar), Enter lo conserva."""
    r = leer(f"{etiqueta}{f' [{actual}]' if actual else ''}: ")
    return r or actual


def numero(etiqueta: str, actual: float | None = None, decimales: int = 0) -> float | None:
    """Pide un número. None si no lo es (ya avisó)."""
    s = campo(etiqueta, "" if actual is None else f"{actual:.{decimales}f}")
    try:
        return float(s)
    except ValueError:
        print(f"'{etiqueta}' debe ser un número.")
        return None


def confirmar(pregunta: str) -> bool:
    return leer(f"{pregunta} (s/n): ").upper() in ("S", "SI")


# ---------- Formularios: `p` es el registro actual al editar (la clave no se vuelve a pedir) ----------

def form_ciudad(p: Ciudad | None) -> Ciudad | None:
    id_ = p.id if p else leer("Id (2 a 4 letras, ej. POP): ").upper()
    nombre = campo("Nombre", p.nombre if p else "")
    depto = campo("Departamento", p.departamento if p else "")
    lat = numero("Latitud", p.lat if p else None, 4)
    lon = numero("Longitud", p.lon if p else None, 4)
    if lat is None or lon is None:
        return None
    return Ciudad(id_, nombre, depto, lat, lon, p.activo if p else True)


def form_ruta(p: Ruta | None) -> Ruta | None:
    o = p.origen if p else leer("Ciudad origen (id): ").upper()
    t = p.destino if p else leer("Ciudad destino (id): ").upper()
    km = numero("Km", p.km if p else None)
    mi = numero("Minutos", p.minutos if p else None)
    pe = numero("Peajes", p.peajes if p else None)
    co = numero("Costo total de peajes (COP, cat. I)", p.costo_peajes if p else None)
    if None in (km, mi, pe, co):
        return None
    return Ruta(o, t, km, int(mi), int(pe), int(co), p.activo if p else True)


def form_categoria(p: Categoria | None) -> Categoria | None:
    nombre = p.nombre if p else leer("Nombre (ej. MOTO): ").upper()
    desc = campo("Descripción", p.descripcion if p else "")
    tipo = campo("Categoría de peaje (I a VII)", p.categoria_peaje if p else "").upper()
    fac = numero("Factor de peaje (cat. I = 1.0)", p.factor_peaje if p else None, 2)
    if fac is None:
        return None
    return Categoria(nombre, desc, tipo, fac, p.activo if p else True)


def form_vehiculo(p: Vehiculo | None) -> Vehiculo | None:
    placa = p.placa if p else leer("Placa (ej. ABC123): ").upper()
    marca = campo("Marca", p.marca if p else "")
    modelo = campo("Modelo", p.modelo if p else "")
    anio = numero("Año", p.anio if p else None)
    cat = campo("Categoría", p.categoria if p else "").upper()
    kmg = numero("Km por galón", p.km_por_galon if p else None, 1)
    comb = campo("Combustible (corriente, extra o acpm)", p.combustible if p else "").lower()
    if anio is None or kmg is None:
        return None
    return Vehiculo(placa, marca, modelo, int(anio), cat, kmg, comb, p.activo if p else True)


def form_conductor(d: Datos, p: Conductor | None) -> Conductor | None:
    id_ = p.id if p else crud.siguiente_id_conductor(d)
    if not p:
        print(f"Id asignado: {id_}")
    nombre = campo("Nombre", p.nombre if p else "")
    doc = campo("Documento", p.documento if p else "")
    tel = campo("Teléfono (10 números)", p.telefono if p else "")
    placa = campo("Placa del vehículo", p.placa if p else "").upper()
    ciudad = campo("Ciudad actual (id; deja vacío si va en un tramo)", p.ciudad_actual if p else "").upper()
    activo = p.activo if p else True
    if ciudad:
        est = campo("Estado (disponible o descanso)", p.estado if p and p.estado != "en_ruta" else "disponible")
        return Conductor(id_, nombre, doc, tel, placa, ciudad, "", "", 0.0, est, activo)
    o = campo("Tramo: ciudad origen", p.tramo_origen if p else "").upper()
    t = campo("Tramo: ciudad destino", p.tramo_destino if p else "").upper()
    av = numero("Avance del tramo (0 a 100 %)", p.avance_pct if p else None)
    if av is None:
        return None
    est = campo("Estado", "en_ruta")
    return Conductor(id_, nombre, doc, tel, placa, "", o, t, av, est, activo)


def form_grupo(d: Datos, p: Grupo | None) -> Grupo:
    id_ = p.id if p else crud.siguiente_id_grupo(d)
    if not p:
        print(f"Id asignado: {id_}")
    nombre = campo("Nombre del grupo", p.nombre if p else "")
    curso = campo("Curso", p.curso if p else "")
    return Grupo(id_, nombre, curso, p.activo if p else True)


def form_investigador(d: Datos, p: Investigador | None) -> Investigador:
    id_ = p.id if p else crud.siguiente_id_investigador(d)
    if not p:
        print(f"Id asignado: {id_}")
    nombre = campo("Nombre completo", p.nombre if p else "")
    ini = campo("Iniciales (ej. MG)", p.iniciales if p else "").upper()
    grupo = campo("Id del grupo (ej. G01)", p.grupo if p else "").upper()
    return Investigador(id_, nombre, ini, grupo, p.activo if p else True)


# ---------- Menús ----------

def _resultado(err: str, ok: str) -> bool:
    print(ok if not err else f"No se pudo: {err}")
    return not err


def _accion() -> bool | None:
    r = leer("¿Desactivar (d) o reactivar (r)? ").upper()
    if r not in ("D", "R"):
        print("Escribe d o r.")
        return None
    return r == "R"


def _menu_entidad(titulo: str, listar: Callable, agregar: Callable, editar: Callable,
                  estado: Callable, eliminar: Callable) -> bool:
    cambio = False
    acciones = {"1": listar, "2": agregar, "3": editar, "4": estado, "5": eliminar}
    while True:
        print(f"\n--- {titulo} ---\n1) Listar\n2) Agregar\n3) Editar\n4) Desactivar o reactivar\n5) Eliminar\n0) Volver")
        op = leer("Opción: ")
        if op in ("", "0"):
            return cambio
        if op in acciones:
            cambio = bool(acciones[op]()) or cambio
        else:
            print("Opción no válida.")


def menu_crud(d: Datos) -> bool:
    """Devuelve True si algo cambió."""
    def tramo() -> tuple[str, str]:
        return leer("Ciudad origen (id): ").upper(), leer("Ciudad destino (id): ").upper()

    def buscar(lista: list, pred: Callable, vacio: str):
        x = next((x for x in lista if pred(x)), None)
        if x is None:
            print(vacio)
        return x

    # Ciudades
    def agregar_ciudad():
        c = form_ciudad(None)
        return c and _resultado(crud.agregar_ciudad(d, c), "Ciudad agregada")

    def editar_ciudad():
        id_ = leer("Id de la ciudad a editar: ").upper()
        p = buscar(d.ciudades, lambda x: x.id == id_, "No existe esa ciudad.")
        c = p and form_ciudad(p)
        return c and _resultado(crud.editar_ciudad(d, c), "Ciudad actualizada")

    def estado_ciudad():
        id_ = leer("Id de la ciudad: ").upper()
        a = _accion()
        return a is not None and _resultado(crud.estado_ciudad(d, id_, a), "Ciudad reactivada" if a else "Ciudad desactivada")

    def eliminar_ciudad():
        id_ = leer("Id de la ciudad a eliminar: ").upper()
        return confirmar(f"Se elimina {id_} para siempre") and _resultado(crud.eliminar_ciudad(d, id_), "Ciudad eliminada")

    # Rutas
    def agregar_ruta():
        r = form_ruta(None)
        return r and _resultado(crud.agregar_ruta(d, r), "Ruta agregada")

    def editar_ruta():
        a, b = tramo()
        p = buscar(d.rutas, lambda x: {x.origen, x.destino} == {a, b}, "No existe esa ruta.")
        r = p and form_ruta(p)
        return r and _resultado(crud.editar_ruta(d, r), "Ruta actualizada")

    def estado_ruta():
        a, b = tramo()
        ac = _accion()
        return ac is not None and _resultado(crud.estado_ruta(d, a, b, ac), "Ruta reactivada" if ac else "Ruta desactivada")

    def eliminar_ruta():
        a, b = tramo()
        return confirmar(f"Se elimina la ruta {a}-{b} para siempre") and _resultado(crud.eliminar_ruta(d, a, b), "Ruta eliminada")

    # Categorías
    def agregar_categoria():
        c = form_categoria(None)
        return c and _resultado(crud.agregar_categoria(d, c), "Categoría agregada")

    def editar_categoria():
        n = leer("Nombre de la categoría a editar: ").upper()
        p = buscar(d.categorias, lambda x: x.nombre == n, "No existe esa categoría.")
        c = p and form_categoria(p)
        return c and _resultado(crud.editar_categoria(d, c), "Categoría actualizada")

    def estado_categoria():
        n = leer("Nombre de la categoría: ").upper()
        a = _accion()
        return a is not None and _resultado(crud.estado_categoria(d, n, a), "Categoría reactivada" if a else "Categoría desactivada")

    def eliminar_categoria():
        n = leer("Nombre de la categoría a eliminar: ").upper()
        return confirmar(f"Se elimina {n} para siempre") and _resultado(crud.eliminar_categoria(d, n), "Categoría eliminada")

    # Vehículos
    def agregar_vehiculo():
        v = form_vehiculo(None)
        return v and _resultado(crud.agregar_vehiculo(d, v), "Vehículo agregado")

    def editar_vehiculo():
        pl = leer("Placa del vehículo a editar: ").upper()
        p = buscar(d.vehiculos, lambda x: x.placa == pl, "No existe ese vehículo.")
        v = p and form_vehiculo(p)
        return v and _resultado(crud.editar_vehiculo(d, v), "Vehículo actualizado")

    def estado_vehiculo():
        pl = leer("Placa del vehículo: ").upper()
        a = _accion()
        return a is not None and _resultado(crud.estado_vehiculo(d, pl, a), "Vehículo reactivado" if a else "Vehículo desactivado")

    def eliminar_vehiculo():
        pl = leer("Placa del vehículo a eliminar: ").upper()
        return confirmar(f"Se elimina {pl} para siempre") and _resultado(crud.eliminar_vehiculo(d, pl), "Vehículo eliminado")

    # Conductores
    def agregar_conductor():
        c = form_conductor(d, None)
        return c and _resultado(crud.agregar_conductor(d, c), "Conductor agregado")

    def editar_conductor():
        id_ = leer("Id del conductor a editar: ").upper()
        p = buscar(d.conductores, lambda x: x.id == id_, "No existe ese conductor.")
        c = p and form_conductor(d, p)
        return c and _resultado(crud.editar_conductor(d, c), "Conductor actualizado")

    def estado_conductor():
        id_ = leer("Id del conductor: ").upper()
        a = _accion()
        return a is not None and _resultado(crud.estado_conductor(d, id_, a), "Conductor reactivado" if a else "Conductor desactivado")

    def eliminar_conductor():
        id_ = leer("Id del conductor a eliminar: ").upper()
        return confirmar(f"Se elimina {id_} para siempre") and _resultado(crud.eliminar_conductor(d, id_), "Conductor eliminado")

    # Grupos
    def agregar_grupo():
        return _resultado(crud.agregar_grupo(d, form_grupo(d, None)), "Grupo agregado")

    def editar_grupo():
        id_ = leer("Id del grupo a editar: ").upper()
        p = buscar(d.grupos, lambda x: x.id == id_, "No existe ese grupo.")
        return p and _resultado(crud.editar_grupo(d, form_grupo(d, p)), "Grupo actualizado")

    def estado_grupo():
        id_ = leer("Id del grupo: ").upper()
        a = _accion()
        return a is not None and _resultado(crud.estado_grupo(d, id_, a), "Grupo reactivado" if a else "Grupo desactivado")

    def eliminar_grupo():
        id_ = leer("Id del grupo a eliminar: ").upper()
        return confirmar(f"Se elimina {id_} para siempre") and _resultado(crud.eliminar_grupo(d, id_), "Grupo eliminado")

    # Investigadores
    def agregar_investigador():
        return _resultado(crud.agregar_investigador(d, form_investigador(d, None)), "Investigador agregado")

    def editar_investigador():
        id_ = leer("Id del investigador a editar: ").upper()
        p = buscar(d.investigadores, lambda x: x.id == id_, "No existe ese investigador.")
        return p and _resultado(crud.editar_investigador(d, form_investigador(d, p)), "Investigador actualizado")

    def estado_investigador():
        id_ = leer("Id del investigador: ").upper()
        a = _accion()
        return a is not None and _resultado(crud.estado_investigador(d, id_, a),
                                            "Investigador reactivado" if a else "Investigador desactivado")

    def eliminar_investigador():
        id_ = leer("Id del investigador a eliminar: ").upper()
        return confirmar(f"Se elimina {id_} para siempre") and _resultado(crud.eliminar_investigador(d, id_), "Investigador eliminado")

    def peajes():
        listados.listar_peajes(d)
        a, b = tramo()
        pe, co = numero("Peajes"), numero("Costo total de peajes (COP, cat. I)")
        if pe is None or co is None:
            return False
        return _resultado(crud.editar_peajes(d, a, b, int(pe), int(co)), "Peajes actualizados")

    cambio = False
    while True:
        print("\n=== Gestión de datos (CRUD) ===\n1) Ciudades\n2) Rutas\n3) Peajes de un tramo\n"
              "4) Categorías de vehículo\n5) Vehículos\n6) Conductores\n7) Grupos\n8) Investigadores\n0) Volver")
        op = leer("Opción: ")
        if op in ("", "0"):
            return cambio
        if op == "1":
            cambio = _menu_entidad("Ciudades", lambda: listados.listar_ciudades(d), agregar_ciudad, editar_ciudad,
                                   estado_ciudad, eliminar_ciudad) or cambio
        elif op == "2":
            cambio = _menu_entidad("Rutas", lambda: listados.listar_rutas(d), agregar_ruta, editar_ruta,
                                   estado_ruta, eliminar_ruta) or cambio
        elif op == "3":
            cambio = bool(peajes()) or cambio
        elif op == "4":
            cambio = _menu_entidad("Categorías de vehículo", lambda: listados.listar_categorias(d), agregar_categoria,
                                   editar_categoria, estado_categoria, eliminar_categoria) or cambio
        elif op == "5":
            cambio = _menu_entidad("Vehículos", lambda: listados.listar_vehiculos(d), agregar_vehiculo,
                                   editar_vehiculo, estado_vehiculo, eliminar_vehiculo) or cambio
        elif op == "6":
            cambio = _menu_entidad("Conductores", lambda: listados.listar_conductores(d), agregar_conductor,
                                   editar_conductor, estado_conductor, eliminar_conductor) or cambio
        elif op == "7":
            cambio = _menu_entidad("Grupos", lambda: listados.listar_grupos(d), agregar_grupo, editar_grupo,
                                   estado_grupo, eliminar_grupo) or cambio
        elif op == "8":
            cambio = _menu_entidad("Investigadores", lambda: listados.listar_investigadores(d), agregar_investigador,
                                   editar_investigador, estado_investigador, eliminar_investigador) or cambio
        else:
            print("Opción no válida.")


# ======================================================================
# Módulo: gui
# ======================================================================
try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    import tkinter.font as tkfont
except ImportError:  # Python sin Tk: la consola y la interfaz web siguen funcionando
    tk = None

_Lienzo = tk.Canvas if tk else object
_Marco = tk.Frame if tk else object
_Raiz = tk.Tk if tk else object
_Combo = ttk.Combobox if tk else object


AZUL, NARANJA = "#2a78d6", "#eb6834"
ESTADOS_CONDUCTOR = ["disponible", "en_ruta", "descanso"]
TIPOS_PEAJE = ["I", "II", "III", "IV", "V", "VI", "VII"]
COMBUSTIBLES = ["corriente", "extra", "acpm"]


class _ManejadorMapa(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args) -> None:  # sin mensajes en la consola
        pass


_servidor_mapa = None


def publicar_mapa(mapa) -> str:
    """Guarda el mapa de Folium y lo sirve por un servidor local; devuelve la dirección para abrirlo en el navegador.

    Un archivo abierto directamente (file://) no envía la cabecera Referer y OpenStreetMap bloquea sus teselas
    ("403 Access blocked"); por http://127.0.0.1 el fondo del mapa carga bien."""
    global _servidor_mapa
    carpeta = Path(tempfile.gettempdir()) / "pera_mapa"
    carpeta.mkdir(exist_ok=True)
    mapa.save(str(carpeta / "pera_mapa.html"))
    if _servidor_mapa is None:
        manejador = functools.partial(_ManejadorMapa, directory=str(carpeta))
        _servidor_mapa = socketserver.ThreadingTCPServer(("127.0.0.1", 0), manejador)
        _servidor_mapa.daemon_threads = True
        threading.Thread(target=_servidor_mapa.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{_servidor_mapa.server_address[1]}/pera_mapa.html"


def _num(texto: str, etiqueta: str) -> float:
    try:
        return float(texto.strip().replace(",", "."))
    except ValueError:
        raise ValueError(f"'{etiqueta}' debe ser un número") from None


def _texto_estado(activo: bool) -> str:
    return "activo" if activo else "inactivo"


# ===================================================================== gráficos con Canvas

def _paso_eje(maximo: float, enteros: bool) -> float:
    """Paso 'bonito' (1, 2, 2.5, 5, 10 por una potencia de 10) para unas 4 marcas del eje."""
    bruto = maximo / 4 if maximo > 0 else 1.0
    base = 10 ** math.floor(math.log10(bruto))
    paso = next(m * base for m in (1, 2, 2.5, 5, 10) if bruto <= m * base * (1 + 1e-9))
    return max(1.0, math.ceil(paso)) if enteros else paso


def dibujar_barras(canvas: "tk.Canvas", etiquetas: list[str], valores: list[float], color: str = AZUL,
                   rotulos: list[str] | None = None) -> None:
    """Diagrama de barras sencillo: ejes, rejilla suave, valor sobre cada barra y etiqueta debajo."""
    canvas.delete("all")
    w, h = max(canvas.winfo_width(), 260), max(canvas.winfo_height(), 160)
    if not valores:
        canvas.create_text(w / 2, h / 2, text="Sin datos", fill="#666666")
        return
    izq, der, arriba, abajo = 46, 12, 20, 36
    enteros = all(float(v).is_integer() for v in valores)
    paso = _paso_eje(max(valores) or 1.0, enteros)
    maximo = paso * math.ceil((max(valores) or 1.0) / paso)
    area_h = h - arriba - abajo
    for i in range(int(round(maximo / paso)) + 1):        # rejilla y marcas del eje y
        y = arriba + area_h - area_h * (i * paso) / maximo
        canvas.create_line(izq, y, w - der, y, fill="#e3e3e3")
        canvas.create_text(izq - 6, y, text=f"{i * paso:,.0f}" if enteros or paso >= 1 else f"{i * paso:g}",
                           anchor="e", fill="#555555", font=("Segoe UI", 8))
    canvas.create_line(izq, arriba, izq, arriba + area_h, fill="#999999")
    canvas.create_line(izq, arriba + area_h, w - der, arriba + area_h, fill="#999999")
    ancho = (w - izq - der) / len(valores)
    for i, (v, et) in enumerate(zip(valores, etiquetas)):
        x0 = izq + i * ancho + ancho * 0.18
        x1 = izq + (i + 1) * ancho - ancho * 0.18
        y1 = arriba + area_h
        y0 = y1 - area_h * v / maximo
        canvas.create_rectangle(x0, y0, x1, y1, fill=color, outline="")
        texto = rotulos[i] if rotulos else f"{v:g}"
        canvas.create_text((x0 + x1) / 2, y0 - 8, text=texto, fill="#333333", font=("Segoe UI", 8))
        canvas.create_text((x0 + x1) / 2, y1 + 6, text=et if len(et) <= 14 else et[:13] + "…", anchor="n",
                           fill="#333333", font=("Segoe UI", 8))


# ===================================================================== pestañas de gestión (CRUD)

class PestanaCrud(ttk.Frame if tk else object):
    """Formulario + botones + tabla. Cada entidad define sus campos y cómo convertirlos en un objeto;
    la lógica y las validaciones están en crud.py."""

    titulo = ""
    campos: list[tuple[str, str, int]] = []          # (clave, etiqueta, ancho)
    columnas: list[tuple[str, int]] = []             # (encabezado, ancho)
    solo_modificar = False

    def __init__(self, app: "App") -> None:
        super().__init__(app.cuaderno, padding=8)
        self.app = app
        self.widgets: dict[str, ttk.Entry | ttk.Combobox] = {}
        form = ttk.Frame(self)
        form.pack(fill="x")
        for i, (clave, etiqueta, ancho) in enumerate(self.campos):
            fila, col = divmod(i, 4)
            ttk.Label(form, text=etiqueta + ":").grid(row=fila, column=col * 2, sticky="e", padx=(10, 3), pady=4)
            opciones = self.opciones(clave)
            w = ttk.Entry(form, width=ancho) if opciones is None else ttk.Combobox(form, width=ancho, state="readonly", values=opciones)
            w.grid(row=fila, column=col * 2 + 1, sticky="w", pady=4)
            self.widgets[clave] = w

        botones = ttk.Frame(self)
        botones.pack(fill="x", pady=(8, 6))
        if not self.solo_modificar:
            ttk.Button(botones, text="Crear", command=self.crear).pack(side="left", padx=4)
        ttk.Button(botones, text="Modificar", command=self.modificar).pack(side="left", padx=4)
        if not self.solo_modificar:
            self.boton_estado = ttk.Button(botones, text="Desactivar", command=self.cambiar_estado)
            self.boton_estado.pack(side="left", padx=4)
            ttk.Button(botones, text="Eliminar", command=self.eliminar).pack(side="left", padx=4)
        ttk.Button(botones, text="Limpiar", command=self.limpiar).pack(side="left", padx=4)
        ttk.Button(botones, text="Guardar en archivo", command=app.guardar).pack(side="left", padx=(24, 4))
        ttk.Button(botones, text="Cargar desde archivo", command=app.cargar_desde_dialogo).pack(side="left", padx=4)

        marco = ttk.Frame(self)
        marco.pack(fill="both", expand=True)
        self.tabla = ttk.Treeview(marco, columns=[f"c{i}" for i in range(len(self.columnas))], show="headings", selectmode="browse")
        for i, (texto, ancho) in enumerate(self.columnas):
            self.tabla.heading(f"c{i}", text=texto)
            self.tabla.column(f"c{i}", width=ancho, anchor="center")
        barra = ttk.Scrollbar(marco, orient="vertical", command=self.tabla.yview)
        self.tabla.configure(yscrollcommand=barra.set)
        self.tabla.pack(side="left", fill="both", expand=True)
        barra.pack(side="right", fill="y")
        self.tabla.bind("<<TreeviewSelect>>", lambda _e: self.al_seleccionar())

    # ---- lo que define cada entidad
    def opciones(self, clave: str) -> list[str] | None:
        return None

    def registros(self) -> list:
        return []

    def clave(self, obj) -> str:
        raise NotImplementedError

    def fila(self, obj) -> tuple:
        raise NotImplementedError

    def a_form(self, obj) -> dict[str, str]:
        raise NotImplementedError

    def construir(self, v: dict[str, str], existente):
        raise NotImplementedError

    def op_agregar(self, obj) -> str:
        raise NotImplementedError

    def op_editar(self, obj) -> str:
        raise NotImplementedError

    def op_estado(self, clave: str, activo: bool) -> str:
        raise NotImplementedError

    def op_eliminar(self, clave: str) -> str:
        raise NotImplementedError

    # ---- comportamiento común
    def valores(self) -> dict[str, str]:
        return {k: w.get().strip() for k, w in self.widgets.items()}

    def poner(self, valores: dict[str, str]) -> None:
        for k, w in self.widgets.items():
            if isinstance(w, ttk.Combobox):
                w.set(valores.get(k, ""))
            else:
                w.delete(0, "end")
                w.insert(0, valores.get(k, ""))

    def seleccionado(self):
        sel = self.tabla.selection()
        if not sel:
            return None
        return next((o for o in self.registros() if self.clave(o) == sel[0]), None)

    def refrescar(self) -> None:
        previo = self.tabla.selection()
        self.tabla.delete(*self.tabla.get_children())
        for o in self.registros():
            self.tabla.insert("", "end", iid=self.clave(o), values=self.fila(o))
        for k, w in self.widgets.items():
            if isinstance(w, ttk.Combobox):
                w["values"] = self.opciones(k) or []
        if previo and self.tabla.exists(previo[0]):
            self.tabla.selection_set(previo[0])
        self.actualizar_boton_estado()

    def actualizar_boton_estado(self) -> None:
        if not self.solo_modificar:
            sel = self.seleccionado()
            self.boton_estado.config(text="Reactivar" if sel is not None and not sel.activo else "Desactivar")

    def al_seleccionar(self) -> None:
        sel = self.seleccionado()
        if sel is not None:
            self.poner(self.a_form(sel))
        self.actualizar_boton_estado()

    def limpiar(self) -> None:
        self.tabla.selection_remove(*self.tabla.selection())
        self.poner({})
        self.actualizar_boton_estado()

    def _terminar(self, error: str, ok: str) -> None:
        if error:
            self.app.avisar(error, True)
        else:
            self.app.cambio(ok)

    def crear(self) -> None:
        try:
            obj = self.construir(self.valores(), None)
        except ValueError as e:
            return self.app.avisar(str(e), True)
        self._terminar(self.op_agregar(obj), f"{self.titulo}: registro creado")

    def modificar(self) -> None:
        existente = self.seleccionado()
        if existente is None:
            return self.app.avisar("Selecciona primero un registro de la tabla.", True)
        try:
            obj = self.construir(self.valores(), existente)
        except ValueError as e:
            return self.app.avisar(str(e), True)
        self._terminar(self.op_editar(obj), f"{self.titulo}: registro modificado")

    def cambiar_estado(self) -> None:
        sel = self.seleccionado()
        if sel is None:
            return self.app.avisar("Selecciona primero un registro de la tabla.", True)
        activar = not sel.activo
        self._terminar(self.op_estado(self.clave(sel), activar),
                       f"{self.titulo}: registro {'reactivado' if activar else 'desactivado'}")

    def eliminar(self) -> None:
        sel = self.seleccionado()
        if sel is None:
            return self.app.avisar("Selecciona primero un registro de la tabla.", True)
        if self.app.confirmar(f"¿Eliminar {self.clave(sel)} para siempre?\nSi solo quieres sacarlo de uso, desactívalo."):
            self._terminar(self.op_eliminar(self.clave(sel)), f"{self.titulo}: registro eliminado")


def _ids_ciudades(app: "App") -> list[str]:
    return [c.id for c in app.d.ciudades]


class PestanaCiudades(PestanaCrud):
    titulo = "Ciudades"
    campos = [("id", "Id", 8), ("nombre", "Nombre", 20), ("departamento", "Departamento", 20), ("lat", "Latitud", 10), ("lon", "Longitud", 10)]
    columnas = [("Id", 60), ("Ciudad", 160), ("Departamento", 160), ("Latitud", 80), ("Longitud", 80), ("Estado", 80)]

    def registros(self): return self.app.d.ciudades
    def clave(self, o): return o.id
    def fila(self, o): return (o.id, o.nombre, o.departamento, f"{o.lat:.4f}", f"{o.lon:.4f}", _texto_estado(o.activo))
    def a_form(self, o): return {"id": o.id, "nombre": o.nombre, "departamento": o.departamento, "lat": f"{o.lat}", "lon": f"{o.lon}"}

    def construir(self, v, e):
        return Ciudad(e.id if e else v["id"].upper(), v["nombre"], v["departamento"], _num(v["lat"], "Latitud"),
                      _num(v["lon"], "Longitud"), e.activo if e else True)

    def op_agregar(self, o): return crud.agregar_ciudad(self.app.d, o)
    def op_editar(self, o): return crud.editar_ciudad(self.app.d, o)
    def op_estado(self, k, a): return crud.estado_ciudad(self.app.d, k, a)
    def op_eliminar(self, k): return crud.eliminar_ciudad(self.app.d, k)


class PestanaRutas(PestanaCrud):
    titulo = "Rutas"
    campos = [("origen", "Origen", 8), ("destino", "Destino", 8), ("km", "Km", 8), ("minutos", "Minutos", 8),
              ("peajes", "Peajes", 8), ("costo", "Costo peajes (COP)", 12)]
    columnas = [("Origen", 70), ("Destino", 70), ("Km", 70), ("Tiempo", 100), ("Peajes", 70), ("Costo peajes", 110), ("Estado", 80)]

    def opciones(self, clave): return _ids_ciudades(self.app) if clave in ("origen", "destino") else None
    def registros(self): return self.app.d.rutas
    def clave(self, o): return f"{o.origen}|{o.destino}"
    def fila(self, o): return (o.origen, o.destino, f"{o.km:g}", horas(o.minutos), o.peajes, pesos(o.costo_peajes), _texto_estado(o.activo))
    def a_form(self, o): return {"origen": o.origen, "destino": o.destino, "km": f"{o.km:g}", "minutos": str(o.minutos),
                                 "peajes": str(o.peajes), "costo": str(o.costo_peajes)}

    def construir(self, v, e):
        return Ruta(e.origen if e else v["origen"], e.destino if e else v["destino"], _num(v["km"], "Km"),
                    int(_num(v["minutos"], "Minutos")), int(_num(v["peajes"] or "0", "Peajes")),
                    int(_num(v["costo"] or "0", "Costo de peajes")), e.activo if e else True)

    def op_agregar(self, o): return crud.agregar_ruta(self.app.d, o)
    def op_editar(self, o): return crud.editar_ruta(self.app.d, o)
    def op_estado(self, k, a): return crud.estado_ruta(self.app.d, *k.split("|"), a)
    def op_eliminar(self, k): return crud.eliminar_ruta(self.app.d, *k.split("|"))


class PestanaPeajes(PestanaRutas):
    """Peajes de cada tramo (cantidad y costo total para categoría I). Solo se modifican, no se crean aquí."""
    titulo = "Peajes"
    campos = [("origen", "Origen", 8), ("destino", "Destino", 8), ("peajes", "Peajes", 8), ("costo", "Costo peajes (COP)", 12)]
    columnas = [("Origen", 80), ("Destino", 80), ("Peajes", 80), ("Costo total", 130), ("Estado", 80)]
    solo_modificar = True

    def opciones(self, clave): return None
    def fila(self, o): return (o.origen, o.destino, o.peajes, pesos(o.costo_peajes), _texto_estado(o.activo))
    def a_form(self, o): return {"origen": o.origen, "destino": o.destino, "peajes": str(o.peajes), "costo": str(o.costo_peajes)}

    def construir(self, v, e):
        if e is None:
            raise ValueError("Selecciona primero un tramo de la tabla.")
        return Ruta(e.origen, e.destino, e.km, e.minutos, int(_num(v["peajes"] or "0", "Peajes")),
                    int(_num(v["costo"] or "0", "Costo de peajes")), e.activo)

    def op_editar(self, o): return crud.editar_peajes(self.app.d, o.origen, o.destino, o.peajes, o.costo_peajes)


class PestanaCategorias(PestanaCrud):
    titulo = "Categorías"
    campos = [("nombre", "Nombre", 14), ("descripcion", "Descripción", 22), ("tipo", "Categoría de peaje", 8), ("factor", "Factor de peaje", 8)]
    columnas = [("Categoría", 120), ("Descripción", 220), ("Peaje", 70), ("Factor", 70), ("Estado", 80)]

    def opciones(self, clave): return TIPOS_PEAJE if clave == "tipo" else None
    def registros(self): return self.app.d.categorias
    def clave(self, o): return o.nombre
    def fila(self, o): return (o.nombre, o.descripcion, o.categoria_peaje, f"{o.factor_peaje:.2f}", _texto_estado(o.activo))
    def a_form(self, o): return {"nombre": o.nombre, "descripcion": o.descripcion, "tipo": o.categoria_peaje, "factor": f"{o.factor_peaje}"}

    def construir(self, v, e):
        return Categoria(e.nombre if e else v["nombre"].upper(), v["descripcion"], v["tipo"],
                         _num(v["factor"], "Factor de peaje"), e.activo if e else True)

    def op_agregar(self, o): return crud.agregar_categoria(self.app.d, o)
    def op_editar(self, o): return crud.editar_categoria(self.app.d, o)
    def op_estado(self, k, a): return crud.estado_categoria(self.app.d, k, a)
    def op_eliminar(self, k): return crud.eliminar_categoria(self.app.d, k)


class PestanaVehiculos(PestanaCrud):
    titulo = "Vehículos"
    campos = [("placa", "Placa", 9), ("marca", "Marca", 12), ("modelo", "Modelo", 12), ("anio", "Año", 6),
              ("categoria", "Categoría", 12), ("kmgal", "Km por galón", 8), ("combustible", "Combustible", 10)]
    columnas = [("Placa", 80), ("Vehículo", 170), ("Año", 60), ("Categoría", 100), ("Km/gal", 70), ("Combustible", 90), ("Estado", 80)]

    def opciones(self, clave):
        return [c.nombre for c in self.app.d.categorias] if clave == "categoria" else COMBUSTIBLES if clave == "combustible" else None

    def registros(self): return self.app.d.vehiculos
    def clave(self, o): return o.placa
    def fila(self, o): return (o.placa, f"{o.marca} {o.modelo}", o.anio, o.categoria, f"{o.km_por_galon:g}", o.combustible, _texto_estado(o.activo))
    def a_form(self, o): return {"placa": o.placa, "marca": o.marca, "modelo": o.modelo, "anio": str(o.anio),
                                 "categoria": o.categoria, "kmgal": f"{o.km_por_galon:g}", "combustible": o.combustible}

    def construir(self, v, e):
        return Vehiculo(e.placa if e else v["placa"].upper(), v["marca"], v["modelo"], int(_num(v["anio"], "Año")),
                        v["categoria"], _num(v["kmgal"], "Km por galón"), v["combustible"], e.activo if e else True)

    def op_agregar(self, o): return crud.agregar_vehiculo(self.app.d, o)
    def op_editar(self, o): return crud.editar_vehiculo(self.app.d, o)
    def op_estado(self, k, a): return crud.estado_vehiculo(self.app.d, k, a)
    def op_eliminar(self, k): return crud.eliminar_vehiculo(self.app.d, k)


class PestanaConductores(PestanaCrud):
    titulo = "Conductores"
    campos = [("id", "Id", 7), ("nombre", "Nombre", 18), ("documento", "Documento", 12), ("telefono", "Teléfono", 12),
              ("placa", "Vehículo", 9), ("ciudad", "Ciudad actual", 8), ("t_origen", "Tramo origen", 8),
              ("t_destino", "Tramo destino", 8), ("avance", "Avance %", 7), ("estado", "Estado", 11)]
    columnas = [("Id", 55), ("Nombre", 150), ("Documento", 90), ("Placa", 70), ("Dónde está", 190), ("Estado", 90), ("Registro", 80)]

    def opciones(self, clave):
        if clave == "placa":
            return [v.placa for v in self.app.d.vehiculos]
        if clave in ("ciudad", "t_origen", "t_destino"):
            return [""] + _ids_ciudades(self.app)
        return ESTADOS_CONDUCTOR if clave == "estado" else None

    def registros(self): return self.app.d.conductores
    def clave(self, o): return o.id

    def fila(self, o):
        p = seguimiento.posicion(self.app.d, o)
        return (o.id, o.nombre, o.documento, o.placa, p.texto if p.ok else "sin ubicación", o.estado, _texto_estado(o.activo))

    def a_form(self, o):
        return {"id": o.id, "nombre": o.nombre, "documento": o.documento, "telefono": o.telefono, "placa": o.placa,
                "ciudad": o.ciudad_actual, "t_origen": o.tramo_origen, "t_destino": o.tramo_destino,
                "avance": f"{o.avance_pct:g}", "estado": o.estado}

    def construir(self, v, e):
        id_ = e.id if e else (v["id"].upper() or crud.siguiente_id_conductor(self.app.d))
        en_ciudad = bool(v["ciudad"])
        avance = 0.0 if en_ciudad else _num(v["avance"] or "0", "Avance")
        return Conductor(id_, v["nombre"], v["documento"], v["telefono"], v["placa"], v["ciudad"],
                         "" if en_ciudad else v["t_origen"], "" if en_ciudad else v["t_destino"], avance, v["estado"],
                         e.activo if e else True)

    def op_agregar(self, o): return crud.agregar_conductor(self.app.d, o)
    def op_editar(self, o): return crud.editar_conductor(self.app.d, o)
    def op_estado(self, k, a): return crud.estado_conductor(self.app.d, k, a)
    def op_eliminar(self, k): return crud.eliminar_conductor(self.app.d, k)


class PestanaGrupos(PestanaCrud):
    titulo = "Grupos"
    campos = [("id", "Id", 7), ("nombre", "Nombre del grupo", 24), ("curso", "Curso", 34)]
    columnas = [("Id", 70), ("Nombre", 220), ("Curso", 300), ("Estado", 80)]

    def registros(self): return self.app.d.grupos
    def clave(self, o): return o.id
    def fila(self, o): return (o.id, o.nombre, o.curso, _texto_estado(o.activo))
    def a_form(self, o): return {"id": o.id, "nombre": o.nombre, "curso": o.curso}

    def construir(self, v, e):
        return Grupo(e.id if e else (v["id"].upper() or crud.siguiente_id_grupo(self.app.d)), v["nombre"], v["curso"],
                     e.activo if e else True)

    def op_agregar(self, o): return crud.agregar_grupo(self.app.d, o)
    def op_editar(self, o): return crud.editar_grupo(self.app.d, o)
    def op_estado(self, k, a): return crud.estado_grupo(self.app.d, k, a)
    def op_eliminar(self, k): return crud.eliminar_grupo(self.app.d, k)


class PestanaInvestigadores(PestanaCrud):
    titulo = "Investigadores"
    campos = [("id", "Id", 7), ("nombre", "Nombre completo", 26), ("iniciales", "Iniciales", 7), ("grupo", "Grupo", 8)]
    columnas = [("Id", 70), ("Nombre", 240), ("Iniciales", 80), ("Grupo", 80), ("Estado", 80)]

    def opciones(self, clave): return [g.id for g in self.app.d.grupos] if clave == "grupo" else None
    def registros(self): return self.app.d.investigadores
    def clave(self, o): return o.id
    def fila(self, o): return (o.id, o.nombre, o.iniciales, o.grupo, _texto_estado(o.activo))
    def a_form(self, o): return {"id": o.id, "nombre": o.nombre, "iniciales": o.iniciales, "grupo": o.grupo}

    def construir(self, v, e):
        return Investigador(e.id if e else (v["id"].upper() or crud.siguiente_id_investigador(self.app.d)), v["nombre"],
                            v["iniciales"].upper(), v["grupo"], e.activo if e else True)

    def op_agregar(self, o): return crud.agregar_investigador(self.app.d, o)
    def op_editar(self, o): return crud.editar_investigador(self.app.d, o)
    def op_estado(self, k, a): return crud.estado_investigador(self.app.d, k, a)
    def op_eliminar(self, k): return crud.eliminar_investigador(self.app.d, k)


# ===================================================================== rutas óptimas

# ===================================================================== estadísticas

class PestanaEstadisticas(ttk.Frame if tk else object):
    titulo = "Estadísticas"

    def __init__(self, app: "App") -> None:
        super().__init__(app.cuaderno, padding=8)
        self.app = app
        cols = ["Variable", "n", "Mín", "Q1", "Mediana", "Media", "Q3", "Máx", "Desv.", "CV %", "Moda"]
        self.tabla = ttk.Treeview(self, columns=cols, show="headings", height=12, selectmode="none")
        for c, a in zip(cols, (230, 40, 70, 70, 80, 80, 70, 80, 80, 60, 70)):
            self.tabla.heading(c, text=c)
            self.tabla.column(c, width=a, anchor="w" if c == "Variable" else "center")
        self.tabla.pack(fill="x")
        ttk.Label(self, text="Registros activos · desviación estándar muestral (n − 1) · cuartiles por interpolación lineal",
                  foreground="#666666").pack(anchor="w", pady=(2, 6))

        graficos = ttk.Frame(self)
        graficos.pack(fill="both", expand=True)
        graficos.columnconfigure((0, 1), weight=1, uniform="g")
        graficos.rowconfigure(1, weight=1)
        # histograma
        izq = ttk.Frame(graficos)
        izq.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        ttk.Label(izq, text="Histograma", font=("Segoe UI", 10, "bold")).pack(side="left")
        self.var_hist = tk.StringVar()
        self.c_hist = ttk.Combobox(izq, textvariable=self.var_hist, state="readonly", width=30)
        self.c_hist.pack(side="left", padx=6)
        self.intervalos = tk.IntVar(value=5)
        ttk.Spinbox(izq, from_=3, to=10, width=4, textvariable=self.intervalos, command=self.dibujar).pack(side="left")
        ttk.Label(izq, text="intervalos").pack(side="left", padx=3)
        self.lienzo_hist = tk.Canvas(graficos, background="white", highlightthickness=1, highlightbackground="#cccccc")
        self.lienzo_hist.grid(row=1, column=0, sticky="nsew", padx=(0, 6))
        # barras
        der = ttk.Frame(graficos)
        der.grid(row=0, column=1, sticky="ew", padx=(6, 0))
        ttk.Label(der, text="Diagrama de barras", font=("Segoe UI", 10, "bold")).pack(side="left")
        self.var_barras = tk.StringVar()
        self.c_barras = ttk.Combobox(der, textvariable=self.var_barras, state="readonly", width=30)
        self.c_barras.pack(side="left", padx=6)
        self.lienzo_barras = tk.Canvas(graficos, background="white", highlightthickness=1, highlightbackground="#cccccc")
        self.lienzo_barras.grid(row=1, column=1, sticky="nsew", padx=(6, 0))
        for w in (self.c_hist, self.c_barras):
            w.bind("<<ComboboxSelected>>", lambda _e: self.dibujar())
        for lienzo in (self.lienzo_hist, self.lienzo_barras):
            lienzo.bind("<Configure>", lambda _e: self.dibujar())

    def refrescar(self) -> None:
        d = self.app.d
        self.tabla.delete(*self.tabla.get_children())
        for f, v in zip(tabla_descriptiva(d), variables(d)):      # mismo orden: v da los decimales de cada variable
            sep = "" if "año" in f["Variable"] else ","

            def n(x, k=v.decimales):
                return "-" if x is None or f["n"] == 0 else f"{x:{sep}.{k}f}"
            self.tabla.insert("", "end", values=(f["Variable"], f["n"], n(f["Mín"]), n(f["Q1"]), n(f["Mediana"]), n(f["Media"]),
                                                 n(f["Q3"]), n(f["Máx"]), n(f["Desv."], v.decimales + 1),
                                                 n(f["CV %"], 1) if f["n"] else "-", n(f["Moda"])))
        nombres = [v.nombre for v in variables(d) if v.valores]
        self.c_hist["values"] = nombres
        if self.var_hist.get() not in nombres:
            self.var_hist.set(nombres[0] if nombres else "")
        cats = [k for k, v in categorias(d).items() if v]
        self.c_barras["values"] = cats
        if self.var_barras.get() not in cats:
            self.var_barras.set(cats[0] if cats else "")
        self.dibujar()

    def dibujar(self) -> None:
        d = self.app.d
        v = next((x for x in variables(d) if x.nombre == self.var_hist.get() and x.valores), None)
        if v is None:
            dibujar_barras(self.lienzo_hist, [], [])
        else:
            try:
                bins = histograma(v.valores, max(3, min(10, int(self.intervalos.get()))))
            except (ValueError, tk.TclError):
                bins = histograma(v.valores, 5)
            dibujar_barras(self.lienzo_hist, [f"{i.desde:.{v.decimales}f}-{i.hasta:.{v.decimales}f}" for i in bins],
                           [float(i.cuenta) for i in bins], AZUL)
        cats = categorias(d).get(self.var_barras.get(), [])
        if cats:
            fr = frecuencias(cats)
            dibujar_barras(self.lienzo_barras, [f.valor for f in fr], [float(f.cuenta) for f in fr], NARANJA,
                           [f"{f.cuenta} ({f.porcentaje:.0f}%)" for f in fr])
        else:
            dibujar_barras(self.lienzo_barras, [], [])


# ===================================================================== mapa y persistencia

# ===================================================================== interfaz estilo app de macOS
# Todo el dibujo (incluido el mapa de Colombia) se hace con Canvas de Tkinter: sin internet, sin navegador y sin librerías.

class T:
    """Colores de la interfaz (claro, al estilo macOS)."""
    FONDO, LATERAL, TARJETA, LINEA, SOMBRA = "#F5F6F8", "#EDEFF3", "#FFFFFF", "#E3E6EB", "#E4E7EC"
    TEXTO, SUAVE, TENUE = "#111827", "#5B6472", "#626B7A"          # contraste mínimo 4.5:1 sobre todos los fondos
    ACENTO, ACENTO_OSC, ACENTO_CLARO = "#0A6CE8", "#0857BA", "#E5F0FF"
    OK, AVISO, PELIGRO = "#30B455", "#FF9F0A", "#E5382F"
    HUD, HUD_TEXTO = "#1C1C1E", "#FFFFFF"


COLOR_OPCION = {"rapida": "#0A6CE8", "corta": "#AF52DE", "economica": "#30B455"}
NOMBRE_OPCION = {"rapida": "Más rápida", "corta": "Más corta", "economica": "Más económica"}
COLOR_ESTADO_COND = {"en_ruta": "#0A6CE8", "disponible": "#30B455", "descanso": "#8E8E93"}
TEXTO_ESTADO_COND = {"en_ruta": "En ruta", "disponible": "Disponible", "descanso": "Descansando"}

MAPA_CLARO = {"mar": "#B9D7EE", "otros": "#E6E3DB", "tierra": "#F7F5EF", "borde": "#BDB8A8", "red": "#C4C4CC",
              "ciudad": "#FFFFFF", "ciudad_borde": "#6E6E73", "texto": "#3A3A3C", "halo": "#FFFFFF",
              "pais": "#B0ABA0", "agua": "#7FA6C6"}
MAPA_OSCURO = {"mar": "#0C1722", "otros": "#1A222C", "tierra": "#27323F", "borde": "#3D4B5C", "red": "#4A5868",
               "ciudad": "#27323F", "ciudad_borde": "#9AA7B5", "texto": "#DCE3EA", "halo": "#0C1722",
               "pais": "#55626F", "agua": "#3F5B75"}

# Contornos simplificados (lat, lon) de Colombia y sus vecinos, a partir de Natural Earth (dominio público, escala 1:50 millones).
# Solo son el dibujo de fondo: las ciudades usan sus coordenadas reales.
COLOMBIA = [(11.86, -71.32), (11.67, -71.96), (11.2, -72.25), (11.11, -72.45), (10.84, -72.69), (10.49, -72.87), (9.79, -73.01), (9.19, -73.37), (9.17, -73.34), (9.19, -73.19), (9.26, -73.06), (9.24, -73.01), (9.13, -72.96), (9.11, -72.8), (8.63, -72.67), (8.38, -72.42), (8.29, -72.39), (8.09, -72.36), (7.97, -72.45), (7.52, -72.47), (7.42, -72.39), (7.37, -72.21), (7.1, -72.08), (7.03, -72.01), (6.99, -71.89), (7.03, -71.62), (6.99, -71.13), (7.09, -70.74), (6.97, -70.39), (6.95, -70.13), (6.12, -69.43), (6.15, -69.36), (6.1, -69.27), (6.18, -69.09), (6.2, -68.94), (6.16, -68.47), (6.24, -67.94), (6.29, -67.86), (6.24, -67.57), (6.18, -67.48), (6.03, -67.44), (5.93, -67.47), (5.83, -67.58), (5.56, -67.64), (5.27, -67.83), (5.13, -67.8), (4.51, -67.86), (3.86, -67.66), (3.42, -67.31), (3.32, -67.35), (2.89, -67.83), (2.79, -67.86), (2.83, -67.77), (2.79, -67.62), (2.69, -67.57), (2.39, -67.21), (2.27, -67.22), (2.05, -67.11), (2.0, -67.13), (1.36, -66.88), (1.22, -66.88), (1.19, -67.08), (1.7, -67.12), (2.12, -67.4), (2.07, -67.56), (1.79, -67.81), (1.75, -67.94), (1.79, -68.03), (1.96, -68.13), (1.99, -68.19), (1.85, -68.26), (1.72, -68.18), (1.72, -69.32), (1.77, -69.54), (1.71, -69.85), (1.06, -69.85), (1.05, -69.31), (0.86, -69.16), (0.66, -69.15), (0.63, -69.28), (0.73, -69.47), (0.61, -69.81), (0.58, -70.05), (-0.14, -70.07), (-0.32, -69.92), (-0.51, -69.63), (-0.64, -69.59), (-0.76, -69.61), (-0.92, -69.54), (-1.0, -69.45), (-1.2, -69.4), (-4.24, -69.97), (-4.05, -70.17), (-3.88, -70.24), (-3.81, -70.34), (-3.87, -70.53), (-3.78, -70.73), (-2.75, -70.07), (-2.66, -70.1), (-2.41, -70.65), (-2.21, -70.97), (-2.25, -71.11), (-2.31, -71.2), (-2.33, -71.4), (-2.15, -71.75), (-2.33, -71.98), (-2.4, -72.22), (-2.43, -72.4), (-2.35, -72.62), (-2.4, -72.81), (-2.39, -72.94), (-2.28, -73.15), (-2.21, -73.17), (-2.08, -73.13), (-1.83, -73.2), (-1.79, -73.22), (-1.78, -73.35), (-1.69, -73.5), (-1.45, -73.52), (-1.25, -73.66), (-1.2, -73.86), (-1.03, -74.05), (-0.97, -74.25), (-0.85, -74.33), (-0.58, -74.42), (-0.37, -74.62), (-0.3, -74.75), (-0.2, -74.8), (-0.19, -74.94), (-0.05, -75.14), (-0.04, -75.22), (-0.11, -75.28), (0.06, -75.62), (0.09, -75.78), (0.35, -76.07), (0.44, -76.27), (0.41, -76.39), (0.26, -76.43), (0.23, -76.5), (0.27, -76.73), (0.25, -76.83), (0.35, -77.11), (0.39, -77.4), (0.64, -77.47), (0.72, -77.65), (0.84, -77.7), (0.82, -77.83), (1.05, -78.31), (1.28, -78.68), (1.52, -78.89), (1.62, -79.03), (1.75, -78.96), (1.85, -78.79), (1.77, -78.58), (1.92, -78.55), (2.06, -78.63), (2.36, -78.59), (2.48, -78.42), (2.46, -78.34), (2.51, -78.3), (2.51, -78.07), (2.73, -77.88), (2.72, -77.81), (2.88, -77.67), (3.04, -77.69), (3.08, -77.56), (3.34, -77.42), (3.35, -77.36), (3.48, -77.32), (3.91, -77.08), (3.86, -77.17), (3.89, -77.26), (4.04, -77.25), (4.06, -77.28), (3.94, -77.36), (4.06, -77.43), (4.25, -77.41), (4.21, -77.52), (4.26, -77.52), (4.4, -77.35), (4.72, -77.29), (4.84, -77.34), (5.32, -77.37), (5.42, -77.4), (5.54, -77.53), (5.68, -77.33), (5.78, -77.25), (6.18, -77.47), (6.29, -77.47), (6.28, -77.4), (6.58, -77.37), (6.69, -77.44), (6.69, -77.53), (7.14, -77.8), (7.23, -77.9), (7.44, -77.83), (7.54, -77.74), (7.7, -77.76), (7.69, -77.71), (7.54, -77.59), (7.57, -77.54), (7.71, -77.35), (7.84, -77.35), (7.97, -77.2), (8.43, -77.41), (8.5, -77.48), (8.64, -77.39), (8.64, -77.34), (8.49, -77.26), (8.4, -77.13), (8.09, -76.85), (8.03, -76.91), (7.94, -76.9), (7.93, -76.79), (8.0, -76.74), (8.31, -76.77), (8.46, -76.82), (8.57, -76.92), (8.99, -76.28), (9.27, -76.14), (9.37, -76.03), (9.43, -75.91), (9.42, -75.76), (9.45, -75.64), (9.54, -75.6), (9.73, -75.68), (9.99, -75.59), (10.13, -75.6), (10.21, -75.54), (10.24, -75.56), (10.14, -75.71), (10.33, -75.55), (10.61, -75.45), (11.11, -74.84), (10.99, -74.45), (11.0, -74.33), (10.93, -74.49), (10.86, -74.52), (10.77, -74.4), (11.11, -74.22), (11.27, -74.2), (11.32, -74.14), (11.34, -74.06), (11.27, -73.68), (11.3, -73.31), (11.71, -72.72), (11.89, -72.28), (12.06, -72.17), (12.19, -72.14), (12.24, -71.97), (12.31, -71.92), (12.42, -71.72), (12.43, -71.49), (12.34, -71.26), (12.16, -71.16), (12.05, -71.14), (11.86, -71.32)]
_VENEZUELA = [(8.55, -60.02), (8.25, -59.85), (8.05, -60.03), (7.81, -60.51), (7.54, -60.72), (7.21, -60.63), (7.15, -60.34), (7.0, -60.35), (6.77, -60.72), (6.7, -61.15), (6.59, -61.2), (6.21, -61.13), (5.94, -61.39), (5.16, -60.67), (4.89, -60.63), (4.54, -61.0), (4.52, -61.28), (4.29, -61.55), (4.1, -62.15), (4.16, -62.41), (4.02, -62.71), (3.67, -62.77), (3.59, -62.86), (3.59, -62.97), (3.94, -63.34), (3.93, -64.02), (4.13, -64.19), (4.14, -64.58), (4.28, -64.79), (4.01, -64.67), (3.59, -64.22), (3.21, -64.22), (2.67, -64.01), (2.5, -64.05), (2.41, -63.39), (2.22, -63.39), (1.93, -64.01), (1.53, -64.2), (1.16, -65.03), (0.69, -65.56), (0.84, -65.52), (0.97, -65.64), (0.75, -66.3), (1.22, -66.88), (2.39, -67.21), (2.79, -67.62), (2.79, -67.86), (3.42, -67.31), (3.86, -67.66), (4.51, -67.86), (5.27, -67.83), (5.93, -67.47), (6.18, -67.48), (6.29, -67.86), (6.16, -68.47), (6.12, -69.43), (6.95, -70.13), (7.09, -70.74), (6.99, -71.13), (7.03, -72.01), (7.37, -72.21), (7.52, -72.47), (8.29, -72.39), (8.63, -72.67), (9.11, -72.8), (9.26, -73.06), (9.19, -73.37), (9.79, -73.01), (10.49, -72.87), (10.84, -72.69), (11.11, -72.45), (11.2, -72.25), (11.67, -71.96), (11.86, -71.32), (11.57, -71.96), (11.19, -71.83), (11.01, -71.64), (10.99, -71.73), (10.66, -71.59), (9.82, -72.11), (9.34, -71.76), (9.07, -71.69), (9.16, -71.24), (9.35, -71.09), (9.71, -71.05), (10.53, -71.49), (10.78, -71.55), (10.96, -71.47), (11.37, -70.23), (11.52, -70.1), (11.47, -69.81), (11.67, -69.82), (11.62, -70.19), (11.89, -70.29), (12.1, -70.2), (12.18, -70.0), (12.05, -69.86), (11.48, -69.63), (11.52, -69.23), (11.43, -68.83), (11.16, -68.4), (10.88, -68.27), (10.69, -68.3), (10.49, -68.14), (10.63, -66.25), (10.26, -65.85), (10.07, -65.13), (10.1, -64.85), (10.46, -64.19), (10.5, -63.73), (10.54, -64.25), (10.63, -64.3), (10.74, -61.88), (10.55, -62.38), (10.53, -62.91), (10.29, -62.69), (10.06, -62.74), (10.2, -62.55), (9.78, -62.32), (9.88, -62.22), (9.82, -62.15), (9.98, -62.16), (9.97, -62.08), (9.63, -61.74), (9.81, -61.77), (9.89, -61.59), (9.63, -61.31), (9.56, -61.01), (9.36, -60.79), (9.15, -61.02), (8.6, -61.25), (8.6, -61.62), (8.41, -61.3), (8.59, -60.8), (8.55, -60.48), (8.63, -60.34), (8.55, -60.02)]
_BRASIL = [(1.22, -66.88), (0.77, -66.35), (0.98, -65.68), (0.69, -65.47), (1.11, -65.1), (1.53, -64.2), (1.93, -64.01), (2.16, -63.43), (2.41, -63.39), (2.5, -64.05), (3.59, -64.22), (4.28, -64.79), (3.93, -64.02), (3.94, -63.34), (3.59, -62.86), (4.02, -62.71), (4.54, -61.0), (4.89, -60.63), (5.22, -60.65), (5.24, -60.14), (5.08, -59.99), (4.53, -60.15), (4.38, -59.7), (3.93, -59.55), (3.59, -59.85), (2.69, -59.99), (1.75, -59.67), (1.2, -58.86), (1.28, -58.51), (1.59, -58.34), (1.52, -58.03), (2.01, -57.12), (1.86, -55.96), (2.26, -56.14), (2.52, -55.96), (2.41, -55.73), (2.6, -54.98), (2.12, -54.13), (2.35, -53.77), (2.18, -52.97), (4.31, -51.46), (4.09, -51.22), (2.13, -50.71), (1.83, -50.46), (1.66, -49.96), (1.16, -49.9), (0.22, -50.76), (-0.09, -51.28), (-1.37, -51.98), (-1.55, -52.66), (-1.59, -51.95), (-0.94, -50.9), (-1.76, -50.69), (-2.02, -50.4), (-1.73, -49.31), (-2.66, -49.64), (-1.92, -49.21), (-1.49, -48.71), (-1.61, -48.46), (-1.48, -48.35), (-1.15, -48.45), (-0.74, -48.12), (-0.65, -47.27), (-1.36, -45.46), (-1.72, -45.33), (-1.47, -45.08), (-1.75, -44.65), (-2.05, -44.54), (-2.27, -44.76), (-2.37, -44.66), (-2.17, -44.44), (-2.37, -44.38), (-3.21, -44.72), (-2.47, -44.23), (-2.81, -44.19), (-2.38, -43.38), (-2.92, -41.48), (-2.86, -39.97), (-3.72, -38.48), (-4.91, -37.17), (-5.13, -35.55), (-5.57, -35.23), (-7.29, -34.8), (-8.41, -34.97), (-9.54, -35.6), (-11.25, -37.36), (-12.1, -37.69), (-12.84, -38.24), (-12.96, -38.5), (-12.62, -38.69), (-12.79, -38.85), (-13.59, -39.09), (-15.86, -38.88), (-17.18, -39.2), (-17.7, -39.15), (-18.25, -39.65), (-19.57, -39.78), (-21.24, -40.95), (-22.0, -41.0), (-22.31, -41.71), (-22.95, -42.04), (-22.97, -42.96), (-22.73, -43.15), (-22.99, -43.22), (-23.05, -44.64), (-23.27, -44.57), (-23.8, -45.46), (-23.8, -45.97), (-24.24, -46.87), (-25.04, -47.99), (-25.42, -48.2), (-25.27, -48.4), (-25.44, -48.48), (-25.37, -48.73), (-25.6, -48.4), (-25.84, -48.67), (-26.27, -48.75), (-27.2, -48.55), (-28.57, -48.8), (-29.36, -49.75), (-31.26, -50.92), (-32.12, -52.04), (-31.83, -52.06), (-31.48, -51.27), (-30.44, -50.58), (-30.25, -50.56), (-30.37, -51.02), (-30.04, -51.3), (-30.36, -51.16), (-30.75, -51.28), (-31.38, -51.97), (-31.89, -52.19), (-32.17, -52.13), (-33.14, -52.65), (-33.74, -53.37), (-33.66, -53.53), (-33.17, -53.53), (-32.74, -53.13), (-32.06, -53.76), (-31.28, -55.17), (-30.85, -55.6), (-31.08, -56.01), (-30.78, -56.05), (-30.11, -56.83), (-30.28, -57.21), (-30.19, -57.61), (-28.37, -55.89), (-28.38, -55.69), (-28.2, -55.73), (-27.55, -54.83), (-27.12, -53.84), (-26.23, -53.67), (-25.58, -54.01), (-25.58, -54.62), (-24.05, -54.24), (-23.81, -54.62), (-23.95, -55.42), (-22.35, -55.8), (-22.08, -56.45), (-22.27, -56.94), (-22.05, -57.99), (-21.0, -57.83), (-20.16, -58.16), (-19.98, -57.86), (-19.75, -58.13), (-18.21, -57.5), (-17.51, -57.83), (-17.23, -58.4), (-16.28, -58.35), (-16.27, -60.18), (-15.48, -60.24), (-15.1, -60.58), (-15.09, -60.27), (-13.79, -60.51), (-13.49, -61.08), (-13.53, -61.79), (-13.16, -62.12), (-13.0, -62.77), (-12.67, -63.07), (-12.44, -64.42), (-11.97, -64.99), (-11.25, -65.39), (-9.71, -65.4), (-9.9, -66.58), (-11.11, -68.62), (-10.96, -69.23), (-11.01, -70.64), (-9.44, -70.54), (-9.97, -71.24), (-10.0, -72.18), (-9.51, -72.38), (-9.41, -73.21), (-8.99, -72.97), (-7.56, -74.0), (-7.31, -73.72), (-6.91, -73.76), (-6.47, -73.14), (-6.1, -73.24), (-5.12, -72.89), (-4.5, -71.84), (-4.17, -70.8), (-4.3, -69.97), (-1.2, -69.4), (-0.51, -69.63), (-0.14, -70.07), (0.58, -70.05), (0.66, -69.15), (1.05, -69.31), (1.06, -69.85), (1.71, -69.85), (1.72, -68.18), (1.99, -68.19), (1.75, -67.94), (2.12, -67.4), (1.7, -67.12), (1.19, -67.08), (1.22, -66.88)]
_PERU = [(-4.24, -69.97), (-4.33, -70.05), (-4.15, -70.41), (-4.17, -70.8), (-4.35, -70.97), (-4.5, -71.84), (-5.12, -72.89), (-6.1, -73.24), (-6.47, -73.14), (-6.91, -73.76), (-7.31, -73.72), (-7.38, -73.96), (-7.56, -74.0), (-8.99, -72.97), (-9.41, -73.21), (-9.51, -72.38), (-10.0, -72.18), (-9.97, -71.24), (-9.44, -70.54), (-11.01, -70.64), (-10.95, -69.58), (-12.5, -68.69), (-12.88, -68.98), (-13.68, -69.07), (-14.17, -68.87), (-14.79, -69.36), (-15.24, -69.17), (-15.64, -69.42), (-16.15, -69.22), (-16.34, -68.84), (-17.2, -69.62), (-17.51, -69.51), (-17.7, -69.85), (-18.21, -69.93), (-18.35, -70.42), (-17.68, -71.34), (-17.29, -71.53), (-15.41, -75.1), (-14.63, -75.93), (-13.86, -76.38), (-13.37, -76.22), (-12.06, -77.15), (-11.66, -77.22), (-11.29, -77.63), (-8.62, -78.76), (-6.77, -80.0), (-6.06, -81.14), (-5.88, -81.16), (-5.84, -80.93), (-5.63, -80.88), (-4.67, -81.34), (-4.23, -81.23), (-3.39, -80.33), (-3.88, -80.18), (-4.01, -80.49), (-4.21, -80.35), (-4.43, -80.48), (-4.3, -80.14), (-4.46, -79.64), (-4.93, -79.33), (-4.97, -79.03), (-4.56, -78.69), (-3.4, -78.34), (-3.46, -78.16), (-2.98, -77.86), (-2.56, -76.68), (-1.53, -75.57), (-0.92, -75.41), (-0.95, -75.25), (-0.59, -75.26), (-0.12, -75.63), (-0.04, -75.22), (-0.37, -74.62), (-0.97, -74.25), (-1.25, -73.66), (-1.69, -73.5), (-1.83, -73.2), (-2.28, -73.15), (-2.39, -72.94), (-2.4, -72.22), (-2.15, -71.75), (-2.33, -71.4), (-2.21, -70.97), (-2.66, -70.1), (-3.78, -70.73), (-3.81, -70.34), (-4.24, -69.97)]
_ECUADOR = [(-0.11, -75.28), (-0.12, -75.63), (-0.59, -75.26), (-0.95, -75.25), (-0.92, -75.41), (-1.53, -75.57), (-2.13, -76.09), (-2.56, -76.68), (-2.98, -77.86), (-3.35, -78.18), (-3.46, -78.16), (-3.4, -78.34), (-3.78, -78.42), (-4.33, -78.68), (-4.56, -78.69), (-4.71, -78.91), (-4.86, -78.92), (-4.97, -79.03), (-4.93, -79.33), (-4.54, -79.52), (-4.46, -79.64), (-4.48, -79.8), (-4.3, -80.14), (-4.46, -80.38), (-4.43, -80.48), (-4.21, -80.35), (-4.17, -80.49), (-4.01, -80.49), (-4.0, -80.3), (-3.88, -80.18), (-3.39, -80.33), (-3.16, -79.96), (-2.58, -79.73), (-2.07, -79.84), (-2.55, -79.93), (-2.56, -80.03), (-2.35, -80.01), (-2.71, -80.28), (-2.27, -80.93), (-2.19, -80.96), (-2.08, -80.77), (-1.94, -80.76), (-1.63, -80.83), (-1.38, -80.8), (-1.08, -80.9), (-0.97, -80.84), (-0.85, -80.55), (-0.58, -80.45), (-0.62, -80.28), (-0.58, -80.39), (-0.37, -80.48), (0.15, -80.05), (0.79, -80.09), (0.83, -80.04), (1.21, -78.9), (1.3, -78.83), (1.46, -78.86), (0.97, -78.18), (0.84, -77.7), (0.72, -77.65), (0.64, -77.47), (0.39, -77.4), (0.23, -76.5), (0.41, -76.39), (0.44, -76.27), (0.09, -75.78), (-0.11, -75.28)]
_PANAMA = [(8.66, -77.37), (8.5, -77.48), (7.97, -77.2), (7.84, -77.35), (7.71, -77.35), (7.57, -77.54), (7.7, -77.76), (7.54, -77.74), (7.23, -77.9), (7.54, -78.17), (8.06, -78.42), (8.09, -78.29), (8.25, -78.28), (8.39, -78.14), (8.13, -77.76), (8.32, -78.01), (8.5, -78.1), (8.4, -78.22), (8.51, -78.4), (8.36, -78.41), (8.63, -78.51), (9.0, -79.09), (8.97, -79.51), (8.85, -79.69), (8.64, -79.82), (8.6, -79.75), (8.21, -80.46), (8.08, -80.46), (7.67, -80.08), (7.5, -80.01), (7.23, -80.67), (7.28, -80.9), (7.9, -81.06), (7.62, -81.27), (7.72, -81.5), (8.14, -81.73), (8.2, -82.16), (8.31, -82.23), (8.32, -82.68), (8.25, -82.87), (8.07, -82.88), (8.34, -83.03), (8.45, -82.86), (8.74, -82.92), (8.92, -82.73), (9.06, -82.94), (9.45, -82.94), (9.59, -82.8), (9.51, -82.64), (9.58, -82.56), (9.43, -82.37), (9.21, -82.34), (9.19, -82.19), (9.03, -82.24), (8.94, -82.08), (8.96, -81.78), (9.14, -81.89), (8.83, -81.55), (8.78, -81.36), (8.89, -80.84), (9.08, -80.55), (9.21, -80.13), (9.6, -79.58), (9.54, -79.11), (9.43, -78.93), (9.41, -78.5), (9.24, -78.08), (8.66, -77.37)]
VECINOS = [_VENEZUELA, _BRASIL, _PERU, _ECUADOR, _PANAMA]
PAISES = [("VENEZUELA", 7.6, -66.6), ("BRASIL", -0.5, -67.2), ("PERÚ", -4.0, -73.3), ("ECUADOR", -1.2, -78.0), ("PANAMÁ", 8.5, -80.0),
          ("Mar Caribe", 12.6, -75.8), ("Océano Pacífico", 4.6, -79.5)]
LIMITES = (-4.5, 13.2, -80.5, -66.0)   # lat mín, lat máx, lon mín, lon máx

ESCALA = 1.0
_FAMILIA = "TkDefaultFont"


def px(n: float) -> int:
    return max(1, int(round(n * ESCALA)))


def F(tam: float, negrita: bool = False) -> tuple:
    return (_FAMILIA, -px(tam), "bold") if negrita else (_FAMILIA, -px(tam))


def mezclar(c1: str, c2: str, t: float) -> str:
    """Color intermedio entre c1 y c2 (t=0 -> c1, t=1 -> c2)."""
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{int(round(x + (y - x) * t)):02X}" for x, y in zip(a, b))


def _tiene_foco(w: "tk.Misc") -> bool:
    try:
        return str(w.tk.call("focus")) == str(w)       # focus_get() falla cuando el foco está en una lista desplegable
    except tk.TclError:
        return False


def oscuro(color: str) -> str:
    """Versión oscura de un color de acento: para texto sobre su tinte claro (contraste mínimo 4.5:1)."""
    return mezclar(color, "#000000", .42)


def rrect(c: "tk.Canvas", x1: float, y1: float, x2: float, y2: float, r: float, **kw) -> int:
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    p = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return c.create_polygon(p, smooth=True, **kw)


def preparar_tema(raiz: "tk.Tk") -> None:
    """Elige la tipografía del sistema y deja los widgets ttk con aspecto de macOS."""
    global ESCALA, _FAMILIA
    ESCALA = 1.0 if sys.platform == "darwin" else max(1.0, float(raiz.tk.call("tk", "scaling")) / (96 / 72))
    libres = set(tkfont.families(raiz))
    for f in ("SF Pro Text", ".AppleSystemUIFont", "Helvetica Neue", "Segoe UI Variable Text", "Segoe UI", "Inter",
              "Noto Sans", "DejaVu Sans", "Arial"):
        if f in libres:
            _FAMILIA = f
            break
    raiz.configure(background=T.FONDO)
    e = ttk.Style(raiz)
    e.theme_use("clam")
    e.configure(".", font=F(13), background=T.FONDO, foreground=T.TEXTO, bordercolor=T.LINEA, lightcolor=T.TARJETA,
                darkcolor=T.TARJETA, focuscolor=T.ACENTO, troughcolor=T.FONDO)
    e.configure("TFrame", background=T.FONDO)
    e.configure("TLabel", background=T.FONDO, foreground=T.TEXTO)
    e.configure("TButton", padding=(px(12), px(6)), background=T.TARJETA, foreground=T.TEXTO, relief="flat",
                bordercolor=T.LINEA, borderwidth=1, focusthickness=0)
    e.map("TButton", background=[("active", "#EDEDF2"), ("pressed", "#E2E2E8")])
    e.configure("TEntry", fieldbackground=T.TARJETA, padding=px(6), bordercolor=T.LINEA, lightcolor=T.LINEA, darkcolor=T.LINEA)
    e.map("TEntry", bordercolor=[("focus", T.ACENTO)], lightcolor=[("focus", T.ACENTO)], darkcolor=[("focus", T.ACENTO)])
    e.configure("TCombobox", fieldbackground=T.TARJETA, background=T.TARJETA, padding=px(6), arrowsize=px(14),
                bordercolor=T.LINEA, lightcolor=T.LINEA, darkcolor=T.LINEA, selectbackground=T.TARJETA, selectforeground=T.TEXTO,
                arrowcolor=T.SUAVE)
    e.map("TCombobox", fieldbackground=[("readonly", T.TARJETA)], bordercolor=[("focus", T.ACENTO)],
          lightcolor=[("focus", T.ACENTO)], darkcolor=[("focus", T.ACENTO)])
    e.configure("Treeview", rowheight=px(30), background=T.TARJETA, fieldbackground=T.TARJETA, borderwidth=0,
                font=F(13), foreground=T.TEXTO)
    e.map("Treeview", background=[("selected", T.ACENTO)], foreground=[("selected", "#FFFFFF")])
    e.configure("Treeview.Heading", background="#F0F0F5", foreground=T.SUAVE, relief="flat", padding=px(7),
                font=F(12, True), borderwidth=0)
    e.map("Treeview.Heading", background=[("active", "#E8E8EE")])
    e.configure("TNotebook", background=T.FONDO, borderwidth=0, tabmargins=(0, 0, 0, 0))
    e.configure("TNotebook.Tab", padding=(px(14), px(8)), background=T.FONDO, foreground=T.SUAVE, borderwidth=0, font=F(13))
    e.map("TNotebook.Tab", background=[("selected", T.TARJETA)], foreground=[("selected", T.ACENTO)])
    e.configure("Vertical.TScrollbar", background="#C9C9D0", troughcolor=T.FONDO, bordercolor=T.FONDO,
                arrowsize=px(1), relief="flat", gripcount=0, width=px(9))
    e.map("Vertical.TScrollbar", background=[("active", "#A9A9B2")])
    e.configure("TCheckbutton", background=T.FONDO, font=F(13))
    e.configure("TSpinbox", padding=px(4), arrowsize=px(12))
    raiz.option_add("*TCombobox*Listbox.font", F(13))
    raiz.option_add("*TCombobox*Listbox.selectBackground", T.ACENTO)


# ===================================================================== widgets propios

class Boton(_Lienzo):
    """Botón redondeado. primario=True lo pinta con el color de acento."""

    def __init__(self, master, texto: str, comando, primario: bool = False, ancho: int | None = None, alto: int = 36,
                 fondo: str = T.TARJETA, peligro: bool = False, tam: float = 13, suave: bool = False) -> None:
        self.alto = px(alto)
        self.texto, self.comando, self.primario, self.peligro, self.suave = texto, comando, primario, peligro, suave
        self.fuente = F(tam, True)
        ancho_px = px(ancho) if ancho else tkfont.Font(font=self.fuente).measure(texto) + px(30)
        super().__init__(master, width=ancho_px, height=self.alto, bg=fondo, highlightthickness=0, bd=0, cursor="hand2")
        self.estado, self.activo = "normal", True
        self.bind("<Configure>", lambda _e: self._dibujar())
        self.bind("<Enter>", lambda _e: self._cambiar("hover"))
        self.bind("<Leave>", lambda _e: self._cambiar("normal"))
        self.bind("<ButtonPress-1>", lambda _e: self._cambiar("presionado"))
        self.bind("<ButtonRelease-1>", self._soltar)
        self.config(takefocus=1)
        self.bind("<FocusIn>", lambda _e: self._dibujar())
        self.bind("<FocusOut>", lambda _e: self._dibujar())
        for tecla in ("<Return>", "<space>"):
            self.bind(tecla, lambda _e: self.comando() if self.activo and self.comando else None)

    def _cambiar(self, estado: str) -> None:
        self.estado = estado
        self._dibujar()

    def _soltar(self, e) -> None:
        dentro = 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height()
        self._cambiar("hover" if dentro else "normal")
        if dentro and self.activo and self.comando:
            self.comando()

    def poner(self, texto: str) -> None:
        self.texto = texto
        self._dibujar()

    def _colores(self) -> tuple[str, str, str]:
        if not self.activo:
            return "#E9E9EE", "#E9E9EE", T.TENUE
        if self.primario:
            base = T.PELIGRO if self.peligro else T.ACENTO
            fondo = {"normal": base, "hover": mezclar(base, "#000000", .10), "presionado": mezclar(base, "#000000", .22)}[self.estado]
            return fondo, fondo, "#FFFFFF"
        fondo = {"normal": "#FFFFFF" if not self.suave else "#ECECF1", "hover": "#F0F0F5", "presionado": "#E4E4EA"}[self.estado]
        return fondo, (fondo if self.suave else T.LINEA), (T.PELIGRO if self.peligro else (T.TEXTO if not self.suave else T.ACENTO_OSC))

    def _dibujar(self) -> None:
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 4:
            return
        fondo, borde, texto = self._colores()
        rrect(self, 1, 1, w - 1, h - 1, px(9), fill=fondo, outline=borde)
        self.create_text(w / 2, h / 2, text=self.texto, fill=texto, font=self.fuente)
        if _tiene_foco(self):       # anillo de foco para quien navega con el teclado
            rrect(self, 1, 1, w - 1, h - 1, px(9), fill="", outline=T.ACENTO_OSC, width=px(2.5))

    def habilitar(self, si: bool) -> None:
        self.activo = si
        self.config(cursor="hand2" if si else "arrow")
        self._dibujar()


class Etiqueta(_Lienzo):
    """Pastilla de color (chip) con texto corto."""

    def __init__(self, master, texto: str, color: str, fondo: str = T.TARJETA, tam: float = 11) -> None:
        f = F(tam, True)
        w = tkfont.Font(font=f).measure(texto) + px(16)
        h = px(tam + 10)
        super().__init__(master, width=w, height=h, bg=fondo, highlightthickness=0, bd=0)
        rrect(self, 0, 0, w - 1, h - 1, h / 2, fill=mezclar(color, "#FFFFFF", .86), outline="")
        self.create_text(w / 2, h / 2, text=texto, fill=oscuro(color), font=f)


class Desplazable(_Marco):
    """Contenedor con desplazamiento vertical (rueda del ratón)."""

    def __init__(self, master, fondo: str = T.FONDO) -> None:
        super().__init__(master, bg=fondo)
        self.lienzo = tk.Canvas(self, bg=fondo, highlightthickness=0, bd=0)
        self.barra = ttk.Scrollbar(self, orient="vertical", command=self.lienzo.yview)
        self.lienzo.configure(yscrollcommand=self._barra)
        self.lienzo.pack(side="left", fill="both", expand=True)
        self.interior = tk.Frame(self.lienzo, bg=fondo)
        self._ventana = self.lienzo.create_window(0, 0, window=self.interior, anchor="nw")
        self.interior.bind("<Configure>", lambda _e: self.lienzo.configure(scrollregion=self.lienzo.bbox("all")))
        self.lienzo.bind("<Configure>", lambda e: self.lienzo.itemconfigure(self._ventana, width=e.width))
        self.bind("<Enter>", self._entrar)
        self.bind("<Leave>", self._salir)

    def _barra(self, a, b) -> None:
        self.barra.set(a, b)
        if float(a) <= 0.0 and float(b) >= 1.0:
            self.barra.pack_forget()
        elif not self.barra.winfo_ismapped():
            self.barra.pack(side="right", fill="y", before=self.lienzo)

    def _entrar(self, _e) -> None:
        self.bind_all("<MouseWheel>", self._rueda)
        self.bind_all("<Button-4>", self._rueda)
        self.bind_all("<Button-5>", self._rueda)

    def _salir(self, e) -> None:
        if self.winfo_containing(e.x_root, e.y_root) is None or not str(self.winfo_containing(e.x_root, e.y_root)).startswith(str(self)):
            for s in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                self.unbind_all(s)

    def _rueda(self, e) -> None:
        if self.interior.winfo_height() <= self.lienzo.winfo_height():
            return
        paso = -1 if (e.num == 4 or getattr(e, "delta", 0) > 0) else 1
        self.lienzo.yview_scroll(paso * 2, "units")

    def arriba(self) -> None:
        self.lienzo.yview_moveto(0)


class CiudadBox(_Combo):
    """Lista desplegable que filtra mientras se escribe."""

    def __init__(self, master, **kw) -> None:
        super().__init__(master, font=F(13), **kw)
        self._todos: list[str] = []
        self.bind("<KeyRelease>", self._filtrar)
        self.bind("<Return>", self._elegir)

    def poner(self, valores: list[str]) -> None:
        self._todos = list(valores)
        self["values"] = self._todos

    def _filtrar(self, e) -> None:
        if e.keysym in ("Up", "Down", "Return", "Escape", "Tab", "Left", "Right"):
            return
        t = self.get().strip().lower()
        self["values"] = [v for v in self._todos if t in v.lower()] if t else self._todos

    def _elegir(self, _e) -> None:
        t = self.get().strip().lower()
        for v in self._todos:
            if t and t in v.lower():
                self.set(v)
                self.event_generate("<<ComboboxSelected>>")
                break
        self["values"] = self._todos


class Segmentado(_Lienzo):
    """Selector de una opción entre varias (como los controles segmentados de macOS)."""

    def __init__(self, master, opciones: list[tuple[str, int]], valor: int, comando=None, fondo: str = T.TARJETA) -> None:
        super().__init__(master, height=px(34), bg=fondo, highlightthickness=0, bd=0, cursor="hand2")
        self.opciones, self.valor, self.comando = opciones, valor, comando
        self.bind("<Configure>", lambda _e: self._dibujar())
        self.bind("<Button-1>", self._click)

    def _dibujar(self) -> None:
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 10:
            return
        rrect(self, 1, 1, w - 1, h - 1, px(9), fill="#E9E9EE", outline="")
        n = len(self.opciones)
        for i, (texto, v) in enumerate(self.opciones):
            x0, x1 = 3 + (w - 6) * i / n, 3 + (w - 6) * (i + 1) / n
            if v == self.valor:
                rrect(self, x0 + 1, 3, x1 - 1, h - 3, px(7), fill="#FFFFFF", outline=T.LINEA)
            self.create_text((x0 + x1) / 2, h / 2, text=texto, font=F(12, True), fill=T.TEXTO if v == self.valor else T.SUAVE)

    def _click(self, e) -> None:
        n = len(self.opciones)
        i = max(0, min(n - 1, int((e.x - 3) / max(1, (self.winfo_width() - 6) / n))))
        self.valor = self.opciones[i][1]
        self._dibujar()
        if self.comando:
            self.comando(self.valor)


class Toast(_Lienzo):
    """Aviso breve y redondeado en la parte superior de la ventana."""

    def __init__(self, master) -> None:
        super().__init__(master, highlightthickness=0, bd=0, bg=T.FONDO)
        self._job = None

    def mostrar(self, texto: str, color: str = "#2C2C2E", ms: int = 3400) -> None:
        f = F(13, True)
        w = min(tkfont.Font(font=f).measure(texto) + px(40), self.master.winfo_width() - px(40))
        h = px(42)
        self.delete("all")
        self.config(width=w, height=h)
        rrect(self, 1, 1, w - 1, h - 1, h / 2, fill=color, outline="")
        self.create_text(w / 2, h / 2, text=texto, fill="#FFFFFF", font=f, width=w - px(24))
        self.place(relx=.5, y=px(64), anchor="n")
        tk.Misc.tkraise(self)
        if self._job:
            self.after_cancel(self._job)
        self._job = self.after(ms, self.place_forget)


def tarjeta(master, relleno: int = 14) -> tk.Frame:
    """Tarjeta blanca con borde fino; el contenido va en `.cuerpo`."""
    sombra = tk.Frame(master, bg=T.SOMBRA, bd=0)          # franja inferior: sombra sutil (shadow-sm)
    t = tk.Frame(sombra, bg=T.TARJETA, highlightbackground=T.LINEA, highlightthickness=1, bd=0)
    t.pack(fill="both", expand=True, pady=(0, px(2)))
    sombra.cuerpo = tk.Frame(t, bg=T.TARJETA)
    sombra.cuerpo.pack(fill="both", expand=True, padx=px(relleno), pady=px(relleno))
    return sombra


def estado_vacio(master, titulo: str, texto: str, fondo: str = T.FONDO, ancho: int = 360) -> tk.Frame:
    """Pantalla vacía que orienta: icono, qué pasa y qué hacer (en vez de dejar un hueco en blanco)."""
    f = tk.Frame(master, bg=fondo)
    c = tk.Canvas(f, width=px(64), height=px(64), bg=fondo, highlightthickness=0)
    c.pack(pady=(px(14), px(8)))
    c.create_oval(px(2), px(2), px(62), px(62), fill=T.ACENTO_CLARO, outline="")
    c.create_line(px(20), px(42), px(20), px(30), px(44), px(30), px(44), px(24), fill=T.ACENTO, width=px(3), smooth=True, capstyle="round")
    c.create_oval(px(15), px(40), px(25), px(50), outline=T.ACENTO, width=px(3))
    c.create_oval(px(40), px(15), px(50), px(25), fill=T.ACENTO, outline=T.ACENTO)
    tk.Label(f, text=titulo, font=F(15, True), bg=fondo, fg=T.TEXTO).pack()
    tk.Label(f, text=texto, font=F(13), bg=fondo, fg=T.SUAVE, wraplength=px(ancho), justify="center").pack(pady=(px(4), px(14)))
    return f


def etiqueta(master, texto: str = "", tam: float = 13, negrita: bool = False, color: str = T.TEXTO, fondo: str = T.TARJETA,
             **kw) -> tk.Label:
    return tk.Label(master, text=texto, font=F(tam, negrita), fg=color, bg=fondo, **kw)


# ===================================================================== mapa de Colombia dibujado en la ventana

class MapaCanvas(_Lienzo):
    """Mapa interactivo (zoom con la rueda, arrastrar para mover, pasar el ratón para ver datos).
    Dibuja las ciudades, la red de rutas, rutas resaltadas, conductores y el vehículo de un viaje."""

    def __init__(self, master, app: "App") -> None:
        self.tema = MAPA_CLARO
        super().__init__(master, highlightthickness=0, bd=0, bg=self.tema["mar"])
        self.app = app
        self.oscuro = False
        self.capas = {"red": True, "ciudades": True, "conductores": True, "nombres": True}
        self.rutas: list[dict] = []            # {"pts": [(lat, lon)], "ids": [...], "color", "ancho", "sel"}
        self.origen = self.destino = None      # ids de ciudad
        self.vehiculo: tuple[float, float, float] | None = None
        self.hud: dict | None = None
        self.cond_sel: str | None = None
        self.seguir = False
        self.al_click_ciudad = None
        self.al_click_conductor = None
        self.base = 1.0
        self.vista = [0.0, 0.0, 1.0]           # centro x, centro y (Mercator) y zoom
        self.meta = [0.0, 0.0, 1.0]
        self.fase = 0.0
        self._acciones: dict[str, object] = {}
        self._arrastre = None
        self._mov = 0
        self._listo = False
        self._huellas: list[tuple[str, str, float, float]] = []
        self._muestras: list[tuple[float, float, float]] = []   # historial del arrastre, para la inercia
        self._inercia: tuple[float, float] | None = None
        self.pulso: tuple[float, float] | None = None          # círculo que late al llegar al destino
        self._hud_t0: float | None = None
        self.bind("<Configure>", self._al_cambiar_tamano)
        self.bind("<ButtonPress-1>", self._presionar)
        self.bind("<B1-Motion>", self._arrastrar)
        self.bind("<ButtonRelease-1>", self._soltar)
        self.bind("<Motion>", self._pasar)
        self.bind("<Leave>", lambda _e: self.delete("tip"))
        self.bind("<MouseWheel>", lambda e: self._rueda(e.x, e.y, 1.18 if e.delta > 0 else 1 / 1.18))
        self.bind("<Button-4>", lambda e: self._rueda(e.x, e.y, 1.18))
        self.bind("<Button-5>", lambda e: self._rueda(e.x, e.y, 1 / 1.18))
        self.bind("<Double-Button-1>", lambda e: self._rueda(e.x, e.y, 1.6))
        self._tick_id = self.after(33, self._tick)

    def destroy(self) -> None:
        if getattr(self, "_tick_id", None):
            self.after_cancel(self._tick_id)
            self._tick_id = None
        super().destroy()

    # ---- proyección
    @staticmethod
    def _merc(lat: float, lon: float) -> tuple[float, float]:
        return math.radians(lon), math.log(math.tan(math.pi / 4 + math.radians(max(-80.0, min(80.0, lat))) / 2))

    def _p(self, lat: float, lon: float) -> tuple[float, float]:
        x, y = self._merc(lat, lon)
        s = self.base * self.vista[2]
        return self.winfo_width() / 2 + (x - self.vista[0]) * s, self.winfo_height() / 2 - (y - self.vista[1]) * s

    def _inversa(self, sx: float, sy: float) -> tuple[float, float]:
        s = self.base * self.vista[2]
        x = self.vista[0] + (sx - self.winfo_width() / 2) / s
        y = self.vista[1] - (sy - self.winfo_height() / 2) / s
        return math.degrees(2 * math.atan(math.exp(y)) - math.pi / 2), math.degrees(x)

    def _ajustar_base(self) -> None:
        x1, y1 = self._merc(LIMITES[0], LIMITES[2])
        x2, y2 = self._merc(LIMITES[1], LIMITES[3])
        self.base = min(self.winfo_width() / abs(x2 - x1), self.winfo_height() / abs(y2 - y1)) * 0.94

    def _al_cambiar_tamano(self, _e) -> None:
        if self.winfo_width() < 60:
            return
        self._ajustar_base()
        if not self._listo:
            self._listo = True
            self.ver_todo(False)
        self.redibujar()

    # ---- vista
    def ver_todo(self, suave: bool = True) -> None:
        x1, y1 = self._merc(LIMITES[0] + 1.2, LIMITES[2] + 1.8)
        x2, y2 = self._merc(LIMITES[1] - 1.4, LIMITES[3] - 1.2)
        self._fijar_vista((x1 + x2) / 2, (y1 + y2) / 2, 1.0, suave)

    def ver_puntos(self, pts: list[tuple[float, float]], suave: bool = True, margen: float = 0.72) -> None:
        if not pts:
            return self.ver_todo(suave)
        m = [self._merc(a, b) for a, b in pts]
        xs, ys = [p[0] for p in m], [p[1] for p in m]
        dx, dy = max(max(xs) - min(xs), 1e-4), max(max(ys) - min(ys), 1e-4)
        z = min(self.winfo_width() / (dx * self.base), self.winfo_height() / (dy * self.base)) * margen
        self._fijar_vista((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(0.8, min(z, 9.0)), suave)

    def centrar(self, lat: float, lon: float, zoom: float | None = None, suave: bool = True) -> None:
        x, y = self._merc(lat, lon)
        self._fijar_vista(x, y, zoom or self.meta[2], suave)

    def _fijar_vista(self, x: float, y: float, z: float, suave: bool) -> None:
        self.meta = [x, y, z]
        if not suave:
            self.vista = [x, y, z]
            self.redibujar()

    def _rueda(self, sx: float, sy: float, f: float) -> None:
        z = max(0.8, min(14.0, self.meta[2] * f))
        lat, lon = self._inversa(sx, sy)
        # mantener bajo el cursor el mismo punto
        self.vista[2] = self.meta[2] = z
        x, y = self._merc(lat, lon)
        s = self.base * z
        self.vista[0] = self.meta[0] = x - (sx - self.winfo_width() / 2) / s
        self.vista[1] = self.meta[1] = y + (sy - self.winfo_height() / 2) / s
        self.seguir = False
        self.redibujar()

    # ---- ratón
    def _presionar(self, e) -> None:
        self._mov = 0
        self._inercia = None
        self._muestras = [(time.monotonic(), e.x, e.y)]
        self._arrastre = (e.x, e.y, self.vista[0], self.vista[1])
        for item in self.find_withtag("current"):
            for t in self.gettags(item):
                if t.startswith("act:"):
                    self._arrastre = None
                    accion = self._acciones.get(t[4:])
                    if accion:
                        accion()
                    return

    def _arrastrar(self, e) -> None:
        if not self._arrastre:
            return
        x0, y0, cx, cy = self._arrastre
        self._mov = max(self._mov, abs(e.x - x0) + abs(e.y - y0))
        self._muestras = (self._muestras + [(time.monotonic(), e.x, e.y)])[-6:]
        if self._mov > 4:
            s = self.base * self.vista[2]
            self.vista[0] = self.meta[0] = cx - (e.x - x0) / s
            self.vista[1] = self.meta[1] = cy + (e.y - y0) / s
            self.seguir = False
            self.redibujar()

    def _soltar(self, e) -> None:
        if self._arrastre and self._mov > 4 and len(self._muestras) >= 2:
            # el mapa sigue un poco con la velocidad del dedo (inercia), como una página que se lanza
            t0, x0, y0 = self._muestras[0]
            t1, x1, y1 = self._muestras[-1]
            dt = max(t1 - t0, 1e-3)
            vx, vy = (x1 - x0) / dt * 0.033, (y1 - y0) / dt * 0.033
            if time.monotonic() - t1 < 0.08 and math.hypot(vx, vy) > 2:
                self._inercia = (vx, vy)
        if self._arrastre and self._mov <= 4:
            c = self._objeto_en(e.x, e.y)
            if c and c[0] == "ciudad" and self.al_click_ciudad:
                self.al_click_ciudad(c[1])
            elif c and c[0] == "cond" and self.al_click_conductor:
                self.al_click_conductor(c[1])
        self._arrastre = None

    def _objeto_en(self, sx: float, sy: float):
        mejor, dist = None, px(13)
        for tipo, ident, x, y in self._huellas:
            d = math.hypot(sx - x, sy - y)
            if d < dist:
                mejor, dist = (tipo, ident, x, y), d
        return mejor

    def _pasar(self, e) -> None:
        self.delete("tip")
        for item in self.find_withtag("current"):
            if any(t.startswith("act:") for t in self.gettags(item)):
                self.config(cursor="hand2")
                return
        o = self._objeto_en(e.x, e.y)
        self.config(cursor="hand2" if o else "")
        if not o:
            return
        r = px(11)
        self.create_oval(o[2] - r, o[3] - r, o[2] + r, o[3] + r, outline=T.ACENTO, width=px(2.5), tags="tip")
        d = self.app.d
        if o[0] == "ciudad":
            c = next((c for c in d.ciudades if c.id == o[1]), None)
            if not c:
                return
            vecinos = sum(1 for r in d.rutas if r.activo and c.id in (r.origen, r.destino))
            self._tip(e.x, e.y, c.nombre, f"{c.departamento} · {vecinos} tramos")
        else:
            c = next((c for c in d.conductores if c.id == o[1]), None)
            if not c:
                return
            p = seguimiento.posicion(d, c)
            self._tip(e.x, e.y, c.nombre, f"{TEXTO_ESTADO_COND.get(c.estado, c.estado)} · {p.texto}")

    def _tip(self, x: float, y: float, titulo: str, sub: str) -> None:
        f1, f2 = F(13, True), F(12)
        w = max(tkfont.Font(font=f1).measure(titulo), tkfont.Font(font=f2).measure(sub)) + px(24)
        h = px(50)
        x0 = min(x + px(14), self.winfo_width() - w - px(8))
        y0 = max(px(8), y - h - px(10))
        rrect(self, x0, y0, x0 + w, y0 + h, px(10), fill=T.HUD, outline="", tags="tip")
        self.create_text(x0 + px(12), y0 + px(17), text=titulo, anchor="w", fill="#FFFFFF", font=f1, tags="tip")
        self.create_text(x0 + px(12), y0 + px(35), text=sub, anchor="w", fill="#C7C7CC", font=f2, tags="tip")

    # ---- dibujo
    def poner_tema(self, oscuro: bool) -> None:
        self.oscuro = oscuro
        self.tema = MAPA_OSCURO if oscuro else MAPA_CLARO
        self.redibujar()

    def redibujar(self) -> None:
        if not self._listo:
            return
        t = self.tema
        self.configure(bg=t["mar"])
        self.delete("est")
        self._huellas = []
        self._dibujar_tierra()
        d = self.app.d
        activas = {c.id: c for c in d.ciudades if c.activo}
        if self.capas["red"]:
            for r in d.rutas:
                if r.activo and r.origen in activas and r.destino in activas:
                    a, b = activas[r.origen], activas[r.destino]
                    x1, y1 = self._p(a.lat, a.lon)
                    x2, y2 = self._p(b.lat, b.lon)
                    self.create_line(x1, y1, x2, y2, fill=t["red"], width=px(1.4), tags="est")
        for ruta in sorted(self.rutas, key=lambda r: r.get("sel", False)):
            self._dibujar_ruta(ruta)
        en_ruta = {i for r in self.rutas if r.get("sel") for i in r.get("ids", [])}
        marcados = en_ruta | {x for x in (self.origen, self.destino) if x}
        ocupado: list[tuple[float, float, float, float]] = []
        fuente = F(12, True)
        medidor = tkfont.Font(font=fuente)
        if self.capas["ciudades"]:
            # primero las ciudades marcadas, así sus nombres ganan los espacios
            orden = sorted(activas.values(), key=lambda c: c.id not in marcados)
            for c in orden:
                x, y = self._p(c.lat, c.lon)
                if not (-20 < x < self.winfo_width() + 20 and -20 < y < self.winfo_height() + 20):
                    continue
                self._huellas.append(("ciudad", c.id, x, y))
                grande = c.id in marcados
                r = px(5.5 if grande else 3.8)
                self.create_oval(x - r, y - r, x + r, y + r, fill=t["ciudad"], outline=t["ciudad_borde"] if not grande else T.TEXTO,
                                 width=px(1.6), tags="est")
                mostrar = self.capas["nombres"]
                if mostrar:
                    ancho = medidor.measure(c.nombre)
                    alto = px(13)
                    for dx, dy, anc in ((r + px(4), 0, "w"), (-(r + px(4)), 0, "e"), (0, -(r + px(9)), "s"), (0, r + px(9), "n")):
                        x0 = x + dx if anc == "w" else (x + dx - ancho if anc == "e" else x - ancho / 2)
                        caja = (x0 - 2, y + dy - alto / 2 - 1 if anc in "we" else (y + dy - alto if anc == "s" else y + dy),
                                x0 + ancho + 2, 0)
                        caja = (caja[0], caja[1], caja[2], caja[1] + alto + 2)
                        if any(not (caja[2] < o[0] or caja[0] > o[2] or caja[3] < o[1] or caja[1] > o[3]) for o in ocupado):
                            continue
                        ocupado.append(caja)
                        self._texto_con_halo(x + dx, y + dy, c.nombre, anc, fuente, T.TEXTO if grande and not self.oscuro else t["texto"],
                                             t["halo"])
                        break
        self._dibujar_extremos()
        self._dibujar_ui()
        self._tick_dinamico()

    def _dibujar_tierra(self) -> None:
        t = self.tema
        def poligono(pts, **kw):
            plano = []
            for lat, lon in pts:
                plano += list(self._p(lat, lon))
            self.create_polygon(plano, tags="est", **kw)
        for vecino in VECINOS:
            poligono(vecino, fill=t["otros"], outline=t["borde"], width=px(1))
        poligono(COLOMBIA, fill=t["tierra"], outline=t["borde"], width=px(2.2), joinstyle="round")
        for nombre, lat, lon in PAISES:
            x, y = self._p(lat, lon)
            agua = nombre.startswith(("Mar", "Océano"))
            self.create_text(x, y, text=nombre if agua else nombre, fill=t["agua"] if agua else t["pais"],
                             font=(_FAMILIA, -px(12 if not agua else 12), "italic" if agua else "bold"), tags="est")

    def _texto_con_halo(self, x, y, texto, anc, fuente, color, halo) -> None:
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1), (-1, 1), (1, -1)):
            self.create_text(x + dx, y + dy, text=texto, anchor=anc, fill=halo, font=fuente, tags="est")
        self.create_text(x, y, text=texto, anchor=anc, fill=color, font=fuente, tags="est")

    def _dibujar_ruta(self, ruta: dict) -> None:
        pts = []
        for lat, lon in ruta["pts"]:
            pts += list(self._p(lat, lon))
        if len(pts) < 4:
            return
        sel = ruta.get("sel", False)
        color = ruta["color"] if sel else mezclar(ruta["color"], self.tema["tierra"], .45)
        ancho = px(ruta.get("ancho", 6) if sel else 4)
        self.create_line(*pts, fill=self.tema["halo"] if not self.oscuro else "#0C1722", width=ancho + px(4), capstyle="round",
                         joinstyle="round", tags="est")
        self.create_line(*pts, fill=color, width=ancho, capstyle="round", joinstyle="round", tags="est")

    def _dibujar_extremos(self) -> None:
        d = self.app.d
        por_id = {c.id: c for c in d.ciudades}
        for ident, color, letra in ((self.origen, T.OK, "A"), (self.destino, T.PELIGRO, "B")):
            c = por_id.get(ident) if ident else None
            if not c:
                continue
            x, y = self._p(c.lat, c.lon)
            self.create_polygon(x, y, x - px(9), y - px(20), x + px(9), y - px(20), fill=color, outline="", tags="est")
            self.create_oval(x - px(12), y - px(36), x + px(12), y - px(12), fill=color, outline="#FFFFFF", width=px(2.5), tags="est")
            self.create_text(x, y - px(24), text=letra, fill="#FFFFFF", font=F(13, True), tags="est")

    def _tick_dinamico(self) -> None:
        """Lo que se mueve: conductores, vehículo del viaje, línea animada de la ruta."""
        self.delete("din")
        if not self._listo:
            return
        self._huellas = [h for h in self._huellas if h[0] != "cond"]
        d = self.app.d
        t = self.tema
        for ruta in self.rutas:
            if ruta.get("sel") and len(ruta["pts"]) > 1 and ruta.get("animar", True):
                pts = []
                for lat, lon in ruta["pts"]:
                    pts += list(self._p(lat, lon))
                self.create_line(*pts, fill="#FFFFFF", width=px(2), dash=(px(2), px(10)), dashoffset=-int(self.fase * 18) % px(12),
                                 capstyle="round", tags="din")
        if self.capas["conductores"]:
            for c in d.conductores:
                if not c.activo:
                    continue
                p = seguimiento.posicion(d, c)
                if not p.ok:
                    continue
                x, y = self._p(p.lat, p.lon)
                if not (-30 < x < self.winfo_width() + 30 and -30 < y < self.winfo_height() + 30):
                    continue
                self._huellas.append(("cond", c.id, x, y))
                col = COLOR_ESTADO_COND.get(c.estado, "#8E8E93")
                sel = c.id == self.cond_sel
                if c.estado == "en_ruta" or sel:
                    r = px(11 + 4 * math.sin(self.fase * 3))
                    self.create_oval(x - r, y - r, x + r, y + r, fill=mezclar(col, t["tierra"], .72), outline="", tags="din")
                r = px(9 if sel else 7.5)
                self.create_oval(x - r, y - r, x + r, y + r, fill=col, outline="#FFFFFF", width=px(2.2), tags="din")
                if c.estado == "en_ruta":          # flecha
                    self.create_polygon(x, y - px(4), x + px(3.6), y + px(3), x, y + px(1.2), x - px(3.6), y + px(3), fill="#FFFFFF", outline="", tags="din")
                elif c.estado == "descanso":       # pausa
                    for dx in (-2.2, 1.0):
                        self.create_rectangle(x + px(dx), y - px(3), x + px(dx + 1.4), y + px(3), fill="#FFFFFF", outline="", tags="din")
                else:                              # visto bueno
                    self.create_line(x - px(3.4), y, x - px(1), y + px(2.6), x + px(3.6), y - px(2.6), fill="#FFFFFF", width=px(2), tags="din")
                if sel:
                    self._texto_con_halo_din(x, y - px(16), c.nombre, F(12, True), T.TEXTO if not self.oscuro else t["texto"], t["halo"])
        if self.pulso:
            x, y = self._p(*self.pulso)
            for k in range(3):
                f = (self.fase * 0.7 + k / 3) % 1.0
                r = px(8 + 46 * f)
                self.create_oval(x - r, y - r, x + r, y + r, outline=mezclar(T.OK, t["tierra"], f), width=px(3 * (1 - f) + 0.6), tags="din")
        if self.vehiculo:
            lat, lon, rumbo = self.vehiculo
            x, y = self._p(lat, lon)
            r = px(20 + 3 * math.sin(self.fase * 4))
            self.create_oval(x - r, y - r, x + r, y + r, fill=mezclar(T.ACENTO, t["tierra"], .8), outline="", tags="din")
            a = math.radians(rumbo)
            pts = []
            for dx, dy in ((0, -15), (10, 11), (0, 6), (-10, 11)):
                pts += [x + px(dx) * math.cos(a) - px(dy) * math.sin(a), y + px(dx) * math.sin(a) + px(dy) * math.cos(a)]
            self.create_polygon(pts, fill=T.ACENTO, outline="#FFFFFF", width=px(2.4), joinstyle="round", tags="din")
        self.tag_raise("ui")
        self.tag_raise("tip")

    def _texto_con_halo_din(self, x, y, texto, fuente, color, halo) -> None:
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            self.create_text(x + dx, y + dy, text=texto, fill=halo, font=fuente, tags="din")
        self.create_text(x, y, text=texto, fill=color, font=fuente, tags="din")

    # ---- controles encima del mapa (zoom, leyenda, instrucciones del viaje)
    def _boton_circular(self, x: float, y: float, r: float, dibujo: str, accion) -> None:
        tag = f"b{dibujo}"
        self._acciones[tag] = accion
        fondo = T.HUD if self.oscuro else "#FFFFFF"
        fg = "#FFFFFF" if self.oscuro else T.TEXTO
        self.create_oval(x - r + 1, y - r + 3, x + r + 1, y + r + 3, fill=mezclar(self.tema["mar"], "#000000", .12), outline="", tags=("ui", "act:" + tag))
        self.create_oval(x - r, y - r, x + r, y + r, fill=fondo, outline=T.LINEA if not self.oscuro else "#3A3A3C", tags=("ui", "act:" + tag))
        if dibujo == "mas":
            self.create_line(x - r / 2.4, y, x + r / 2.4, y, fill=fg, width=px(2), tags=("ui", "act:" + tag))
            self.create_line(x, y - r / 2.4, x, y + r / 2.4, fill=fg, width=px(2), tags=("ui", "act:" + tag))
        elif dibujo == "menos":
            self.create_line(x - r / 2.4, y, x + r / 2.4, y, fill=fg, width=px(2), tags=("ui", "act:" + tag))
        elif dibujo == "todo":
            k = r / 2.2
            self.create_rectangle(x - k, y - k, x + k, y + k, outline=fg, width=px(1.8), tags=("ui", "act:" + tag))
            self.create_oval(x - 2, y - 2, x + 2, y + 2, fill=fg, outline="", tags=("ui", "act:" + tag))
        elif dibujo == "tema":
            self.create_oval(x - r / 2.4, y - r / 2.4, x + r / 2.4, y + r / 2.4, outline=fg, width=px(1.8), tags=("ui", "act:" + tag))
            self.create_arc(x - r / 2.4, y - r / 2.4, x + r / 2.4, y + r / 2.4, start=90, extent=180, fill=fg, outline=fg,
                            tags=("ui", "act:" + tag))
        elif dibujo == "seguir":
            self.create_polygon(x, y - r / 2, x + r / 2.6, y + r / 2.4, x, y + r / 6, x - r / 2.6, y + r / 2.4, fill=fg, outline="",
                                tags=("ui", "act:" + tag))

    def _dibujar_ui(self) -> None:
        self.delete("ui")
        self._acciones = {}
        w, h = self.winfo_width(), self.winfo_height()
        r = px(19)
        x = w - px(34)
        y = h - px(40)
        self._boton_circular(x, y, r, "todo", lambda: self.ver_todo())
        self._boton_circular(x, y - px(46), r, "menos", lambda: self._rueda(w / 2, h / 2, 1 / 1.4))
        self._boton_circular(x, y - px(92), r, "mas", lambda: self._rueda(w / 2, h / 2, 1.4))
        self._boton_circular(x, y - px(150), r, "tema", lambda: self.poner_tema(not self.oscuro))
        if self.vehiculo is not None and not self.seguir:
            self._boton_circular(x, y - px(196), r, "seguir", self._volver_a_seguir)
        self._dibujar_escala(w, h)
        self._dibujar_hud(w, h)

    def _dibujar_escala(self, w: int, h: int) -> None:
        """Regla de distancias (km), útil para ver cuánto mide un trayecto en el mapa."""
        lat, _ = self._inversa(w / 2, h / 2)
        m_px = 6378137 * math.cos(math.radians(lat)) / (self.base * self.vista[2])
        for km in (1000, 500, 200, 100, 50, 20, 10, 5, 2, 1):
            largo = km * 1000 / m_px
            if largo <= px(150):
                break
        x1, y = w - px(76), h - px(22)
        x0 = x1 - largo
        col = "#FFFFFF" if self.oscuro else T.TEXTO
        halo = self.tema["mar"] if self.oscuro else "#FFFFFF"
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            self.create_text(x1 - largo / 2 + dx, y - px(10) + dy, text=f"{km} km", fill=halo, font=F(11, True), tags="ui")
        self.create_text(x1 - largo / 2, y - px(10), text=f"{km} km", fill=col, font=F(11, True), tags="ui")
        self.create_line(x0, y - px(4), x0, y, x1, y, x1, y - px(4), fill=col, width=px(2), tags="ui")

    def _volver_a_seguir(self) -> None:
        self.seguir = True

    def _dibujar_hud(self, w: int, h: int) -> None:
        hud = self.hud
        if not hud:
            self._hud_t0 = None
            return
        if self._hud_t0 is None:
            self._hud_t0 = time.monotonic()
        p = min(1.0, (time.monotonic() - self._hud_t0) / 0.32)
        p = 1 - (1 - p) ** 3                          # aparece deslizando desde su borde y frena suave
        sombra = mezclar(self.tema["mar"], "#000000", .28)
        if hud.get("titulo"):
            f1, f2 = F(20, True), F(13)
            ancho = min(w - px(100), max(px(360), tkfont.Font(font=f1).measure(hud["titulo"]) + px(110)))
            x0, y0 = px(24), px(20) - (1 - p) * px(110)
            rrect(self, x0 + px(2), y0 + px(5), x0 + ancho + px(2), y0 + px(81), px(16), fill=sombra, outline="", tags="ui")
            rrect(self, x0, y0, x0 + ancho, y0 + px(76), px(16), fill=T.HUD, outline="", tags="ui")
            self.create_oval(x0 + px(16), y0 + px(16), x0 + px(60), y0 + px(60), fill=hud.get("color", T.ACENTO), outline="", tags="ui")
            self.create_text(x0 + px(38), y0 + px(38), text=hud.get("icono", "➜"), fill="#FFFFFF", font=F(22, True), tags="ui")
            self.create_text(x0 + px(76), y0 + px(27), text=hud["titulo"], anchor="w", fill="#FFFFFF", font=f1, tags="ui")
            self.create_text(x0 + px(76), y0 + px(53), text=hud.get("sub", ""), anchor="w", fill="#C7C7CC", font=f2, tags="ui")
        if hud.get("estado"):
            ancho = min(w - px(100), px(620))
            alto = px(112)
            x0 = (w - ancho) / 2 - px(30)
            y0 = h - alto - px(22) + (1 - p) * px(160)
            rrect(self, x0 + px(2), y0 + px(5), x0 + ancho + px(2), y0 + alto + px(5), px(18), fill=sombra, outline="", tags="ui")
            rrect(self, x0, y0, x0 + ancho, y0 + alto, px(18), fill=T.HUD, outline="", tags="ui")
            e = hud["estado"]
            self.create_text(x0 + px(24), y0 + px(28), text=e["llegada"], anchor="w", fill="#FFFFFF", font=F(24, True), tags="ui")
            self.create_text(x0 + px(24), y0 + px(54), text=e["detalle"], anchor="w", fill="#C7C7CC", font=F(13), tags="ui")
            bx0, bx1, by = x0 + px(24), x0 + ancho - px(24), y0 + px(78)
            rrect(self, bx0, by, bx1, by + px(8), px(4), fill="#3A3A3C", outline="", tags="ui")
            if e["avance"] > 0.01:
                rrect(self, bx0, by, bx0 + (bx1 - bx0) * min(1, e["avance"]), by + px(8), px(4), fill=T.ACENTO, outline="", tags="ui")
            bx = x0 + ancho - px(24)
            for i, (txt, cmd) in enumerate(reversed(hud.get("botones", []))):
                tag = f"hud{i}"
                self._acciones[tag] = cmd
                f = F(13, True)
                bw = tkfont.Font(font=f).measure(txt) + px(28)
                rrect(self, bx - bw, y0 + px(14), bx, y0 + px(46), px(12), fill="#3A3A3C" if i else T.ACENTO, outline="", tags=("ui", "act:" + tag))
                self.create_text(bx - bw / 2, y0 + px(30), text=txt, fill="#FFFFFF", font=f, tags=("ui", "act:" + tag))
                bx -= bw + px(8)

    # ---- animación
    def _tick(self) -> None:
        try:
            if not self.winfo_exists():
                return
            if self.winfo_ismapped() and self._listo:
                self.fase += 0.033
                if self._inercia:
                    vx, vy = self._inercia
                    s = self.base * self.vista[2]
                    self.vista[0] = self.meta[0] = self.vista[0] - vx / s
                    self.vista[1] = self.meta[1] = self.vista[1] + vy / s
                    self._inercia = (vx * 0.936, vy * 0.936) if math.hypot(vx, vy) > 0.4 else None
                    self.redibujar()
                v, m = self.vista, self.meta
                if self.seguir and self.vehiculo:
                    x, y = self._merc(self.vehiculo[0], self.vehiculo[1])
                    self.meta = m = [x, y, max(m[2], 2.6)]
                if abs(v[0] - m[0]) > 1e-6 or abs(v[1] - m[1]) > 1e-6 or abs(v[2] - m[2]) > 1e-3:
                    for i in range(3):
                        v[i] += (m[i] - v[i]) * 0.22
                    self.redibujar()
                else:
                    self._tick_dinamico()
            self._tick_id = self.after(33 if self.winfo_ismapped() else 250, self._tick)
        except tk.TclError:
            pass

    # ---- utilidades para las páginas
    def poner_rutas(self, rutas: list[dict]) -> None:
        self.rutas = rutas
        self.redibujar()


# ===================================================================== análisis avanzado (funciones nuevas de la versión Python)
# Todo se calcula sobre los mismos grafos del proyecto (lista de adyacencia + Dijkstra), sin librerías.

KG_CO2_GALON = {"corriente": 8.89, "extra": 8.89, "acpm": 10.18}   # kg de CO2 por galón quemado (factores EPA)
KG_CO2_ARBOL_ANIO = 21.0                                              # kg de CO2 que absorbe un árbol adulto en un año
VALORES_HORA = [0, 2000, 5000, 10000, 20000, 35000, 50000, 80000, 120000, 200000, 400000, 1000000]


def co2_kg(res: Resumen, v: Vehiculo) -> float:
    return res.galones * KG_CO2_GALON.get(v.combustible, 8.89)


def grafo_generalizado(d: Datos, v: Vehiculo, fav: GasolineraFavorita, valor_hora: float) -> Grafo:
    """Peajes + combustible + el valor del tiempo (COP por hora). Con valor_hora = 0 es el grafo económico."""
    if v.km_por_galon <= 0:
        raise ValueError(f"El vehículo {v.placa} no tiene rendimiento km/galón")
    precio, factor = fav.precio_galon(d, v), factor_peaje(d, v)
    return construir_grafo(d, "Costo con tiempo (COP)",
                           lambda r: r.costo_peajes * factor + r.km / v.km_por_galon * precio + valor_hora * r.minutos / 60.0)


def ruta_a_tu_medida(d: Datos, o: str, t: str, v: Vehiculo, fav: GasolineraFavorita, valor_hora: float) -> Opcion:
    cam = dijkstra(grafo_generalizado(d, v, fav, valor_hora), o, t)
    if not cam.existe:
        raise ValueError(f"No hay ruta entre {o} y {t}")
    return Opcion("A tu medida", cam, evaluar(d, cam, v, fav))


def frontera_tiempo_costo(d: Datos, o: str, t: str, v: Vehiculo, fav: GasolineraFavorita) -> list[tuple[int, Opcion]]:
    """Rutas que no dominan unas a otras (más rápidas = más caras), con el valor de la hora desde el que conviene cada una."""
    vistas: dict[tuple, int] = {}
    res: list[tuple[int, Opcion]] = []
    for vh in VALORES_HORA:
        op = ruta_a_tu_medida(d, o, t, v, fav, vh)
        k = tuple(op.camino.nodos)
        if k not in vistas:
            vistas[k] = vh
            res.append((vh, op))
    return res


def distancias_desde(g: Grafo, origen: str) -> dict[str, float]:
    """Dijkstra hacia todas las ciudades: lo que cuesta llegar desde `origen` a cada una."""
    dist = {origen: 0.0}
    cola = [(0.0, origen)]
    while cola:
        dd, u = heapq.heappop(cola)
        if dd > dist.get(u, float("inf")):
            continue
        for w, peso in g.ady.get(u, []):
            nd = dd + peso
            if nd < dist.get(w, float("inf")):
                dist[w] = nd
                heapq.heappush(cola, (nd, w))
    return dist


def sin_tramos(d: Datos, cerrados: set) -> Datos:
    """Copia de los datos con ciertos tramos cerrados (escenario hipotético: no toca los datos reales)."""
    return replace(d, rutas=[replace(r, activo=False) if frozenset((r.origen, r.destino)) in cerrados else r for r in d.rutas])


@dataclass
class Critico:
    tramo: tuple[str, str]
    extra_min: float      # minutos promedio que se alargan los viajes que dependían de este tramo
    aisladas: int         # pares de ciudades que quedarían sin conexión
    afectados: int        # pares de ciudades cuyo trayecto cambia o se pierde


def tramos_criticos(d: Datos) -> list[Critico]:
    """Qué tramos duelen más si se cierran (derrumbe, protesta, mantenimiento): análisis de resiliencia de la red."""
    ids = [c.id for c in d.ciudades if c.activo]
    g0 = grafo_tiempo(d)
    base = {a: distancias_desde(g0, a) for a in ids}
    out: list[Critico] = []
    for r in d.rutas:
        if not r.activo:
            continue
        g1 = grafo_tiempo(sin_tramos(d, {frozenset((r.origen, r.destino))}))
        nuevo = {a: distancias_desde(g1, a) for a in ids}
        extra, n, aisl = 0.0, 0, 0
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                x0, x1 = base[a].get(b), nuevo[a].get(b)
                if x0 is None:
                    continue
                if x1 is None:
                    aisl += 1
                elif x1 > x0 + 1e-9:
                    extra += x1 - x0
                    n += 1
        out.append(Critico((r.origen, r.destino), extra / n if n else 0.0, aisl, n + aisl))
    out.sort(key=lambda c: (-c.aisladas, -c.afectados * c.extra_min))
    return out


@dataclass
class PlanParadas:
    orden: list[str]                 # ids, empezando por el origen
    caminos: list[Camino]            # un camino por cada tramo entre paradas
    resumen: Resumen
    minutos_sin_optimizar: int
    km_sin_optimizar: float


def _suma(partes: list[Resumen]) -> Resumen:
    t = Resumen()
    for p in partes:
        t.km += p.km
        t.minutos += p.minutos
        t.peajes += p.peajes
        t.costo_peajes += p.costo_peajes
        t.galones += p.galones
        t.costo_combustible += p.costo_combustible
    return t


def planificar_paradas(d: Datos, origen: str, paradas: list[str], v: Vehiculo, fav: GasolineraFavorita,
                       volver: bool = True) -> PlanParadas:
    """Mejor orden para visitar varias ciudades (hasta 7 se prueba todo; más, con vecino más cercano y mejora 2-opt)."""
    if not paradas:
        raise ValueError("Elige al menos una parada")
    g = grafo_tiempo(d)
    nodos = [origen] + [p for p in paradas if p != origen]
    dist = {a: distancias_desde(g, a) for a in nodos}
    for a in nodos:
        for b in nodos:
            if a != b and b not in dist[a]:
                raise ValueError(f"No hay ruta entre {_nombre_ciudad(d, a)} y {_nombre_ciudad(d, b)}")

    def total(orden: list[str]) -> float:
        ruta = orden + ([origen] if volver else [])
        return sum(dist[a][b] for a, b in zip(ruta, ruta[1:]))

    resto = nodos[1:]
    if len(resto) <= 7:
        mejor = min(itertools.permutations(resto), key=lambda p: total([origen, *p]))
        orden = [origen, *mejor]
    else:
        orden, libres = [origen], set(resto)
        while libres:
            sig = min(libres, key=lambda x: dist[orden[-1]][x])
            orden.append(sig)
            libres.remove(sig)
        mejora = True
        while mejora:
            mejora = False
            for i in range(1, len(orden) - 1):
                for j in range(i + 1, len(orden)):
                    cand = orden[:i] + orden[i:j + 1][::-1] + orden[j + 1:]
                    if total(cand) + 1e-9 < total(orden):
                        orden, mejora = cand, True
    ruta = orden + ([origen] if volver else [])
    caminos = [dijkstra(g, a, b) for a, b in zip(ruta, ruta[1:])]
    resumen = _suma([evaluar(d, c, v, fav) for c in caminos])
    sin = [origen] + [p for p in paradas if p != origen]
    sin_ruta = sin + ([origen] if volver else [])
    sin_res = _suma([evaluar(d, dijkstra(g, a, b), v, fav) for a, b in zip(sin_ruta, sin_ruta[1:])])
    return PlanParadas(orden, caminos, resumen, sin_res.minutos, sin_res.km)


# ===================================================================== widgets animados

def animar_numero(w: "tk.Label", hasta: float, formato, ms: int = 700, desde: float = 0.0) -> None:
    """Cuenta de `desde` a `hasta` con frenado suave (como los contadores de las apps de Apple)."""
    ficha = object()
    w._ficha_anim = ficha
    t0 = time.monotonic()

    def paso() -> None:
        try:
            if getattr(w, "_ficha_anim", None) is not ficha or not w.winfo_exists():
                return
            p = min(1.0, (time.monotonic() - t0) * 1000 / ms)
            w.config(text=formato(desde + (hasta - desde) * (1 - (1 - p) ** 3)))
            if p < 1.0:
                w.after(16, paso)
        except tk.TclError:
            pass

    paso()


class Esqueleto(_Lienzo):
    """Marcador de posición con un brillo que recorre la forma mientras se calcula (skeleton loading)."""

    def __init__(self, master, alto: int = 112, lineas: tuple = (0.42, 0.7, 0.55), fondo: str = T.FONDO) -> None:
        super().__init__(master, height=px(alto), bg=fondo, highlightthickness=0, bd=0)
        self.lineas, self._t, self._id = lineas, 0.0, None
        self.bind("<Configure>", lambda _e: self._dibujar())
        self._id = self.after(33, self._tick)

    def _dibujar(self) -> None:
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 20:
            return
        base, brillo = "#E4E7EC", "#F3F5F8"
        rrect(self, 1, 1, w - 1, h - 1, px(12), fill=T.TARJETA, outline=T.LINEA)
        y, alto_l = px(16), px(14)
        for i, f in enumerate(self.lineas):
            hh = alto_l if i != 1 else px(24)
            rrect(self, px(18), y, px(18) + (w - px(36)) * f, y + hh, px(6), fill=base, outline="")
            y += hh + px(12)
        # brillo diagonal que pasa de izquierda a derecha
        x = -px(140) + (w + px(280)) * self._t
        for k in range(10):
            c = mezclar(T.TARJETA, brillo, 1 - abs(k - 4.5) / 4.5)
            self.create_rectangle(x + k * px(14), 2, x + (k + 1) * px(14), h - 2, fill=c, outline="", stipple="gray50")

    def _tick(self) -> None:
        try:
            if not self.winfo_exists():
                return
            self._t = (self._t + 0.025) % 1.0
            self._dibujar()
            self._id = self.after(33, self._tick)
        except tk.TclError:
            pass

    def destroy(self) -> None:
        if self._id:
            try:
                self.after_cancel(self._id)
            except tk.TclError:
                pass
        super().destroy()


class Deslizador(_Lienzo):
    """Control deslizante con teclado (flechas) y foco visible."""

    def __init__(self, master, minimo: float, maximo: float, valor: float, comando, paso: float = 1, fondo: str = T.TARJETA) -> None:
        super().__init__(master, height=px(34), bg=fondo, highlightthickness=0, bd=0, cursor="hand2", takefocus=1)
        self.min, self.max, self.valor, self.comando, self.paso = minimo, maximo, valor, comando, paso
        self.bind("<Configure>", lambda _e: self._dibujar())
        self.bind("<Button-1>", self._mover)
        self.bind("<B1-Motion>", self._mover)
        self.bind("<Left>", lambda _e: self.poner(self.valor - self.paso))
        self.bind("<Right>", lambda _e: self.poner(self.valor + self.paso))
        self.bind("<FocusIn>", lambda _e: self._dibujar())
        self.bind("<FocusOut>", lambda _e: self._dibujar())

    def _mover(self, e) -> None:
        self.focus_set()
        w = max(1, self.winfo_width() - 2 * px(12))
        f = max(0.0, min(1.0, (e.x - px(12)) / w))
        self.poner(round((self.min + (self.max - self.min) * f) / self.paso) * self.paso)

    def poner(self, v: float, avisar: bool = True) -> None:
        v = max(self.min, min(self.max, v))
        cambio = v != self.valor
        self.valor = v
        self._dibujar()
        if cambio and avisar and self.comando:
            self.comando(v)

    def _dibujar(self) -> None:
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 30:
            return
        x0, x1, y = px(12), w - px(12), h / 2
        f = (self.valor - self.min) / (self.max - self.min) if self.max > self.min else 0
        xv = x0 + (x1 - x0) * f
        rrect(self, x0, y - px(3), x1, y + px(3), px(3), fill="#E1E4EA", outline="")
        if xv > x0 + 1:
            rrect(self, x0, y - px(3), xv, y + px(3), px(3), fill=T.ACENTO, outline="")
        r = px(10)
        self.create_oval(xv - r, y - r + 2, xv + r, y + r + 2, fill=T.SOMBRA, outline="")
        self.create_oval(xv - r, y - r, xv + r, y + r, fill="#FFFFFF", outline=T.LINEA, width=px(1.2))
        if _tiene_foco(self):
            self.create_oval(xv - r - 3, y - r - 3, xv + r + 3, y + r + 3, outline=T.ACENTO_OSC, width=px(2.5))


# ===================================================================== páginas

def _nombre_ciudad(d: Datos, id_: str) -> str:
    return next((c.nombre for c in d.ciudades if c.id == id_), id_)


def _pts(d: Datos, ids: list[str]) -> list[tuple[float, float]]:
    por_id = {c.id: c for c in d.ciudades}
    return [(por_id[i].lat, por_id[i].lon) for i in ids if i in por_id]


def _rumbo(a: tuple[float, float], b: tuple[float, float]) -> float:
    dx = (b[1] - a[1]) * math.cos(math.radians((a[0] + b[0]) / 2))
    return math.degrees(math.atan2(dx, b[0] - a[0])) % 360


def _hora(t: datetime) -> str:
    return t.strftime("%H:%M")


_MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")


def _fecha_hora(t: datetime) -> str:
    """'1 dic, 14:30': el mes escrito evita confundir día y mes (01/12 puede ser 1 de diciembre o 12 de enero)."""
    return f"{t.day} {_MESES[t.month - 1]}, {t.strftime('%H:%M')}"


class PaginaViaje(_Marco):
    """Planificador de viajes: compara las tres rutas y permite recorrer la elegida con navegación."""
    nombre = "Viajar"

    def __init__(self, app: "App", padre) -> None:
        super().__init__(padre, bg=T.FONDO)
        self.app = app
        self.analisis: Analisis | None = None
        self.sel = "rapida"
        self.viaje: dict | None = None
        self._job = None
        self.ids_ciudad: dict[str, str] = {}
        self.ids_vehiculo: dict[str, str] = {}

        self.panel = tk.Frame(self, bg=T.FONDO, width=px(430))
        self.panel.pack(side="left", fill="y")
        self.panel.pack_propagate(False)
        tk.Frame(self, bg=T.LINEA, width=1).pack(side="left", fill="y")
        self.mapa = MapaCanvas(self, app)
        self.mapa.pack(side="left", fill="both", expand=True)
        self.mapa.al_click_ciudad = self._click_mapa
        self.scroll = Desplazable(self.panel)
        self.scroll.pack(fill="both", expand=True)
        marco = tk.Frame(self.scroll.interior, bg=T.FONDO)
        marco.pack(fill="x", padx=px(18), pady=px(16))

        etiqueta(marco, "Planifica tu viaje", 24, True, fondo=T.FONDO).pack(anchor="w")
        etiqueta(marco, "Compara la ruta más rápida, la más corta y la más económica entre capitales.", 13, color=T.SUAVE,
                 fondo=T.FONDO, wraplength=px(380), justify="left").pack(anchor="w", pady=(2, 14))

        busc = tarjeta(marco)
        busc.pack(fill="x")
        fila = tk.Frame(busc.cuerpo, bg=T.TARJETA)
        fila.pack(fill="x")
        self.guia = tk.Canvas(fila, width=px(24), height=px(86), bg=T.TARJETA, highlightthickness=0)
        self.guia.pack(side="left", padx=(0, px(8)))
        self.guia.create_oval(px(5), px(11), px(19), px(25), fill=T.OK, outline="")
        self.guia.create_line(px(12), px(32), px(12), px(52), fill=T.TENUE, dash=(2, 4), width=px(2))
        self.guia.create_rectangle(px(6), px(58), px(18), px(70), fill=T.PELIGRO, outline="")
        centro = tk.Frame(fila, bg=T.TARJETA)
        centro.pack(side="left", fill="x", expand=True)
        self.c_origen = CiudadBox(centro)
        self.c_origen.pack(fill="x", pady=(0, px(10)))
        self.c_destino = CiudadBox(centro)
        self.c_destino.pack(fill="x")
        Boton(fila, "↕", self.intercambiar, ancho=38, alto=38, suave=True, tam=16).pack(side="left", padx=(px(8), 0))
        tk.Frame(busc.cuerpo, bg=T.TARJETA, height=px(10)).pack()
        self.c_vehiculo = ttk.Combobox(busc.cuerpo, state="readonly", font=F(13))
        self.c_vehiculo.pack(fill="x")
        self.info_comb = etiqueta(busc.cuerpo, "", 12, color=T.SUAVE, anchor="w", justify="left", wraplength=px(370))
        self.info_comb.pack(fill="x", pady=(8, 10))
        Boton(busc.cuerpo, "Buscar rutas", self.calcular, primario=True, alto=42, tam=14).pack(fill="x")
        self.aviso = etiqueta(busc.cuerpo, "", 12, color=T.PELIGRO, anchor="w", justify="left", wraplength=px(370))
        self.aviso.pack(fill="x")

        self.res = tk.Frame(marco, bg=T.FONDO)
        self.res.pack(fill="x", pady=(14, 0))
        self.vacio = estado_vacio(self.res, "Aún no hay rutas", "Elige origen y destino, o toca dos ciudades en el mapa. Luego pulsa Buscar rutas.")
        self.vacio.pack(fill="x")
        self._siguiente_toque = "origen"
        for c in (self.c_origen, self.c_destino):
            c.bind("<<ComboboxSelected>>", lambda _e: self._previsualizar())
        self.c_vehiculo.bind("<<ComboboxSelected>>", lambda _e: self._info_combustible())

    # ---- datos de los selectores
    def refrescar(self) -> None:
        d = self.app.d
        ciudades = sorted((c for c in d.ciudades if c.activo), key=lambda c: c.nombre)
        self.ids_ciudad = {f"{c.nombre} · {c.departamento}": c.id for c in ciudades}
        nombres = list(self.ids_ciudad)
        self.c_origen.poner(nombres)
        self.c_destino.poner(nombres)
        for combo, por_defecto in ((self.c_origen, "BOG"), (self.c_destino, "PEI")):
            if combo.get() not in self.ids_ciudad:
                combo.set(next((n for n, i in self.ids_ciudad.items() if i == por_defecto), nombres[0] if nombres else ""))
        veh = [v for v in d.vehiculos if v.activo]
        self.ids_vehiculo = {f"{v.placa} · {v.marca} {v.modelo}": v.placa for v in veh}
        self.c_vehiculo["values"] = list(self.ids_vehiculo)
        if self.c_vehiculo.get() not in self.ids_vehiculo:
            self.c_vehiculo.set(next(iter(self.ids_vehiculo), ""))
        self._info_combustible()
        self.mapa.redibujar()
        if self.analisis and not self.viaje:      # los datos cambiaron: el resultado anterior ya no vale
            self.analisis = None
            self._limpiar_resultados()
            self.mapa.poner_rutas([])
        self._previsualizar(False)

    def _info_combustible(self) -> None:
        v = buscar_vehiculo(self.app.d, self.ids_vehiculo.get(self.c_vehiculo.get(), ""))
        if not v:
            self.info_comb.config(text="No hay vehículos activos. Agrega uno en Datos para calcular el combustible.")
        elif not self.app.fav.hay():
            self.info_comb.config(text=f"{v.categoria.title()} · {v.km_por_galon:.0f} km/gal · {v.combustible}.\n"
                                       "Elige tu gasolinera favorita (arriba a la derecha) para calcular el combustible.")
        else:
            try:
                p = self.app.fav.precio_galon(self.app.d, v)
                self.info_comb.config(text=f"{v.categoria.title()} · {v.km_por_galon:.0f} km/gal · {v.combustible} a {pesos(p)}/gal en {self.app.fav.marca}")
            except ValueError as e:
                self.info_comb.config(text=str(e))

    def _id(self, combo) -> str:
        return self.ids_ciudad.get(combo.get(), "")

    def _previsualizar(self, ajustar: bool = True) -> None:
        """Marca origen y destino en el mapa mientras se eligen."""
        o, t = self._id(self.c_origen), self._id(self.c_destino)
        self.mapa.origen, self.mapa.destino = o or None, t or None
        if not self.analisis:
            self.mapa.redibujar()
            if ajustar and o and t:
                self.mapa.ver_puntos(_pts(self.app.d, [o, t]), margen=0.55)

    def _click_mapa(self, id_: str) -> None:
        if self.viaje:
            return
        nombre = next((n for n, i in self.ids_ciudad.items() if i == id_), None)
        if not nombre:
            return
        if self._siguiente_toque == "origen":
            self.c_origen.set(nombre)
            self._siguiente_toque = "destino"
        else:
            self.c_destino.set(nombre)
            self._siguiente_toque = "origen"
        self.analisis = None
        self._limpiar_resultados()
        self.mapa.poner_rutas([])
        self._previsualizar(False)

    def intercambiar(self) -> None:
        o, t = self.c_origen.get(), self.c_destino.get()
        self.c_origen.set(t)
        self.c_destino.set(o)
        self._previsualizar()

    # ---- cálculo
    def calcular(self) -> None:
        self.detener_viaje()
        self.aviso.config(text="")
        o, t = self._id(self.c_origen), self._id(self.c_destino)
        if not o or not t:
            self.aviso.config(text="Faltan datos. Elige el origen y el destino de la lista.")
            return
        if not self.app.fav.hay():
            self.aviso.config(text="Falta la gasolinera favorita. El combustible se calcula con su precio. Elígela arriba a la derecha.")
            self.app.pedir_favorita()
            return
        v = buscar_vehiculo(self.app.d, self.ids_vehiculo.get(self.c_vehiculo.get(), ""))
        if v is None:
            self.aviso.config(text="Falta el vehículo. Elige uno activo de la lista o agrégalo en Datos.")
            return
        try:
            self.analisis = analizar(self.app.d, o, t, v, self.app.fav)
        except ValueError as e:
            self.analisis = None
            self.aviso.config(text=str(e))
            self._limpiar_resultados()
            self.mapa.poner_rutas([])
            return
        self.vehiculo_sel = v
        self.sel = "economica" if (self.analisis.economica.camino.nodos != self.analisis.rapida.camino.nodos
                                   and self.analisis.economica.resumen.total < self.analisis.rapida.resumen.total) else "rapida"
        self._construir_resultados()
        self.app.mensaje(f"Rutas calculadas: {_nombre_ciudad(self.app.d, o)} → {_nombre_ciudad(self.app.d, t)}")

    def _opciones(self) -> dict[str, Opcion]:
        a = self.analisis
        return {"rapida": a.rapida, "corta": a.corta, "economica": a.economica}

    def _limpiar_resultados(self) -> None:
        for w in self.res.winfo_children():
            w.destroy()
        self.vacio = estado_vacio(self.res, "Aún no hay rutas", "Elige origen y destino, o toca dos ciudades en el mapa. Luego pulsa Buscar rutas.")
        self.vacio.pack(fill="x")

    def _construir_resultados(self) -> None:
        for w in self.res.winfo_children():
            w.destroy()
        ops = self._opciones()
        mejor_t = min(o.resumen.minutos for o in ops.values())
        mejor_c = min(o.resumen.total for o in ops.values())
        mejor_k = min(o.resumen.km for o in ops.values())
        # rutas con el mismo camino se muestran juntas: tres tarjetas iguales solo estorban
        self.grupos: dict[str, list[str]] = {}
        por_camino: dict[tuple, str] = {}
        for clave in ("rapida", "economica", "corta"):
            k = tuple(ops[clave].camino.nodos)
            rep = por_camino.setdefault(k, clave)
            self.grupos.setdefault(rep, []).append(clave)
        etiqueta(self.res, "Rutas disponibles" if len(self.grupos) > 1 else "Ruta recomendada", 15, True, fondo=T.FONDO).pack(anchor="w", pady=(0, 8))
        self.tarjetas: dict[str, tk.Frame] = {}
        for rep, claves in self.grupos.items():
            op = ops[rep]
            r = op.resumen
            if len(claves) == 3:
                titulo = "Mejor opción en todo"
            else:
                titulo = " y ".join(NOMBRE_OPCION[c] if i == 0 else NOMBRE_OPCION[c].lower() for i, c in enumerate(claves))
            marcas = []
            if len(claves) == 1:
                if r.minutos == mejor_t:
                    marcas.append(("Más rápida", COLOR_OPCION["rapida"]))
                if r.total == mejor_c:
                    marcas.append(("Más barata", COLOR_OPCION["economica"]))
                if r.km == mejor_k:
                    marcas.append(("Más corta", COLOR_OPCION["corta"]))
            t = tk.Frame(self.res, bg=T.TARJETA, highlightthickness=2, highlightbackground=T.LINEA, bd=0, cursor="hand2", takefocus=1)
            t.pack(fill="x", pady=(0, px(8)))
            t.bind("<Return>", lambda _e, c=rep: self._seleccionar(c))
            t.bind("<space>", lambda _e, c=rep: self._seleccionar(c))
            barra = tk.Frame(t, bg=COLOR_OPCION[rep], width=px(6))
            barra.pack(side="left", fill="y")
            cuerpo = tk.Frame(t, bg=T.TARJETA)
            cuerpo.pack(side="left", fill="both", expand=True, padx=px(12), pady=px(10))
            sup = tk.Frame(cuerpo, bg=T.TARJETA)
            sup.pack(fill="x")
            etiqueta(sup, titulo, 13, True, color=oscuro(COLOR_OPCION[rep])).pack(side="left")
            etiqueta(sup, pesos(r.total), 17, True).pack(side="right")
            med = tk.Frame(cuerpo, bg=T.TARJETA)
            med.pack(fill="x", pady=(2, 0))
            etiqueta(med, horas(r.minutos), 20, True).pack(side="left")
            etiqueta(med, f"{r.km:.0f} km · {r.peajes} peaje{'' if r.peajes == 1 else 's'}", 12, color=T.SUAVE).pack(side="right")
            via = " → ".join(_nombre_ciudad(self.app.d, n) for n in op.camino.nodos)
            etiqueta(cuerpo, "Por " + via, 12, color=T.SUAVE, anchor="w", justify="left", wraplength=px(330)).pack(fill="x", pady=(4, 0))
            if marcas:
                chips = tk.Frame(cuerpo, bg=T.TARJETA)
                chips.pack(fill="x", pady=(6, 0))
                for texto, color in marcas:
                    Etiqueta(chips, texto, color).pack(side="left", padx=(0, 6))
            self._enlazar(t, rep)
            self.tarjetas[rep] = t
        if len(self.grupos) == 1:
            etiqueta(self.res, "Las tres rutas coinciden: es la más rápida, la más corta y la más económica.", 12, color=T.SUAVE, fondo=T.FONDO,
                     wraplength=px(380), justify="left", anchor="w").pack(fill="x", pady=(0, 6))
        self.detalle = tk.Frame(self.res, bg=T.FONDO)
        self.detalle.pack(fill="x")
        self.sel = next(r for r, g in self.grupos.items() if self.sel in g)
        self._seleccionar(self.sel, ajustar=True)

    def _enlazar(self, w, clave: str) -> None:
        w.bind("<Button-1>", lambda _e, c=clave: self._seleccionar(c))
        for h in w.winfo_children():
            self._enlazar(h, clave)

    def _seleccionar(self, clave: str, ajustar: bool = False) -> None:
        if self.viaje:
            return
        clave = next((r for r, g in self.grupos.items() if clave in g), clave)
        self.sel = clave
        for k, t in self.tarjetas.items():
            t.config(highlightbackground=COLOR_OPCION[k] if k == clave else T.LINEA)
        ops = self._opciones()
        rutas = []
        orden = [k for k in self.grupos if k != clave] + [clave]
        for k in orden:
            ids = ops[k].camino.nodos
            rutas.append({"pts": _pts(self.app.d, ids), "ids": ids, "color": COLOR_OPCION[k], "ancho": 7, "sel": k == clave})
        self.mapa.origen, self.mapa.destino = self.analisis.rapida.camino.nodos[0], self.analisis.rapida.camino.nodos[-1]
        self.mapa.poner_rutas(rutas)
        if ajustar:
            todas = sum((r["pts"] for r in rutas), [])
            self.mapa.ver_puntos(todas, margen=0.66)
        self._construir_detalle()

    def _construir_detalle(self) -> None:
        for w in self.detalle.winfo_children():
            w.destroy()
        d = self.app.d
        op = self._opciones()[self.sel]
        r = op.resumen
        v = self.vehiculo_sel
        # desglose de costo
        etiqueta(self.detalle, "Costo del viaje", 15, True, fondo=T.FONDO).pack(anchor="w", pady=(10, 8))
        c = tarjeta(self.detalle)
        c.pack(fill="x")
        for texto, valor, fuerte in ((f"Peajes ({r.peajes})", pesos(r.costo_peajes), False),
                                     (f"Combustible ({r.galones:.1f} gal {v.combustible})", pesos(r.costo_combustible), False),
                                     ("Total estimado", pesos(r.total), True)):
            f = tk.Frame(c.cuerpo, bg=T.TARJETA)
            f.pack(fill="x", pady=px(2))
            etiqueta(f, texto, 13, fuerte, color=T.TEXTO if fuerte else T.SUAVE).pack(side="left")
            etiqueta(f, valor, 14 if fuerte else 13, fuerte).pack(side="right")
        etiqueta(c.cuerpo, f"Combustible a precio de {self.app.fav.marca}.", 11, color=T.TENUE, anchor="w").pack(fill="x", pady=(4, 0))
        Boton(self.detalle, "Iniciar viaje con navegación", self.iniciar_viaje, primario=True, alto=44, tam=14,
              fondo=T.FONDO).pack(fill="x", pady=(12, 0))
        Boton(self.detalle, "Ver estas rutas en Folium", lambda: self.app.abrir_mapa_folium(self.analisis), alto=38, suave=True,
              fondo=T.FONDO).pack(fill="x", pady=(8, 0))

        # itinerario
        etiqueta(self.detalle, "Itinerario", 15, True, fondo=T.FONDO).pack(anchor="w", pady=(18, 8))
        it = tarjeta(self.detalle, 12)
        it.pack(fill="x")
        nodos = op.camino.nodos
        for i, n in enumerate(nodos):
            fila = tk.Frame(it.cuerpo, bg=T.TARJETA)
            fila.pack(fill="x")
            g = tk.Canvas(fila, width=px(22), height=px(46), bg=T.TARJETA, highlightthickness=0)
            g.pack(side="left")
            col = T.OK if i == 0 else (T.PELIGRO if i == len(nodos) - 1 else T.ACENTO)
            if i > 0:
                g.create_line(px(11), 0, px(11), px(17), fill=T.LINEA, width=px(3))
            if i < len(nodos) - 1:
                g.create_line(px(11), px(23), px(11), px(46), fill=T.LINEA, width=px(3))
            g.create_oval(px(5), px(11), px(17), px(23), fill=col, outline="")
            txt = tk.Frame(fila, bg=T.TARJETA)
            txt.pack(side="left", fill="x", expand=True, padx=(px(8), 0))
            etiqueta(txt, _nombre_ciudad(d, n), 13, True, anchor="w").pack(fill="x", pady=(px(8), 0))
            if i < len(nodos) - 1:
                tr = buscar_ruta(d, n, nodos[i + 1])
                if tr:
                    etiqueta(txt, f"{tr.km:.0f} km · {horas(tr.minutos)}" + (f" · {tr.peajes} peaje{'' if tr.peajes == 1 else 's'}" if tr.peajes else ""),
                             12, color=T.SUAVE, anchor="w").pack(fill="x")

        # recomendaciones
        etiqueta(self.detalle, "Recomendaciones", 15, True, fondo=T.FONDO).pack(anchor="w", pady=(18, 8))
        rc = tarjeta(self.detalle, 12)
        rc.pack(fill="x", pady=(0, px(20)))
        for s in self.analisis.alertas:
            if s.startswith("Ahorro"):
                col, ico = T.OK, "$"
            elif s.startswith(("Viaje de", "Los peajes", "La categoría")):
                col, ico = T.AVISO, "!"
            else:
                col, ico = T.ACENTO, "i"
            f = tk.Frame(rc.cuerpo, bg=T.TARJETA)
            f.pack(fill="x", pady=px(5))
            ic = tk.Canvas(f, width=px(26), height=px(26), bg=T.TARJETA, highlightthickness=0)
            ic.pack(side="left", anchor="n")
            ic.create_oval(1, 1, px(25), px(25), fill=mezclar(col, "#FFFFFF", .85), outline="")
            ic.create_text(px(13), px(13), text=ico, fill=oscuro(col), font=F(13, True))
            etiqueta(f, s, 12, anchor="w", justify="left", wraplength=px(320)).pack(side="left", fill="x", expand=True, padx=(px(10), 0))

    # ---- navegación (recorrido simulado)
    def iniciar_viaje(self) -> None:
        if not self.analisis:
            return
        d = self.app.d
        op = self._opciones()[self.sel]
        nodos = op.camino.nodos
        tramos = []
        for a, b in zip(nodos, nodos[1:]):
            r = buscar_ruta(d, a, b)
            if r:
                tramos.append((a, b, float(r.minutos), r.km))
        self.viaje = {"nodos": nodos, "tramos": tramos, "t": 0.0, "total": sum(x[2] for x in tramos), "pausa": False,
                      "vel": 60, "ini": datetime.now(), "fin": False, "resumen": op.resumen}
        self.mapa.rutas = [{"pts": _pts(d, nodos), "ids": nodos, "color": COLOR_OPCION[self.sel], "ancho": 8, "sel": True}]
        self.mapa.origen, self.mapa.destino = nodos[0], nodos[-1]
        self.mapa.seguir = True
        self.mapa.meta[2] = 3.2
        self.app.mensaje("Navegación iniciada. Puedes pausar o cambiar la velocidad de la simulación.")
        self._bucle_viaje()

    def detener_viaje(self) -> None:
        if self._job:
            self.after_cancel(self._job)
            self._job = None
        if self.viaje:
            self.viaje = None
            self.mapa.vehiculo = None
            self.mapa.pulso = None
            self.mapa.hud = None
            self.mapa.seguir = False
            if self.analisis:
                self._seleccionar(self.sel, ajustar=True)
            else:
                self.mapa.redibujar()

    def _posicion(self, t: float):
        v = self.viaje
        d = self.app.d
        acum = 0.0
        por_id = {c.id: c for c in d.ciudades}
        for i, (a, b, mins, km) in enumerate(v["tramos"]):
            if t <= acum + mins or i == len(v["tramos"]) - 1:
                f = 0.0 if mins <= 0 else max(0.0, min(1.0, (t - acum) / mins))
                ca, cb = por_id[a], por_id[b]
                lat, lon = ca.lat + (cb.lat - ca.lat) * f, ca.lon + (cb.lon - ca.lon) * f
                return lat, lon, _rumbo((ca.lat, ca.lon), (cb.lat, cb.lon)), i, f
            acum += mins
        return None

    def _bucle_viaje(self) -> None:
        v = self.viaje
        if not v:
            return
        d = self.app.d
        if not v["pausa"] and not v["fin"]:
            v["t"] = min(v["total"], v["t"] + v["vel"] * 0.04)
        pos = self._posicion(v["t"])
        if pos:
            lat, lon, rumbo, i, f = pos
            self.mapa.vehiculo = (lat, lon, rumbo)
            restante = max(0.0, v["total"] - v["t"])
            km_rest = sum(x[3] for x in v["tramos"][i + 1:]) + v["tramos"][i][3] * (1 - f)
            llegada = datetime.now() + timedelta(minutes=restante)
            a, b, mins, km = v["tramos"][i]
            if restante <= 0.01:
                v["fin"] = True
            if v["fin"]:
                destino = _nombre_ciudad(d, v["nodos"][-1])
                r = v["resumen"]
                self.mapa.pulso = (lat, lon)
                hud = {"titulo": f"¡Llegaste a {destino}!", "sub": f"{r.km:.0f} km en {horas(r.minutos)} · {pesos(r.total)} en total",
                       "icono": "✓", "color": T.OK,
                       "estado": {"llegada": "Viaje terminado", "detalle": f"Costo: {pesos(r.peajes and r.costo_peajes)} de peajes + {pesos(r.costo_combustible)} de combustible",
                                  "avance": 1.0},
                       "botones": [("Cerrar", self.detener_viaje)]}
            else:
                nombre_sig = _nombre_ciudad(d, b)
                km_tramo = km * (1 - f)
                hud = {"titulo": f"Siga hacia {nombre_sig}", "sub": f"en {km_tramo:.0f} km · saliendo de {_nombre_ciudad(d, a)}",
                       "icono": "➜", "color": T.ACENTO,
                       "estado": {"llegada": f"Llegada {_hora(llegada)}", "detalle": f"{horas(int(restante + 0.5))} · {km_rest:.0f} km restantes",
                                  "avance": v["t"] / v["total"] if v["total"] else 1.0},
                       "botones": [("Finalizar", self.detener_viaje), ("Reanudar" if v["pausa"] else "Pausar", self._alternar_pausa),
                                   (f"Velocidad ×{v['vel']}", self._cambiar_vel)]}
            self.mapa.hud = hud
            self.mapa._dibujar_ui()
            self.mapa._tick_dinamico()
        self._job = self.after(40, self._bucle_viaje)

    def _alternar_pausa(self) -> None:
        if self.viaje:
            self.viaje["pausa"] = not self.viaje["pausa"]

    def _cambiar_vel(self) -> None:
        if self.viaje:
            vels = [15, 60, 180, 600]
            self.viaje["vel"] = vels[(vels.index(self.viaje["vel"]) + 1) % len(vels)] if self.viaje["vel"] in vels else 60

    def al_salir(self) -> None:
        pass


class PaginaConductores(_Marco):
    """Seguimiento de conductores: dónde está cada uno, cuánto tarda en llegar y simulación del avance."""
    nombre = "Conductores"

    def __init__(self, app: "App", padre) -> None:
        super().__init__(padre, bg=T.FONDO)
        self.app = app
        self.corriendo = False
        self._job = None
        self.ids_ciudad: dict[str, str] = {}
        self.sel: str | None = None
        self.eventos: list[str] = []

        self.panel = tk.Frame(self, bg=T.FONDO, width=px(430))
        self.panel.pack(side="left", fill="y")
        self.panel.pack_propagate(False)
        tk.Frame(self, bg=T.LINEA, width=1).pack(side="left", fill="y")
        self.mapa = MapaCanvas(self, app)
        self.mapa.pack(side="left", fill="both", expand=True)
        self.mapa.al_click_conductor = self.elegir
        self.mapa.al_click_ciudad = self._click_ciudad
        self.scroll = Desplazable(self.panel)
        self.scroll.pack(fill="both", expand=True)
        marco = tk.Frame(self.scroll.interior, bg=T.FONDO)
        marco.pack(fill="x", padx=px(18), pady=px(16))

        etiqueta(marco, "Conductores", 24, True, fondo=T.FONDO).pack(anchor="w")
        etiqueta(marco, "Mira dónde está cada conductor, cuándo llegaría a una ciudad y quién está más cerca.", 13, color=T.SUAVE,
                 fondo=T.FONDO, wraplength=px(380), justify="left").pack(anchor="w", pady=(2, 14))

        busc = tarjeta(marco)
        busc.pack(fill="x")
        etiqueta(busc.cuerpo, "¿A qué ciudad necesitas un conductor?", 13, True, anchor="w").pack(fill="x", pady=(0, 8))
        self.c_destino = CiudadBox(busc.cuerpo)
        self.c_destino.pack(fill="x")
        self.c_destino.bind("<<ComboboxSelected>>", lambda _e: self.actualizar())
        fila = tk.Frame(busc.cuerpo, bg=T.TARJETA)
        fila.pack(fill="x", pady=(10, 0))
        Boton(fila, "Buscar conductor más cercano", self.actualizar, primario=True, alto=40).pack(side="left", fill="x", expand=True)
        Boton(fila, "Limpiar", self._quitar_destino, alto=40, suave=True).pack(side="left", padx=(px(8), 0))
        Boton(busc.cuerpo, "Ver conductores en Folium", lambda: app.abrir_mapa_folium(None, self._destino() or None), alto=36, suave=True).pack(fill="x", pady=(8, 0))

        sim = tarjeta(marco)
        sim.pack(fill="x", pady=(px(12), 0))
        sup = tk.Frame(sim.cuerpo, bg=T.TARJETA)
        sup.pack(fill="x")
        etiqueta(sup, "Hora simulada", 13, True).pack(side="left")
        self.reloj = etiqueta(sup, "", 13, True, color=T.ACENTO)
        self.reloj.pack(side="right")
        etiqueta(sim.cuerpo, "Minutos que avanza cada paso", 12, color=T.SUAVE, anchor="w").pack(fill="x", pady=(10, 4))
        self.paso = tk.IntVar(value=30)
        Segmentado(sim.cuerpo, [("15", 15), ("30", 30), ("60", 60), ("120", 120), ("240", 240)], 30,
                   lambda v: self.paso.set(v)).pack(fill="x")
        f3 = tk.Frame(sim.cuerpo, bg=T.TARJETA)
        f3.pack(fill="x", pady=(8, 0))
        self.b_play = Boton(f3, "▶  Simular en vivo", self.alternar, primario=True, alto=38)
        self.b_play.pack(side="left", fill="x", expand=True)
        Boton(f3, "Avanzar un paso", self.avanzar, alto=38).pack(side="left", padx=(px(8), 0))
        self.registro = tk.Frame(sim.cuerpo, bg=T.TARJETA)
        self.registro.pack(fill="x")

        etiqueta(marco, "En la carretera", 15, True, fondo=T.FONDO).pack(anchor="w", pady=(18, 8))
        self.lista = tk.Frame(marco, bg=T.FONDO)
        self.lista.pack(fill="x", pady=(0, px(20)))

    def refrescar(self) -> None:
        d = self.app.d
        ciudades = sorted((c for c in d.ciudades if c.activo), key=lambda c: c.nombre)
        self.ids_ciudad = {f"{c.nombre} · {c.departamento}": c.id for c in ciudades}
        self.c_destino.poner(list(self.ids_ciudad))
        if self.c_destino.get() and self.c_destino.get() not in self.ids_ciudad:
            self.c_destino.set("")
        self.actualizar(False)

    def _destino(self) -> str:
        return self.ids_ciudad.get(self.c_destino.get(), "")

    def _click_ciudad(self, id_: str) -> None:
        nombre = next((n for n, i in self.ids_ciudad.items() if i == id_), None)
        if nombre:
            self.c_destino.set(nombre)
            self.actualizar(False)

    def _quitar_destino(self) -> None:
        self.c_destino.set("")
        self.sel = None
        self.actualizar(False)

    def elegir(self, id_: str) -> None:
        self.sel = None if self.sel == id_ else id_
        self.actualizar(False)

    def actualizar(self, ajustar: bool = True) -> None:
        d, ahora = self.app.d, self.app.ahora
        dest = self._destino()
        self.reloj.config(text=_fecha_hora(ahora))
        filas = []
        for c in d.conductores:
            if not c.activo:
                continue
            p = seguimiento.posicion(d, c)
            e = seguimiento.calcular_eta(d, c, dest, ahora) if dest else None
            filas.append((c, p, e))
        if dest:
            filas.sort(key=lambda f: (f[0].estado == "descanso", not (f[2] and f[2].ok), f[2].minutos if f[2] and f[2].ok else 10 ** 9))
        for w in self.lista.winfo_children():
            w.destroy()
        if not filas:
            estado_vacio(self.lista, "No hay conductores", "Agrega conductores en Datos, sección Conductores, y aquí verás dónde están.").pack(fill="x")
        primero = True
        for c, p, e in filas:
            es_cercano = bool(dest and e and e.ok and c.estado != "descanso" and primero)
            if es_cercano:
                primero = False
            self._tarjeta_conductor(c, p, e, es_cercano)
        # mapa
        self.mapa.cond_sel = self.sel
        self.mapa.origen = None
        self.mapa.destino = dest or None
        rutas = []
        if dest:
            objetivo = self.sel
            if objetivo is None and filas and filas[0][2] and filas[0][2].ok and filas[0][0].estado != "descanso":
                objetivo = filas[0][0].id
            for c, p, e in filas:
                if c.id == objetivo and e and e.ok and p.ok:
                    ids = e.ruta
                    pts = [(p.lat, p.lon)] + _pts(d, ids)
                    rutas.append({"pts": pts, "ids": ids, "color": T.ACENTO, "ancho": 7, "sel": True})
        self.mapa.rutas = rutas
        self.mapa.redibujar()
        if ajustar:
            pts = []
            for r in rutas:
                pts += r["pts"]
            if len({(round(a, 2), round(b, 2)) for a, b in pts}) > 1:
                self.mapa.ver_puntos(pts, margen=0.6)
            else:
                self.mapa.ver_todo()

    def _tarjeta_conductor(self, c: Conductor, p, e, cercano: bool) -> None:
        sel = c.id == self.sel
        t = tk.Frame(self.lista, bg=T.TARJETA, highlightthickness=2, highlightbackground=T.ACENTO if sel else (T.OK if cercano else T.LINEA),
                     bd=0, cursor="hand2")
        t.pack(fill="x", pady=(0, px(8)))
        cuerpo = tk.Frame(t, bg=T.TARJETA)
        cuerpo.pack(fill="x", padx=px(12), pady=px(10))
        col = COLOR_ESTADO_COND.get(c.estado, "#8E8E93")
        av = tk.Canvas(cuerpo, width=px(44), height=px(44), bg=T.TARJETA, highlightthickness=0)
        av.pack(side="left", anchor="n")
        av.create_oval(1, 1, px(43), px(43), fill=mezclar(col, "#FFFFFF", .82), outline="")
        ini = "".join(x[0] for x in c.nombre.split()[:2]).upper()
        av.create_text(px(22), px(22), text=ini, fill=col, font=F(15, True))
        medio = tk.Frame(cuerpo, bg=T.TARJETA)
        medio.pack(side="left", fill="x", expand=True, padx=(px(12), 0))
        fila = tk.Frame(medio, bg=T.TARJETA)
        fila.pack(fill="x")
        etiqueta(fila, c.nombre, 14, True, anchor="w").pack(side="left")
        veh = buscar_vehiculo(self.app.d, c.placa)
        etiqueta(medio, f"{c.placa}" + (f" · {veh.marca} {veh.modelo}" if veh else ""), 12, color=T.SUAVE, anchor="w").pack(fill="x")
        etiqueta(medio, p.texto if p.ok else "Sin ubicación", 12, anchor="w", justify="left").pack(fill="x", pady=(2, 0))
        chips = tk.Frame(medio, bg=T.TARJETA)
        chips.pack(fill="x", pady=(6, 0))
        Etiqueta(chips, TEXTO_ESTADO_COND.get(c.estado, c.estado), col).pack(side="left", padx=(0, 6))
        if cercano:
            Etiqueta(chips, "Más cercano", T.OK).pack(side="left", padx=(0, 6))
        if e is not None:
            if e.ok:
                der = tk.Frame(cuerpo, bg=T.TARJETA)
                der.pack(side="right", anchor="n")
                etiqueta(der, horas(e.minutos), 14, True, anchor="e").pack(anchor="e")
                etiqueta(der, "llega " + _fecha_hora(e.llegada), 11, color=T.SUAVE, anchor="e").pack(anchor="e")
                etiqueta(der, f"{e.km:.0f} km", 11, color=T.SUAVE, anchor="e").pack(anchor="e")
            else:
                etiqueta(medio, e.error, 11, color=T.PELIGRO, anchor="w", justify="left", wraplength=px(240)).pack(fill="x")
        self._enlazar(t, c.id)

    def _enlazar(self, w, id_: str) -> None:
        w.bind("<Button-1>", lambda _e, i=id_: self.elegir(i))
        for h in w.winfo_children():
            self._enlazar(h, id_)

    # ---- simulación
    def avanzar(self) -> None:
        minutos = int(self.paso.get())
        llegadas = seguimiento.avanzar(self.app.d, minutos)
        self.app.ahora += timedelta(minutes=minutos)
        self.app.modificado = True
        for l in llegadas:
            self.eventos.insert(0, f"{_hora(self.app.ahora)} · {l}")
        self.eventos = self.eventos[:4]
        for w in self.registro.winfo_children():
            w.destroy()
        for x in self.eventos:
            etiqueta(self.registro, "✓ " + x, 12, color=T.OK, anchor="w", justify="left", wraplength=px(340)).pack(fill="x", pady=(px(6), 0))
        if llegadas:
            self.app.mensaje("  ·  ".join(llegadas))
        self.app.refrescar_todo()

    def alternar(self) -> None:
        self.corriendo = not self.corriendo
        self.b_play.poner("⏸  Pausar" if self.corriendo else "▶  Simular en vivo")
        if self.corriendo:
            self._paso_vivo()

    def _paso_vivo(self) -> None:
        if self.corriendo:
            self.avanzar()
            self._job = self.after(1500, self._paso_vivo)


class PaginaMapa(_Marco):
    """El mapa de Colombia a pantalla completa, con capas."""
    nombre = "Mapa"

    def __init__(self, app: "App", padre) -> None:
        super().__init__(padre, bg=T.FONDO)
        self.app = app
        self.mapa = MapaCanvas(self, app)
        self.mapa.pack(fill="both", expand=True)
        self.mapa.al_click_ciudad = self._ciudad
        self.mapa.al_click_conductor = self._conductor
        panel = tk.Frame(self, bg=T.TARJETA, highlightbackground=T.LINEA, highlightthickness=1)
        panel.place(x=px(20), y=px(20))
        etiqueta(panel, "Capas", 13, True).pack(anchor="w", padx=px(14), pady=(px(10), px(4)))
        self.vars = {}
        for clave, texto in (("red", "Red de carreteras"), ("ciudades", "Ciudades"), ("nombres", "Nombres"), ("conductores", "Conductores")):
            v = tk.BooleanVar(value=True)
            self.vars[clave] = v
            tk.Checkbutton(panel, text=texto, variable=v, bg=T.TARJETA, activebackground=T.TARJETA, font=F(13), anchor="w",
                           selectcolor=T.TARJETA, command=self._capas, highlightthickness=0, bd=0).pack(fill="x", padx=px(10), pady=px(1))
        tk.Frame(panel, bg=T.LINEA, height=1).pack(fill="x", padx=px(12), pady=(px(6), px(8)))
        Boton(panel, "Abrir en Folium", lambda: app.abrir_mapa_folium(), alto=34, suave=True).pack(fill="x", padx=px(12), pady=(0, px(12)))
        self.info = tk.Frame(self, bg=T.TARJETA, highlightbackground=T.LINEA, highlightthickness=1)
        self.leyenda = tk.Frame(self, bg=T.TARJETA, highlightbackground=T.LINEA, highlightthickness=1)
        self.leyenda.place(x=px(20), rely=1.0, y=-px(20), anchor="sw")
        for texto, col in (("En ruta", COLOR_ESTADO_COND["en_ruta"]), ("Disponible", COLOR_ESTADO_COND["disponible"]), ("Descansando", COLOR_ESTADO_COND["descanso"])):
            f = tk.Frame(self.leyenda, bg=T.TARJETA)
            f.pack(side="left", padx=px(10), pady=px(8))
            c = tk.Canvas(f, width=px(14), height=px(14), bg=T.TARJETA, highlightthickness=0)
            c.pack(side="left")
            c.create_oval(1, 1, px(13), px(13), fill=col, outline="")
            etiqueta(f, texto, 12, color=T.SUAVE).pack(side="left", padx=(px(5), 0))

    def _capas(self) -> None:
        self.mapa.capas = {k: v.get() for k, v in self.vars.items()}
        self.mapa.redibujar()

    def refrescar(self) -> None:
        self.mapa.redibujar()

    def _ciudad(self, id_: str) -> None:
        d = self.app.d
        c = next((c for c in d.ciudades if c.id == id_), None)
        if not c:
            return
        for w in self.info.winfo_children():
            w.destroy()
        etiqueta(self.info, c.nombre, 16, True).pack(anchor="w", padx=px(16), pady=(px(12), 0))
        etiqueta(self.info, f"{c.departamento} · {c.lat:.4f}, {c.lon:.4f}", 12, color=T.SUAVE).pack(anchor="w", padx=px(16))
        tramos = [r for r in d.rutas if r.activo and id_ in (r.origen, r.destino)]
        etiqueta(self.info, f"{len(tramos)} tramos conectados", 12, True).pack(anchor="w", padx=px(16), pady=(px(8), px(2)))
        for r in tramos[:7]:
            otro = r.destino if r.origen == id_ else r.origen
            etiqueta(self.info, f"{_nombre_ciudad(d, otro)}  ·  {r.km:.0f} km  ·  {horas(r.minutos)}", 12, color=T.TEXTO).pack(anchor="w", padx=px(16))
        tk.Frame(self.info, bg=T.TARJETA, height=px(12)).pack()
        self.info.place(relx=1.0, x=-px(20), y=px(20), anchor="ne")
        self.info.lift()

    def _conductor(self, id_: str) -> None:
        d = self.app.d
        c = next((c for c in d.conductores if c.id == id_), None)
        if not c:
            return
        p = seguimiento.posicion(d, c)
        for w in self.info.winfo_children():
            w.destroy()
        etiqueta(self.info, c.nombre, 16, True).pack(anchor="w", padx=px(16), pady=(px(12), 0))
        etiqueta(self.info, f"{c.placa} · {TEXTO_ESTADO_COND.get(c.estado, c.estado)}", 12, color=T.SUAVE).pack(anchor="w", padx=px(16))
        etiqueta(self.info, p.texto, 13).pack(anchor="w", padx=px(16), pady=(px(6), px(12)))
        self.info.place(relx=1.0, x=-px(20), y=px(20), anchor="ne")
        self.info.lift()


class PaginaDatos(_Marco):
    """Altas, bajas, modificaciones y desactivación de todas las entidades (RF-02 a RF-07)."""
    nombre = "Datos"

    def __init__(self, app: "App", padre) -> None:
        super().__init__(padre, bg=T.FONDO)
        self.app = app
        self.cuaderno = ttk.Notebook(self)
        self.cuaderno.pack(fill="both", expand=True, padx=px(18), pady=px(14))
        anterior, app.cuaderno = getattr(app, "cuaderno", None), self.cuaderno
        self.pestanas = [c(app) for c in (PestanaCiudades, PestanaRutas, PestanaPeajes, PestanaCategorias, PestanaVehiculos,
                                          PestanaConductores, PestanaGrupos, PestanaInvestigadores)]
        app.cuaderno = anterior
        for p in self.pestanas:
            self.cuaderno.add(p, text=p.titulo)

    def refrescar(self) -> None:
        for p in self.pestanas:
            p.refrescar()


class PaginaEstadisticas(_Marco):
    nombre = "Estadísticas"

    def __init__(self, app: "App", padre) -> None:
        super().__init__(padre, bg=T.FONDO)
        self.app = app
        anterior, app.cuaderno = getattr(app, "cuaderno", None), self
        self.contenido = PestanaEstadisticas(app)
        app.cuaderno = anterior
        self.contenido.pack(fill="both", expand=True, padx=px(18), pady=px(14))

    def refrescar(self) -> None:
        self.contenido.refrescar()


class PaginaArchivo(_Marco):
    nombre = "Archivo"

    def __init__(self, app: "App", padre) -> None:
        super().__init__(padre, bg=T.FONDO)
        self.app = app
        marco = tk.Frame(self, bg=T.FONDO)
        marco.pack(anchor="nw", padx=px(28), pady=px(24))
        etiqueta(marco, "Archivo", 24, True, fondo=T.FONDO).pack(anchor="w")
        self.carpeta = etiqueta(marco, "", 13, color=T.SUAVE, fondo=T.FONDO)
        self.carpeta.pack(anchor="w", pady=(2, 16))
        rejilla = tk.Frame(marco, bg=T.FONDO)
        rejilla.pack(anchor="w")
        acciones = (("Guardar los datos", "Escribe los ocho archivos CSV en la carpeta de datos.", app.guardar, True, "Guardar"),
                    ("Cargar desde una carpeta", "Lee los CSV de otra carpeta y reemplaza lo que ves en pantalla.", app.cargar_desde_dialogo, False, "Elegir carpeta"),
                    ("Iniciar el sistema vacío", "Descarta lo que hay en pantalla (los archivos no se borran).", app.iniciar_vacio, False, "Vaciar"),
                    ("Exportar identificación", "Crea el archivo de texto con los datos de los investigadores.", app.exportar, False, "Exportar"))
        for i, (titulo, sub, cmd, prim, boton) in enumerate(acciones):
            t = tarjeta(rejilla)
            t.grid(row=i // 2, column=i % 2, padx=px(8), pady=px(8), sticky="nsew")
            etiqueta(t.cuerpo, titulo, 15, True, anchor="w").pack(fill="x")
            etiqueta(t.cuerpo, sub, 12, color=T.SUAVE, anchor="w", justify="left", wraplength=px(300)).pack(fill="x", pady=(4, 12))
            Boton(t.cuerpo, boton, cmd, primario=prim, ancho=140, alto=36).pack(anchor="w", side="bottom")
        etiqueta(marco, "PERA · Programa Estadístico de Rutas de Automóviles · Universidad Popular del Cesar", 12, color=T.TENUE,
                 fondo=T.FONDO).pack(anchor="w", pady=(24, 0))

    def refrescar(self) -> None:
        self.carpeta.config(text=f"Carpeta de datos: {self.app.carpeta}")


# ===================================================================== ventana principal

def _icono(c: "tk.Canvas", clave: str, x: float, y: float, col: str) -> None:
    k = px(1)
    w = px(2)
    if clave == "viajar":
        c.create_oval(x - 8 * k, y + 2 * k, x - 3 * k, y + 7 * k, outline=col, width=w)
        c.create_oval(x + 3 * k, y - 7 * k, x + 8 * k, y - 2 * k, fill=col, outline=col, width=w)
        c.create_line(x - 5 * k, y + 2 * k, x - 5 * k, y - 4 * k, x + 2 * k, y - 4 * k, fill=col, width=w, smooth=True)
    elif clave == "conductores":
        c.create_line(x - 8 * k, y + 2 * k, x - 6 * k, y - 4 * k, x + 6 * k, y - 4 * k, x + 8 * k, y + 2 * k, fill=col, width=w, joinstyle="round")
        c.create_rectangle(x - 9 * k, y + 1 * k, x + 9 * k, y + 6 * k, outline=col, width=w)
        c.create_oval(x - 6 * k, y + 5 * k, x - 3 * k, y + 8 * k, fill=col, outline=col)
        c.create_oval(x + 3 * k, y + 5 * k, x + 6 * k, y + 8 * k, fill=col, outline=col)
    elif clave == "mapa":
        c.create_polygon(x - 9 * k, y - 6 * k, x - 3 * k, y - 8 * k, x + 3 * k, y - 6 * k, x + 9 * k, y - 8 * k, x + 9 * k, y + 6 * k,
                         x + 3 * k, y + 8 * k, x - 3 * k, y + 6 * k, x - 9 * k, y + 8 * k, outline=col, fill="", width=w, joinstyle="round")
        c.create_line(x - 3 * k, y - 8 * k, x - 3 * k, y + 6 * k, fill=col, width=px(1.4))
        c.create_line(x + 3 * k, y - 6 * k, x + 3 * k, y + 8 * k, fill=col, width=px(1.4))
    elif clave == "datos":
        for dy in (-6, 0, 6):
            c.create_oval(x - 8 * k, y + (dy - 2.5) * k, x + 8 * k, y + (dy + 2.5) * k, outline=col, width=px(1.6))
    elif clave == "estadisticas":
        for dx, h in ((-6, 6), (0, 11), (6, 8)):
            c.create_rectangle(x + (dx - 2.2) * k, y + 8 * k - h * k, x + (dx + 2.2) * k, y + 8 * k, fill=col, outline=col)
    elif clave == "archivo":
        c.create_polygon(x - 6 * k, y - 8 * k, x + 2 * k, y - 8 * k, x + 7 * k, y - 3 * k, x + 7 * k, y + 8 * k, x - 6 * k, y + 8 * k,
                         outline=col, fill="", width=w, joinstyle="round")
        c.create_line(x - 3 * k, y + 1 * k, x + 4 * k, y + 1 * k, fill=col, width=px(1.6))
        c.create_line(x - 3 * k, y + 4 * k, x + 4 * k, y + 4 * k, fill=col, width=px(1.6))


class ItemNav(_Lienzo):
    def __init__(self, master, clave: str, texto: str, comando, atajo: str = "") -> None:
        super().__init__(master, height=px(38), bg=T.LATERAL, highlightthickness=0, bd=0, cursor="hand2", takefocus=1)
        self.clave, self.texto, self.comando, self.atajo = clave, texto, comando, atajo
        self.bind("<FocusIn>", lambda _e: self.dibujar())
        self.bind("<FocusOut>", lambda _e: self.dibujar())
        for tecla in ("<Return>", "<space>"):
            self.bind(tecla, lambda _e: self.comando())
        self.activo = self.hover = False
        self.bind("<Configure>", lambda _e: self.dibujar())
        self.bind("<Enter>", lambda _e: self._h(True))
        self.bind("<Leave>", lambda _e: self._h(False))
        self.bind("<Button-1>", lambda _e: self.comando())

    def _h(self, v: bool) -> None:
        self.hover = v
        self.dibujar()

    def poner_activo(self, v: bool) -> None:
        self.activo = v
        self.dibujar()

    def dibujar(self) -> None:
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if self.activo:
            rrect(self, 2, 1, w - 2, h - 1, px(9), fill=T.ACENTO, outline="")
        elif self.hover:
            rrect(self, 2, 1, w - 2, h - 1, px(9), fill="#DCDCE3", outline="")
        if _tiene_foco(self) and not self.activo:      # foco de teclado visible
            rrect(self, 2, 1, w - 2, h - 1, px(9), fill="", outline=T.ACENTO, width=px(2))
        col = "#FFFFFF" if self.activo else T.SUAVE
        _icono(self, self.clave, px(24), h / 2, col)
        self.create_text(px(46), h / 2, text=self.texto, anchor="w", fill="#FFFFFF" if self.activo else T.TEXTO, font=F(14, self.activo))
        if self.atajo:
            self.create_text(w - px(14), h / 2, text=self.atajo, anchor="e", fill="#DCE9FF" if self.activo else T.TENUE, font=F(11))


class App(_Raiz):
    def __init__(self, datos: Datos, carpeta: Path) -> None:
        super().__init__()
        preparar_tema(self)
        self.title("PERA — Programa Estadístico de Rutas de Automóviles")
        self.geometry(f"{px(1360)}x{px(840)}")
        self.minsize(px(1080), px(680))
        self.d = datos
        self.carpeta = Path(carpeta)
        self.fav = GasolineraFavorita()
        cargar_favorita(self.d, self.fav, self.carpeta)
        self.modificado = False
        self.ahora = datetime.now().replace(second=0, microsecond=0)
        self.cuaderno = None

        # barra lateral
        self.lateral = tk.Frame(self, bg=T.LATERAL, width=px(224))
        self.lateral.pack(side="left", fill="y")
        self.lateral.pack_propagate(False)
        tk.Frame(self, bg=T.LINEA, width=1).pack(side="left", fill="y")
        logo = tk.Canvas(self.lateral, width=px(224), height=px(78), bg=T.LATERAL, highlightthickness=0)
        logo.pack(fill="x")
        rrect(logo, px(18), px(22), px(58), px(62), px(11), fill=T.ACENTO, outline="")
        logo.create_oval(px(26), px(46), px(32), px(52), outline="#FFFFFF", width=px(2))
        logo.create_oval(px(44), px(32), px(50), px(38), fill="#FFFFFF", outline="#FFFFFF")
        logo.create_line(px(29), px(46), px(29), px(38), px(47), px(38), fill="#FFFFFF", width=px(2), smooth=True)
        logo.create_text(px(68), px(34), text="PERA", anchor="w", fill=T.TEXTO, font=F(21, True))
        logo.create_text(px(68), px(54), text="Rutas de Automóviles", anchor="w", fill=T.SUAVE, font=F(11))

        # área de trabajo
        derecha = tk.Frame(self, bg=T.FONDO)
        derecha.pack(side="left", fill="both", expand=True)
        self.barra = tk.Frame(derecha, bg=T.TARJETA, height=px(58))
        self.barra.pack(fill="x")
        self.barra.pack_propagate(False)
        tk.Frame(derecha, bg=T.LINEA, height=1).pack(fill="x")
        self.titulo = tk.Label(self.barra, text="", font=F(18, True), bg=T.TARJETA, fg=T.TEXTO)
        self.titulo.pack(side="left", padx=px(22))
        self.b_guardar = Boton(self.barra, "Guardar", self.guardar, alto=34, ancho=96, suave=True, fondo=T.TARJETA)
        self.b_guardar.pack(side="right", padx=(px(8), px(20)))
        self.pill = tk.Frame(self.barra, bg=T.TARJETA, highlightthickness=2, highlightbackground=T.TARJETA)
        self.pill.pack(side="right")
        self.etq_fav = tk.Label(self.pill, text="Gasolinera favorita", font=F(13), bg=T.TARJETA, fg=T.SUAVE)
        self.etq_fav.pack(side="left", padx=(px(6), px(8)))
        self.var_fav = tk.StringVar()
        self.c_fav = ttk.Combobox(self.pill, textvariable=self.var_fav, state="readonly", width=13, font=F(13))
        self.c_fav.pack(side="left", padx=(0, px(2)), pady=px(2))
        self.c_fav.bind("<<ComboboxSelected>>", lambda _e: self.elegir_favorita())
        self.contenedor = tk.Frame(derecha, bg=T.FONDO)
        self.contenedor.pack(fill="both", expand=True)
        self.toast = Toast(derecha)

        # páginas y navegación
        clases = [("viajar", PaginaViaje), ("conductores", PaginaConductores), ("mapa", PaginaMapa), None,
                  ("datos", PaginaDatos), ("estadisticas", PaginaEstadisticas), ("archivo", PaginaArchivo)]
        self.paginas: dict[str, tk.Frame] = {}
        self.items: dict[str, ItemNav] = {}
        etiq = lambda t: tk.Label(self.lateral, text=t, font=F(11, True), bg=T.LATERAL, fg=T.TENUE, anchor="w")
        etiq("EXPLORAR").pack(fill="x", padx=px(20), pady=(px(6), px(4)))
        for c in clases:
            if c is None:
                etiq("GESTIÓN").pack(fill="x", padx=px(20), pady=(px(18), px(4)))
                continue
            clave, clase = c
            p = clase(self, self.contenedor)
            p.place(relx=0, rely=0, relwidth=1, relheight=1)
            self.paginas[clave] = p
            n = len(self.items) + 1
            item = ItemNav(self.lateral, clave, p.nombre, lambda k=clave: self.ir(k), f"⌘{n}" if sys.platform == "darwin" else f"Ctrl+{n}")
            item.pack(fill="x", padx=px(10), pady=px(1))
            self.items[clave] = item
            self.bind_all(f"<{'Command' if sys.platform == 'darwin' else 'Control'}-Key-{n}>", lambda _e, k=clave: self.ir(k))
        tk.Label(self.lateral, text="Universidad Popular del Cesar\nEstructura de datos · Grafos", font=F(11), bg=T.LATERAL, fg=T.TENUE,
                 justify="left").pack(side="bottom", anchor="w", padx=px(20), pady=px(16))

        self.protocol("WM_DELETE_WINDOW", self.cerrar)
        self.bind_all("<Control-s>", lambda _e: self.guardar())
        self.bind_all("<Command-s>", lambda _e: self.guardar())
        self.refrescar_todo()
        self.ir("viajar")

    def ir(self, clave: str) -> None:
        self.actual = clave
        for k, i in self.items.items():
            i.poner_activo(k == clave)
        p = self.paginas[clave]
        p.lift()
        self.titulo.config(text=p.nombre)
        if hasattr(p, "mapa"):
            p.mapa.after(30, p.mapa.redibujar)

    # ---- avisos (las pruebas reemplazan avisar y confirmar para no abrir ventanas)
    def mensaje(self, texto: str) -> None:
        self.toast.mostrar(texto)

    def avisar(self, texto: str, error: bool = False) -> None:
        if error:
            messagebox.showerror("PERA", texto, parent=self)
        else:
            messagebox.showinfo("PERA", texto, parent=self)

    def confirmar(self, texto: str) -> bool:
        return messagebox.askyesno("PERA", texto, parent=self)

    def pedir_favorita(self) -> None:
        self.toast.mostrar("Elige tu gasolinera favorita para calcular el combustible", "#8A5A00")
        self.c_fav.focus_set()
        self.after(150, lambda: self.c_fav.event_generate("<Down>"))

    # ---- datos
    def refrescar_todo(self) -> None:
        marcas = [g.marca for g in self.d.gasolineras if g.activo]
        self.c_fav["values"] = marcas
        self.var_fav.set(self.fav.marca if self.fav.hay() and self.fav.marca in marcas else "")
        self.b_guardar.poner("● Guardar" if self.modificado else "Guardar")
        self.b_guardar.primario = self.modificado
        self.b_guardar._dibujar()
        falta = not self.fav.hay() or not self.var_fav.get()      # sin favorita no hay costo de combustible: se avisa en ámbar
        self.pill.config(highlightbackground=T.AVISO if falta else T.TARJETA)
        self.etq_fav.config(text="Elige gasolinera favorita" if falta else "Gasolinera favorita", fg=T.TEXTO if falta else T.SUAVE)
        for p in getattr(self, "paginas", {}).values():
            p.refrescar()

    def cambio(self, texto: str) -> None:
        self.modificado = True
        self.refrescar_todo()
        self.mensaje(texto)

    def elegir_favorita(self) -> None:
        if self.fav.elegir(self.d, self.var_fav.get()):
            try:
                guardar_favorita(self.fav, self.carpeta)
            except OSError as e:
                self.avisar(f"No se pudo recordar la favorita: {e}", True)
            self.mensaje(f"Gasolinera favorita: {self.fav.marca}")
            self.refrescar_todo()
            self.focus_set()

    def guardar(self) -> bool:
        try:
            guardar_datos(self.d, self.carpeta)
        except OSError as e:
            self.avisar(f"No se pudo guardar: {e}", True)
            return False
        self.modificado = False
        self.refrescar_todo()
        self.mensaje("Datos guardados")
        return True

    def cargar_desde(self, carpeta: Path) -> bool:
        avisos: list[str] = []
        try:
            nuevo = cargar_datos(carpeta, avisos)
        except FileNotFoundError as e:
            self.avisar(str(e), True)
            return False
        self.d, self.carpeta = nuevo, Path(carpeta)
        self.fav = GasolineraFavorita()
        cargar_favorita(self.d, self.fav, self.carpeta)
        self.modificado = False
        self.refrescar_todo()
        self.mensaje("Datos cargados")
        if avisos:
            self.avisar("Algunas filas se omitieron:\n" + "\n".join(avisos[:10]))
        return True

    def cargar_desde_dialogo(self) -> None:
        carpeta = filedialog.askdirectory(parent=self, title="Carpeta con los archivos CSV", initialdir=str(self.carpeta))
        if carpeta:
            self.cargar_desde(Path(carpeta))

    def iniciar_vacio(self) -> None:
        if self.confirmar("¿Empezar con el sistema vacío? Los datos en pantalla se descartan (los archivos no se borran)."):
            self.d = datos_vacios()
            self.fav = GasolineraFavorita()
            self.modificado = False
            self.refrescar_todo()
            self.mensaje("Sistema vacío. Agrega datos en la sección Datos.")

    def abrir_mapa_folium(self, analisis=None, destino: str | None = None) -> None:
        """Mapa interactivo de Folium (bono del enunciado) en el navegador, con las mismas rutas y conductores de la ventana."""
        try:
            url = publicar_mapa(construir_mapa(self.d, analisis, self.ahora, destino))
        except RuntimeError as e:          # folium no está instalado
            if getattr(sys, "frozen", False):
                return self.avisar("El mapa de Folium no viene dentro del ejecutable (lo haría mucho más pesado).\n"
                                   "Para verlo, ejecuta el programa con Python:  pip install folium  y luego  py MJ-MG-JA.py A")
            return self.avisar(str(e))
        webbrowser.open(url)
        self.mensaje("Mapa de Folium abierto en tu navegador")

    def exportar(self) -> None:
        ruta = self.carpeta / "identificacion_estudiantes.txt"
        try:
            exportar_identificacion(self.d, ruta)
        except OSError as e:
            return self.avisar(f"No se pudo exportar: {e}", True)
        self.mensaje(f"Identificación guardada en {ruta.name}")

    def cerrar(self) -> None:
        if self.modificado:
            r = messagebox.askyesnocancel("PERA", "Hay cambios sin guardar. ¿Guardarlos antes de salir?", parent=self)
            if r is None or (r and not self.guardar()):
                return
        self.destroy()

    def destroy(self) -> None:
        for p in getattr(self, "paginas", {}).values():     # detener temporizadores antes de cerrar
            for nombre in ("_job",):
                if getattr(p, nombre, None):
                    try:
                        p.after_cancel(getattr(p, nombre))
                    except tk.TclError:
                        pass
                    setattr(p, nombre, None)
            if hasattr(p, "corriendo"):
                p.corriendo = False
            if hasattr(p, "viaje"):
                p.viaje = None
        super().destroy()


# ===================================================================== arranque

def elegir_modo() -> str | None:
    """Pantalla de bienvenida: cargar los datos reales o empezar con el sistema vacío (RF-01)."""
    raiz = tk.Tk()
    preparar_tema(raiz)
    raiz.title("PERA")
    raiz.resizable(False, False)
    resultado: dict[str, str | None] = {"modo": None}

    def elegir(modo: str) -> None:
        resultado["modo"] = modo
        raiz.destroy()

    W, H = px(820), px(500)
    raiz.geometry(f"{W}x{H}+{(raiz.winfo_screenwidth() - W) // 2}+{max(20, (raiz.winfo_screenheight() - H) // 3)}")
    izq = tk.Canvas(raiz, width=px(340), height=H, bg=MAPA_CLARO["mar"], highlightthickness=0)
    izq.pack(side="left")
    # Colombia dibujada con su contorno
    x1, y1, x2, y2 = LIMITES[2], LIMITES[0], LIMITES[3], LIMITES[1]
    esc = min(px(340) / (x2 - x1), H / (y2 - y1)) * 0.98
    def a_pantalla(lat, lon):
        return (lon - x1) * esc - px(0), (y2 - lat) * esc
    for pts, relleno in [(v, MAPA_CLARO["otros"]) for v in VECINOS] + [(COLOMBIA, "#FFFFFF")]:
        plano = []
        for lat, lon in pts:
            plano += list(a_pantalla(lat, lon))
        izq.create_polygon(plano, fill=relleno, outline=MAPA_CLARO["borde"], width=px(1.5))
    ruta = [a_pantalla(*p) for p in ((4.711, -74.07), (4.43, -75.2), (4.81, -75.69), (6.25, -75.57), (10.4, -75.5))]
    izq.create_line(*[v for p in ruta for v in p], fill=T.ACENTO, width=px(5), capstyle="round", joinstyle="round", smooth=True)
    for i, p in enumerate(ruta):
        izq.create_oval(p[0] - px(6), p[1] - px(6), p[0] + px(6), p[1] + px(6), fill="#FFFFFF", outline=T.ACENTO if 0 < i < 4 else (T.OK if i == 0 else T.PELIGRO), width=px(3))
    der = tk.Frame(raiz, bg=T.FONDO)
    der.pack(side="left", fill="both", expand=True)
    cuerpo = tk.Frame(der, bg=T.FONDO)
    cuerpo.place(relx=.5, rely=.5, anchor="center")
    logo = tk.Canvas(cuerpo, width=px(64), height=px(64), bg=T.FONDO, highlightthickness=0)
    logo.pack(anchor="w")
    rrect(logo, 2, 2, px(62), px(62), px(15), fill=T.ACENTO, outline="")
    logo.create_oval(px(16), px(38), px(24), px(46), outline="#FFFFFF", width=px(3))
    logo.create_oval(px(40), px(18), px(48), px(26), fill="#FFFFFF", outline="#FFFFFF")
    logo.create_line(px(20), px(38), px(20), px(24), px(42), px(24), fill="#FFFFFF", width=px(3), smooth=True)
    tk.Label(cuerpo, text="PERA", font=F(36, True), bg=T.FONDO, fg=T.TEXTO).pack(anchor="w", pady=(px(8), 0))
    tk.Label(cuerpo, text="Programa Estadístico de Rutas de Automóviles", font=F(14), bg=T.FONDO, fg=T.SUAVE).pack(anchor="w")
    tk.Label(cuerpo, text="Universidad Popular del Cesar", font=F(12), bg=T.FONDO, fg=T.TENUE).pack(anchor="w", pady=(0, px(26)))
    tk.Label(cuerpo, text="¿Cómo quieres empezar?", font=F(15, True), bg=T.FONDO, fg=T.TEXTO).pack(anchor="w", pady=(0, px(10)))
    Boton(cuerpo, "Cargar los datos reales de Colombia", lambda: elegir("A"), primario=True, ancho=380, alto=46, tam=14, fondo=T.FONDO).pack(pady=px(4))
    Boton(cuerpo, "Iniciar el sistema vacío", lambda: elegir("B"), ancho=380, alto=46, tam=14, fondo=T.FONDO).pack(pady=px(4))
    Boton(cuerpo, "Salir", raiz.destroy, ancho=380, alto=40, suave=True, fondo=T.FONDO).pack(pady=(px(14), 0))
    raiz.mainloop()
    return resultado["modo"]


def abrir_interfaz_clasica(args: list[str], carpeta_por_defecto: Path) -> int:
    """Ventana Tkinter (modo clásico). args: [A|B] [carpeta]. Sin A o B se muestra la pantalla de bienvenida."""
    if tk is None:
        print("Esta instalación de Python no incluye Tkinter. Usa el menú de consola:  python MJ-MG-JA.py --consola")
        return 1
    if sys.platform == "win32":      # letras nítidas en pantallas de alta resolución
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    modo = args[0].upper() if args and args[0].upper() in ("A", "B") else None
    carpeta = Path(args[1]) if len(args) > 1 else carpeta_por_defecto
    modo = modo or elegir_modo()
    if modo is None:
        return 0
    datos = datos_vacios()
    avisos: list[str] = []
    if modo == "A":
        try:
            datos = cargar_datos(carpeta, avisos)
        except FileNotFoundError as e:
            raiz = tk.Tk()
            raiz.withdraw()
            messagebox.showerror("PERA", f"{e}\n\nEjecuta el programa desde la carpeta que contiene data/.")
            return 1
    app = App(datos, carpeta)
    app.mensaje("Datos reales cargados" if modo == "A" else "Sistema vacío: agrega datos en la sección Datos")
    if avisos:
        app.avisar("Algunas filas se omitieron:\n" + "\n".join(avisos[:10]))
    app.mainloop()
    return 0


# ===================================================================== interfaz web (ventana de escritorio + mapa de Folium integrado)
# La interfaz es una página moderna (HTML, CSS y JavaScript) que se muestra en una ventana propia del programa (pywebview) o, si no
# está instalado, en el navegador. El mapa es Folium dentro de la misma ventana, controlado por la interfaz. Todo el cálculo
# sigue siendo Python (los mismos grafos, Dijkstra y validaciones del resto del proyecto).

PAGINA_WEB = r'''<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>PERA</title>
<style>:root{
  --bg:#EEF0F4;--panel:rgba(255,255,255,.80);--sol:#FFFFFF;--sol2:#F6F7F9;--txt:#0B1220;--sub:#505A6A;--tenue:#5A6473;
  --line:rgba(15,23,42,.09);--acc:#0A6CE8;--acc2:#0857BA;--accs:rgba(10,108,232,.10);
  --ok:#136C35;--oks:rgba(23,128,61,.12);--warn:#9A5400;--warns:rgba(232,137,12,.14);--bad:#C5221A;--bads:rgba(217,48,37,.10);
  --mor:#7C2FB0;--mors:rgba(124,47,176,.11);
  --sh:0 18px 48px rgba(15,23,42,.14),0 2px 8px rgba(15,23,42,.06);--sh2:0 1px 2px rgba(15,23,42,.06),0 4px 14px rgba(15,23,42,.06);
  --r:22px;--spring:cubic-bezier(.32,1.28,.4,1);--suave:cubic-bezier(.22,.9,.28,1);
  --fuente:-apple-system,BlinkMacSystemFont,"SF Pro Display","SF Pro Text","Segoe UI Variable Display","Segoe UI",Inter,"Helvetica Neue",system-ui,sans-serif;
}
body.osc{
  --bg:#0A0D13;--panel:rgba(22,25,33,.76);--sol:#161921;--sol2:#1D212B;--txt:#F2F4F8;--sub:#A7B1C2;--tenue:#8E99AB;
  --line:rgba(255,255,255,.10);--acc:#4C9AFF;--acc2:#7DB4FF;--accs:rgba(76,154,255,.16);
  --ok:#4ADE80;--oks:rgba(74,222,128,.14);--warn:#FBB040;--warns:rgba(251,176,64,.16);--bad:#FF6B63;--bads:rgba(255,107,99,.16);
  --mor:#C58BFF;--mors:rgba(197,139,255,.16);
  --sh:0 18px 48px rgba(0,0,0,.55),0 2px 8px rgba(0,0,0,.4);--sh2:0 1px 2px rgba(0,0,0,.4),0 4px 14px rgba(0,0,0,.35);
}
*{box-sizing:border-box;margin:0;padding:0}
html,body{height:100%}
body{font-family:var(--fuente);background:var(--bg);color:var(--txt);font-size:14px;line-height:1.45;-webkit-font-smoothing:antialiased;overflow:hidden;transition:background .4s,color .4s}
button,input,select{font:inherit;color:inherit}
button{cursor:pointer;border:0;background:none}
h1,h2,h3{letter-spacing:-.022em;font-weight:700}
.num{font-variant-numeric:tabular-nums}
:focus-visible{outline:3px solid var(--acc);outline-offset:2px;border-radius:10px}

#app{display:grid;grid-template-columns:240px 1fr;height:100vh}
/* barra lateral */
#lateral{background:var(--panel);backdrop-filter:blur(30px) saturate(180%);-webkit-backdrop-filter:blur(30px) saturate(180%);border-right:1px solid var(--line);display:flex;flex-direction:column;padding:18px 12px;z-index:30}
.marca{display:flex;align-items:center;gap:12px;padding:4px 10px 20px}
.marca .ico{width:42px;height:42px;border-radius:12px;background:linear-gradient(145deg,#2F8BFF,#0A5AD0);display:grid;place-items:center;box-shadow:0 6px 16px rgba(10,108,232,.35)}
.marca b{font-size:22px;letter-spacing:-.03em;display:block;line-height:1}
.marca small{color:var(--sub);font-size:11.5px}
.grupo{font-size:11px;font-weight:700;letter-spacing:.08em;color:var(--tenue);padding:16px 12px 6px;text-transform:uppercase}
.nav{display:flex;align-items:center;gap:12px;width:100%;padding:9px 12px;border-radius:11px;color:var(--txt);font-weight:550;font-size:14px;text-align:left;transition:background .2s,transform .2s var(--spring)}
.nav svg{width:19px;height:19px;flex:none;color:var(--sub);transition:color .2s}
.nav kbd{margin-left:auto;font:11px var(--fuente);color:var(--tenue)}
.nav:hover{background:var(--accs)}
.nav:active{transform:scale(.97)}
.nav.act{background:var(--acc);color:#fff;box-shadow:0 6px 16px rgba(10,108,232,.32)}
.nav.act svg,.nav.act kbd{color:#fff}
.pie{margin-top:auto;padding:12px;font-size:11.5px;color:var(--tenue);line-height:1.5}

/* área principal */
#main{position:relative;overflow:hidden;min-width:0}
#mapa{position:absolute;inset:0;width:100%;height:100%;border:0;background:var(--bg);transition:opacity .5s}
#mapa.oculto{opacity:0;pointer-events:none}
#barra{position:absolute;top:16px;right:16px;display:flex;gap:10px;align-items:center;z-index:20}
.pill{display:flex;align-items:center;gap:8px;padding:6px 8px 6px 14px;border-radius:999px;background:var(--panel);backdrop-filter:blur(24px) saturate(180%);-webkit-backdrop-filter:blur(24px) saturate(180%);box-shadow:var(--sh2);border:1px solid var(--line);font-size:13px;font-weight:550;transition:box-shadow .3s,border-color .3s}
.pill.falta{border-color:var(--warn);box-shadow:0 0 0 4px var(--warns),var(--sh2)}
.pill select{background:var(--sol2);border:1px solid var(--line);border-radius:999px;padding:5px 12px;font-weight:600;cursor:pointer}
.ib{width:40px;height:40px;border-radius:999px;display:grid;place-items:center;background:var(--panel);backdrop-filter:blur(24px);-webkit-backdrop-filter:blur(24px);box-shadow:var(--sh2);border:1px solid var(--line);transition:transform .25s var(--spring)}
.ib:hover{transform:scale(1.08)}.ib:active{transform:scale(.92)}
.ib svg{width:19px;height:19px}
.guardar{padding:9px 16px;border-radius:999px;background:var(--panel);border:1px solid var(--line);box-shadow:var(--sh2);font-weight:650;font-size:13px;backdrop-filter:blur(24px);-webkit-backdrop-filter:blur(24px);display:flex;gap:8px;align-items:center;transition:transform .25s var(--spring)}
.guardar:active{transform:scale(.95)}
.guardar.mod{background:var(--acc);color:#fff;border-color:transparent}
.guardar.mod::before{content:"";width:8px;height:8px;border-radius:50%;background:#fff;animation:late 1.6s infinite}
@keyframes late{50%{transform:scale(.55);opacity:.6}}

/* hoja flotante (estilo Uber) */
#hoja{position:absolute;left:16px;top:16px;bottom:16px;width:432px;background:var(--panel);backdrop-filter:blur(34px) saturate(190%);-webkit-backdrop-filter:blur(34px) saturate(190%);border-radius:var(--r);box-shadow:var(--sh);border:1px solid var(--line);overflow:hidden;display:flex;flex-direction:column;z-index:10;animation:entra .5s var(--spring)}
#hoja .scroll{overflow:auto;padding:22px 20px 28px;flex:1;scrollbar-width:thin}
#hoja.oculto,#vista.oculto{display:none}
#vista{position:absolute;inset:0;overflow:auto;padding:84px 36px 40px;background:var(--bg);z-index:5}
@keyframes entra{from{opacity:0;transform:translateY(14px) scale(.985)}to{opacity:1;transform:none}}
.pagina{animation:entra .45s var(--suave)}
h1{font-size:30px;line-height:1.1}
h2{font-size:18px;margin:22px 0 10px}
.sub{color:var(--sub);margin:6px 0 18px;font-size:14px}

/* tarjetas y controles */
.card{background:var(--sol);border-radius:18px;border:1px solid var(--line);box-shadow:var(--sh2);padding:16px}
.card+.card{margin-top:12px}
label.cmp{display:block;font-size:12px;font-weight:650;color:var(--sub);margin:12px 0 6px;letter-spacing:.01em}
.inp,.sel{width:100%;padding:11px 14px;border-radius:13px;background:var(--sol2);border:1.5px solid var(--line);transition:border-color .2s,box-shadow .2s;font-size:14.5px}
.inp:focus,.sel:focus{outline:0;border-color:var(--acc);box-shadow:0 0 0 4px var(--accs)}
.btn{display:flex;justify-content:center;align-items:center;gap:8px;width:100%;padding:13px 18px;border-radius:14px;font-weight:680;font-size:15px;background:var(--sol2);border:1px solid var(--line);transition:transform .25s var(--spring),filter .2s,box-shadow .2s}
.btn:hover{filter:brightness(.97)}.btn:active{transform:scale(.97)}
.btn.p{background:linear-gradient(180deg,#2E86F5,#0A6CE8);color:#fff;border-color:transparent;box-shadow:0 8px 20px rgba(10,108,232,.34)}
body.osc .btn.p{background:linear-gradient(180deg,#5AA3FF,#3B86F0);color:#06142B}
.btn.s{padding:9px 14px;font-size:13.5px;width:auto;display:inline-flex}
.btn.bad{color:var(--bad)}
.btn[disabled]{opacity:.45;pointer-events:none}
.fila{display:flex;gap:10px;align-items:center}
.fila>*{min-width:0}
.sp{justify-content:space-between}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.chip{display:inline-flex;align-items:center;gap:6px;padding:4px 10px;border-radius:999px;font-size:12px;font-weight:680;white-space:nowrap}
.chip.az{background:var(--accs);color:var(--acc2)}.chip.ve{background:var(--oks);color:var(--ok)}.chip.am{background:var(--warns);color:var(--warn)}.chip.mo{background:var(--mors);color:var(--mor)}.chip.ro{background:var(--bads);color:var(--bad)}.chip.gr{background:var(--sol2);color:var(--sub)}
.aviso{margin-top:10px;padding:10px 12px;border-radius:12px;font-size:13px;background:var(--bads);color:var(--bad);animation:entra .3s}
.aviso.ok{background:var(--oks);color:var(--ok)}.aviso.am{background:var(--warns);color:var(--warn)}
.seg{display:flex;background:var(--sol2);border-radius:12px;padding:3px;gap:2px;border:1px solid var(--line)}
.seg button{flex:1;padding:8px 6px;border-radius:9px;font-weight:650;font-size:13px;color:var(--sub);transition:background .25s,color .25s,box-shadow .25s}
.seg button.on{background:var(--sol);color:var(--txt);box-shadow:var(--sh2)}

/* ciudades: combo */
.combo{position:relative}
.combo .lista{position:absolute;left:0;right:0;top:calc(100% + 6px);background:var(--sol);border:1px solid var(--line);border-radius:14px;box-shadow:var(--sh);max-height:260px;overflow:auto;z-index:50;display:none;padding:6px}
.combo.abre .lista{display:block;animation:entra .2s}
.combo .it{padding:9px 12px;border-radius:10px;cursor:pointer;display:flex;justify-content:space-between}
.combo .it small{color:var(--tenue)}
.combo .it.on,.combo .it:hover{background:var(--accs)}

/* tarjetas de ruta */
.ruta{position:relative;border-radius:18px;background:var(--sol);border:2px solid var(--line);padding:14px 16px 14px 20px;cursor:pointer;margin-bottom:10px;box-shadow:var(--sh2);transition:transform .35s var(--spring),border-color .25s,box-shadow .25s;overflow:hidden;animation:aparece .55s var(--spring) both}
.ruta::before{content:"";position:absolute;left:0;top:0;bottom:0;width:6px;background:var(--c)}
.ruta:hover{transform:translateY(-2px)}
.ruta.sel{border-color:var(--c);box-shadow:0 10px 28px color-mix(in srgb,var(--c) 28%,transparent)}
.ruta .t{font-size:13px;font-weight:700;color:color-mix(in srgb,var(--c) 62%,var(--txt))}
.ruta .g{font-size:24px;font-weight:760;letter-spacing:-.03em}
.ruta .p{font-size:19px;font-weight:740;letter-spacing:-.02em}
.ruta .v{color:var(--sub);font-size:12.5px;margin-top:4px}
@keyframes aparece{from{opacity:0;transform:translateY(18px) scale(.96)}to{opacity:1;transform:none}}
/* esqueletos */
.sk{position:relative;overflow:hidden;background:var(--sol2);border-radius:10px}
.sk::after{content:"";position:absolute;inset:0;transform:translateX(-100%);background:linear-gradient(100deg,transparent 20%,rgba(255,255,255,.55) 50%,transparent 80%);animation:brillo 1.3s infinite}
body.osc .sk::after{background:linear-gradient(100deg,transparent 20%,rgba(255,255,255,.08) 50%,transparent 80%)}
@keyframes brillo{to{transform:translateX(100%)}}
.skc{border-radius:18px;background:var(--sol);border:1px solid var(--line);padding:16px;margin-bottom:10px}
/* línea de tiempo */
.tl{position:relative;padding-left:30px}
.tl .p{position:relative;padding:2px 0 16px}
.tl .p::before{content:"";position:absolute;left:-23px;top:8px;bottom:-8px;width:3px;background:var(--line);border-radius:2px}
.tl .p:last-child::before{display:none}
.tl .p::after{content:"";position:absolute;left:-29px;top:4px;width:15px;height:15px;border-radius:50%;background:var(--sol);border:4px solid var(--acc)}
.tl .p.a::after{border-color:var(--ok)}.tl .p.z::after{border-color:var(--bad);border-radius:4px}
.tl b{font-size:14.5px}.tl span{display:block;color:var(--sub);font-size:12.5px}
.kv{display:flex;justify-content:space-between;padding:6px 0;color:var(--sub)}
.kv b{color:var(--txt);font-weight:650}
.kv.t{border-top:1px solid var(--line);margin-top:6px;padding-top:12px;color:var(--txt);font-weight:700;font-size:16px}
.rec{display:flex;gap:12px;padding:10px 0;font-size:13.2px;border-top:1px solid var(--line)}
.rec:first-child{border:0}.rec i{flex:none;width:26px;height:26px;border-radius:50%;display:grid;place-items:center;font:700 13px var(--fuente);font-style:normal}
/* HUD de navegación sobre el mapa */
.hud{position:absolute;z-index:15;pointer-events:none}
.hud>*{pointer-events:auto}
#hudArriba{top:84px;left:480px;right:auto;transition:transform .55s var(--spring),opacity .4s}
#hudAbajo{bottom:22px;left:calc(50% + 120px);transform:translateX(-50%);width:min(620px,calc(100% - 560px));transition:transform .55s var(--spring),opacity .4s}
.hud.fuera{opacity:0;pointer-events:none}
#hudArriba.fuera{transform:translateY(-120%)}#hudAbajo.fuera{transform:translate(-50%,140%)}
.hudc{background:#12141A;color:#fff;border-radius:22px;box-shadow:0 18px 44px rgba(0,0,0,.45);padding:16px 20px}
.hudc .g{font-size:26px;font-weight:760;letter-spacing:-.03em}
.hudc small{color:#BAC2CF;font-size:13px}
.prog{height:8px;border-radius:4px;background:#2B303B;margin:12px 0;overflow:hidden}
.prog>i{display:block;height:100%;background:linear-gradient(90deg,#4C9AFF,#7DD3FC);border-radius:4px;transition:width .15s linear}
.hudb{padding:9px 16px;border-radius:12px;background:#2B303B;color:#fff;font-weight:650;font-size:13.5px;transition:transform .2s var(--spring)}
.hudb:active{transform:scale(.94)}.hudb.p{background:#2F86F5}
.flecha{width:46px;height:46px;border-radius:50%;background:#2F86F5;display:grid;place-items:center;flex:none}
/* gráficos SVG */
svg text{font-family:var(--fuente)}
.tabla{width:100%;border-collapse:collapse;background:var(--sol);border-radius:16px;overflow:hidden;box-shadow:var(--sh2);border:1px solid var(--line)}
.tabla th{font-size:11.5px;text-transform:uppercase;letter-spacing:.06em;color:var(--tenue);text-align:left;padding:12px 14px;background:var(--sol2);position:sticky;top:0}
.tabla td{padding:11px 14px;border-top:1px solid var(--line);font-size:13.5px;transition:background .2s}
.tabla tbody tr{animation:aparece .4s var(--suave) both}
.tabla tbody tr:hover td{background:var(--accs)}
.pestanas{display:flex;gap:6px;flex-wrap:wrap;margin:14px 0}
.pestanas button{padding:8px 16px;border-radius:999px;font-weight:650;font-size:13.5px;color:var(--sub);background:var(--sol);border:1px solid var(--line);transition:all .25s var(--spring)}
.pestanas button.on{background:var(--acc);color:#fff;border-color:transparent;box-shadow:0 6px 16px rgba(10,108,232,.3)}
/* kpi */
.kpis{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.kpi{padding:14px 16px;border-radius:18px;background:var(--sol);border:1px solid var(--line);box-shadow:var(--sh2)}
.kpi b{display:block;font-size:30px;font-weight:780;letter-spacing:-.035em;line-height:1.1}
.kpi span{color:var(--sub);font-size:12.5px;font-weight:600}
.acc{display:flex;gap:12px;align-items:center;padding:14px;border-radius:16px;background:var(--sol);border:1px solid var(--line);box-shadow:var(--sh2);width:100%;text-align:left;margin-bottom:8px;transition:transform .3s var(--spring),box-shadow .3s}
.acc:hover{transform:translateX(4px);box-shadow:var(--sh)}
.acc i{width:40px;height:40px;border-radius:12px;display:grid;place-items:center;flex:none;background:var(--accs);color:var(--acc)}
.acc b{display:block;font-size:14.5px}.acc small{color:var(--sub);font-size:12.5px}
.driver{display:flex;gap:12px;padding:12px;border-radius:16px;background:var(--sol);border:2px solid var(--line);margin-bottom:8px;cursor:pointer;box-shadow:var(--sh2);transition:transform .3s var(--spring),border-color .25s}
.driver.sel{border-color:var(--acc)}.driver.cerca{border-color:var(--ok)}
.driver:hover{transform:translateY(-2px)}
.av{width:44px;height:44px;border-radius:50%;display:grid;place-items:center;font-weight:750;flex:none}
/* modal / paleta / toast */
.vel{position:fixed;inset:0;background:rgba(8,12,20,.45);backdrop-filter:blur(6px);display:grid;place-items:start center;padding-top:14vh;z-index:100;animation:fundido .25s}
.vel.centro{place-items:center;padding:0}
@keyframes fundido{from{opacity:0}}
.modal{width:min(560px,92vw);max-height:84vh;overflow:auto;background:var(--sol);border-radius:24px;box-shadow:var(--sh);padding:24px;animation:salta .45s var(--spring)}
@keyframes salta{from{opacity:0;transform:translateY(24px) scale(.94)}}
.pal{width:min(640px,92vw);background:var(--sol);border-radius:22px;box-shadow:var(--sh);overflow:hidden;animation:salta .4s var(--spring)}
.pal input{width:100%;padding:20px 22px;font-size:18px;background:transparent;border:0;border-bottom:1px solid var(--line);outline:0}
.pal .res{max-height:50vh;overflow:auto;padding:8px}
.pal .it{display:flex;align-items:center;gap:12px;padding:11px 14px;border-radius:12px;cursor:pointer}
.pal .it.on{background:var(--accs)}.pal .it small{margin-left:auto;color:var(--tenue)}
#toasts{position:fixed;top:18px;left:50%;transform:translateX(-50%);z-index:200;display:flex;flex-direction:column;gap:8px;align-items:center}
.toast{background:#14171E;color:#fff;padding:12px 20px;border-radius:999px;font-weight:600;font-size:13.5px;box-shadow:var(--sh);animation:baja .5s var(--spring)}
.toast.am{background:#8A5200}.toast.ro{background:#B3261E}
.toast.sale{opacity:0;transform:translateY(-14px);transition:all .4s}
@keyframes baja{from{opacity:0;transform:translateY(-30px) scale(.9)}}
/* bienvenida */
#bienvenida{position:fixed;inset:0;z-index:150;background:radial-gradient(1200px 700px at 20% 10%,#1E5BD6 0,transparent 60%),radial-gradient(900px 600px at 90% 90%,#0AA37F 0,transparent 55%),#0A0D13;display:grid;place-items:center;transition:opacity .7s,transform .7s var(--suave)}
#bienvenida.fuera{opacity:0;transform:scale(1.04);pointer-events:none}
.bien{width:min(520px,92vw);text-align:center;color:#fff;animation:entra .9s var(--spring)}
.bien .logo{width:84px;height:84px;margin:0 auto 18px;border-radius:24px;background:linear-gradient(145deg,#3B93FF,#0A5AD0);display:grid;place-items:center;box-shadow:0 18px 44px rgba(10,108,232,.5);animation:flota 5s ease-in-out infinite}
@keyframes flota{50%{transform:translateY(-8px)}}
.bien h1{font-size:60px;letter-spacing:-.05em}.bien p{color:#C9D3E3;margin:8px 0 28px;font-size:16px}
.bien .btn{margin-top:12px;padding:16px;font-size:16px;background:rgba(255,255,255,.12);color:#fff;border:1px solid rgba(255,255,255,.2);backdrop-filter:blur(10px)}
.bien .btn.p{background:#fff;color:#0A1A33;box-shadow:0 14px 34px rgba(0,0,0,.35)}
.confeti{position:fixed;top:-10px;width:9px;height:14px;z-index:300;animation:cae 2.2s linear forwards;pointer-events:none}
@keyframes cae{to{transform:translateY(110vh) rotate(720deg);opacity:.9}}
@media (prefers-reduced-motion:reduce){*{animation-duration:.01ms!important;transition-duration:.01ms!important}}
@media (max-width:1180px){#hoja{width:380px}#hudArriba{left:420px}}

body.osc .nav.act,body.osc .nav.act svg,body.osc .nav.act kbd{color:#04112A}
body.osc .nav.act{background:#6FB1FF}
.vh{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.vel .modal h1{outline:0}
body.osc .pestanas button.on{color:#04112A;background:#6FB1FF}
</style></head><body>
<div id="app">
  <aside id="lateral">
    <div class="marca"><div class="ico"><svg viewBox="0 0 24 24" width="24" height="24"><circle cx="6" cy="18" r="2.6" fill="none" stroke="#fff" stroke-width="2.2"/><circle cx="18" cy="6" r="2.6" fill="#fff"/><path d="M6 15.4V11a3 3 0 0 1 3-3h6" fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round"/></svg></div><div><b>PERA</b><small>Rutas de Automóviles</small></div></div>
    <nav id="nav" aria-label="Secciones"></nav>
    <div class="pie">Universidad Popular del Cesar<br>Estructura de datos · Grafos</div>
  </aside>
  <main id="main">
    <iframe id="mapa" title="Mapa de Colombia (Folium)"></iframe>
    <div id="barra">
      <div class="pill" id="pill"><span id="favEtq">Gasolinera favorita</span><select id="fav" aria-label="Gasolinera favorita"></select></div>
      <button class="ib" id="paleta" title="Buscar y ejecutar comandos (Ctrl+K)" aria-label="Buscar comandos"><svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="6.5" fill="none" stroke="currentColor" stroke-width="2"/><path d="M16 16l4.5 4.5" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg></button>
      <button class="ib" id="tema" title="Modo claro u oscuro" aria-label="Cambiar entre modo claro y oscuro"><svg viewBox="0 0 24 24"><path d="M20 14.5A8.5 8.5 0 1 1 9.5 4a7 7 0 0 0 10.5 10.5z" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/></svg></button>
      <button class="guardar" id="guardar"><span>Guardado</span></button>
    </div>
    <section id="hoja" class="oculto"><div class="scroll"></div></section>
    <section id="vista" class="oculto"></section>
    <div id="hudArriba" class="hud fuera"></div><div id="hudAbajo" class="hud fuera"></div>
  </main>
</div>
<div id="toasts" aria-live="polite"></div>
<div id="bienvenida"><div class="bien"><div class="logo"><svg viewBox="0 0 24 24" width="44" height="44"><circle cx="6" cy="18" r="2.6" fill="none" stroke="#fff" stroke-width="2.2"/><circle cx="18" cy="6" r="2.6" fill="#fff"/><path d="M6 15.4V11a3 3 0 0 1 3-3h6" fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round"/></svg></div>
<h1>PERA</h1><p>Programa Estadístico de Rutas de Automóviles<br>Universidad Popular del Cesar</p>
<button class="btn p" id="bAuto">Cargar los datos reales de Colombia</button><button class="btn" id="bVacio">Iniciar el sistema vacío</button></div></div>
<script>'use strict';
/* PERA - interfaz web (se muestra en una ventana de escritorio; el mapa es Folium). */
const $ = (s, e = document) => e.querySelector(s);
function h(t, a, ...c) {
  const e = document.createElement(t);
  for (const k in a || {}) {
    const v = a[k];
    if (k === 'class') e.className = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'html') e.innerHTML = v;
    else if (v !== false && v != null) e.setAttribute(k, v === true ? '' : v);
  }
  for (const x of c.flat()) if (x != null && x !== false) e.append(x.nodeType ? x : document.createTextNode(x));
  return e;
}
const api = (n, p = {}) => fetch('/api/' + n, { method: 'POST', body: JSON.stringify(p) }).then(r => r.json());
const pesos = v => '$' + Math.round(v).toLocaleString('es-CO');
const horas = m => `${Math.floor(Math.round(m) / 60)} h ${Math.round(m) % 60} min`;
const norm = s => (s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
const MES = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];
const fechaHora = d => `${d.getDate()} ${MES[d.getMonth()]}, ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
const guardado = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) { return null; } };

const IC = {
  inicio: '<path d="M4 11l8-7 8 7v8a1 1 0 0 1-1 1h-4v-6H9v6H5a1 1 0 0 1-1-1z" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/>',
  viajar: '<circle cx="6" cy="18" r="2.6" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="18" cy="6" r="2.6" fill="currentColor"/><path d="M6 15.4V11a3 3 0 0 1 3-3h6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
  multi: '<circle cx="5" cy="18" r="2.2" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="12" cy="6" r="2.2" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="19" cy="17" r="2.2" fill="currentColor"/><path d="M6.4 16.3l4.3-8M13.8 7.6l4 7.6" stroke="currentColor" stroke-width="1.8" fill="none"/>',
  alcance: '<circle cx="12" cy="12" r="2.4" fill="currentColor"/><circle cx="12" cy="12" r="6" fill="none" stroke="currentColor" stroke-width="1.8"/><circle cx="12" cy="12" r="9.5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-dasharray="3 3"/>',
  escenarios: '<path d="M12 3l9.5 16.5h-19z" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/><path d="M12 10v4.5M12 17.2v.1" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
  conductores: '<path d="M4 14l2-5.5A2 2 0 0 1 7.9 7h8.2a2 2 0 0 1 1.9 1.5L20 14v4h-2.5v-1.5h-11V18H4z" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/><circle cx="7.8" cy="14" r="1.2" fill="currentColor"/><circle cx="16.2" cy="14" r="1.2" fill="currentColor"/>',
  mapa: '<path d="M3 6.5l6-2.5 6 2.5 6-2.5v13.5l-6 2.5-6-2.5-6 2.5z" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/><path d="M9 4v13.5M15 6.5V20" stroke="currentColor" stroke-width="1.6"/>',
  datos: '<ellipse cx="12" cy="6" rx="7.5" ry="3" fill="none" stroke="currentColor" stroke-width="1.9"/><path d="M4.5 6v6c0 1.7 3.4 3 7.5 3s7.5-1.3 7.5-3V6M4.5 12v6c0 1.7 3.4 3 7.5 3s7.5-1.3 7.5-3v-6" fill="none" stroke="currentColor" stroke-width="1.9"/>',
  estadisticas: '<rect x="4" y="12" width="4" height="8" rx="1" fill="currentColor"/><rect x="10" y="5" width="4" height="15" rx="1" fill="currentColor"/><rect x="16" y="9" width="4" height="11" rx="1" fill="currentColor"/>',
  archivo: '<path d="M7 3h7l5 5v12a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/><path d="M14 3v5h5M9 13h6M9 17h6" stroke="currentColor" stroke-width="1.7" fill="none"/>',
  luna: '<path d="M20 14.5A8.5 8.5 0 1 1 9.5 4a7 7 0 0 0 10.5 10.5z" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/>',
  buscar: '<circle cx="11" cy="11" r="6.5" fill="none" stroke="currentColor" stroke-width="2"/><path d="M16 16l4.5 4.5" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
  flecha: '<path d="M5 12h13M13 6l6 6-6 6" fill="none" stroke="#fff" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>',
};
const svg = (n, w = 20) => `<svg viewBox="0 0 24 24" width="${w}" height="${w}">${IC[n]}</svg>`;

/* ---------- estado global ---------- */
const S = { est: null, cat: null, pagina: null, osc: false, cmds: {}, listo: false, cola: [], version: 0 };
const COLOR = { rapida: '#0A6CE8', corta: '#8E3FD0', economica: '#17A34A', medida: '#F08C0A' };
const NOMBRE = { rapida: 'Más rápida', corta: 'Más corta', economica: 'Más económica' };

function confirmar(titulo, texto, etiqueta = 'Confirmar') {
  return new Promise(ok => {
    const fin = v => { ov.remove(); ok(v); };
    const ov = h('div', { class: 'vel centro', onmousedown: e => { if (e.target === ov) fin(false); } }, h('div', { class: 'modal', role: 'alertdialog', 'aria-modal': 'true', style: 'max-width:440px' },
      h('h1', { style: 'font-size:22px' }, titulo), h('p', { class: 'sub', style: 'margin:8px 0 20px' }, texto), h('div', { class: 'fila' }, h('button', { class: 'btn', onclick: () => fin(false) }, 'Cancelar'), h('button', { class: 'btn p', onclick: () => fin(true) }, etiqueta))));
    document.body.append(ov); ov.querySelector('.btn').focus();
  });
}
function toast(msg, tipo = '') {
  const t = h('div', { class: 'toast ' + tipo, role: 'status' }, msg);
  $('#toasts').append(t);
  setTimeout(() => { t.classList.add('sale'); setTimeout(() => t.remove(), 450); }, 3200);
}
function contar(el, hasta, fmt = v => Math.round(v).toLocaleString('es-CO'), ms = 900) {
  const t0 = performance.now(), ficha = el._f = {};
  const paso = ahora => {
    if (el._f !== ficha) return;
    const p = Math.min(1, (ahora - t0) / ms);
    el.textContent = fmt(hasta * (1 - Math.pow(1 - p, 3)));
    if (p < 1) requestAnimationFrame(paso);
  };
  requestAnimationFrame(paso);
}
function confeti() {
  const cs = ['#0A6CE8', '#17A34A', '#F08C0A', '#8E3FD0', '#D93025', '#14B8A6'];
  for (let i = 0; i < 70; i++) {
    const c = h('i', { class: 'confeti' });
    c.style.left = Math.random() * 100 + 'vw';
    c.style.background = cs[i % cs.length];
    c.style.animationDelay = Math.random() * .7 + 's';
    c.style.animationDuration = 1.6 + Math.random() * 1.4 + 's';
    c.style.borderRadius = i % 3 ? '2px' : '50%';
    document.body.append(c);
    setTimeout(() => c.remove(), 3600);
  }
}

/* ---------- mapa de Folium (iframe) ---------- */
const MAPA = $('#mapa');
function mapaEnviar(cmd, datos = {}) {
  const m = Object.assign({ cmd }, datos);
  if (S.listo) MAPA.contentWindow.postMessage(m, '*'); else S.cola.push(m);
}
function mapa(cmd, datos = {}, persistir = true) { if (persistir) S.cmds[cmd] = datos; mapaEnviar(cmd, datos); }
function mapaCargar() {
  S.listo = false;
  MAPA.src = `/mapa.html?v=${S.version}&osc=${S.osc ? 1 : 0}`;
}
window.addEventListener('message', ev => {
  const m = ev.data;
  if (!m || !m.pera) return;
  if (m.evt === 'listo') {
    S.listo = true;
    mapaEnviar('tema', { osc: S.osc });
    for (const k in S.cmds) mapaEnviar(k, S.cmds[k]);
    S.cola.splice(0).forEach(x => MAPA.contentWindow.postMessage(x, '*'));
  } else if (m.evt === 'ciudad' && PAG && PAG.alCiudad) PAG.alCiudad(m.id);
  else if (m.evt === 'tramo' && PAG && PAG.alTramo) PAG.alTramo(m.a, m.b);
  else if (m.evt === 'conductor' && PAG && PAG.alConductor) PAG.alConductor(m.id);
  else if (m.evt === 'mover' && PAG && PAG.alMover) PAG.alMover();
});
const ptsDe = ids => ids.map(i => { const c = S.cat.ciudades.find(x => x.id === i); return [c.lat, c.lon]; });
const nombreDe = id => (S.cat.ciudades.find(x => x.id === id) || { nombre: id }).nombre;

/* ---------- componentes ---------- */
function combo(items, { valor, al, ph = 'Escribe una ciudad…' } = {}) {
  let sel = valor || null;
  const uid = 'cb' + Math.random().toString(36).slice(2, 8);
  const el = h('div', { class: 'combo' }), inp = h('input', { class: 'inp', placeholder: ph, autocomplete: 'off', role: 'combobox', 'aria-label': ph, 'aria-autocomplete': 'list', 'aria-expanded': 'false', 'aria-controls': uid }), lista = h('div', { class: 'lista', id: uid, role: 'listbox', 'aria-label': ph });
  el.append(inp, lista);
  const pintar = (q = '') => lista.replaceChildren(...items.filter(c => norm(c.nombre + ' ' + c.depto).includes(norm(q))).slice(0, 40)
    .map(c => h('div', { class: 'it', role: 'option', 'aria-selected': c.id === sel ? 'true' : 'false', onmousedown: e => { e.preventDefault(); poner(c.id, true); } }, h('span', {}, c.nombre), h('small', {}, c.depto))));
  const abre = v => { el.classList.toggle('abre', v); inp.setAttribute('aria-expanded', v ? 'true' : 'false'); };
  function poner(id, ev) { sel = id; const c = items.find(x => x.id === id); inp.value = c ? c.nombre : ''; abre(false); if (ev && al) al(id); }
  inp.addEventListener('focus', () => { inp.select(); pintar(''); abre(true); });
  inp.addEventListener('input', () => { pintar(inp.value); abre(true); });
  inp.addEventListener('blur', () => setTimeout(() => { abre(false); const c = items.find(x => x.id === sel); inp.value = c ? c.nombre : ''; }, 130));
  inp.addEventListener('keydown', e => { if (e.key === 'Enter') { const q = norm(inp.value); const c = items.find(x => norm(x.nombre).includes(q)); if (c) poner(c.id, true); inp.blur(); } });
  if (sel) poner(sel);
  return { el, get: () => sel, set: id => poner(id, false) };
}
const seg = (opciones, valor, al) => {
  const b = h('div', { class: 'seg', role: 'tablist' });
  const pinta = v => [...b.children].forEach(x => x.classList.toggle('on', x.dataset.v === String(v)));
  opciones.forEach(([t, v]) => b.append(h('button', { 'data-v': v, role: 'tab', onclick: () => { pinta(v); al(v); } }, t)));
  pinta(valor);
  return b;
};
const esqueleto = n => h('div', {}, ...Array.from({ length: n }, () => h('div', { class: 'skc' },
  h('div', { class: 'sk', style: 'height:14px;width:38%;margin-bottom:12px' }), h('div', { class: 'sk', style: 'height:26px;width:70%;margin-bottom:12px' }), h('div', { class: 'sk', style: 'height:12px;width:55%' }))));
const vehiculoSel = () => h('select', { class: 'sel', 'aria-label': 'Vehículo' }, ...S.cat.vehiculos.map(v => h('option', { value: v.placa }, `${v.placa} · ${v.marca} ${v.modelo}`)));
const ciudadesItems = () => S.cat.ciudades.map(c => ({ id: c.id, nombre: c.nombre, depto: c.depto }));
const aviso = (el, txt, tipo = '') => { el.replaceChildren(); if (txt) el.append(h('div', { class: 'aviso ' + tipo, role: 'alert' }, txt)); };

/* ---------- páginas ---------- */
let PAG = null;
const PAGINAS = {};
const ORDEN = [['inicio', 'Inicio'], ['viajar', 'Viajar'], ['multi', 'Varias paradas'], ['alcance', 'Alcance'], ['escenarios', 'Escenarios'], ['conductores', 'Conductores'], ['mapa', 'Mapa'],
  null, ['datos', 'Datos'], ['estadisticas', 'Estadísticas'], ['archivo', 'Archivo']];

/* Inicio */
PAGINAS.inicio = {
  mapa: true, async montar(c) {
    const hora = new Date().getHours();
    c.append(h('h1', {}, hora < 12 ? 'Buenos días' : hora < 19 ? 'Buenas tardes' : 'Buenas noches'), h('p', { class: 'sub' }, 'Así está hoy la red vial de Colombia.'));
    const kp = h('div', { class: 'kpis' }, ...[0, 1, 2, 3].map(() => h('div', { class: 'kpi' }, h('div', { class: 'sk', style: 'height:30px;width:60%;margin-bottom:8px' }), h('div', { class: 'sk', style: 'height:12px;width:80%' }))));
    const crit = h('div', {}, esqueleto(2));
    c.append(kp, h('h2', {}, 'Empieza aquí'));
    const acciones = [['viajar', 'Planificar un viaje', 'Compara la ruta más rápida, la más corta y la más barata'], ['multi', 'Visitar varias ciudades', 'Encuentra el mejor orden de las paradas'],
      ['alcance', '¿Hasta dónde llego?', 'Mira qué capitales alcanzas con tu tiempo o tu dinero'], ['escenarios', 'Simular un cierre vial', 'Prueba qué pasa si se bloquea un tramo']];
    acciones.forEach(([k, t, s]) => c.append(h('button', { class: 'acc', onclick: () => ir(k) }, h('i', { html: svg(k, 22) }), h('span', {}, h('b', {}, t), h('small', {}, s)))));
    c.append(h('h2', {}, 'Tramos más críticos'), h('p', { class: 'sub', style: 'margin-top:-4px' }, 'Si se cierran, estos son los que más afectan a la red.'), crit);
    const [r, cr] = await Promise.all([api('resumen'), api('criticos')]);
    await new Promise(ok => setTimeout(ok, 380));
    const datos = [[r.ciudades, 'Capitales activas'], [r.tramos, 'Tramos de carretera'], [r.km, 'Kilómetros de red'], [r.en_ruta, 'Conductores en ruta']];
    kp.replaceChildren(...datos.map(([v, t], i) => { const b = h('b', { class: 'num' }, '0'); contar(b, v, undefined, 900 + i * 120); return h('div', { class: 'kpi', style: `animation:aparece .55s var(--spring) ${i * 70}ms both` }, b, h('span', {}, t)); }));
    crit.replaceChildren(...cr.slice(0, 4).map((x, i) => h('button', { class: 'acc', style: `animation:aparece .5s var(--spring) ${i * 80}ms both`, onclick: () => ir('escenarios', { cerrar: x.tramo }) },
      h('i', { style: 'background:var(--warns);color:var(--warn)', html: svg('escenarios', 20) }),
      h('span', {}, h('b', {}, `${nombreDe(x.tramo[0])} – ${nombreDe(x.tramo[1])}`),
        h('small', {}, x.aisladas ? `Dejaría ${x.aisladas} pares de ciudades sin conexión` : `Alarga ${horas(x.extra_min)} en promedio ${x.afectados} trayectos`)))));
    mapa('cerrados', { cerrados: [], criticos: cr.slice(0, 4).map(x => x.tramo) });
    mapa('cond', { lista: (await api('conductores', {})).lista });
    mapa('todo');
  },
};

/* Viajar */
PAGINAS.viajar = {
  mapa: true, montar(c, par = {}) {
    const E = { op: null, sel: 'rapida', grupos: {}, viaje: null, raf: 0 };
    const o = combo(ciudadesItems(), { valor: par.origen || 'BOG', al: () => prev() }), t = combo(ciudadesItems(), { valor: par.destino || 'PEI', al: () => prev() });
    const veh = vehiculoSel(), av = h('div'), res = h('div', { style: 'margin-top:16px' });
    const prev = () => { mapa('pines', { origen: o.get(), destino: t.get() }); if (!E.op && o.get() && t.get()) mapa('ver', { pts: ptsDe([o.get(), t.get()]) }); };
    this.alCiudad = id => { if (!o.get() || (o.get() && t.get() && E._t === 'd')) { o.set(id); E._t = 'o'; t.set(null); } else { t.set(id); E._t = 'd'; } prev(); res.replaceChildren(); E.op = null; };
    this.alMover = () => mapa('seguir', { v: false }, false);
    const intercambiar = () => { const a = o.get(), b = t.get(); o.set(b); t.set(a); prev(); };
    c.append(h('h1', {}, 'Planifica tu viaje'), h('p', { class: 'sub' }, 'Compara la ruta más rápida, la más corta y la más económica.'),
      h('div', { class: 'card' }, h('div', { class: 'fila' }, h('div', { style: 'flex:1' }, h('label', { class: 'cmp', style: 'margin-top:0' }, 'Origen'), o.el, h('label', { class: 'cmp' }, 'Destino'), t.el),
        h('button', { class: 'ib', title: 'Intercambiar origen y destino', 'aria-label': 'Intercambiar origen y destino', onclick: intercambiar, html: '<svg viewBox="0 0 24 24"><path d="M8 4v16M8 4L4 8m4-4l4 4M16 20V4m0 16l-4-4m4 4l4-4" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>' })),
        h('label', { class: 'cmp' }, 'Vehículo'), veh, h('button', { class: 'btn p', style: 'margin-top:16px', onclick: () => buscar() }, 'Buscar rutas'), av), res);
    prev();
    const buscar = async () => {
      detener(); aviso(av, '');
      if (!o.get() || !t.get()) return aviso(av, 'Faltan datos. Elige el origen y el destino de la lista.');
      if (!S.est.favorita) { aviso(av, 'Falta la gasolinera favorita. El combustible se calcula con su precio. Elígela arriba a la derecha.', 'am'); return pedirFavorita(); }
      res.replaceChildren(h('div', { class: 'sub', id: 'paso', style: 'margin:0 0 10px' }, 'Construyendo los tres grafos…'), esqueleto(3));
      const pasos = ['Ejecutando Dijkstra sobre la red…', 'Comparando peajes y combustible…', 'Calculando emisiones…'];
      pasos.forEach((p, i) => setTimeout(() => { const e = $('#paso'); if (e) e.textContent = p; }, 160 * (i + 1)));
      const [r] = await Promise.all([api('calcular', { origen: o.get(), destino: t.get(), placa: veh.value }), new Promise(ok => setTimeout(ok, 620))]);
      if (r.error) { res.replaceChildren(); return aviso(av, r.error); }
      E.op = r; E.veh = veh.value; E.sel = r.sugerida; pintar(r);
    };
    const pintar = r => {
      res.replaceChildren();
      const ops = r.ops, grupos = {}, vistos = {};
      ['rapida', 'economica', 'corta'].forEach(k => { const key = ops[k].nodos.join(); const rep = vistos[key] || (vistos[key] = k); (grupos[rep] = grupos[rep] || []).push(k); });
      E.grupos = grupos;
      res.append(h('h2', { style: 'margin-top:0' }, Object.keys(grupos).length > 1 ? 'Rutas disponibles' : 'Ruta recomendada'));
      const tarj = {};
      Object.entries(grupos).forEach(([rep, ks], i) => {
        const x = ops[rep], titulo = ks.length === 3 ? 'Mejor opción en todo' : ks.map((k, j) => j ? NOMBRE[k].toLowerCase() : NOMBRE[k]).join(' y ');
        const pr = h('span', { class: 'p num' }, pesos(0)), g = h('span', { class: 'g num' }, '0 h 0 min');
        contar(pr, x.total, pesos, 800); contar(g, x.minutos, horas, 800);
        const chips = ks.length === 1 ? [x.minutos === r.mejor.t && ['Más rápida', 'az'], x.total === r.mejor.c && ['Más barata', 've'], x.km === r.mejor.k && ['Más corta', 'mo'], x.co2 === r.mejor.co2 && ['Menos CO₂', 've']].filter(Boolean) : [];
        const card = h('div', { class: 'ruta', style: `--c:${COLOR[rep]};animation-delay:${i * 110}ms`, tabindex: 0, role: 'button', onclick: () => elegir(rep), onkeydown: e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); elegir(rep); } } },
          h('div', { class: 'fila sp' }, h('span', { class: 't' }, titulo), pr), h('div', { class: 'fila sp', style: 'align-items:baseline' }, g, h('span', { class: 'v' }, `${Math.round(x.km)} km · ${x.peajes} peaje${x.peajes === 1 ? '' : 's'}`)),
          h('div', { class: 'v' }, 'Por ' + x.nombres.join(' → ')), chips.length ? h('div', { class: 'fila', style: 'margin-top:8px;gap:6px' }, chips.map(([t, k]) => h('span', { class: 'chip ' + k }, t))) : null);
        tarj[rep] = card; res.append(card);
      });
      if (Object.keys(grupos).length === 1) res.append(h('p', { class: 'sub', style: 'margin:0 0 6px;font-size:13px' }, 'Las tres rutas coinciden: es la más rápida, la más corta y la más económica.'));
      E.tarj = tarj; E.det = h('div'); res.append(E.det);
      elegir(E.sel in grupos ? E.sel : Object.keys(grupos).find(k => grupos[k].includes(E.sel)), true);
    };
    const elegir = (k, ajustar = false) => {
      if (E.viaje) return;
      k = Object.keys(E.grupos).find(r => E.grupos[r].includes(k)) || k; E.sel = k;
      for (const r in E.tarj) E.tarj[r].classList.toggle('sel', r === k);
      const rutas = Object.keys(E.grupos).filter(r => r !== k).concat([k]).map(r => ({ pts: ptsDe(E.op.ops[r].nodos), color: COLOR[r], sel: r === k, ancho: 7 }));
      E.rutas = rutas; mapa('rutas', { rutas }); mapa('pines', { origen: o.get(), destino: t.get() });
      if (ajustar) mapa('ver', { pts: rutas.flatMap(x => x.pts) });
      detalle();
    };
    const detalle = () => {
      const x = E.op.ops[E.sel], d = E.det; d.replaceChildren();
      const kv = (a, b, cls = '') => h('div', { class: 'kv ' + cls }, h('span', {}, a), h('b', { class: 'num' }, b));
      const arb = x.co2 / 21;
      d.append(h('h2', {}, 'Costo del viaje'), h('div', { class: 'card' }, kv(`Peajes (${x.peajes})`, pesos(x.costo_peajes)), kv(`Combustible (${x.galones.toFixed(1)} gal ${E.op.combustible})`, pesos(x.costo_combustible)), kv('Total estimado', pesos(x.total), 't'),
        h('div', { class: 'fila', style: 'margin-top:10px;gap:8px' }, h('span', { class: 'chip ve' }, `${Math.round(x.co2)} kg de CO₂`), h('span', { style: 'font-size:12.5px;color:var(--sub)' }, `Un árbol tarda ${Math.max(1, Math.round(arb))} año${Math.round(arb) > 1 ? 's' : ''} en absorberlo`))),
        h('button', { class: 'btn p', style: 'margin-top:12px', onclick: () => iniciar() }, 'Iniciar viaje con navegación'));
      // a tu medida
      const vh = h('b', { class: 'num' }, pesos(0)), txt = h('div', { style: 'font-size:13.5px;margin-top:8px' }), graf = h('div');
      const rango = h('input', { type: 'range', min: 0, max: 200000, step: 5000, value: 0, 'aria-label': 'Valor de tu hora', style: 'width:100%;accent-color:var(--acc)' });
      let tmr = 0;
      const act = async () => {
        vh.textContent = pesos(+rango.value);
        const m = await api('medida', { origen: o.get(), destino: t.get(), placa: E.veh, valor_hora: +rango.value });
        if (m.error) return;
        const igual = Object.keys(E.op.ops).find(k => E.op.ops[k].nodos.join() === m.op.nodos.join());
        txt.replaceChildren(h('b', {}, horas(m.op.minutos)), ' · ', h('b', {}, pesos(m.op.total)), ` · ${Math.round(m.op.km)} km`, h('br'), h('span', { style: 'color:var(--sub)' }, `Por ${m.op.nombres.join(' → ')}${igual ? ` · es la ${NOMBRE[igual].toLowerCase()}` : ' · una ruta distinta'}`));
        graf.replaceChildren(pareto(E.op.frontera, m.op));
        mapa('rutas', { rutas: E.rutas.concat([{ pts: ptsDe(m.op.nodos), color: COLOR.medida, sel: true, ancho: 5 }]) });
      };
      rango.addEventListener('input', () => { vh.textContent = pesos(+rango.value); clearTimeout(tmr); tmr = setTimeout(act, 90); });
      d.append(h('h2', {}, 'A tu medida'), h('div', { class: 'card' }, h('div', { class: 'fila sp' }, h('span', { style: 'font-weight:650' }, '¿Cuánto vale tu hora?'), vh), rango,
        h('p', { style: 'font-size:12.5px;color:var(--sub);margin:4px 0 6px' }, 'Mueve el control: la ruta ideal cambia según lo que valga tu tiempo.'), txt, graf));
      act();
      const it = h('div', { class: 'tl' });
      x.tramos.forEach((p, i) => it.append(h('div', { class: 'p' + (i === 0 ? ' a' : '') }, h('b', {}, p.de), h('span', {}, `${Math.round(p.km)} km · ${horas(p.min)}${p.peajes ? ` · ${p.peajes} peaje${p.peajes > 1 ? 's' : ''}` : ''}`))));
      it.append(h('div', { class: 'p z' }, h('b', {}, x.nombres[x.nombres.length - 1])));
      d.append(h('h2', {}, 'Itinerario'), h('div', { class: 'card' }, it));
      d.append(h('h2', {}, 'Recomendaciones'), h('div', { class: 'card' }, E.op.alertas.map(a => {
        const k = a.startsWith('Ahorro') ? ['ve', '$'] : /^(Viaje de|Los peajes|La categoría)/.test(a) ? ['am', '!'] : ['az', 'i'];
        return h('div', { class: 'rec' }, h('i', { class: 'chip ' + k[0] }, k[1]), h('span', {}, a));
      })), h('div', { style: 'height:30px' }));
    };
    /* navegación simulada */
    const iniciar = () => {
      const x = E.op.ops[E.sel], tr = x.tramos, total = tr.reduce((s, p) => s + p.min, 0);
      E.viaje = { t: 0, total, vel: 60, pausa: false, fin: false, ini: Date.now(), ult: performance.now() };
      mapa('rutas', { rutas: [{ pts: ptsDe(x.nodos), color: COLOR[E.sel], sel: true, ancho: 8 }] });
      toast('Navegación iniciada');
      const bucle = ahora => {
        const v = E.viaje; if (!v) return;
        const dt = (ahora - v.ult) / 1000; v.ult = ahora;
        if (!v.pausa && !v.fin) v.t = Math.min(v.total, v.t + v.vel * dt);
        let acum = 0, i = 0;
        for (; i < tr.length - 1 && v.t > acum + tr[i].min; i++) acum += tr[i].min;
        const f = tr[i].min ? Math.max(0, Math.min(1, (v.t - acum) / tr[i].min)) : 1, a = ptsDe([tr[i].a])[0], b = ptsDe([tr[i].b])[0];
        const lat = a[0] + (b[0] - a[0]) * f, lon = a[1] + (b[1] - a[1]) * f, rumbo = Math.atan2((b[1] - a[1]) * Math.cos((a[0] + b[0]) / 2 * Math.PI / 180), b[0] - a[0]) * 180 / Math.PI;
        mapaEnviar('veh', { lat, lon, rumbo, seguir: !v.fin });
        const resto = v.total - v.t, kmRest = tr.slice(i + 1).reduce((s, p) => s + p.km, 0) + tr[i].km * (1 - f);
        if (resto <= 0.01 && !v.fin) { v.fin = true; confeti(); mapaEnviar('pulso', { lat, lon }); }
        hud(v, tr[i], f, resto, kmRest);
        E.raf = requestAnimationFrame(bucle);
      };
      E.raf = requestAnimationFrame(bucle);
    };
    const hud = (v, p, f, resto, kmRest) => {
      const A = $('#hudArriba'), B = $('#hudAbajo'), llegada = new Date(Date.now() + resto * 60000), x = E.op.ops[E.sel];
      A.classList.remove('fuera'); B.classList.remove('fuera');
      const modo = v.fin ? 'fin' : 'nav';
      if (E.hudModo !== modo) {            // se arma una sola vez: así los botones se pueden pulsar mientras la información se actualiza
        E.hudModo = modo; const R = E.hr = {};
        if (modo === 'fin') {
          A.replaceChildren(h('div', { class: 'hudc fila', style: 'gap:16px' }, h('div', { class: 'flecha', style: 'background:#17A34A', html: '<svg viewBox="0 0 24 24" width="24"><path d="M5 12.5l4.5 4.5L19 7" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/></svg>' }),
            h('div', {}, h('div', { class: 'g' }, `¡Llegaste a ${x.nombres[x.nombres.length - 1]}!`), h('small', {}, `${Math.round(x.km)} km en ${horas(x.minutos)} · ${pesos(x.total)} en total`))));
          B.replaceChildren(h('div', { class: 'hudc fila sp' }, h('div', {}, h('div', { class: 'g' }, 'Viaje terminado'), h('small', {}, `${pesos(x.costo_peajes)} de peajes + ${pesos(x.costo_combustible)} de combustible · ${Math.round(x.co2)} kg de CO₂`)), h('button', { class: 'hudb p', onclick: detener }, 'Cerrar')));
        } else {
          R.tit = h('div', { class: 'g' }); R.sub = h('small'); R.lleg = h('div', { class: 'g num' }); R.det = h('small', { class: 'num' }); R.barra = h('i', { style: 'width:0' });
          R.pausa = h('button', { class: 'hudb', onclick: () => { if (E.viaje) E.viaje.pausa = !E.viaje.pausa; } }, 'Pausar');
          R.vel = h('button', { class: 'hudb p', onclick: () => { const w = E.viaje; if (!w) return; const vs = [15, 60, 180, 600]; w.vel = vs[(vs.indexOf(w.vel) + 1) % vs.length]; } }, '');
          A.replaceChildren(h('div', { class: 'hudc fila', style: 'gap:16px' }, h('div', { class: 'flecha', html: svg('flecha', 24) }), h('div', {}, R.tit, R.sub)));
          B.replaceChildren(h('div', { class: 'hudc' }, h('div', { class: 'fila sp' }, h('div', {}, R.lleg, R.det), h('div', { class: 'fila', style: 'gap:8px' }, h('button', { class: 'hudb', onclick: detener }, 'Finalizar'), R.pausa, R.vel)), h('div', { class: 'prog' }, R.barra)));
        }
      }
      if (modo === 'nav') {
        const R = E.hr, set = (el, t) => { if (el.textContent !== t) el.textContent = t; };
        set(R.tit, `Siga hacia ${p.hacia}`); set(R.sub, `en ${Math.round(p.km * (1 - f))} km · saliendo de ${p.de}`);
        set(R.lleg, 'Llegada ' + String(llegada.getHours()).padStart(2, '0') + ':' + String(llegada.getMinutes()).padStart(2, '0')); set(R.det, `${horas(resto)} · ${Math.round(kmRest)} km restantes`);
        set(R.pausa, v.pausa ? 'Reanudar' : 'Pausar'); set(R.vel, `Velocidad ×${v.vel}`); R.barra.style.width = (v.t / v.total * 100).toFixed(1) + '%';
      }
    };
    const detener = () => {
      cancelAnimationFrame(E.raf); if (!E.viaje) return; E.viaje = null; E.hudModo = null;
      $('#hudArriba').classList.add('fuera'); $('#hudAbajo').classList.add('fuera');
      mapaEnviar('veh', null); mapaEnviar('pulso', null);
      if (E.op) elegir(E.sel, true);
    };
    this.salir = detener;
    if (par.buscar) setTimeout(buscar, 80);
  },
};
function pareto(fr, actual) {
  const W = 380, H = 150, P = 30, ts = fr.map(x => x.minutos), cs = fr.map(x => x.total);
  const t0 = Math.min(...ts), t1 = Math.max(...ts, t0 + 1), c0 = Math.min(...cs), c1 = Math.max(...cs, c0 + 1);
  const X = t => P + (t - t0) / (t1 - t0 || 1) * (W - 2 * P), Y = c => H - P - (c - c0) / (c1 - c0 || 1) * (H - 2 * P);
  const orden = fr.slice().sort((a, b) => a.minutos - b.minutos);
  const linea = orden.map((x, i) => (i ? 'L' : 'M') + X(x.minutos) + ' ' + Y(x.total)).join(' ');
  const pts = orden.map(x => { const on = x.nodos.join() === actual.nodos.join(); return `<g><circle cx="${X(x.minutos)}" cy="${Y(x.total)}" r="${on ? 9 : 5.5}" fill="${on ? '#F08C0A' : 'var(--acc)'}" stroke="var(--sol)" stroke-width="2.5"><title>${horas(x.minutos)} · ${pesos(x.total)}</title></circle></g>`; }).join('');
  return h('div', { style: 'margin-top:10px', html: `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Frontera entre tiempo y costo"><path d="M${P} ${H - P}H${W - P}M${P} ${H - P}V10" stroke="var(--line)" fill="none"/><path d="${linea}" stroke="var(--acc)" stroke-width="2" fill="none" stroke-dasharray="4 4" opacity=".6"/>${pts}<text x="${W - P}" y="${H - 8}" text-anchor="end" font-size="11" fill="var(--sub)">Más tiempo →</text><text x="${P}" y="12" font-size="11" fill="var(--sub)">Más caro ↑</text></svg><div style="font-size:11.5px;color:var(--sub)">Cada punto es una ruta que no pierde frente a otra: más rápida = más cara.</div>` });
}

/* Varias paradas */
PAGINAS.multi = {
  mapa: true, montar(c) {
    const paradas = []; const o = combo(ciudadesItems(), { valor: 'BOG' }), nueva = combo(ciudadesItems(), { ph: 'Añadir parada…', al: id => { if (id && !paradas.includes(id) && id !== o.get()) { paradas.push(id); chips(); nueva.set(null); } } });
    const veh = vehiculoSel(), lista = h('div', { class: 'fila', style: 'flex-wrap:wrap;gap:8px;margin-top:10px' }), av = h('div'), res = h('div', { style: 'margin-top:14px' });
    let volver = true;
    const chips = () => { lista.replaceChildren(...paradas.map((id, i) => h('span', { class: 'chip az', style: 'padding:6px 8px 6px 12px' }, `${i + 1}. ${nombreDe(id)}`, h('button', { 'aria-label': 'Quitar ' + nombreDe(id), style: 'font-size:15px;line-height:1;color:var(--acc2)', onclick: () => { paradas.splice(i, 1); chips(); } }, '×')))); mapa('numeros', { ids: paradas.map((id, i) => [id, String(i + 1)]) }); };
    this.alCiudad = id => { if (id !== o.get() && !paradas.includes(id)) { paradas.push(id); chips(); } };
    c.append(h('h1', {}, 'Varias paradas'), h('p', { class: 'sub' }, 'Elige las ciudades que debes visitar y PERA encuentra el mejor orden.'),
      h('div', { class: 'card' }, h('label', { class: 'cmp', style: 'margin-top:0' }, 'Sales de'), o.el, h('label', { class: 'cmp' }, 'Paradas (también puedes tocar ciudades en el mapa)'), nueva.el, lista,
        h('label', { class: 'cmp' }, 'Vehículo'), veh, h('label', { class: 'fila', style: 'margin:14px 0 4px;gap:10px;font-weight:600' }, h('input', { type: 'checkbox', checked: true, onchange: e => volver = e.target.checked, style: 'width:18px;height:18px;accent-color:var(--acc)' }), 'Volver al origen al terminar'),
        h('button', { class: 'btn p', style: 'margin-top:10px', onclick: async () => {
          aviso(av, ''); if (!S.est.favorita) { aviso(av, 'Falta la gasolinera favorita. Elígela arriba a la derecha.', 'am'); return pedirFavorita(); }
          if (!paradas.length) return aviso(av, 'Faltan paradas. Añade al menos una ciudad.');
          res.replaceChildren(esqueleto(2));
          const [r] = await Promise.all([api('multiparada', { origen: o.get(), paradas, placa: veh.value, volver }), new Promise(ok => setTimeout(ok, 520))]);
          if (r.error) { res.replaceChildren(); return aviso(av, r.error); }
          pintar(r);
        } }, 'Optimizar el orden'), av), res);
    const pintar = r => {
      res.replaceChildren();
      const ahorro = r.minutos_sin - r.resumen.minutos;
      const t = h('div', { class: 'tl' }); r.orden.forEach((id, i) => t.append(h('div', { class: 'p' + (i === 0 ? ' a' : '') }, h('b', {}, `${i === 0 ? 'Sales de ' : i + '. '}${nombreDe(id)}`), r.caminos[i] ? h('span', {}, `${Math.round(r.caminos[i].km)} km · ${horas(r.caminos[i].min)}`) : null)));
      if (r.volver) t.append(h('div', { class: 'p z' }, h('b', {}, `Regresas a ${nombreDe(r.orden[0])}`)));
      const tot = h('b', { class: 'g num', style: 'font-size:26px' }, ''); contar(tot, r.resumen.total, pesos);
      res.append(h('h2', { style: 'margin-top:0' }, 'Orden recomendado'), h('div', { class: 'card' }, h('div', { class: 'fila sp' }, h('span', { class: 'chip ve' }, ahorro > 0 ? `Ahorras ${horas(ahorro)}` : 'Ya es el mejor orden'), tot),
        h('div', { class: 'kv' }, h('span', {}, 'Tiempo total'), h('b', {}, horas(r.resumen.minutos))), h('div', { class: 'kv' }, h('span', {}, 'Distancia'), h('b', {}, Math.round(r.resumen.km) + ' km')),
        h('div', { class: 'kv' }, h('span', {}, 'Peajes + combustible'), h('b', {}, `${pesos(r.resumen.costo_peajes)} + ${pesos(r.resumen.costo_combustible)}`)), h('div', { class: 'kv' }, h('span', {}, 'Emisiones'), h('b', {}, Math.round(r.co2) + ' kg de CO₂'))), h('h2', {}, 'Itinerario'), h('div', { class: 'card' }, t));
      const rutas = r.caminos.map((x, i) => ({ pts: ptsDe(x.nodos), color: ['#0A6CE8', '#8E3FD0', '#17A34A', '#F08C0A', '#D93025', '#14B8A6', '#6366F1', '#DB2777'][i % 8], sel: true, ancho: 6, ant: false }));
      mapa('rutas', { rutas }); mapa('numeros', { ids: r.orden.map((id, i) => [id, i === 0 ? '★' : String(i)]) }); mapa('ver', { pts: rutas.flatMap(x => x.pts) });
    };
    chips();
  },
};

/* Alcance */
PAGINAS.alcance = {
  mapa: true, montar(c) {
    const o = combo(ciudadesItems(), { valor: 'BOG', al: () => act() }), veh = vehiculoSel(); let modo = 'tiempo', lim = 6 * 60;
    const lbl = h('b', { class: 'num' }), rango = h('input', { type: 'range', 'aria-label': 'Límite', style: 'width:100%;accent-color:var(--acc)' }), res = h('div', { style: 'margin-top:14px' }), vw = h('div');
    const cfg = () => { if (modo === 'tiempo') { rango.min = 60; rango.max = 1800; rango.step = 30; if (!(lim >= 60 && lim <= 1800)) lim = 360; } else { rango.min = 20000; rango.max = 600000; rango.step = 10000; if (lim < 20000 || lim > 600000) lim = 200000; } rango.value = lim; vw.style.display = modo === 'dinero' ? '' : 'none'; };
    const txt = () => lbl.textContent = modo === 'tiempo' ? horas(lim) : pesos(lim);
    this.alCiudad = id => { o.set(id); act(); };
    let tmr = 0; rango.addEventListener('input', () => { lim = +rango.value; txt(); clearTimeout(tmr); tmr = setTimeout(act, 70); });
    c.append(h('h1', {}, '¿Hasta dónde llego?'), h('p', { class: 'sub' }, 'Mira qué capitales alcanzas desde una ciudad con tu tiempo o tu dinero.'),
      h('div', { class: 'card' }, h('label', { class: 'cmp', style: 'margin-top:0' }, 'Desde'), o.el, h('label', { class: 'cmp' }, 'Mido por'), seg([['Tiempo', 'tiempo'], ['Dinero', 'dinero']], 'tiempo', v => { modo = v; lim = v === 'tiempo' ? 360 : 200000; cfg(); txt(); act(); }),
        h('div', { class: 'fila sp', style: 'margin-top:16px' }, h('span', { style: 'font-weight:650' }, modo === 'tiempo' ? 'Tengo' : 'Tengo'), lbl), rango, h('div', {}, vw)), res);
    vw.append(h('label', { class: 'cmp' }, 'Vehículo (peajes + combustible)'), veh); veh.onchange = () => act();
    const act = async () => {
      if (modo === 'dinero' && !S.est.favorita) { pedirFavorita(); return; }
      const r = await api('alcance', { origen: o.get(), modo, limite: lim, placa: veh.value });
      if (r.error) return toast(r.error, 'am');
      const n = r.alcanzables.length, tot = r.total, num = h('b', { class: 'num', style: 'font-size:38px;letter-spacing:-.04em' }, '0'); contar(num, n, v => Math.round(v), 600);
      const bandas = ['#17A34A', '#14B8A6', '#0A6CE8', '#8E3FD0'];
      const est = {}; r.alcanzables.forEach(x => { const f = x.valor / lim; est[x.id] = { color: bandas[Math.min(3, Math.floor(f * 4 - 1e-9))], nota: modo === 'tiempo' ? horas(x.valor) : pesos(x.valor), r: 9 }; }); est[o.get()] = { color: '#0B1220', nota: 'Origen', r: 11 };
      r.fuera.forEach(id => est[id] = { color: '#9AA3B2', r: 4, tenue: true });
      mapa('ciudades', { estilos: est }); mapa('pines', { origen: o.get() }); mapa('ver', { pts: ptsDe([o.get(), ...r.alcanzables.map(x => x.id)]), pad: 70 });
      res.replaceChildren(h('div', { class: 'card' }, h('div', { class: 'fila', style: 'gap:12px;align-items:baseline' }, num, h('span', { style: 'color:var(--sub);font-weight:600' }, `de ${tot} capitales a tu alcance`)),
        h('div', { class: 'fila', style: 'margin-top:8px;gap:6px;flex-wrap:wrap' }, ['¼', '½', '¾', 'Todo'].map((t, i) => h('span', { class: 'chip', style: `background:${bandas[i]}22;color:color-mix(in srgb,${bandas[i]} 55%,var(--txt))` }, '● ' + t + ' del límite')))),
        h('h2', {}, 'Ciudades'), h('div', { class: 'card' }, r.alcanzables.sort((a, b) => a.valor - b.valor).map(x => h('div', { class: 'kv' }, h('span', {}, nombreDe(x.id)), h('b', { class: 'num' }, modo === 'tiempo' ? horas(x.valor) : pesos(x.valor))))));
    };
    cfg(); txt(); act();
  },
};

/* Escenarios */
PAGINAS.escenarios = {
  mapa: true, montar(c, par = {}) {
    const cerr = new Set(); if (par.cerrar) cerr.add(par.cerrar.slice().sort().join('|'));
    const o = combo(ciudadesItems(), { valor: 'BOG', al: () => act() }), t = combo(ciudadesItems(), { valor: 'SMR', al: () => act() }), chips = h('div', { class: 'fila', style: 'flex-wrap:wrap;gap:8px;margin-top:10px' }), res = h('div', { style: 'margin-top:14px' }), crit = h('div');
    const pares = () => [...cerr].map(k => k.split('|'));
    this.alTramo = (a, b) => { const k = [a, b].sort().join('|'); cerr.has(k) ? cerr.delete(k) : cerr.add(k); act(); };
    this.alCiudad = id => { if (!o.get() || (o.get() && t.get())) { o.set(id); t.set(null); } else t.set(id); act(); };
    c.append(h('h1', {}, '¿Y si se cierra una vía?'), h('p', { class: 'sub' }, 'Toca un tramo en el mapa para cerrarlo y mira cómo cambia tu viaje. Los datos reales no se modifican.'),
      h('div', { class: 'card' }, h('label', { class: 'cmp', style: 'margin-top:0' }, 'Origen'), o.el, h('label', { class: 'cmp' }, 'Destino'), t.el, h('div', { class: 'fila sp', style: 'margin-top:14px' }, h('b', {}, 'Tramos cerrados'), h('button', { class: 'btn s', onclick: () => { cerr.clear(); act(); } }, 'Reabrir todos')), chips), res,
      h('h2', {}, 'Los tramos más críticos'), crit);
    const act = async () => {
      chips.replaceChildren(...(cerr.size ? pares().map(([a, b]) => h('span', { class: 'chip ro', style: 'padding:6px 8px 6px 12px' }, `${nombreDe(a)} – ${nombreDe(b)}`, h('button', { 'aria-label': 'Reabrir', style: 'font-size:15px;color:var(--bad)', onclick: () => { cerr.delete(a + '|' + b); act(); } }, '×'))) : [h('span', { style: 'color:var(--sub);font-size:13px' }, 'Ninguno. Toca un tramo del mapa o elige uno de la lista.')]));
      mapa('cerrados', { cerrados: pares(), criticos: [] }); mapa('pines', { origen: o.get(), destino: t.get() });
      if (!o.get() || !t.get()) return res.replaceChildren();
      const r = await api('escenario', { origen: o.get(), destino: t.get(), cerrados: pares() });
      if (r.error) { res.replaceChildren(h('div', { class: 'aviso' }, r.error)); return mapa('rutas', { rutas: [] }); }
      const a = r.base, b = r.alterna, rutas = [{ pts: ptsDe(a.nodos), color: '#8A94A6', sel: false, ancho: 5 }];
      let card;
      if (!b) card = h('div', { class: 'aviso' }, 'Sin conexión. Con esos cierres no hay ninguna ruta entre estas ciudades. Reabre un tramo para recuperarla.');
      else {
        rutas.push({ pts: ptsDe(b.nodos), color: cerr.size ? '#F08C0A' : '#0A6CE8', sel: true, ancho: 7 });
        const dm = b.minutos - a.minutos, dk = b.km - a.km;
        card = h('div', { class: 'card' }, h('div', { class: 'fila sp' }, h('span', { class: 'chip ' + (dm > 0 ? 'am' : 've') }, dm > 0 ? `+${horas(dm)} por el desvío` : 'Sin desvío'), h('b', { class: 'num', style: 'font-size:22px' }, horas(b.minutos))),
          h('div', { class: 'kv' }, h('span', {}, 'Ruta normal'), h('b', { class: 'num' }, `${horas(a.minutos)} · ${Math.round(a.km)} km`)), h('div', { class: 'kv' }, h('span', {}, 'Con los cierres'), h('b', { class: 'num' }, `${horas(b.minutos)} · ${Math.round(b.km)} km`)),
          h('div', { class: 'kv' }, h('span', {}, 'Diferencia'), h('b', { class: 'num' }, `${dk >= 0 ? '+' : ''}${Math.round(dk)} km`)), h('p', { style: 'font-size:12.5px;color:var(--sub);margin-top:8px' }, 'Por ' + b.nombres.join(' → ')));
      }
      res.replaceChildren(card); mapa('rutas', { rutas }); mapa('ver', { pts: rutas.flatMap(x => x.pts) });
    };
    api('criticos').then(cr => crit.replaceChildren(...cr.slice(0, 6).map((x, i) => h('button', { class: 'acc', style: `animation:aparece .5s var(--spring) ${i * 60}ms both`, onclick: () => { cerr.add(x.tramo.slice().sort().join('|')); act(); } },
      h('i', { style: 'background:var(--warns);color:var(--warn)', html: svg('escenarios', 20) }), h('span', {}, h('b', {}, `${nombreDe(x.tramo[0])} – ${nombreDe(x.tramo[1])}`), h('small', {}, x.aisladas ? `Aísla ${x.aisladas} pares de ciudades` : `+${horas(x.extra_min)} en ${x.afectados} trayectos`))))));
    act();
  },
};

/* Conductores */
PAGINAS.conductores = {
  mapa: true, montar(c) {
    let sel = null, corre = false, paso = 30, lista = [], tm = 0;
    const d = combo(ciudadesItems(), { al: () => act() }), cont = h('div', { style: 'margin-top:12px' }), reloj = h('b', { class: 'num', style: 'color:var(--acc)' }), reg = h('div');
    this.alCiudad = id => { d.set(id); act(); }; this.alConductor = id => { sel = sel === id ? null : id; act(false); };
    c.append(h('h1', {}, 'Conductores'), h('p', { class: 'sub' }, 'Mira dónde está cada conductor y cuándo llegaría a una ciudad.'),
      h('div', { class: 'card' }, h('label', { class: 'cmp', style: 'margin-top:0' }, '¿A qué ciudad necesitas un conductor?'), d.el, h('div', { class: 'fila', style: 'margin-top:12px' }, h('button', { class: 'btn p', onclick: () => act() }, 'Buscar conductor más cercano'), h('button', { class: 'btn s', onclick: () => { d.set(null); sel = null; act(); } }, 'Limpiar'))),
      h('div', { class: 'card' }, h('div', { class: 'fila sp' }, h('b', {}, 'Hora simulada'), reloj), h('label', { class: 'cmp' }, 'Minutos que avanza cada paso'), seg([['15', 15], ['30', 30], ['60', 60], ['120', 120], ['240', 240]], 30, v => paso = v),
        h('div', { class: 'fila', style: 'margin-top:12px' }, h('button', { class: 'btn p', id: 'play', onclick: () => alterna() }, '▶  Simular en vivo'), h('button', { class: 'btn s', onclick: () => avanza() }, 'Avanzar un paso')), reg), h('h2', {}, 'En la carretera'), cont);
    const alterna = () => { corre = !corre; $('#play').textContent = corre ? '⏸  Pausar' : '▶  Simular en vivo'; clearInterval(tm); if (corre) tm = setInterval(avanza, 1500); };
    this.salir = () => clearInterval(tm);
    const avanza = async () => {
      const r = await api('simular', { minutos: paso }); S.est.modificado = true; barra();
      if (r.eventos.length) { r.eventos.forEach(e => toast('✓ ' + e)); reg.replaceChildren(...r.eventos.map(e => h('div', { class: 'aviso ok' }, '✓ ' + e))); }
      act(false);
    };
    const act = async (ajustar = true) => {
      const r = await api('conductores', { destino: d.get() }); lista = r.lista; reloj.textContent = fechaHora(new Date(r.ahora));
      cont.replaceChildren(...(lista.length ? lista.map((x, i) => tarjeta(x, i)) : [h('p', { class: 'sub' }, 'No hay conductores activos. Agrégalos en Datos.')]));
      const objetivo = sel || (lista.find(x => x.cercano) || {}).id; const x = lista.find(y => y.id === objetivo);
      mapa('cond', { lista, sel: objetivo }); mapa('pines', { destino: d.get() });
      const rutas = x && x.eta && x.eta.ok ? [{ pts: [[x.lat, x.lon], ...ptsDe(x.eta.ruta)], color: '#0A6CE8', sel: true, ancho: 7 }] : []; mapa('rutas', { rutas });
      if (ajustar) rutas.length ? mapa('ver', { pts: rutas[0].pts }) : mapa('todo');
    };
    const tarjeta = (x, i) => {
      const col = { en_ruta: 'az', disponible: 've', descanso: 'gr' }[x.estado], txt = { en_ruta: 'En ruta', disponible: 'Disponible', descanso: 'Descansando' }[x.estado];
      return h('div', { class: 'driver' + (x.id === sel ? ' sel' : '') + (x.cercano ? ' cerca' : ''), style: `animation:aparece .5s var(--spring) ${i * 50}ms both`, tabindex: 0, role: 'button', onclick: () => { sel = sel === x.id ? null : x.id; act(false); }, onkeydown: e => { if (e.key === 'Enter') { sel = x.id; act(false); } } },
        h('div', { class: 'av chip ' + col, style: 'font-size:15px' }, x.nombre.split(' ').slice(0, 2).map(p => p[0]).join('')),
        h('div', { style: 'flex:1;min-width:0' }, h('b', {}, x.nombre), h('div', { style: 'color:var(--sub);font-size:12.5px' }, `${x.placa} · ${x.vehiculo}`), h('div', { style: 'font-size:13px;margin-top:2px' }, x.texto),
          h('div', { class: 'fila', style: 'gap:6px;margin-top:6px' }, h('span', { class: 'chip ' + col }, txt), x.cercano ? h('span', { class: 'chip ve' }, 'Más cercano') : null)),
        x.eta ? (x.eta.ok ? h('div', { style: 'text-align:right' }, h('b', { class: 'num', style: 'font-size:16px' }, horas(x.eta.min)), h('div', { style: 'color:var(--sub);font-size:12px' }, 'llega ' + fechaHora(new Date(x.eta.llegada))), h('div', { style: 'color:var(--sub);font-size:12px' }, Math.round(x.eta.km) + ' km')) : h('div', { style: 'color:var(--bad);font-size:12px;max-width:110px' }, x.eta.error)) : null);
    };
    act();
  },
};

/* Mapa */
PAGINAS.mapa = {
  mapa: true, pantalla: true, montar(c) {
    const capas = { red: true, ciudades: true, conductores: true }, info = h('div');
    this.alCiudad = async id => { const r = await api('ciudad', { id }); info.replaceChildren(h('div', { class: 'card' }, h('b', { style: 'font-size:18px' }, r.nombre), h('div', { style: 'color:var(--sub)' }, `${r.depto} · ${r.lat.toFixed(3)}, ${r.lon.toFixed(3)}`), h('div', { style: 'margin-top:10px;font-weight:650' }, `${r.tramos.length} tramos conectados`), r.tramos.slice(0, 7).map(t => h('div', { class: 'kv' }, h('span', {}, t.otro), h('b', { class: 'num' }, `${Math.round(t.km)} km · ${horas(t.min)}`))))); };
    this.alConductor = id => { const x = S.cond && S.cond.find(y => y.id === id); if (x) info.replaceChildren(h('div', { class: 'card' }, h('b', { style: 'font-size:18px' }, x.nombre), h('div', { style: 'color:var(--sub)' }, `${x.placa} · ${x.estado}`), h('div', { style: 'margin-top:8px' }, x.texto))); };
    c.append(h('h1', {}, 'Mapa de Colombia'), h('p', { class: 'sub' }, 'Red vial, capitales y conductores sobre Folium. Toca una ciudad o un conductor.'),
      h('div', { class: 'card' }, [['red', 'Red de carreteras'], ['ciudades', 'Capitales'], ['conductores', 'Conductores']].map(([k, t]) => h('label', { class: 'fila', style: 'padding:6px 0;font-weight:600' }, h('input', { type: 'checkbox', checked: true, style: 'width:18px;height:18px;accent-color:var(--acc)', onchange: e => { capas[k] = e.target.checked; mapa('capas', capas); } }), t))),
      h('div', { style: 'height:12px' }), info, h('div', { class: 'card', style: 'margin-top:12px' }, h('b', {}, 'Leyenda'), h('div', { class: 'fila', style: 'gap:8px;margin-top:8px;flex-wrap:wrap' }, h('span', { class: 'chip az' }, '● En ruta'), h('span', { class: 'chip ve' }, '● Disponible'), h('span', { class: 'chip gr' }, '● Descansando'))));
    api('conductores', {}).then(r => { S.cond = r.lista; mapa('cond', { lista: r.lista }); }); mapa('todo');
  },
};

/* Datos (altas, bajas, ediciones, desactivación) */
PAGINAS.datos = {
  mapa: false, async montar(c) {
    const ents = [['ciudades', 'Ciudades'], ['rutas', 'Rutas'], ['categorias', 'Categorías'], ['vehiculos', 'Vehículos'], ['conductores', 'Conductores'], ['grupos', 'Grupos'], ['investigadores', 'Investigadores']];
    let actual = guardado('pera_ent') || 'ciudades'; const pest = h('div', { class: 'pestanas', role: 'tablist' }), cuerpo = h('div'), buscar = h('input', { class: 'inp', placeholder: 'Buscar…', style: 'max-width:280px', 'aria-label': 'Buscar en la tabla' });
    c.append(h('h1', {}, 'Datos'), h('p', { class: 'sub' }, 'Crea, edita, desactiva o elimina registros. Desactivar conserva el registro; eliminar solo se permite si nada depende de él.'), pest, h('div', { class: 'fila sp', style: 'margin-bottom:12px' }, buscar, h('button', { class: 'btn p s', id: 'nuevo' }, '+ Nuevo registro')), cuerpo);
    const pintaPest = () => pest.replaceChildren(...ents.map(([k, t]) => h('button', { class: k === actual ? 'on' : '', role: 'tab', onclick: () => { actual = k; guardado('pera_ent', k); pintaPest(); cargar(); } }, t)));
    let datos = null;
    const tabla = () => {
      const q = norm(buscar.value), filas = datos.filas.filter(f => !q || norm(Object.values(f).join(' ')).includes(q));
      if (!filas.length) return cuerpo.replaceChildren(h('div', { class: 'card', style: 'text-align:center;padding:40px' }, h('b', { style: 'font-size:17px' }, q ? 'Sin resultados' : 'Aún no hay registros'), h('p', { class: 'sub', style: 'margin:6px 0 0' }, q ? 'Prueba con otra búsqueda.' : 'Pulsa «Nuevo registro» para crear el primero.')));
      cuerpo.replaceChildren(h('table', { class: 'tabla' }, h('thead', {}, h('tr', {}, datos.campos.map(x => h('th', {}, x.etq)), h('th', {}, 'Estado'), h('th', {}, h('span', { class: 'vh' }, 'Acciones')))),
        h('tbody', {}, filas.map((f, i) => h('tr', { style: `animation-delay:${Math.min(i, 14) * 25}ms` }, datos.campos.map(x => h('td', { class: typeof f[x.k] === 'number' ? 'num' : '' }, String(f[x.k] ?? ''))),
          h('td', {}, h('span', { class: 'chip ' + (f.activo ? 've' : 'gr') }, f.activo ? 'activo' : 'inactivo')),
          h('td', { style: 'white-space:nowrap;text-align:right' }, h('button', { class: 'btn s', onclick: () => form(f) }, 'Editar'), ' ', h('button', { class: 'btn s', onclick: () => accion('estado', f) }, f.activo ? 'Desactivar' : 'Reactivar'), ' ', h('button', { class: 'btn s bad', onclick: () => accion('eliminar', f) }, 'Eliminar')))))));
    };
    const accion = async (a, f) => {
      if (a === 'eliminar' && !(await confirmar('¿Eliminar este registro?', 'Se borra para siempre. Si solo quieres sacarlo de uso, desactívalo.', 'Eliminar'))) return;
      const r = await api('entidad_' + a, { nombre: actual, clave: datos.clave.map(k => f[k]), activo: !f.activo });
      if (r.error) return toast(r.error, 'ro'); toast(a === 'eliminar' ? 'Registro eliminado' : f.activo ? 'Registro desactivado' : 'Registro reactivado'); await cambio(); cargar();
    };
    const form = f => {
      const nuevo = !f, v = {}, av = h('div'), campos = datos.campos.map(x => {
        const val = f ? f[x.k] : (x.def ?? ''), ro = f && datos.clave.includes(x.k);
        const inp = x.opciones ? h('select', { class: 'sel', disabled: ro }, ...(x.vacio ? [h('option', { value: '' }, '—')] : []), ...x.opciones.map(op => h('option', { value: op[0], selected: String(op[0]) === String(val) }, op[1]))) : h('input', { class: 'inp', value: val, disabled: ro, type: 'text', inputmode: x.tipo === 'num' ? 'decimal' : 'text' });
        v[x.k] = inp; return h('div', {}, h('label', { class: 'cmp' }, x.etq), inp);
      });
      const cerrar = () => ov.remove();
      const ov = h('div', { class: 'vel centro', onmousedown: e => { if (e.target === ov) cerrar(); } }, h('div', { class: 'modal', role: 'dialog', 'aria-modal': 'true' }, h('h1', { style: 'font-size:24px' }, nuevo ? 'Nuevo registro' : 'Editar registro'), h('div', { class: 'grid2' }, campos), av,
        h('div', { class: 'fila', style: 'margin-top:18px' }, h('button', { class: 'btn', onclick: cerrar }, 'Cancelar'), h('button', { class: 'btn p', onclick: async () => {
          const valores = {}; for (const k in v) valores[k] = v[k].value;
          const r = await api('entidad_guardar', { nombre: actual, valores, nuevo }); if (r.error) return aviso(av, r.error);
          cerrar(); toast(nuevo ? 'Registro creado' : 'Cambios guardados'); await cambio(); cargar(); } }, nuevo ? 'Crear' : 'Guardar cambios'))));
      document.body.append(ov); const p = ov.querySelector('input,select:not([disabled])'); if (p) p.focus();
    };
    const cargar = async () => { cuerpo.replaceChildren(h('div', { class: 'sk', style: 'height:280px;border-radius:16px' })); datos = await api('entidad_listar', { nombre: actual }); tabla(); };
    $('#nuevo').onclick = () => form(null); buscar.oninput = () => datos && tabla(); pintaPest(); cargar();
  },
};

/* Estadísticas */
PAGINAS.estadisticas = {
  mapa: false, async montar(c) {
    c.append(h('h1', {}, 'Estadísticas'), h('p', { class: 'sub' }, 'Registros activos · desviación estándar muestral (n − 1) · cuartiles por interpolación lineal.'), h('div', { class: 'sk', style: 'height:340px;border-radius:16px' }));
    const e = await api('estadisticas'); c.lastChild.remove();
    const f = (x, dec = 1) => x == null ? '—' : Number(x).toLocaleString('es-CO', { maximumFractionDigits: dec, minimumFractionDigits: 0 });
    const cols = ['Variable', 'n', 'Mín', 'Q1', 'Mediana', 'Media', 'Q3', 'Máx', 'Desv.', 'CV %', 'Moda'];
    c.append(h('table', { class: 'tabla' }, h('thead', {}, h('tr', {}, cols.map(x => h('th', {}, x)))), h('tbody', {}, e.tabla.map((r, i) => h('tr', { style: `animation-delay:${i * 30}ms` }, cols.map((k, j) => h('td', { class: j ? 'num' : '', style: j ? 'text-align:right' : 'font-weight:600' }, j ? f(r[k], 2) : r[k])))))));
    const hist = h('div', { class: 'card' }), barr = h('div', { class: 'card' }); let nint = 5, hv = Math.max(0, e.variables.findIndex(v => v.valores.length)), bv = Object.keys(e.categorias)[0];
    const dib = () => {
      const v = e.variables[hv], vals = v.valores; let html = '<p class="sub">Sin datos para esta variable.</p>';
      if (vals.length) {
        const mn = Math.min(...vals), mx = Math.max(...vals), w = (mx - mn) / nint || 1, bins = Array(nint).fill(0); vals.forEach(x => bins[Math.min(nint - 1, Math.floor((x - mn) / w))]++);
        const M = Math.max(...bins), W = 520, H = 220; html = `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Histograma de ${v.nombre}">${bins.map((n, i) => { const bw = (W - 60) / nint, x = 40 + i * bw, hh = (H - 50) * n / M, y = H - 30 - hh; return `<rect x="${x + 4}" y="${y}" width="${bw - 8}" height="${hh}" rx="8" fill="var(--acc)" opacity=".9"><animate attributeName="height" from="0" to="${hh}" dur=".6s" fill="freeze"/><animate attributeName="y" from="${H - 30}" to="${y}" dur=".6s" fill="freeze"/></rect><text x="${x + bw / 2}" y="${y - 6}" text-anchor="middle" font-size="12" font-weight="700" fill="var(--txt)">${n}</text><text x="${x + bw / 2}" y="${H - 10}" text-anchor="middle" font-size="10.5" fill="var(--sub)">${f(mn + i * w, 0)}–${f(mn + (i + 1) * w, 0)}</text>`; }).join('')}</svg>`; }
      const sel = h('select', { class: 'sel', 'aria-label': 'Variable', onchange: ev => { hv = +ev.target.value; dib(); } }, ...e.variables.map((x, i) => h('option', { value: i, selected: i === hv }, x.nombre)));
      hist.replaceChildren(h('div', { class: 'fila sp' }, h('b', { style: 'font-size:16px' }, 'Histograma'), h('div', { class: 'fila' }, sel, h('input', { class: 'inp', type: 'number', min: 3, max: 10, value: nint, style: 'width:70px', 'aria-label': 'Intervalos', onchange: ev => { nint = Math.max(3, Math.min(10, +ev.target.value || 5)); dib(); } }))), h('div', { html }));
      const cats = e.categorias[bv], cnt = {}; cats.forEach(x => cnt[x] = (cnt[x] || 0) + 1); const ks = Object.keys(cnt), M2 = Math.max(1, ...Object.values(cnt)), W = 520, H = 220;
      const sel2 = h('select', { class: 'sel', 'aria-label': 'Variable categórica', onchange: ev => { bv = ev.target.value; dib(); } }, ...Object.keys(e.categorias).map(k => h('option', { value: k, selected: k === bv }, k)));
      barr.replaceChildren(h('div', { class: 'fila sp' }, h('b', { style: 'font-size:16px' }, 'Diagrama de barras'), sel2), h('div', { html: `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Diagrama de barras">${ks.map((k, i) => { const bw = (W - 60) / ks.length, x = 40 + i * bw, hh = (H - 60) * cnt[k] / M2, y = H - 30 - hh; return `<rect x="${x + 6}" y="${y}" width="${bw - 12}" height="${hh}" rx="8" fill="#E8890C"><animate attributeName="height" from="0" to="${hh}" dur=".6s" fill="freeze"/><animate attributeName="y" from="${H - 30}" to="${y}" dur=".6s" fill="freeze"/></rect><text x="${x + bw / 2}" y="${y - 6}" text-anchor="middle" font-size="12" font-weight="700" fill="var(--txt)">${cnt[k]} (${Math.round(100 * cnt[k] / cats.length)}%)</text><text x="${x + bw / 2}" y="${H - 10}" text-anchor="middle" font-size="10.5" fill="var(--sub)">${k}</text>`; }).join('')}</svg>` }));
    };
    c.append(h('div', { class: 'grid2', style: 'margin-top:18px;gap:16px' }, hist, barr)); dib();
  },
};

/* Archivo */
PAGINAS.archivo = {
  mapa: false, montar(c) {
    const acc = [['Guardar los datos', 'Escribe los ocho archivos CSV en la carpeta de datos.', async () => { await guardar(); }, true], ['Volver a cargar', 'Lee otra vez los CSV de la carpeta y reemplaza lo que ves.', async () => { const r = await api('cargar'); if (r.error) return toast(r.error, 'ro'); await cambio(true); toast('Datos cargados'); }, false],
      ['Iniciar el sistema vacío', 'Descarta lo que hay en pantalla (los archivos no se borran).', async () => { if (!(await confirmar('¿Empezar con el sistema vacío?', 'Los datos en pantalla se descartan. Los archivos no se borran.', 'Vaciar'))) return; await api('vaciar'); await cambio(true); toast('Sistema vacío'); }, false],
      ['Exportar identificación', 'Crea el archivo de texto con los datos de los investigadores.', async () => { const r = await api('exportar'); toast(r.error || 'Guardado: ' + r.ruta, r.error ? 'ro' : ''); }, false]];
    c.append(h('h1', {}, 'Archivo'), h('p', { class: 'sub' }, 'Carpeta de datos: ' + S.est.carpeta), h('div', { class: 'grid2', style: 'max-width:820px;gap:14px' }, acc.map(([t, s, f, p], i) => h('div', { class: 'card', style: `animation:aparece .5s var(--spring) ${i * 80}ms both` }, h('b', { style: 'font-size:16px' }, t), h('p', { class: 'sub', style: 'margin:4px 0 14px' }, s), h('button', { class: 'btn s' + (p ? ' p' : ''), onclick: f }, t.split(' ')[0])))),
      h('p', { class: 'sub', style: 'margin-top:26px' }, 'PERA · Programa Estadístico de Rutas de Automóviles · Universidad Popular del Cesar'));
  },
};

/* ---------- navegación y marco ---------- */
function ir(clave, par) {
  if (PAG && PAG.salir) PAG.salir();
  PAG = {}; S.pagina = clave; S.cmds = {};
  mapaEnviar('limpiar'); $('#hudArriba').classList.add('fuera'); $('#hudAbajo').classList.add('fuera');
  document.querySelectorAll('.nav').forEach(n => n.classList.toggle('act', n.dataset.k === clave));
  const def = PAGINAS[clave], hoja = $('#hoja'), vista = $('#vista'), cont = def.mapa ? $('.scroll', hoja) : vista;
  hoja.classList.toggle('oculto', !def.mapa); vista.classList.toggle('oculto', def.mapa); MAPA.classList.toggle('oculto', !def.mapa);
  cont.replaceChildren(); cont.scrollTop = 0; const pag = h('div', { class: 'pagina' }); cont.append(pag);
  PAG = Object.assign({}, def); def.montar.call(PAG, pag, par || {});
  history.replaceState(null, '', '#' + clave);
}
function barra() {
  const g = $('#guardar'); g.classList.toggle('mod', !!S.est.modificado); g.lastChild.textContent = S.est.modificado ? 'Guardar cambios' : 'Guardado';
  const sel = $('#fav'), falta = !S.est.favorita; $('#pill').classList.toggle('falta', falta); $('#favEtq').textContent = falta ? 'Elige gasolinera favorita' : 'Gasolinera favorita';
  if (!sel.options.length || sel.dataset.n !== String(S.est.gasolineras.length)) { sel.replaceChildren(h('option', { value: '' }, 'Elegir…'), ...S.est.gasolineras.map(m => h('option', { value: m }, m))); sel.dataset.n = S.est.gasolineras.length; }
  sel.value = S.est.favorita || '';
}
function pedirFavorita() { toast('Elige tu gasolinera favorita para calcular el combustible', 'am'); const s = $('#fav'); s.focus(); try { s.showPicker && s.showPicker(); } catch (e) { /* no disponible */ } }
async function refrescarEstado() { S.est = await api('estado'); S.cat = await api('catalogo'); barra(); }
async function cambio(recargarMapa = true) { await refrescarEstado(); if (recargarMapa) { S.version++; mapaCargar(); } }
async function guardar() { const r = await api('guardar'); if (r.error) return toast(r.error, 'ro'); S.est.modificado = false; barra(); toast('Datos guardados'); }
function tema(osc) { S.osc = osc; document.body.classList.toggle('osc', osc); guardado('pera_osc', osc ? '1' : '0'); mapa('tema', { osc }); }

/* paleta de comandos (Ctrl/⌘ + K) */
function paleta() {
  if ($('.pal')) return;
  const acciones = ORDEN.filter(Boolean).map(([k, t]) => ({ t: 'Ir a ' + t, s: 'Sección', f: () => ir(k), i: svg(k, 18) })).concat([{ t: 'Guardar los datos', s: 'Acción', f: guardar, i: svg('archivo', 18) }, { t: 'Cambiar entre modo claro y oscuro', s: 'Acción', f: () => tema(!S.osc), i: svg('luna', 18) }]);
  S.cat.ciudades.forEach(c => acciones.push({ t: 'Ver ' + c.nombre + ' en el mapa', s: c.depto, f: () => { ir('mapa'); setTimeout(() => mapa('ver', { pts: [[c.lat, c.lon]], zoom: 9 }, false), 300); }, i: svg('mapa', 18) }));
  const inp = h('input', { placeholder: 'Escribe un comando o «Bogotá a Cali»…', 'aria-label': 'Buscar comando', autocomplete: 'off' }), res = h('div', { class: 'res', role: 'listbox' });
  let items = [], on = 0;
  const cerrar = () => ov.remove();
  const resolver = nm => { const q = norm(nm).trim(); return S.cat.ciudades.find(c => norm(c.nombre) === q) || S.cat.ciudades.find(c => norm(c.nombre).startsWith(q) && q.length > 2) || S.cat.ciudades.find(c => norm(c.nombre).includes(q) && q.length > 2); };
  const pinta = () => {
    const q = norm(inp.value).trim(); items = [];
    const m = inp.value.split(/\s+(?:a|hasta|->|→|-)\s+/i);
    if (m.length === 2) { const a = resolver(m[0]), b = resolver(m[1]); if (a && b) items.push({ t: `Ruta de ${a.nombre} a ${b.nombre}`, s: 'Calcular viaje', f: () => ir('viajar', { origen: a.id, destino: b.id, buscar: true }), i: svg('viajar', 18) }); }
    items = items.concat(acciones.filter(a => !q || norm(a.t).includes(q)).slice(0, 9)); on = 0;
    res.replaceChildren(...items.map((x, i) => h('div', { class: 'it' + (i === on ? ' on' : ''), role: 'option', onmousemove: () => { on = i; marca(); }, onclick: () => { cerrar(); x.f(); } }, h('span', { html: x.i }), x.t, h('small', {}, x.s))));
  };
  const marca = () => [...res.children].forEach((e, i) => e.classList.toggle('on', i === on));
  inp.addEventListener('input', pinta);
  inp.addEventListener('keydown', e => { if (e.key === 'Escape') cerrar(); else if (e.key === 'ArrowDown') { on = Math.min(items.length - 1, on + 1); marca(); e.preventDefault(); } else if (e.key === 'ArrowUp') { on = Math.max(0, on - 1); marca(); e.preventDefault(); } else if (e.key === 'Enter' && items[on]) { cerrar(); items[on].f(); } });
  const ov = h('div', { class: 'vel', onmousedown: e => { if (e.target === ov) cerrar(); } }, h('div', { class: 'pal', role: 'dialog', 'aria-modal': 'true' }, inp, res));
  document.body.append(ov); inp.focus(); pinta();
}

function paginaInicial() { const k = (location.hash || '#inicio').slice(1); return k in PAGINAS ? k : 'inicio'; }
async function arrancar(modo) {
  const r = await api('iniciar', { modo }); if (r.error) return toast(r.error, 'ro');
  await refrescarEstado(); $('#bienvenida').classList.add('fuera'); setTimeout(() => $('#bienvenida').remove(), 800); mapaCargar();
  ir(paginaInicial()); toast(modo === 'A' ? 'Datos reales cargados' : 'Sistema vacío: agrega datos en la sección Datos');
}
(async function () {
  S.osc = guardado('pera_osc') === '1' || (guardado('pera_osc') == null && matchMedia('(prefers-color-scheme: dark)').matches); document.body.classList.toggle('osc', S.osc);
  const nav = $('#nav'); let n = 0;
  ORDEN.forEach(x => { if (!x) return nav.append(h('div', { class: 'grupo' }, 'Gestión')); n++; nav.append(h('button', { class: 'nav', 'data-k': x[0], onclick: () => ir(x[0]) }, h('span', { html: svg(x[0], 19) }), x[1], h('kbd', {}, (navigator.platform.includes('Mac') ? '⌘' : 'Ctrl+') + (n % 10)))); });
  nav.insertBefore(h('div', { class: 'grupo' }, 'Explorar'), nav.firstChild);
  $('#fav').addEventListener('change', async e => { const r = await api('favorita', { marca: e.target.value }); if (r.error) return toast(r.error, 'ro'); await refrescarEstado(); toast('Gasolinera favorita: ' + e.target.value); if (PAG && PAG.refrescar) PAG.refrescar(); });
  $('#guardar').onclick = guardar; $('#tema').onclick = () => tema(!S.osc); $('#paleta').onclick = paleta;
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') { const v = [...document.querySelectorAll('.vel')].pop(); if (v) { v.remove(); return; } }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); paleta(); }
    else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); guardar(); }
    else if ((e.ctrlKey || e.metaKey) && /^[0-9]$/.test(e.key) && S.est) { const k = ORDEN.filter(Boolean)[(+e.key + 9) % 10]; if (k) { e.preventDefault(); ir(k[0]); } }
  });
  setInterval(() => fetch('/api/ping', { method: 'POST', body: '{}' }).catch(() => { }), 2500);
  S.est = await api('estado');
  $('#bAuto').onclick = () => arrancar('A'); $('#bVacio').onclick = () => arrancar('B');
  if (S.est.iniciado) { await refrescarEstado(); $('#bienvenida').remove(); mapaCargar(); ir(paginaInicial()); }
  window.addEventListener('beforeunload', () => { if (S.est && S.est.modificado) return 'Hay cambios sin guardar'; });
})();
</script></body></html>
'''

PUENTE_MAPA = r'''(function(){
var M=%MAPA%,CL=%CLARO%,OS=%OSCURO%;
var P=window.PERA={m:M,ciu:%CIUDADES%,tra:%TRAMOS%,rut:L.layerGroup().addTo(M),con:L.layerGroup().addTo(M),pin:L.layerGroup().addTo(M),not:L.layerGroup().addTo(M),veh:null,pul:null,sigue:true,osc:%OSC%,cond:[]};
function esc(s){return String(s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
function post(o){o.pera=1;parent.postMessage(o,'*');}
function icono(html,w,h,ax,ay){return L.divIcon({className:'',html:html,iconSize:[w,h],iconAnchor:[ax==null?w/2:ax,ay==null?h/2:ay]});}
Object.keys(P.ciu).forEach(function(id){var mk=P.ciu[id];var o=mk.options;mk._d={radius:o.radius,color:o.color,fillColor:o.fillColor,weight:o.weight,opacity:1,fillOpacity:1};mk.on('click',function(e){L.DomEvent.stopPropagation(e);post({evt:'ciudad',id:id});});});
Object.keys(P.tra).forEach(function(k){var pl=P.tra[k];pl._d={color:pl.options.color,weight:pl.options.weight,opacity:pl.options.opacity,dashArray:null};pl.on('click',function(){var s=k.split('|');post({evt:'tramo',a:s[0],b:s[1]});});});
M.on('dragstart',function(){post({evt:'mover'});});
function etiquetas(){var z=M.getZoom();M.getContainer().classList.toggle('z-bajo',z<6);}
M.on('zoomend',etiquetas);etiquetas();
var C={};
C.tema=function(m){P.osc=!!m.osc;document.body.classList.toggle('osc',P.osc);if(P.osc){M.removeLayer(CL);M.addLayer(OS);}else{M.removeLayer(OS);M.addLayer(CL);}};
C.limpiar=function(){P.rut.clearLayers();P.con.clearLayers();P.pin.clearLayers();P.not.clearLayers();if(P.veh){M.removeLayer(P.veh);P.veh=null;}if(P.pul){M.removeLayer(P.pul);P.pul=null;}P.sigue=true;
 Object.keys(P.ciu).forEach(function(id){P.ciu[id].setStyle(P.ciu[id]._d).setRadius(P.ciu[id]._d.radius);});
 Object.keys(P.tra).forEach(function(k){P.tra[k].setStyle(P.tra[k]._d);});C.capas({red:true,ciudades:true,conductores:true});};
C.rutas=function(m){P.rut.clearLayers();(m.rutas||[]).forEach(function(r){if(!r.pts||r.pts.length<2)return;var w=r.ancho||6;
 L.polyline(r.pts,{color:P.osc?'#0A0D13':'#FFFFFF',weight:w+(r.sel?6:4),opacity:.95,lineCap:'round',lineJoin:'round'}).addTo(P.rut);
 L.polyline(r.pts,{color:r.color,weight:r.sel?w:Math.max(3,w-3),opacity:r.sel?1:.55,lineCap:'round',lineJoin:'round'}).addTo(P.rut);
 if(r.sel&&r.ant!==false&&L.polyline.antPath){L.polyline.antPath(r.pts,{color:'rgba(255,255,255,0)',pulseColor:'#FFFFFF',weight:Math.max(2,w-4),delay:1100,dashArray:[2,22],opacity:.85,paused:false}).addTo(P.rut);}});};
C.pines=function(m){P.pin.clearLayers();[['origen','A','#17A34A'],['destino','B','#D93025']].forEach(function(x){var c=P.ciu[m[x[0]]];if(!m[x[0]]||!c)return;
 L.marker(c.getLatLng(),{icon:icono('<div class="pin" style="--c:'+x[2]+'"><b>'+x[1]+'</b></div>',34,44,17,42),interactive:false,zIndexOffset:900}).addTo(P.pin);});};
C.numeros=function(m){P.not.eachLayer(function(l){if(l._num)P.not.removeLayer(l);});(m.ids||[]).forEach(function(x){var c=P.ciu[x[0]];if(!c)return;
 var mk=L.marker(c.getLatLng(),{icon:icono('<div class="nu">'+x[1]+'</div>',28,28),interactive:false,zIndexOffset:800});mk._num=1;mk.addTo(P.not);});};
C.ciudades=function(m){P.not.eachLayer(function(l){if(!l._num)P.not.removeLayer(l);});var est=m.estilos||{};
 Object.keys(P.ciu).forEach(function(id){var mk=P.ciu[id],e=est[id];if(!e){mk.setStyle(mk._d);mk.setRadius(mk._d.radius);return;}
  mk.setStyle({fillColor:e.color,color:e.tenue?'#9AA3B2':'#fff',weight:e.tenue?1.5:3,fillOpacity:e.tenue?.55:1,opacity:e.tenue?.6:1});mk.setRadius(e.r||6);
  if(e.nota)L.marker(mk.getLatLng(),{icon:icono('<div class="no">'+e.nota+'</div>',0,0,-12,-6),interactive:false}).addTo(P.not);});};
C.cerrados=function(m){var ce={},cr={};(m.cerrados||[]).forEach(function(p){ce[p.slice().sort().join('|')]=1;});(m.criticos||[]).forEach(function(p){cr[p.slice().sort().join('|')]=1;});
 P.not.eachLayer(function(l){if(l._x)P.not.removeLayer(l);});
 Object.keys(P.tra).forEach(function(k){var pl=P.tra[k];if(ce[k]){pl.setStyle({color:'#D93025',weight:5,opacity:1,dashArray:'2 9',lineCap:'round'});var s=k.split('|'),a=P.ciu[s[0]].getLatLng(),b=P.ciu[s[1]].getLatLng();
  var x=L.marker([(a.lat+b.lat)/2,(a.lng+b.lng)/2],{icon:icono('<div class="xx">✕</div>',26,26),interactive:false});x._x=1;x.addTo(P.not);}
  else if(cr[k])pl.setStyle({color:'#F08C0A',weight:5,opacity:.95,dashArray:null});else pl.setStyle(pl._d);});};
C.cond=function(m){P.con.clearLayers();P.cond=m.lista||[];P.cond.forEach(function(x){var sel=x.id===m.sel;
 var mk=L.marker([x.lat,x.lon],{icon:icono('<div class="cd '+x.estado+(sel?' sel':'')+'"><i></i><span>'+(x.estado==='en_ruta'?'➤':x.estado==='descanso'?'❚❚':'✓')+'</span></div>',34,34),zIndexOffset:sel?700:600});
 mk.bindTooltip('<b>'+esc(x.nombre)+'</b><br>'+esc(x.texto),{direction:'top',offset:[0,-14]});mk.on('click',function(){post({evt:'conductor',id:x.id});});mk.addTo(P.con);});};
C.veh=function(m){if(m.lat==null){if(P.veh){M.removeLayer(P.veh);P.veh=null;}P.sigue=true;return;}
 if(!P.veh){P.veh=L.marker([m.lat,m.lon],{icon:icono('<div class="veh"><div class="ha"></div><svg viewBox="0 0 24 24" width="30" height="30"><path d="M12 2l7 19-7-4-7 4z" fill="#0A6CE8" stroke="#fff" stroke-width="2.2" stroke-linejoin="round"/></svg></div>',44,44),interactive:false,zIndexOffset:1000}).addTo(M);}
 P.veh.setLatLng([m.lat,m.lon]);var el=P.veh._icon&&P.veh._icon.querySelector('svg');if(el)el.style.transform='rotate('+m.rumbo+'deg)';
 if(m.seguir&&P.sigue){M.setView([m.lat,m.lon],Math.max(M.getZoom(),8),{animate:false});}};
C.seguir=function(m){P.sigue=m.v!==false;};
C.pulso=function(m){if(P.pul){M.removeLayer(P.pul);P.pul=null;}if(m.lat==null)return;P.pul=L.marker([m.lat,m.lon],{icon:icono('<div class="pulso"><i></i><i></i><i></i></div>',120,120),interactive:false,zIndexOffset:500}).addTo(M);};
C.ver=function(m){P.sigue=false;var pts=m.pts||[];if(!pts.length)return;if(pts.length===1||m.zoom){M.flyTo(pts[0],m.zoom||9,{duration:.9});return;}
 var pad=m.pad||60;M.flyToBounds(L.latLngBounds(pts),{paddingTopLeft:[480+pad,pad],paddingBottomRight:[pad,pad],duration:.9,maxZoom:10});};
C.todo=function(){P.sigue=false;M.flyToBounds([[-1.2,-78.6],[12.6,-67.2]],{paddingTopLeft:[470,20],paddingBottomRight:[20,20],duration:.9});};
C.zoom=function(m){M.setZoom(M.getZoom()+m.d);};
C.capas=function(m){Object.keys(P.ciu).forEach(function(id){var mk=P.ciu[id],on=m.ciudades!==false;mk.setStyle({opacity:on?mk._d.opacity:0,fillOpacity:on?mk._d.fillOpacity:0});});
 Object.keys(P.tra).forEach(function(k){var on=m.red!==false;P.tra[k].setStyle({opacity:on?P.tra[k]._d.opacity:0});});
 if(m.conductores===false)M.removeLayer(P.con);else M.addLayer(P.con);M.getContainer().classList.toggle('sin-nombres',m.ciudades===false);};
window.addEventListener('message',function(ev){var m=ev.data;if(m&&m.cmd&&C[m.cmd])C[m.cmd](m);});
if(P.osc)C.tema({osc:true});
setTimeout(function(){M.invalidateSize();post({evt:'listo'});},60);
})();
'''

ESTILO_MAPA = r'''<style>
html,body{margin:0;height:100%;background:#E8ECF1}body.osc{background:#0A0D13}
.leaflet-container{font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text","Segoe UI Variable","Segoe UI",Inter,system-ui,sans-serif;background:#E8ECF1}body.osc .leaflet-container{background:#0A0D13}
.cn{font:650 12px/1 -apple-system,"SF Pro Text","Segoe UI",Inter,sans-serif;color:#1B2433;white-space:nowrap;text-shadow:0 0 3px #fff,0 0 3px #fff,0 0 5px #fff,0 0 5px #fff;pointer-events:none}
body.osc .cn{color:#E6EBF3;text-shadow:0 0 3px #0A0D13,0 0 3px #0A0D13,0 0 5px #0A0D13}
.z-bajo .cn,.sin-nombres .cn{display:none}
.leaflet-tooltip{border:0;border-radius:12px;box-shadow:0 10px 30px rgba(0,0,0,.25);padding:8px 12px;font-size:13px;color:#0B1220}
body.osc .leaflet-tooltip{background:#1D212B;color:#F2F4F8}body.osc .leaflet-tooltip-top:before{border-top-color:#1D212B}
.leaflet-control-scale-line{background:rgba(255,255,255,.75);border:2px solid #475066;border-top:0;color:#1B2433;font-weight:650;border-radius:0 0 4px 4px}
body.osc .leaflet-control-scale-line{background:rgba(22,25,33,.7);color:#E6EBF3;border-color:#8E99AB}
.pin{position:relative;width:34px;height:34px;border-radius:50% 50% 50% 0;transform:rotate(-45deg) translate(2px,-2px);background:var(--c);border:3px solid #fff;box-shadow:0 6px 14px rgba(0,0,0,.35);animation:cae .6s cubic-bezier(.32,1.4,.4,1)}
.pin b{display:block;transform:rotate(45deg);color:#fff;font:800 14px/28px -apple-system,sans-serif;text-align:center}
@keyframes cae{from{transform:rotate(-45deg) translate(2px,-60px);opacity:0}}
.nu{width:28px;height:28px;border-radius:50%;background:#0B1220;color:#fff;border:3px solid #fff;font:800 13px/22px -apple-system,sans-serif;text-align:center;box-shadow:0 4px 12px rgba(0,0,0,.4);animation:cae2 .5s cubic-bezier(.32,1.4,.4,1)}
@keyframes cae2{from{transform:scale(0)}}
.no{font:750 12px/1 -apple-system,"Segoe UI",sans-serif;color:#0B1220;background:#fff;padding:3px 8px;border-radius:999px;box-shadow:0 3px 10px rgba(0,0,0,.25);white-space:nowrap}
.xx{width:26px;height:26px;border-radius:50%;background:#D93025;color:#fff;font:800 13px/26px sans-serif;text-align:center;border:3px solid #fff;box-shadow:0 3px 10px rgba(0,0,0,.35)}
.cd{position:relative;width:34px;height:34px;border-radius:50%;background:var(--k,#0A6CE8);border:3px solid #fff;box-shadow:0 5px 14px rgba(0,0,0,.35);display:grid;place-items:center;transition:transform .25s}
.cd span{color:#fff;font:800 12px/1 sans-serif}.cd.en_ruta{--k:#0A6CE8}.cd.disponible{--k:#17A34A}.cd.descanso{--k:#8E8E93}.cd.sel{transform:scale(1.25)}
.cd.en_ruta i{position:absolute;inset:-9px;border-radius:50%;border:2px solid #0A6CE8;opacity:.0;animation:ond 2s infinite}
@keyframes ond{0%{transform:scale(.6);opacity:.7}100%{transform:scale(1.35);opacity:0}}
.veh{position:relative;width:44px;height:44px;display:grid;place-items:center}.veh svg{filter:drop-shadow(0 4px 6px rgba(0,0,0,.4));transition:transform .15s linear}
.veh .ha{position:absolute;inset:2px;border-radius:50%;background:rgba(10,108,232,.22);animation:ond 1.6s infinite}
.pulso{position:relative;width:120px;height:120px}.pulso i{position:absolute;inset:0;border-radius:50%;border:3px solid #17A34A;animation:ond2 2.2s infinite}.pulso i:nth-child(2){animation-delay:.7s}.pulso i:nth-child(3){animation-delay:1.4s}
@keyframes ond2{0%{transform:scale(.1);opacity:.9}100%{transform:scale(1);opacity:0}}
.leaflet-bottom.leaflet-left{left:468px}
.leaflet-control-attribution{background:rgba(255,255,255,.7)!important;font-size:10px!important}body.osc .leaflet-control-attribution{background:rgba(10,13,19,.7)!important;color:#A7B1C2}body.osc .leaflet-control-attribution a{color:#7DB4FF}
</style>
'''

ESQUEMA = {
    "ciudades": dict(cls=Ciudad, lista="ciudades", clave=("id",), agregar=agregar_ciudad, editar=editar_ciudad, estado=estado_ciudad, eliminar=eliminar_ciudad,
                     campos=[("id", "Id", "texto"), ("nombre", "Nombre", "texto"), ("departamento", "Departamento", "texto"), ("lat", "Latitud", "num"), ("lon", "Longitud", "num")]),
    "rutas": dict(cls=Ruta, lista="rutas", clave=("origen", "destino"), agregar=agregar_ruta, editar=editar_ruta, estado=estado_ruta, eliminar=eliminar_ruta,
                  campos=[("origen", "Origen", "ciudad"), ("destino", "Destino", "ciudad"), ("km", "Km", "num"), ("minutos", "Minutos", "num"), ("peajes", "Peajes", "num"), ("costo_peajes", "Costo peajes (COP)", "num")]),
    "categorias": dict(cls=Categoria, lista="categorias", clave=("nombre",), agregar=agregar_categoria, editar=editar_categoria, estado=estado_categoria, eliminar=eliminar_categoria,
                       campos=[("nombre", "Nombre", "texto"), ("descripcion", "Descripción", "texto"), ("categoria_peaje", "Categoría de peaje", "peaje"), ("factor_peaje", "Factor de peaje", "num")]),
    "vehiculos": dict(cls=Vehiculo, lista="vehiculos", clave=("placa",), agregar=agregar_vehiculo, editar=editar_vehiculo, estado=estado_vehiculo, eliminar=eliminar_vehiculo,
                      campos=[("placa", "Placa", "texto"), ("marca", "Marca", "texto"), ("modelo", "Modelo", "texto"), ("anio", "Año", "num"), ("categoria", "Categoría", "categoria"), ("km_por_galon", "Km por galón", "num"), ("combustible", "Combustible", "combustible")]),
    "conductores": dict(cls=Conductor, lista="conductores", clave=("id",), agregar=agregar_conductor, editar=editar_conductor, estado=estado_conductor, eliminar=eliminar_conductor,
                        campos=[("id", "Id", "texto"), ("nombre", "Nombre", "texto"), ("documento", "Documento", "texto"), ("telefono", "Teléfono", "texto"), ("placa", "Placa", "placa"), ("ciudad_actual", "Ciudad actual", "ciudad?"),
                                ("tramo_origen", "Tramo: origen", "ciudad?"), ("tramo_destino", "Tramo: destino", "ciudad?"), ("avance_pct", "Avance (%)", "num"), ("estado", "Estado", "estado")]),
    "grupos": dict(cls=Grupo, lista="grupos", clave=("id",), agregar=agregar_grupo, editar=editar_grupo, estado=estado_grupo, eliminar=eliminar_grupo,
                   campos=[("id", "Id", "texto"), ("nombre", "Nombre", "texto"), ("curso", "Curso", "texto")]),
    "investigadores": dict(cls=Investigador, lista="investigadores", clave=("id",), agregar=agregar_investigador, editar=editar_investigador, estado=estado_investigador, eliminar=eliminar_investigador,
                           campos=[("id", "Id", "texto"), ("nombre", "Nombre", "texto"), ("iniciales", "Iniciales", "texto"), ("grupo", "Grupo", "grupo")]),
}
_MAYUSCULAS = {"id", "placa"}


def _op_json(d: Datos, op: Opcion, v: Vehiculo) -> dict:
    tramos = []
    for a, b in zip(op.camino.nodos, op.camino.nodos[1:]):
        r = buscar_ruta(d, a, b)
        tramos.append({"a": a, "b": b, "de": _nombre_ciudad(d, a), "hacia": _nombre_ciudad(d, b), "km": r.km if r else 0, "min": r.minutos if r else 0, "peajes": r.peajes if r else 0})
    r = op.resumen
    return {"nodos": op.camino.nodos, "nombres": [_nombre_ciudad(d, n) for n in op.camino.nodos], "tramos": tramos, "km": r.km, "minutos": r.minutos, "peajes": r.peajes,
            "costo_peajes": r.costo_peajes, "costo_combustible": r.costo_combustible, "galones": r.galones, "total": r.total, "co2": co2_kg(r, v)}


class Sesion:
    """Estado de la aplicación (datos, favorita, hora simulada) y la interfaz de programación que usa la página."""

    def __init__(self, carpeta: Path) -> None:
        self.carpeta = Path(carpeta)
        self.d: Datos | None = None
        self.fav = GasolineraFavorita()
        self.ahora = datetime.now().replace(second=0, microsecond=0)
        self.modificado = False
        self.version = 0
        self.ping = 0.0
        self.hubo_ping = False
        self.cache_criticos: tuple[int, list] | None = None
        self.cierre = threading.Event()

    # ---- ciclo de vida
    def llamar(self, nombre: str, p: dict) -> dict:
        f = getattr(self, "api_" + nombre, None)
        if f is None:
            return {"error": f"Función desconocida: {nombre}"}
        try:
            return f(p)
        except ValueError as e:
            return {"error": str(e)}
        except Exception as e:  # una falla interna nunca debe cerrar el programa (RNF-05)
            import traceback
            traceback.print_exc()
            return {"error": f"Algo salió mal por dentro ({type(e).__name__}: {e}). Tus datos no cambiaron."}

    def _requiere(self) -> Datos:
        if self.d is None:
            raise ValueError("Primero elige cómo empezar.")
        return self.d

    def api_ping(self, p) -> dict:
        self.ping, self.hubo_ping = time.time(), True
        return {"ok": True}

    def api_iniciar(self, p) -> dict:
        avisos: list[str] = []
        if p.get("modo") == "A":
            try:
                self.d = cargar_datos(self.carpeta, avisos)
            except FileNotFoundError as e:
                return {"error": f"{e}. Ejecuta el programa desde la carpeta que contiene data/."}
        else:
            self.d = datos_vacios()
        self.fav = GasolineraFavorita()
        cargar_favorita(self.d, self.fav, self.carpeta)
        self.modificado = False
        self.version += 1
        return {"ok": True, "avisos": avisos[:10]}

    def api_estado(self, p) -> dict:
        d = self.d
        return {"iniciado": d is not None, "carpeta": str(self.carpeta), "modificado": self.modificado, "favorita": self.fav.marca if (d and self.fav.hay()) else None,
                "gasolineras": [g.marca for g in d.gasolineras if g.activo] if d else []}

    def api_catalogo(self, p) -> dict:
        d = self._requiere()
        return {"ciudades": [{"id": c.id, "nombre": c.nombre, "depto": c.departamento, "lat": c.lat, "lon": c.lon} for c in d.ciudades if c.activo],
                "vehiculos": [{"placa": v.placa, "marca": v.marca, "modelo": v.modelo} for v in d.vehiculos if v.activo]}

    def api_resumen(self, p) -> dict:
        d = self._requiere()
        rutas = [r for r in d.rutas if r.activo]
        return {"ciudades": sum(1 for c in d.ciudades if c.activo), "tramos": len(rutas), "km": round(sum(r.km for r in rutas)),
                "en_ruta": sum(1 for c in d.conductores if c.activo and c.estado == "en_ruta")}

    def api_favorita(self, p) -> dict:
        d = self._requiere()
        marca = p.get("marca", "")
        if not marca:
            self.fav = GasolineraFavorita()
            return {"ok": True}
        if not self.fav.elegir(d, marca):
            return {"error": "Esa gasolinera no existe o está desactivada."}
        try:
            guardar_favorita(self.fav, self.carpeta)
        except OSError as e:
            return {"error": f"No se pudo recordar la favorita: {e}"}
        return {"ok": True}

    # ---- viajes
    def _vehiculo(self, placa: str) -> Vehiculo:
        v = buscar_vehiculo(self._requiere(), placa)
        if v is None:
            raise ValueError("Falta el vehículo. Elige uno activo de la lista o agrégalo en Datos.")
        return v

    def api_calcular(self, p) -> dict:
        d = self._requiere()
        v = self._vehiculo(p.get("placa", ""))
        if not self.fav.hay():
            raise ValueError("Falta la gasolinera favorita. El combustible se calcula con su precio. Elígela arriba a la derecha.")
        a = analizar(d, p["origen"], p["destino"], v, self.fav)
        ops = {"rapida": a.rapida, "corta": a.corta, "economica": a.economica}
        js = {k: _op_json(d, o, v) for k, o in ops.items()}
        fr = [_op_json(d, o, v) for _, o in frontera_tiempo_costo(d, p["origen"], p["destino"], v, self.fav)]
        mejor = {"t": min(x["minutos"] for x in js.values()), "c": min(x["total"] for x in js.values()), "k": min(x["km"] for x in js.values()), "co2": min(x["co2"] for x in js.values())}
        sugerida = "economica" if (js["economica"]["nodos"] != js["rapida"]["nodos"] and js["economica"]["total"] < js["rapida"]["total"]) else "rapida"
        return {"ops": js, "alertas": a.alertas, "frontera": fr, "mejor": mejor, "sugerida": sugerida, "combustible": v.combustible}

    def api_medida(self, p) -> dict:
        d = self._requiere()
        v = self._vehiculo(p.get("placa", ""))
        op = ruta_a_tu_medida(d, p["origen"], p["destino"], v, self.fav, float(p.get("valor_hora", 0)))
        return {"op": _op_json(d, op, v)}

    def api_multiparada(self, p) -> dict:
        d = self._requiere()
        v = self._vehiculo(p.get("placa", ""))
        if not self.fav.hay():
            raise ValueError("Falta la gasolinera favorita. Elígela arriba a la derecha.")
        plan = planificar_paradas(d, p["origen"], list(p.get("paradas", [])), v, self.fav, bool(p.get("volver", True)))
        r = plan.resumen
        caminos = []
        for c in plan.caminos:
            km = sum((buscar_ruta(d, a, b).km for a, b in zip(c.nodos, c.nodos[1:])), 0.0)
            mn = sum((buscar_ruta(d, a, b).minutos for a, b in zip(c.nodos, c.nodos[1:])), 0)
            caminos.append({"nodos": c.nodos, "km": km, "min": mn})
        return {"orden": plan.orden, "caminos": caminos, "volver": bool(p.get("volver", True)), "minutos_sin": plan.minutos_sin_optimizar, "co2": co2_kg(r, v),
                "resumen": {"km": r.km, "minutos": r.minutos, "peajes": r.peajes, "costo_peajes": r.costo_peajes, "costo_combustible": r.costo_combustible, "total": r.total}}

    def api_alcance(self, p) -> dict:
        d = self._requiere()
        o, lim = p["origen"], float(p["limite"])
        if p.get("modo") == "dinero":
            v = self._vehiculo(p.get("placa", ""))
            if not self.fav.hay():
                raise ValueError("Falta la gasolinera favorita. Elígela arriba a la derecha.")
            dist = distancias_desde(grafo_economico(d, v, self.fav), o)
        else:
            dist = distancias_desde(grafo_tiempo(d), o)
        activos = [c.id for c in d.ciudades if c.activo and c.id != o]
        alc = [{"id": i, "valor": dist[i]} for i in activos if i in dist and dist[i] <= lim]
        ids = {x["id"] for x in alc}
        return {"alcanzables": alc, "fuera": [i for i in activos if i not in ids], "total": len(activos)}

    def _ruta_resumen(self, d: Datos, g: Grafo, o: str, t: str) -> dict | None:
        c = dijkstra(g, o, t)
        if not c.existe:
            return None
        rs = [buscar_ruta(d, a, b) for a, b in zip(c.nodos, c.nodos[1:])]
        return {"nodos": c.nodos, "nombres": [_nombre_ciudad(d, n) for n in c.nodos], "km": sum(r.km for r in rs), "minutos": sum(r.minutos for r in rs)}

    def api_escenario(self, p) -> dict:
        d = self._requiere()
        cerr = {frozenset(x) for x in p.get("cerrados", [])}
        base = self._ruta_resumen(d, grafo_tiempo(d), p["origen"], p["destino"])
        if base is None:
            raise ValueError("No hay ruta entre esas ciudades ni siquiera sin cierres.")
        d2 = sin_tramos(d, cerr)
        return {"base": base, "alterna": self._ruta_resumen(d2, grafo_tiempo(d2), p["origen"], p["destino"])}

    def api_criticos(self, p) -> list:
        d = self._requiere()
        if not self.cache_criticos or self.cache_criticos[0] != self.version:
            self.cache_criticos = (self.version, [{"tramo": list(c.tramo), "extra_min": c.extra_min, "aisladas": c.aisladas, "afectados": c.afectados} for c in tramos_criticos(d)])
        return self.cache_criticos[1]

    # ---- conductores
    def api_conductores(self, p) -> dict:
        d = self._requiere()
        dest = p.get("destino") or ""
        filas = []
        for c in d.conductores:
            if not c.activo:
                continue
            pos = seguimiento.posicion(d, c)
            e = seguimiento.calcular_eta(d, c, dest, self.ahora) if dest else None
            veh = buscar_vehiculo(d, c.placa)
            eta = None
            if e is not None:
                eta = {"ok": e.ok, "error": e.error, "min": e.minutos, "km": e.km, "ruta": e.ruta, "llegada": e.llegada.isoformat() if e.llegada else None}
            filas.append({"id": c.id, "nombre": c.nombre, "placa": c.placa, "vehiculo": f"{veh.marca} {veh.modelo}" if veh else "", "estado": c.estado, "texto": pos.texto if pos.ok else "Sin ubicación",
                          "lat": pos.lat, "lon": pos.lon, "eta": eta, "cercano": False})
        if dest:
            filas.sort(key=lambda f: (f["estado"] == "descanso", not (f["eta"] and f["eta"]["ok"]), f["eta"]["min"] if f["eta"] and f["eta"]["ok"] else 10 ** 9))
            for f in filas:
                if f["estado"] != "descanso" and f["eta"] and f["eta"]["ok"]:
                    f["cercano"] = True
                    break
        return {"ahora": self.ahora.isoformat(), "lista": filas}

    def api_simular(self, p) -> dict:
        d = self._requiere()
        minutos = int(p.get("minutos", 30))
        if not 1 <= minutos <= 1440:
            raise ValueError("Los minutos por paso deben estar entre 1 y 1440.")
        ev = seguimiento.avanzar(d, minutos)
        self.ahora += timedelta(minutes=minutos)
        self.modificado = True
        return {"eventos": ev}

    def api_ciudad(self, p) -> dict:
        d = self._requiere()
        c = next((x for x in d.ciudades if x.id == p["id"]), None)
        if c is None:
            raise ValueError("La ciudad no existe.")
        tramos = [{"otro": _nombre_ciudad(d, r.destino if r.origen == c.id else r.origen), "km": r.km, "min": r.minutos} for r in d.rutas if r.activo and c.id in (r.origen, r.destino)]
        return {"nombre": c.nombre, "depto": c.departamento, "lat": c.lat, "lon": c.lon, "tramos": tramos}

    # ---- estadísticas
    def api_estadisticas(self, p) -> dict:
        d = self._requiere()
        return {"tabla": tabla_descriptiva(d), "variables": [{"nombre": v.nombre, "valores": v.valores, "decimales": v.decimales} for v in variables(d)], "categorias": categorias(d)}

    # ---- gestión de datos (CRUD con las mismas validaciones del resto del proyecto)
    def _opciones(self, d: Datos, tipo: str):
        ciu = [(c.id, f"{c.nombre} ({c.id})") for c in d.ciudades if c.activo]
        return {"ciudad": ciu, "ciudad?": ciu, "peaje": [(x, x) for x in TIPOS_PEAJE], "categoria": [(c.nombre, c.nombre) for c in d.categorias if c.activo],
                "combustible": [(x, x) for x in COMBUSTIBLES], "placa": [(v.placa, f"{v.placa} · {v.marca} {v.modelo}") for v in d.vehiculos if v.activo],
                "estado": [(x, x) for x in ESTADOS_CONDUCTOR], "grupo": [(g.id, f"{g.nombre} ({g.id})") for g in d.grupos if g.activo]}.get(tipo)

    def api_entidad_listar(self, p) -> dict:
        d = self._requiere()
        e = ESQUEMA[p["nombre"]]
        campos = []
        for k, etq, tipo in e["campos"]:
            x = {"k": k, "etq": etq, "tipo": "num" if tipo == "num" else "texto"}
            op = self._opciones(d, tipo)
            if op is not None:
                x["opciones"], x["vacio"] = op, tipo.endswith("?")
            campos.append(x)
        nuevo_id = {"grupos": siguiente_id_grupo, "investigadores": siguiente_id_investigador, "conductores": siguiente_id_conductor}.get(p["nombre"])
        if nuevo_id:
            next(c for c in campos if c["k"] == "id")["def"] = nuevo_id(d)
        if p["nombre"] == "conductores":
            next(c for c in campos if c["k"] == "avance_pct")["def"] = "0"
            next(c for c in campos if c["k"] == "estado")["def"] = "disponible"
        filas = []
        for x in getattr(d, e["lista"]):
            f = {k: getattr(x, k) for k, _, _ in e["campos"]}
            f["activo"] = x.activo
            filas.append(f)
        return {"campos": campos, "filas": filas, "clave": list(e["clave"])}

    def _construir(self, d: Datos, e: dict, valores: dict, previo=None):
        kw = {}
        etq = {k: t for k, t, _ in e["campos"]}
        for f in dataclasses.fields(e["cls"]):
            if f.name == "activo":
                kw["activo"] = previo.activo if previo is not None else True
                continue
            raw = str(valores.get(f.name, "")).strip()
            try:
                if f.type == "float":
                    kw[f.name] = float(raw.replace(",", "."))
                elif f.type == "int":
                    kw[f.name] = int(float(raw.replace(",", ".")))
                else:
                    kw[f.name] = raw.upper() if (f.name in _MAYUSCULAS or (e["cls"] is Categoria and f.name == "nombre")) else raw
            except ValueError:
                raise ValueError(f"'{etq.get(f.name, f.name)}' debe ser un número") from None
        return e["cls"](**kw)

    def api_entidad_guardar(self, p) -> dict:
        d = self._requiere()
        e = ESQUEMA[p["nombre"]]
        obj = self._construir(d, e, p["valores"])
        err = e["agregar"](d, obj) if p.get("nuevo") else e["editar"](d, obj)
        if err:
            return {"error": err}
        self.modificado = True
        self.version += 1
        return {"ok": True}

    def api_entidad_estado(self, p) -> dict:
        d = self._requiere()
        e = ESQUEMA[p["nombre"]]
        err = e["estado"](d, *p["clave"], bool(p["activo"]))
        if err:
            return {"error": err}
        self.modificado = True
        self.version += 1
        return {"ok": True}

    def api_entidad_eliminar(self, p) -> dict:
        d = self._requiere()
        e = ESQUEMA[p["nombre"]]
        err = e["eliminar"](d, *p["clave"])
        if err:
            return {"error": err}
        self.modificado = True
        self.version += 1
        return {"ok": True}

    # ---- archivos
    def api_guardar(self, p) -> dict:
        d = self._requiere()
        try:
            guardar_datos(d, self.carpeta)
        except OSError as e:
            return {"error": f"No se pudo guardar: {e}"}
        self.modificado = False
        return {"ok": True}

    def api_cargar(self, p) -> dict:
        avisos: list[str] = []
        try:
            self.d = cargar_datos(self.carpeta, avisos)
        except FileNotFoundError as e:
            return {"error": str(e)}
        self.fav = GasolineraFavorita()
        cargar_favorita(self.d, self.fav, self.carpeta)
        self.modificado = False
        self.version += 1
        return {"ok": True}

    def api_vaciar(self, p) -> dict:
        self.d = datos_vacios()
        self.fav = GasolineraFavorita()
        self.modificado = False
        self.version += 1
        return {"ok": True}

    def api_exportar(self, p) -> dict:
        d = self._requiere()
        ruta = self.carpeta / "identificacion_estudiantes.txt"
        try:
            exportar_identificacion(d, ruta)
        except OSError as e:
            return {"error": f"No se pudo exportar: {e}"}
        return {"ruta": str(ruta)}

    # ---- mapa de Folium
    def mapa_html(self, oscuro: bool) -> str:
        return mapa_base_html(self.d or datos_vacios(), oscuro)


def mapa_base_html(d: Datos, oscuro: bool = False) -> str:
    """Mapa base de Folium (teselas claras y oscuras, red de rutas, capitales) con un puente de mensajes para que la
    interfaz dibuje rutas, conductores, el vehículo del viaje y escenarios encima, sin recargar el mapa."""
    if folium is None:
        return ("<body style='font:16px system-ui;display:grid;place-items:center;height:100vh;margin:0;background:#0A0D13;color:#fff'>"
                "<div style='text-align:center'><h2>Falta Folium</h2><p>Instálalo con:  pip install folium</p></div></body>")
    from folium import plugins
    from html import escape as esc
    m = folium.Map(location=(5.2, -74.0), zoom_start=6, tiles=None, control_scale=True, zoom_control=False, prefer_canvas=True, min_zoom=4, max_zoom=16)
    atrib = 'Mapa base &copy; Esri, DeLorme, NAVTEQ'
    esri = "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/%s/MapServer/tile/{z}/{y}/{x}"
    claro = folium.TileLayer(tiles=esri % "World_Light_Gray_Base", attr=atrib, max_zoom=16, name="claro", control=False)
    oscuro_l = folium.TileLayer(tiles=esri % "World_Dark_Gray_Base", attr=atrib, max_zoom=16, name="oscuro", control=False, show=False)
    claro.add_to(m)
    oscuro_l.add_to(m)
    plugins.AntPath([[0, 0], [0.0001, 0.0001]], opacity=0, weight=0).add_to(m)     # carga la capa de rutas animadas
    activas = {c.id: c for c in d.ciudades if c.activo}
    tramos, ciudades = {}, {}
    for r in d.rutas:
        if r.activo and r.origen in activas and r.destino in activas:
            a, b = activas[r.origen], activas[r.destino]
            pl = folium.PolyLine([(a.lat, a.lon), (b.lat, b.lon)], color="#7C8799", weight=2.5, opacity=0.75,
                                 tooltip=esc(f"{a.nombre} – {b.nombre}: {r.km:.0f} km, {horas(r.minutos)}"))
            pl.add_to(m)
            tramos["|".join(sorted((r.origen, r.destino)))] = pl.get_name()
    for c in activas.values():
        mk = folium.CircleMarker((c.lat, c.lon), radius=6, color="#1B2433", weight=2.2, fill=True, fill_color="#FFFFFF", fill_opacity=1, tooltip=esc(f"{c.nombre} · {c.departamento}"))
        mk.add_to(m)
        ciudades[c.id] = mk.get_name()
        folium.Marker((c.lat, c.lon), icon=folium.DivIcon(html=f'<div class="cn">{esc(c.nombre)}</div>', icon_size=(0, 0), icon_anchor=(-10, 8))).add_to(m)
    js = (PUENTE_MAPA.replace("%MAPA%", m.get_name()).replace("%CLARO%", claro.get_name()).replace("%OSCURO%", oscuro_l.get_name())
          .replace("%CIUDADES%", "{" + ",".join(f'"{k}":{v}' for k, v in ciudades.items()) + "}")
          .replace("%TRAMOS%", "{" + ",".join(f'"{k}":{v}' for k, v in tramos.items()) + "}").replace("%OSC%", "true" if oscuro else "false"))
    m.get_root().header.add_child(folium.Element(ESTILO_MAPA))
    m.get_root().script.add_child(folium.Element("window.addEventListener('load',function(){" + js + "});"))      # tras crear el mapa y las capas
    return m.get_root().render()


# ---------- servidor local ----------
class _Manejador(http.server.BaseHTTPRequestHandler):
    sesion: "Sesion" = None  # type: ignore[assignment]
    lock = threading.Lock()

    def log_message(self, *a) -> None:
        pass

    def _enviar(self, codigo: int, tipo: str, cuerpo: bytes) -> None:
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(cuerpo)

    def do_GET(self) -> None:
        ruta = urllib.parse.urlparse(self.path)
        if ruta.path in ("/", "/index.html"):
            self._enviar(200, "text/html; charset=utf-8", PAGINA_WEB.encode("utf-8"))
        elif ruta.path == "/mapa.html":
            q = urllib.parse.parse_qs(ruta.query)
            with self.lock:
                html = self.sesion.mapa_html(q.get("osc", ["0"])[0] == "1")
            self._enviar(200, "text/html; charset=utf-8", html.encode("utf-8"))
        else:
            self._enviar(404, "text/plain; charset=utf-8", b"No encontrado")

    def do_POST(self) -> None:
        ruta = urllib.parse.urlparse(self.path).path
        if not ruta.startswith("/api/"):
            return self._enviar(404, "text/plain; charset=utf-8", b"No encontrado")
        largo = int(self.headers.get("Content-Length") or 0)
        try:
            p = json.loads(self.rfile.read(largo) or b"{}")
        except ValueError:
            p = {}
        with self.lock:
            r = self.sesion.llamar(ruta[5:], p)
        self._enviar(200, "application/json; charset=utf-8", json.dumps(r, ensure_ascii=False).encode("utf-8"))


def abrir_web(args: list[str], carpeta_por_defecto: Path) -> int:
    """Abre PERA en su ventana (pywebview) o, si no está instalado, en el navegador. args: [A|B] [carpeta]."""
    modo = args[0].upper() if args and args[0].upper() in ("A", "B") else None
    carpeta = Path(args[1]) if len(args) > 1 else carpeta_por_defecto
    ses = Sesion(carpeta)
    if modo:
        r = ses.api_iniciar({"modo": modo})
        if r.get("error"):
            print(r["error"])
            return 1
    _Manejador.sesion = ses
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Manejador)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    try:
        if os.environ.get("PERA_NAVEGADOR"):
            raise ImportError
        import webview
        webview.create_window("PERA — Programa Estadístico de Rutas de Automóviles", url, width=1440, height=900, min_size=(1100, 700), background_color="#0A0D13")
        webview.start()
    except Exception:       # sin pywebview (o sin motor web del sistema): se usa el navegador y se cierra al cerrar la pestaña
        print(f"PERA está abierto en {url}\nPara tener su propia ventana: pip install pywebview. Cierra la pestaña para terminar.")
        webbrowser.open(url)
        t0 = time.time()
        while True:
            time.sleep(1)
            if ses.hubo_ping and time.time() - ses.ping > 15:
                break
            if not ses.hubo_ping and time.time() - t0 > 90:
                break
    srv.shutdown()
    return 0


def abrir_interfaz(args: list[str], carpeta_por_defecto: Path) -> int:
    """Interfaz principal (web en ventana propia, con Folium). `--clasica` abre la ventana Tkinter anterior."""
    if "--clasica" in args or os.environ.get("PERA_CLASICA"):
        return abrir_interfaz_clasica([a for a in args if a != "--clasica"], carpeta_por_defecto)
    return abrir_web(args, carpeta_por_defecto)


# ======================================================================
# Módulo: main
# ======================================================================
def _carpeta_datos() -> Path:
    """Junto a este archivo. En el ejecutable (PyInstaller) los datos viajan dentro del programa y se copian
    la primera vez a la carpeta PERA/data del usuario, para que los cambios se puedan guardar."""
    if getattr(sys, "frozen", False):
        destino = Path.home() / "PERA" / "data"
        origen = Path(getattr(sys, "_MEIPASS", "")) / "data"
        if not destino.exists() and origen.is_dir():
            shutil.copytree(origen, destino)
        return destino
    return Path(__file__).resolve().parent / "data"


CARPETA_DATA = _carpeta_datos()


def preguntar_modo(args: list[str]) -> str:
    if args and args[0][:1].upper() in ("A", "B"):
        return args[0][:1].upper()
    while True:
        print("\n=== PERA - Programa Estadístico de Rutas de Automóviles ===")
        print("  A) Cargar datos reales precargados")
        print("  B) Iniciar el sistema vacío")
        try:
            op = input("Elige una opción (A/B): ").strip().upper()
        except EOFError:
            return "B"
        if op[:1] in ("A", "B"):
            return op[:1]
        print("Opción no válida. Escribe A o B.")


def nombre_ciudad(d: Datos, id_: str) -> str:
    return next((c.nombre for c in d.ciudades if c.id == id_), id_)


def elegir_gasolinera(d: Datos, fav: GasolineraFavorita, carpeta: Path) -> None:
    if not any(g.activo for g in d.gasolineras):
        print("No hay gasolineras activas.")
        return
    listados.listar_gasolineras(d)
    if fav.elegir(d, leer("Escribe la marca de tu favorita: ")):
        print(f"Gasolinera favorita: {fav.marca}. Todo el combustible se calcula con su precio.")
        try:
            guardar_favorita(fav, carpeta)
        except OSError as e:
            print(f"No se pudo recordar la favorita: {e}")
    else:
        print("Marca no válida.")


def calcular_ruta(d: Datos, fav: GasolineraFavorita) -> None:
    if not fav.hay():
        print("Primero elige tu gasolinera favorita (opción 1).")
        return
    print("Ciudades: " + " ".join(c.id for c in d.ciudades if c.activo))
    o = leer("Origen (id): ").upper()
    t = leer("Destino (id): ").upper()
    v = buscar_vehiculo(d, leer("Placa del vehículo: ").upper())
    if v is None:
        print("Vehículo no encontrado o desactivado.")
        return
    try:
        a = analizar(d, o, t, v, fav)
        opciones = [a.corta, a.rapida, a.economica]
        filas = [[op.criterio, f"{op.resumen.km:.0f}", horas(op.resumen.minutos), str(op.resumen.peajes),
                  pesos(op.resumen.costo_peajes), pesos(op.resumen.costo_combustible), pesos(op.resumen.total)]
                 for op in opciones]
        print(f"\nVehículo {v.placa} ({v.categoria}, {v.combustible}) | Gasolinera favorita: "
              f"{fav.marca} a {pesos(fav.precio_galon(d, v))}/gal")
        tabla.imprimir(f"Comparación {nombre_ciudad(d, o)} -> {nombre_ciudad(d, t)}",
                       ["Criterio", "Km", "Tiempo", "Peajes", "Costo peajes", "Combustible", "Total COP"], filas)
        for op in opciones:
            print(f"{op.criterio}: " + " -> ".join(nombre_ciudad(d, n) for n in op.camino.nodos))
        print("\nRecomendaciones:")
        for s in a.alertas:
            print(f"  * {s}")
    except ValueError as e:
        print(f"No se pudo calcular: {e}")


def ubicaciones(d: Datos, ahora: datetime) -> None:
    filas = []
    for c in d.conductores:
        if not c.activo:
            continue
        p = seguimiento.posicion(d, c)
        filas.append([c.id, c.nombre, c.placa, c.estado, p.texto if p.ok else "sin ubicación",
                      f"{p.lat:.4f}, {p.lon:.4f}" if p.ok else "-"])
    tabla.imprimir(f"Ubicación de conductores a las {seguimiento.formato_hora(ahora)}",
                   ["Id", "Conductor", "Placa", "Estado", "Dónde está", "Lat, Lon"], filas)


def eta_conductor(d: Datos, ahora: datetime) -> None:
    id_ = leer("Id del conductor: ").upper()
    c = next((x for x in d.conductores if x.activo and x.id == id_), None)
    if c is None:
        print("Conductor no encontrado o desactivado.")
        return
    destino = leer("Ciudad de destino (id): ").upper()
    e = seguimiento.calcular_eta(d, c, destino, ahora)
    if not e.ok:
        print(f"No se pudo calcular: {e.error}")
        return
    donde = seguimiento.posicion(d, c).texto
    print(f"\n{c.nombre}{' está ' if donde.startswith('en ') else ' va por el tramo '}{donde}.\n"
          f"Llega a {nombre_ciudad(d, destino)} el {seguimiento.formato_hora(e.llegada)} (en {horas(e.minutos)}, "
          f"{e.km:.0f} km por la ruta más rápida).\n"
          f"Pasa por: {' -> '.join(nombre_ciudad(d, n) for n in e.ruta)}")


def mas_cercano(d: Datos, ahora: datetime) -> None:
    origen = leer("Ciudad donde se necesita un conductor (id): ").upper()
    lista = seguimiento.mas_cercanos(d, origen, ahora)
    if not lista:
        print("No hay conductores disponibles que lleguen a esa ciudad.")
        return
    tabla.imprimir(f"Conductores más cercanos a {nombre_ciudad(d, origen)} (sin los que están en descanso)",
                   ["Id", "Conductor", "Placa", "Dónde está", "ETA", "Km", "Llega"],
                   [[x.conductor.id, x.conductor.nombre, x.conductor.placa, seguimiento.posicion(d, x.conductor).texto,
                     horas(x.eta.minutos), f"{x.eta.km:.0f}", seguimiento.formato_hora(x.eta.llegada)] for x in lista])
    print(f"Recomendado: {lista[0].conductor.nombre} ({horas(lista[0].eta.minutos)}).")


def menu_conductores(d: Datos) -> bool:
    """Devuelve True si la simulación cambió datos."""
    cambio = False
    while True:
        print("\n--- Conductores en ruta ---\n1) Dónde está cada conductor\n2) ETA de un conductor a un destino\n"
              "3) Conductor más cercano a una ciudad\n4) Avanzar el tiempo (simulación)\n0) Volver")
        op = leer("Opción: ")
        ahora = datetime.now()
        if op in ("", "0"):
            return cambio
        if op == "1":
            ubicaciones(d, ahora)
        elif op == "2":
            eta_conductor(d, ahora)
        elif op == "3":
            mas_cercano(d, ahora)
        elif op == "4":
            try:
                minutos = float(leer("Minutos que pasan (1 a 1440): "))
            except ValueError:
                minutos = 0
            if not 1 <= minutos <= 1440:
                print("Escribe un número de minutos entre 1 y 1440.")
                continue
            eventos = seguimiento.avanzar(d, int(minutos))
            cambio = True
            for e in eventos:
                print(f"  {e}")
            if not eventos:
                print("  Nadie llegó a su destino todavía.")
            ubicaciones(d, ahora + timedelta(minutes=int(minutos)))
        else:
            print("Opción no válida.")


def mostrar_grafos(d: Datos) -> None:
    gs = [grafo_distancia(d), grafo_tiempo(d), grafo_peajes(d)]
    tabla.imprimir("Grafos construidos (aristas dirigidas)", ["Grafo", "Nodos", "Aristas"],
                   [[g.nombre, str(g.nodos), str(g.aristas)] for g in gs])


def guardar(d: Datos, carpeta: Path) -> bool:
    try:
        guardar_datos(d, carpeta)
    except OSError as e:
        print(f"No se pudo guardar: {e}")
        return False
    print(f"Cambios guardados en '{carpeta}'.")
    return True


def exportar(d: Datos, carpeta: Path) -> None:
    ruta = carpeta / "identificacion_estudiantes.txt"
    try:
        exportar_identificacion(d, ruta)
        print(f"Identificación de los estudiantes guardada en '{ruta}'.")
    except OSError as e:
        print(f"No se pudo exportar: {e}")


def menu(d: Datos, carpeta: Path) -> None:
    fav = GasolineraFavorita()
    cargar_favorita(d, fav, carpeta)
    modificado = False
    while True:
        marca = f" [{fav.marca}]" if fav.hay() else " [sin elegir]"
        pendiente = " [hay cambios sin guardar]" if modificado else ""
        print("\n--- Menú PERA ---\n"
              f"1) Elegir gasolinera favorita{marca}\n"
              "2) Calcular ruta (corta / rápida / económica)\n"
              "3) Ver los 3 grafos\n"
              "4) Ver datos\n"
              "5) Gestionar datos (agregar, editar, desactivar, eliminar)\n"
              "6) Conductores: ubicación, ETA y simulación\n"
              f"7) Guardar cambios{pendiente}\n"
              "8) Exportar identificación de los estudiantes (.txt)\n"
              "0) Salir")
        op = leer("Opción: ")
        if op in ("", "0"):
            if modificado and leer("Hay cambios sin guardar. ¿Guardarlos? (s/n): ").upper() == "S":
                guardar(d, carpeta)
            return
        if op == "1":
            elegir_gasolinera(d, fav, carpeta)
        elif op == "2":
            calcular_ruta(d, fav)
        elif op == "3":
            mostrar_grafos(d)
        elif op == "4":
            listados.listar_todo(d)
        elif op == "5":
            modificado = menu_crud(d) or modificado
        elif op == "6":
            modificado = menu_conductores(d) or modificado
        elif op == "7":
            if guardar(d, carpeta):
                modificado = False
        elif op == "8":
            exportar(d, carpeta)
        else:
            print("Opción no válida.")


def main(args: list[str]) -> int:
    if sys.stdout is not None:            # sin consola (ejecutable con ventana) no hay stdout
        sys.stdout.reconfigure(encoding="utf-8")
    if "--consola" in args:
        return consola([a for a in args if a != "--consola"])
    return abrir_interfaz(args, CARPETA_DATA)


def consola(args: list[str]) -> int:
    modo = preguntar_modo(args)
    carpeta = Path(args[1]) if len(args) > 1 else CARPETA_DATA

    if modo == "A":
        avisos: list[str] = []
        try:
            datos = cargar_datos(carpeta, avisos)
        except FileNotFoundError as e:
            print(f"Error al cargar datos: {e}", file=sys.stderr)
            return 1
        print(f"\nDatos reales cargados desde '{carpeta}'.")
        for a in avisos:
            print(f"  AVISO: {a}")
    else:
        datos = datos_vacios()
        print("\nSistema iniciado vacío. Agrega ciudades, rutas y vehículos en la opción 5.")

    listados.listar_resumen(datos)
    menu(datos, carpeta)
    return 0


# ======================================================================
# Dashboard web (se abre con: streamlit run MJ-MG-JA.py)
# ======================================================================
def dashboard() -> None:
    import pandas as pd
    import plotly.graph_objects as go
    import streamlit as st
    import streamlit.components.v1 as components

    # PERA_DATA permite usar otra carpeta de datos (las pruebas usan una copia temporal).
    CARPETA = Path(os.environ.get("PERA_DATA") or Path(__file__).resolve().parent / "data")
    ESMERALDA, AMBAR, AZUL_RUTA = "#00D4AA", "#F59E0B", "#38BDF8"   # tema oscuro: acento, peajes y rutas
    SUPERFICIE, TEXTO, GRILLA = "#0E1117", "#CBD5E1", "#243044"

    st.set_page_config(page_title="PERA", page_icon=":material/route:", layout="wide")


    # ---------------------------------------------------------------- estado y arranque

    def iniciar(modo: str) -> None:
        st.session_state.d = cargar_datos(CARPETA, []) if modo == "A" else datos_vacios()
        st.session_state.fav = GasolineraFavorita()
        cargar_favorita(st.session_state.d, st.session_state.fav, CARPETA)
        st.session_state.ahora = datetime.now().replace(second=0, microsecond=0)
        st.session_state.modificado = False
        st.session_state.mensaje = ""


    def pantalla_inicio() -> None:
        st.title("PERA")
        st.subheader("Programa Estadístico de Rutas de Automóviles")
        st.write("Elige cómo empezar.")
        a, b = st.columns(2)
        if a.button("Cargar datos reales de Colombia", type="primary", width="stretch"):
            iniciar("A")
            st.rerun()
        if b.button("Iniciar el sistema vacío", width="stretch"):
            iniciar("B")
            st.rerun()
        st.caption("Los datos reales son 27 capitales con carretera, 39 tramos, 5 gasolineras y una flota de ejemplo. "
                   "Distancias, tiempos, peajes y precios son valores aproximados de referencia.")


    if "d" not in st.session_state:
        pantalla_inicio()
        st.stop()

    d: Datos = st.session_state.d
    fav: GasolineraFavorita = st.session_state.fav


    def marcar_cambio(mensaje: str) -> None:
        st.session_state.modificado = True
        st.session_state.mensaje = mensaje


    def mostrar_mensaje() -> None:
        if st.session_state.mensaje:
            st.success(st.session_state.mensaje)
            st.session_state.mensaje = ""


    def df(lista: list) -> pd.DataFrame:
        return pd.DataFrame([asdict(x) for x in lista])


    def mostrar_mapa(m, alto: int, clave: str) -> None:
        """Inserta el mapa de Folium tal cual (sin streamlit-folium): el propio mapa se centra sobre Colombia."""
        html = m.get_root().render()
        if hasattr(st, "iframe"):          # Streamlit reciente: components.html quedó obsoleto
            st.iframe(html, height=alto + 4)
        else:
            components.html(html, height=alto + 4)


    # ---------------------------------------------------------------- gráficos (una serie: sin leyenda)

    def estilo(fig: go.Figure, titulo_y: str, titulo_x: str = "") -> go.Figure:
        fig.update_layout(margin=dict(l=8, r=8, t=24, b=8), height=320, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                          font=dict(color=TEXTO, size=12), bargap=0.18, showlegend=False,
                          xaxis=dict(title=titulo_x, showgrid=False, linecolor="#334155", tickfont=dict(color=TEXTO)),
                          yaxis=dict(title=titulo_y, gridcolor=GRILLA, zeroline=False, tickfont=dict(color=TEXTO)))
        return fig


    def grafico_histograma(nombre: str, valores: list[float], decimales: int, intervalos: int) -> go.Figure:
        h = histograma(valores, intervalos)
        etiquetas = [f"{i.desde:.{decimales}f} a {i.hasta:.{decimales}f}" for i in h]
        fig = go.Figure(go.Bar(x=etiquetas, y=[i.cuenta for i in h], marker=dict(color=ESMERALDA, cornerradius=4),
                               text=[i.cuenta for i in h], textposition="outside", cliponaxis=False,
                               hovertemplate="Intervalo %{x}<br>%{y} registros<extra></extra>"))
        return estilo(fig, "Cantidad", nombre)


    def grafico_barras(nombre: str, valores: list[str]) -> go.Figure:
        f = frecuencias(valores)
        fig = go.Figure(go.Bar(x=[x.valor for x in f], y=[x.cuenta for x in f], marker=dict(color=ESMERALDA, cornerradius=4),
                               text=[f"{x.porcentaje:.0f}%" for x in f], textposition="outside", cliponaxis=False,
                               hovertemplate="%{x}<br>%{y} registros<extra></extra>"))
        return estilo(fig, "Cantidad", nombre)


    def grafico_costos(a) -> go.Figure:
        ops = [a.corta, a.rapida, a.economica]
        fig = go.Figure()
        for nombre, color, campo in (("Peajes", AMBAR, "costo_peajes"), ("Combustible", AZUL_RUTA, "costo_combustible")):
            fig.add_bar(name=nombre, x=[o.criterio for o in ops], y=[getattr(o.resumen, campo) for o in ops],
                        marker=dict(color=color, line=dict(color=SUPERFICIE, width=2)),
                        hovertemplate=f"{nombre}: " + "$%{y:,.0f}<extra></extra>")
        fig.update_layout(barmode="stack")
        estilo(fig, "COP")
        fig.update_layout(showlegend=True, legend=dict(orientation="h", y=1.15, x=0))
        return fig


    # ---------------------------------------------------------------- barra lateral

    with st.sidebar:
        st.header("PERA")
        marcas = [g.marca for g in d.gasolineras if g.activo]
        if marcas:
            opciones = ["Sin elegir"] + marcas
            actual = fav.marca if fav.hay() and fav.marca in marcas else "Sin elegir"
            elegida = st.selectbox("Gasolinera favorita", opciones, index=opciones.index(actual),
                                   help="El combustible se calcula solo con el precio de esta gasolinera.")
            if elegida != actual and elegida != "Sin elegir":
                fav.elegir(d, elegida)
                guardar_favorita(fav, CARPETA)
                st.rerun()
            if fav.hay():
                st.caption(f"Combustible calculado solo con precios de {fav.marca}.")
        else:
            st.info("No hay gasolineras activas.")
        st.divider()
        if st.button("Guardar cambios" + (" (hay cambios)" if st.session_state.modificado else ""), width="stretch"):
            try:
                guardar_datos(d, CARPETA)
                st.session_state.modificado = False
                st.session_state.mensaje = f"Cambios guardados en {CARPETA.name}/"
                st.rerun()
            except OSError as e:
                st.error(f"No se pudo guardar: {e}")
        st.download_button("Descargar identificación (.txt)", texto_identificacion(d),
                           file_name="identificacion_estudiantes.txt", mime="text/plain", width="stretch",
                           disabled=not d.grupos)
        if st.button("Volver al inicio", width="stretch"):
            del st.session_state["d"]
            st.rerun()

    st.title("PERA · Rutas de automóviles en Colombia")
    mostrar_mensaje()
    # Secciones en vez de pestañas: un mapa creado en una pestaña oculta se dibuja mal (tamaño cero).
    SECCIONES = ["Resumen", "Estadísticas", "Rutas óptimas", "Conductores", "Gestionar datos"]
    seccion = st.radio("Sección", SECCIONES, horizontal=True, label_visibility="collapsed", key="seccion")

    # ---------------------------------------------------------------- Resumen
    if seccion == "Resumen":
        if d.vacio():
            st.info("El sistema está vacío. Agrega ciudades, rutas y vehículos en «Gestionar datos».")
        activos = lambda lista: sum(1 for x in lista if x.activo)  # noqa: E731
        c = st.columns(5)
        c[0].metric("Ciudades", activos(d.ciudades))
        c[1].metric("Rutas", activos(d.rutas))
        c[2].metric("Km de red", f"{sum(r.km for r in d.rutas if r.activo):,.0f}".replace(",", "."))
        c[3].metric("Vehículos", activos(d.vehiculos))
        c[4].metric("Conductores", activos(d.conductores))
        st.write("")
        st.dataframe(pd.DataFrame(
            [{"Entidad": n, "Registros": len(x), "Activos": activos(x)} for n, x in (
                ("Ciudades", d.ciudades), ("Rutas", d.rutas), ("Gasolineras", d.gasolineras),
                ("Categorías", d.categorias), ("Vehículos", d.vehiculos), ("Conductores", d.conductores))]),
            hide_index=True, width="stretch")
        st.caption("Mapa de la red. Las líneas unen las ciudades en línea recta; no son el trazado exacto de la carretera.")
        mostrar_mapa(construir_mapa(d), 480, "mapa_resumen")

    # ---------------------------------------------------------------- Estadísticas
    if seccion == "Estadísticas":
        if d.vacio():
            st.info("No hay datos para calcular estadísticas.")
        else:
            st.subheader("Estadísticas descriptivas")
            st.caption("Registros activos. Desviación estándar muestral (n − 1); cuartiles por interpolación lineal.")
            tabla = pd.DataFrame(tabla_descriptiva(d))
            st.dataframe(tabla, hide_index=True, width="stretch", column_config={
                c: st.column_config.NumberColumn(format="%.1f") for c in ("Mín", "Q1", "Mediana", "Media", "Q3", "Máx", "Desv.", "CV %", "Moda")})
            vs = [v for v in variables(d) if v.valores]
            g1, g2 = st.columns(2)
            with g1:
                st.subheader("Histograma")
                v = st.selectbox("Variable", vs, format_func=lambda x: x.nombre, key="var_hist")
                n = st.slider("Intervalos", 3, 10, 5)
                st.plotly_chart(grafico_histograma(v.nombre, v.valores, v.decimales, n), width="stretch")
                s = describir(v.valores)
                st.caption(f"n = {s.n} · media {s.media:,.1f} · mediana {s.mediana:,.1f} · desviación {s.desviacion:,.1f}")
            with g2:
                st.subheader("Diagrama de barras")
                cats = {k: x for k, x in categorias(d).items() if x}
                if cats:
                    k = st.selectbox("Variable", list(cats), key="var_barras")
                    st.plotly_chart(grafico_barras(k, cats[k]), width="stretch")
                    st.dataframe(pd.DataFrame([{"Valor": f.valor, "Cantidad": f.cuenta, "%": round(f.porcentaje, 1)}
                                               for f in frecuencias(cats[k])]), hide_index=True, width="stretch")

    # ---------------------------------------------------------------- Rutas óptimas
    if seccion == "Rutas óptimas":
        ciudades = [c for c in d.ciudades if c.activo]
        flota = [v for v in d.vehiculos if v.activo]
        if len(ciudades) < 2 or not flota:
            st.info("Se necesitan al menos dos ciudades y un vehículo activos.")
        elif not fav.hay():
            st.warning("Elige tu gasolinera favorita en la barra lateral: el combustible se calcula solo con su precio.")
        else:
            a, b, c3 = st.columns(3)
            nombre = {x.id: x.nombre for x in ciudades}
            o = a.selectbox("Origen", list(nombre), format_func=nombre.get, index=0)
            t = b.selectbox("Destino", list(nombre), format_func=nombre.get, index=min(8, len(nombre) - 1))
            v = c3.selectbox("Vehículo", flota, format_func=lambda x: f"{x.placa} · {x.marca} {x.modelo} ({x.categoria})")
            try:
                an = analizar(d, o, t, v, fav)
            except ValueError as e:
                st.error(str(e))
            else:
                st.dataframe(pd.DataFrame([{
                    "Criterio": op.criterio, "Km": round(op.resumen.km), "Tiempo": horas(op.resumen.minutos),
                    "Peajes": op.resumen.peajes, "Costo peajes": pesos(op.resumen.costo_peajes),
                    "Combustible": pesos(op.resumen.costo_combustible), "Total COP": pesos(op.resumen.total),
                    "Ruta": " → ".join(nombre.get(n, n) for n in op.camino.nodos)} for op in (an.corta, an.rapida, an.economica)]),
                    hide_index=True, width="stretch")
                mostrar_mapa(construir_mapa(d, an, st.session_state.ahora), 480, f"mapa_ruta_{o}_{t}_{v.placa}")
                st.caption("Las líneas unen las ciudades en línea recta; no son el trazado exacto de la carretera.")
                izq, der = st.columns(2)
                with izq:
                    st.subheader("Costo por criterio")
                    st.plotly_chart(grafico_costos(an), width="stretch")
                with der:
                    st.subheader("Recomendaciones")
                    for s in an.alertas:
                        st.markdown(f"- {s}")

    # ---------------------------------------------------------------- Conductores
    if seccion == "Conductores":
        st.caption("Los conductores en ruta avanzan por su tramo. La hora es simulada.")
        k1, k2, k3, k4 = st.columns([1, 1, 1, 2])
        paso = k1.number_input("Minutos por paso", 1, 1440, 30)
        if k2.button("Avanzar un paso", width="stretch"):
            for e in seguimiento.avanzar(d, int(paso)):
                st.toast(e)
            st.session_state.ahora += timedelta(minutes=int(paso))
            marcar_cambio("")
            st.rerun()
        vivo = k3.toggle("En vivo", help="Avanza solo, un paso cada 2 segundos.", key="vivo")
        nombres = {c.id: c.nombre for c in d.ciudades if c.activo}
        destino = k4.selectbox("ETA hacia", ["(ninguno)"] + list(nombres), format_func=lambda x: nombres.get(x, x))

        @st.fragment(run_every=2 if vivo else None)
        def panel() -> None:
            if vivo:
                for e in seguimiento.avanzar(d, int(paso)):
                    st.toast(e)
                st.session_state.ahora += timedelta(minutes=int(paso))
                st.session_state.modificado = True
            ahora = st.session_state.ahora
            st.markdown(f"**Hora simulada: {seguimiento.formato_hora(ahora)}**")
            dest = None if destino == "(ninguno)" else destino
            filas = []
            for c in d.conductores:
                if not c.activo:
                    continue
                p = seguimiento.posicion(d, c)
                fila = {"Id": c.id, "Conductor": c.nombre, "Placa": c.placa, "Estado": c.estado,
                        "Dónde está": p.texto if p.ok else "sin ubicación"}
                if dest:
                    e = seguimiento.calcular_eta(d, c, dest, ahora)
                    fila["ETA"] = horas(e.minutos) if e.ok else e.error
                    fila["Llega"] = seguimiento.formato_hora(e.llegada) if e.ok else ""
                filas.append(fila)
            if not filas:
                st.info("No hay conductores activos.")
                return
            mostrar_mapa(construir_mapa(d, None, ahora, dest), 460, "mapa_conductores")
            st.dataframe(pd.DataFrame(filas), hide_index=True, width="stretch")
            if dest:
                cerca = seguimiento.mas_cercanos(d, dest, ahora)
                if cerca:
                    m = cerca[0]
                    st.success(f"Conductor más cercano a {nombres[dest]}: {m.conductor.nombre} "
                               f"({horas(m.eta.minutos)}, llega {seguimiento.formato_hora(m.eta.llegada)}).")

        panel()

    # ---------------------------------------------------------------- Gestionar datos (CRUD)


    def f_ciudad(p: Ciudad | None, k: str) -> Ciudad | None:
        with st.form(k):
            id_ = st.text_input("Id (2 a 4 letras)", p.id if p else "", disabled=p is not None).upper()
            nombre = st.text_input("Nombre", p.nombre if p else "")
            depto = st.text_input("Departamento", p.departamento if p else "")
            lat = st.number_input("Latitud", -90.0, 90.0, p.lat if p else 4.0, format="%.4f")
            lon = st.number_input("Longitud", -180.0, 180.0, p.lon if p else -74.0, format="%.4f")
            if st.form_submit_button("Guardar"):
                return Ciudad(p.id if p else id_, nombre.strip(), depto.strip(), lat, lon, p.activo if p else True)
        return None


    def f_ruta(p: Ruta | None, k: str) -> Ruta | None:
        ids = [c.id for c in d.ciudades]
        with st.form(k):
            o = st.selectbox("Origen", ids, index=ids.index(p.origen) if p and p.origen in ids else 0, disabled=p is not None) if ids else ""
            t = st.selectbox("Destino", ids, index=ids.index(p.destino) if p and p.destino in ids else 0, disabled=p is not None) if ids else ""
            km = st.number_input("Km", 0.0, 100000.0, p.km if p else 100.0)
            mi = st.number_input("Minutos", 0, 100000, p.minutos if p else 120)
            pe = st.number_input("Peajes", 0, 1000, p.peajes if p else 0)
            co = st.number_input("Costo total de peajes (COP, categoría I)", 0, 100000000, p.costo_peajes if p else 0, step=1000)
            if st.form_submit_button("Guardar"):
                return Ruta(p.origen if p else o, p.destino if p else t, km, int(mi), int(pe), int(co), p.activo if p else True)
        return None


    def f_peajes(p: Ruta | None, k: str) -> Ruta | None:
        return f_ruta(p, k)


    def f_categoria(p: Categoria | None, k: str) -> Categoria | None:
        with st.form(k):
            n = st.text_input("Nombre (ej. MOTO)", p.nombre if p else "", disabled=p is not None).upper()
            desc = st.text_input("Descripción", p.descripcion if p else "")
            tipos = ["I", "II", "III", "IV", "V", "VI", "VII"]
            tp = st.selectbox("Categoría de peaje", tipos, index=tipos.index(p.categoria_peaje) if p and p.categoria_peaje in tipos else 0)
            fa = st.number_input("Factor de peaje (categoría I = 1.0)", 0.0, 100.0, p.factor_peaje if p else 1.0, step=0.1)
            if st.form_submit_button("Guardar"):
                return Categoria(p.nombre if p else n, desc.strip(), tp, fa, p.activo if p else True)
        return None


    def f_vehiculo(p: Vehiculo | None, k: str) -> Vehiculo | None:
        cats = [c.nombre for c in d.categorias]
        combs = ["corriente", "extra", "acpm"]
        with st.form(k):
            pl = st.text_input("Placa (ej. ABC123)", p.placa if p else "", disabled=p is not None).upper()
            ma = st.text_input("Marca", p.marca if p else "")
            mo = st.text_input("Modelo", p.modelo if p else "")
            an = st.number_input("Año", 1900, 2100, p.anio if p else 2022)
            ca = st.selectbox("Categoría", cats, index=cats.index(p.categoria) if p and p.categoria in cats else 0) if cats else ""
            km = st.number_input("Km por galón", 0.0, 1000.0, p.km_por_galon if p else 30.0)
            co = st.selectbox("Combustible", combs, index=combs.index(p.combustible) if p and p.combustible in combs else 0)
            if st.form_submit_button("Guardar"):
                return Vehiculo(p.placa if p else pl, ma.strip(), mo.strip(), int(an), ca, km, co, p.activo if p else True)
        return None


    def f_conductor(p: Conductor | None, k: str) -> Conductor | None:
        ids = [c.id for c in d.ciudades]
        placas = [v.placa for v in d.vehiculos]
        estados = ["disponible", "en_ruta", "descanso"]
        with st.form(k):
            nombre = st.text_input("Nombre", p.nombre if p else "")
            doc = st.text_input("Documento", p.documento if p else "")
            tel = st.text_input("Teléfono (10 números, empieza por 3)", p.telefono if p else "")
            pl = st.selectbox("Vehículo", placas, index=placas.index(p.placa) if p and p.placa in placas else 0) if placas else ""
            donde = st.radio("Ubicación", ["En una ciudad", "En un tramo"], index=0 if (not p or p.ciudad_actual) else 1, horizontal=True)
            ciudad = st.selectbox("Ciudad actual", ids, index=ids.index(p.ciudad_actual) if p and p.ciudad_actual in ids else 0) if ids else ""
            to = st.selectbox("Tramo: origen", ids, index=ids.index(p.tramo_origen) if p and p.tramo_origen in ids else 0) if ids else ""
            td = st.selectbox("Tramo: destino", ids, index=ids.index(p.tramo_destino) if p and p.tramo_destino in ids else 0) if ids else ""
            av = st.slider("Avance del tramo (%)", 0, 100, int(p.avance_pct) if p else 0)
            es = st.selectbox("Estado", estados, index=estados.index(p.estado) if p else 0)
            if st.form_submit_button("Guardar"):
                en_ciudad = donde == "En una ciudad"
                return Conductor(p.id if p else crud.siguiente_id_conductor(d), nombre.strip(), doc.strip(), tel.strip(), pl,
                                 ciudad if en_ciudad else "", "" if en_ciudad else to, "" if en_ciudad else td,
                                 0.0 if en_ciudad else float(av), es, p.activo if p else True)
        return None


    def f_grupo(p: Grupo | None, k: str) -> Grupo | None:
        with st.form(k):
            nombre = st.text_input("Nombre del grupo", p.nombre if p else "")
            curso = st.text_input("Curso", p.curso if p else "Estructura de datos 2026-2")
            if st.form_submit_button("Guardar"):
                return Grupo(p.id if p else crud.siguiente_id_grupo(d), nombre.strip(), curso.strip(), p.activo if p else True)
        return None


    def f_investigador(p: Investigador | None, k: str) -> Investigador | None:
        ids = [g.id for g in d.grupos]
        with st.form(k):
            nombre = st.text_input("Nombre completo", p.nombre if p else "")
            ini = st.text_input("Iniciales (ej. MG)", p.iniciales if p else "").upper()
            grupo = st.selectbox("Grupo", ids, index=ids.index(p.grupo) if p and p.grupo in ids else 0) if ids else ""
            if st.form_submit_button("Guardar"):
                return Investigador(p.id if p else crud.siguiente_id_investigador(d), nombre.strip(), ini.strip(), grupo,
                                    p.activo if p else True)
        return None


    def par(clave: str) -> tuple[str, str]:
        a, b = clave.split("|")
        return a, b


    # nombre -> (lista, clave, etiqueta, formulario, agregar, editar, estado, eliminar)
    ENTIDADES = {
        "Ciudades": (lambda: d.ciudades, lambda x: x.id, lambda x: f"{x.id} · {x.nombre}", f_ciudad, crud.agregar_ciudad,
                     crud.editar_ciudad, crud.estado_ciudad, crud.eliminar_ciudad),
        "Rutas": (lambda: d.rutas, lambda x: f"{x.origen}|{x.destino}", lambda x: f"{x.origen} ↔ {x.destino} · {x.km:.0f} km", f_ruta,
                  crud.agregar_ruta, crud.editar_ruta, lambda dd, k, a: crud.estado_ruta(dd, *par(k), a),
                  lambda dd, k: crud.eliminar_ruta(dd, *par(k))),
        "Peajes de un tramo": (lambda: d.rutas, lambda x: f"{x.origen}|{x.destino}",
                               lambda x: f"{x.origen} ↔ {x.destino} · {x.peajes} peajes", f_peajes, None,
                               lambda dd, r: crud.editar_peajes(dd, r.origen, r.destino, r.peajes, r.costo_peajes), None, None),
        "Categorías de vehículo": (lambda: d.categorias, lambda x: x.nombre, lambda x: f"{x.nombre} · {x.descripcion}", f_categoria,
                                   crud.agregar_categoria, crud.editar_categoria, crud.estado_categoria, crud.eliminar_categoria),
        "Vehículos": (lambda: d.vehiculos, lambda x: x.placa, lambda x: f"{x.placa} · {x.marca} {x.modelo}", f_vehiculo,
                      crud.agregar_vehiculo, crud.editar_vehiculo, crud.estado_vehiculo, crud.eliminar_vehiculo),
        "Conductores": (lambda: d.conductores, lambda x: x.id, lambda x: f"{x.id} · {x.nombre}", f_conductor,
                        crud.agregar_conductor, crud.editar_conductor, crud.estado_conductor, crud.eliminar_conductor),
        "Grupos": (lambda: d.grupos, lambda x: x.id, lambda x: f"{x.id} · {x.nombre}", f_grupo,
                   crud.agregar_grupo, crud.editar_grupo, crud.estado_grupo, crud.eliminar_grupo),
        "Investigadores": (lambda: d.investigadores, lambda x: x.id, lambda x: f"{x.id} · {x.iniciales} · {x.nombre}",
                           f_investigador, crud.agregar_investigador, crud.editar_investigador, crud.estado_investigador,
                           crud.eliminar_investigador),
    }


    def aplicar(err: str, ok: str) -> None:
        if err:
            st.error(err)
        else:
            marcar_cambio(ok)
            st.rerun()


    if seccion == "Gestionar datos":
        nombre_ent = st.radio("Entidad", list(ENTIDADES), horizontal=True, label_visibility="collapsed")
        lista_f, clave_f, etiqueta_f, formulario, f_agregar, f_editar, f_estado, f_eliminar = ENTIDADES[nombre_ent]
        registros = lista_f()
        if registros:
            st.dataframe(df(registros), hide_index=True, width="stretch", height=240)
        else:
            st.info(f"No hay registros en «{nombre_ent}».")
        acciones = [a for a, f in (("Agregar", f_agregar), ("Editar", f_editar), ("Desactivar o reactivar", f_estado),
                                   ("Eliminar", f_eliminar)) if f]
        sub = st.tabs(acciones)
        for tab, accion in zip(sub, acciones):
            with tab:
                if accion == "Agregar":
                    nuevo = formulario(None, f"agregar_{nombre_ent}")
                    if nuevo:
                        aplicar(f_agregar(d, nuevo), f"{nombre_ent}: registro agregado")
                    continue
                if not registros:
                    st.caption("Nada que seleccionar todavía.")
                    continue
                claves = {clave_f(x): x for x in registros}
                sel = st.selectbox("Registro", list(claves), format_func=lambda k: etiqueta_f(claves[k]), key=f"sel_{accion}_{nombre_ent}")
                x = claves[sel]
                if accion == "Editar":
                    nuevo = formulario(x, f"editar_{nombre_ent}_{sel}")
                    if nuevo:
                        aplicar(f_editar(d, nuevo), f"{nombre_ent}: registro actualizado")
                elif accion == "Desactivar o reactivar":
                    texto = "Reactivar" if not x.activo else "Desactivar"
                    st.write(f"Estado actual: **{'activo' if x.activo else 'inactivo'}**")
                    if st.button(texto, key=f"estado_{nombre_ent}_{sel}"):
                        aplicar(f_estado(d, sel, not x.activo), f"{nombre_ent}: registro {'reactivado' if not x.activo else 'desactivado'}")
                elif accion == "Eliminar":
                    st.warning("Eliminar borra el registro para siempre. Si solo quieres sacarlo de uso, desactívalo.")
                    ok = st.checkbox("Sí, eliminar definitivamente", key=f"conf_{nombre_ent}_{sel}")
                    if st.button("Eliminar", disabled=not ok, key=f"elim_{nombre_ent}_{sel}"):
                        aplicar(f_eliminar(d, sel), f"{nombre_ent}: registro eliminado")


# ======================================================================
# Módulos con prefijo (por ejemplo seguimiento.posicion) y punto de entrada
# ======================================================================
tabla = types.SimpleNamespace(imprimir=imprimir)
listados = types.SimpleNamespace(pesos=pesos, horas=horas, estado=estado, listar_resumen=listar_resumen, listar_ciudades=listar_ciudades, listar_rutas=listar_rutas, listar_peajes=listar_peajes, listar_gasolineras=listar_gasolineras, listar_categorias=listar_categorias, listar_vehiculos=listar_vehiculos, listar_conductores=listar_conductores, listar_grupos=listar_grupos, listar_investigadores=listar_investigadores, listar_todo=listar_todo)
seguimiento = types.SimpleNamespace(Posicion=Posicion, Eta=Eta, Candidato=Candidato, _ciudad=_ciudad, _redondear=_redondear, posicion=posicion, calcular_eta=calcular_eta, avanzar=avanzar, mas_cercanos=mas_cercanos, formato_hora=formato_hora)
crud = types.SimpleNamespace(E=E, Error=Error, _mismo_tramo=_mismo_tramo, _en_tramo=_en_tramo, _ciudad_activa=_ciudad_activa, _tramo_activo=_tramo_activo, _val_ciudad=_val_ciudad, _val_ruta=_val_ruta, _val_categoria=_val_categoria, _val_vehiculo=_val_vehiculo, _val_conductor=_val_conductor, _val_grupo=_val_grupo, _val_investigador=_val_investigador, Validador=Validador, _agregar=_agregar, _editar=_editar, _estado=_estado, _eliminar=_eliminar, _sin_dependencias=_sin_dependencias, agregar_ciudad=agregar_ciudad, editar_ciudad=editar_ciudad, _conductores_en_ciudad=_conductores_en_ciudad, estado_ciudad=estado_ciudad, eliminar_ciudad=eliminar_ciudad, agregar_ruta=agregar_ruta, editar_ruta=editar_ruta, estado_ruta=estado_ruta, eliminar_ruta=eliminar_ruta, editar_peajes=editar_peajes, agregar_categoria=agregar_categoria, editar_categoria=editar_categoria, estado_categoria=estado_categoria, eliminar_categoria=eliminar_categoria, agregar_vehiculo=agregar_vehiculo, editar_vehiculo=editar_vehiculo, estado_vehiculo=estado_vehiculo, eliminar_vehiculo=eliminar_vehiculo, agregar_conductor=agregar_conductor, editar_conductor=editar_conductor, estado_conductor=estado_conductor, eliminar_conductor=eliminar_conductor, agregar_grupo=agregar_grupo, editar_grupo=editar_grupo, estado_grupo=estado_grupo, eliminar_grupo=eliminar_grupo, agregar_investigador=agregar_investigador, editar_investigador=editar_investigador, estado_investigador=estado_investigador, eliminar_investigador=eliminar_investigador, _siguiente=_siguiente, siguiente_id_grupo=siguiente_id_grupo, siguiente_id_investigador=siguiente_id_investigador, siguiente_id_conductor=siguiente_id_conductor)


def _en_streamlit() -> bool:
    os.environ.setdefault("STREAMLIT_LOGGER_LEVEL", "error")      # sin avisos de streamlit al abrir la ventana normal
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
