"""PERA - Programa Estadístico de Rutas de Automóviles.
Universidad Popular del Cesar - Estructura de datos - Parcial 3
Autores: MJ, MG, JA

Programa en Python. Al ejecutarlo se abre la ventana de la interfaz (Tkinter, no hay que instalar nada):
  python MJ-MG-JA.py                   ventana: pregunta si cargar los datos reales o iniciar vacío
  python MJ-MG-JA.py A                 ventana con los datos reales (B = sistema vacío)
  python MJ-MG-JA.py --consola         menú de consola, sin ventana
  streamlit run MJ-MG-JA.py            dashboard web opcional (necesita: pip install -r requirements.txt)
El mapa de Colombia se dibuja dentro de la ventana (no necesita internet ni navegador).
Folium solo se usa en el dashboard web opcional (streamlit).
Los datos se leen y se guardan en la carpeta data/ (archivos CSV), junto a este archivo.
Este archivo reúne los módulos del proyecto en uno solo; se genera con tools/generar_entrega.py.
"""
from __future__ import annotations

import csv
import functools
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
from dataclasses import dataclass
from dataclasses import dataclass, field
from dataclasses import replace
from datetime import datetime
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable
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
except ImportError:  # Python sin Tk: la consola sigue funcionando
    tk = None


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


def _estado(activo: bool) -> str:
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
    def fila(self, o): return (o.id, o.nombre, o.departamento, f"{o.lat:.4f}", f"{o.lon:.4f}", _estado(o.activo))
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
    def fila(self, o): return (o.origen, o.destino, f"{o.km:g}", horas(o.minutos), o.peajes, pesos(o.costo_peajes), _estado(o.activo))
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
    def fila(self, o): return (o.origen, o.destino, o.peajes, pesos(o.costo_peajes), _estado(o.activo))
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
    def fila(self, o): return (o.nombre, o.descripcion, o.categoria_peaje, f"{o.factor_peaje:.2f}", _estado(o.activo))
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
    def fila(self, o): return (o.placa, f"{o.marca} {o.modelo}", o.anio, o.categoria, f"{o.km_por_galon:g}", o.combustible, _estado(o.activo))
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
        return (o.id, o.nombre, o.documento, o.placa, p.texto if p.ok else "sin ubicación", o.estado, _estado(o.activo))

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
    def fila(self, o): return (o.id, o.nombre, o.curso, _estado(o.activo))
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
    def fila(self, o): return (o.id, o.nombre, o.iniciales, o.grupo, _estado(o.activo))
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

class Boton(tk.Canvas):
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


class Etiqueta(tk.Canvas):
    """Pastilla de color (chip) con texto corto."""

    def __init__(self, master, texto: str, color: str, fondo: str = T.TARJETA, tam: float = 11) -> None:
        f = F(tam, True)
        w = tkfont.Font(font=f).measure(texto) + px(16)
        h = px(tam + 10)
        super().__init__(master, width=w, height=h, bg=fondo, highlightthickness=0, bd=0)
        rrect(self, 0, 0, w - 1, h - 1, h / 2, fill=mezclar(color, "#FFFFFF", .86), outline="")
        self.create_text(w / 2, h / 2, text=texto, fill=oscuro(color), font=f)


class Desplazable(tk.Frame):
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


class CiudadBox(ttk.Combobox):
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


class Segmentado(tk.Canvas):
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


class Toast(tk.Canvas):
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

class MapaCanvas(tk.Canvas):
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


class PaginaViaje(tk.Frame):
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


class PaginaConductores(tk.Frame):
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


class PaginaMapa(tk.Frame):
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


class PaginaDatos(tk.Frame):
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


class PaginaEstadisticas(tk.Frame):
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


class PaginaArchivo(tk.Frame):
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


class ItemNav(tk.Canvas):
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


class App(tk.Tk):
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


def abrir_interfaz(args: list[str], carpeta_por_defecto: Path) -> int:
    """args: [A|B] [carpeta]. Sin A o B se muestra la pantalla de bienvenida."""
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
