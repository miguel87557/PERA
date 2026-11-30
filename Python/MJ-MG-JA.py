"""PERA - Programa Estadístico de Rutas de Automóviles.
Universidad Popular del Cesar - Estructura de datos - Parcial 3
Autores: MJ, MG, JA

Programa en Python. Al ejecutarlo se abre la ventana de la interfaz (Tkinter, no hay que instalar nada):
  python MJ-MG-JA.py                   ventana: pregunta si cargar los datos reales o iniciar vacío
  python MJ-MG-JA.py A                 ventana con los datos reales (B = sistema vacío)
  python MJ-MG-JA.py --consola         menú de consola, sin ventana
  streamlit run MJ-MG-JA.py            dashboard web opcional (necesita: pip install -r requirements.txt)
Para ver el mapa de Colombia (Folium, se abre en el navegador):  pip install folium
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
import socketserver
import sys
import tempfile
import threading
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

class PestanaOptima(ttk.Frame if tk else object):
    titulo = "Rutas óptimas"

    def __init__(self, app: "App") -> None:
        super().__init__(app.cuaderno, padding=8)
        self.app = app
        sup = ttk.Frame(self)
        sup.pack(fill="x")
        self.origen, self.destino, self.vehiculo = tk.StringVar(), tk.StringVar(), tk.StringVar()
        ttk.Label(sup, text="Origen:").grid(row=0, column=0, padx=(8, 3), pady=4)
        self.c_origen = ttk.Combobox(sup, textvariable=self.origen, state="readonly", width=22)
        self.c_origen.grid(row=0, column=1)
        ttk.Label(sup, text="Destino:").grid(row=0, column=2, padx=(12, 3))
        self.c_destino = ttk.Combobox(sup, textvariable=self.destino, state="readonly", width=22)
        self.c_destino.grid(row=0, column=3)
        ttk.Label(sup, text="Vehículo:").grid(row=0, column=4, padx=(12, 3))
        self.c_vehiculo = ttk.Combobox(sup, textvariable=self.vehiculo, state="readonly", width=38)
        self.c_vehiculo.grid(row=0, column=5)
        ttk.Button(sup, text="Calcular", command=self.calcular).grid(row=0, column=6, padx=12)
        ttk.Button(sup, text="Ver mapa de las rutas", command=self.ver_mapa).grid(row=0, column=7)

        cols = ["Criterio", "Km", "Tiempo", "Peajes", "Costo peajes", "Combustible", "Total COP", "Ruta"]
        self.tabla = ttk.Treeview(self, columns=cols, show="headings", height=4, selectmode="none")
        for c, a in zip(cols, (110, 60, 90, 60, 100, 100, 100, 420)):
            self.tabla.heading(c, text=c)
            self.tabla.column(c, width=a, anchor="center" if c != "Ruta" else "w")
        self.tabla.pack(fill="x", pady=8)
        ttk.Label(self, text="Recomendaciones", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        self.texto = tk.Text(self, height=12, wrap="word", state="disabled", relief="flat", background="#f4f4f4",
                             font=("Segoe UI", 10), spacing3=4, padx=8, pady=8)
        self.texto.pack(fill="both", expand=True, pady=(4, 0))
        self.analisis = None

    def _nombre(self, id_: str) -> str:
        return next((c.nombre for c in self.app.d.ciudades if c.id == id_), id_)

    def refrescar(self) -> None:
        ciudades = [f"{c.id} - {c.nombre}" for c in self.app.d.ciudades if c.activo]
        self.c_origen["values"] = ciudades
        self.c_destino["values"] = ciudades
        self.c_vehiculo["values"] = [f"{v.placa} · {v.marca} {v.modelo} ({v.categoria})" for v in self.app.d.vehiculos if v.activo]
        for var, valores, por_defecto in ((self.origen, ciudades, "BOG"), (self.destino, ciudades, "PEI"), (self.vehiculo, self.c_vehiculo["values"], "")):
            if var.get() not in valores:
                var.set(next((v for v in valores if v.startswith(por_defecto)), valores[0] if valores else ""))

    def calcular(self) -> None:
        if not self.app.fav.hay():
            return self.app.avisar("Elige tu gasolinera favorita (arriba): el combustible se calcula solo con su precio.", True)
        try:
            o, t = self.origen.get().split(" - ")[0], self.destino.get().split(" - ")[0]
            v = buscar_vehiculo(self.app.d, self.vehiculo.get().split(" · ")[0])
            if v is None:
                raise ValueError("Elige un vehículo activo.")
            a = analizar(self.app.d, o, t, v, self.app.fav)
        except ValueError as e:
            return self.app.avisar(str(e), True)
        self.analisis = a
        self.tabla.delete(*self.tabla.get_children())
        for op in (a.corta, a.rapida, a.economica):
            r = op.resumen
            self.tabla.insert("", "end", values=(op.criterio, f"{r.km:.0f}", horas(r.minutos), r.peajes, pesos(r.costo_peajes),
                                                 pesos(r.costo_combustible), pesos(r.total),
                                                 " → ".join(self._nombre(n) for n in op.camino.nodos)))
        self.texto.config(state="normal")
        self.texto.delete("1.0", "end")
        self.texto.insert("end", f"Vehículo {v.placa} ({v.categoria}, {v.combustible}) con la gasolinera {self.app.fav.marca} "
                                 f"a {pesos(self.app.fav.precio_galon(self.app.d, v))} por galón.\n\n")
        for s in a.alertas:
            self.texto.insert("end", f"•  {s}\n\n")
        self.texto.config(state="disabled")
        self.app.mensaje(f"Ruta calculada: {self._nombre(o)} → {self._nombre(t)}")

    def ver_mapa(self) -> None:
        if self.analisis is None:
            return self.app.avisar("Primero calcula una ruta.", True)
        self.app.abrir_mapa(self.analisis)


# ===================================================================== seguimiento de conductores

class PestanaSeguimiento(ttk.Frame if tk else object):
    titulo = "Conductores en ruta"

    def __init__(self, app: "App") -> None:
        super().__init__(app.cuaderno, padding=8)
        self.app = app
        sup = ttk.Frame(self)
        sup.pack(fill="x")
        self.hora = ttk.Label(sup, font=("Segoe UI", 10, "bold"))
        self.hora.grid(row=0, column=0, columnspan=3, sticky="w", padx=8, pady=4)
        ttk.Label(sup, text="Minutos por paso:").grid(row=1, column=0, padx=(8, 3))
        self.paso = ttk.Entry(sup, width=6)
        self.paso.insert(0, "30")
        self.paso.grid(row=1, column=1)
        ttk.Button(sup, text="Avanzar", command=self.avanzar).grid(row=1, column=2, padx=8)
        self.vivo = tk.BooleanVar(value=False)
        ttk.Checkbutton(sup, text="En vivo (cada 2 s)", variable=self.vivo, command=self._alternar_vivo).grid(row=1, column=3, padx=8)
        ttk.Label(sup, text="ETA hacia:").grid(row=1, column=4, padx=(20, 3))
        self.destino = tk.StringVar()
        self.c_destino = ttk.Combobox(sup, textvariable=self.destino, state="readonly", width=24)
        self.c_destino.grid(row=1, column=5)
        ttk.Button(sup, text="Calcular ETA", command=self.refrescar).grid(row=1, column=6, padx=8)
        ttk.Button(sup, text="Ver mapa", command=self.ver_mapa).grid(row=1, column=7)

        cols = ["Id", "Conductor", "Placa", "Estado", "Dónde está", "Latitud", "Longitud", "ETA", "Llega"]
        self.tabla = ttk.Treeview(self, columns=cols, show="headings", selectmode="none")
        for c, a in zip(cols, (50, 150, 70, 90, 220, 80, 80, 110, 100)):
            self.tabla.heading(c, text=c)
            self.tabla.column(c, width=a, anchor="center")
        self.tabla.pack(fill="both", expand=True, pady=8)
        self.cercano = ttk.Label(self, text="", font=("Segoe UI", 10))
        self.cercano.pack(anchor="w")

    def _destino_id(self) -> str:
        return self.destino.get().split(" - ")[0] if self.destino.get() else ""

    def refrescar(self) -> None:
        d, ahora = self.app.d, self.app.ahora
        ciudades = [f"{c.id} - {c.nombre}" for c in d.ciudades if c.activo]
        self.c_destino["values"] = [""] + ciudades
        self.hora.config(text=f"Hora simulada: {seguimiento.formato_hora(ahora)}")
        dest = self._destino_id()
        self.tabla.delete(*self.tabla.get_children())
        for c in d.conductores:
            if not c.activo:
                continue
            p = seguimiento.posicion(d, c)
            eta, llega = "", ""
            if dest:
                e = seguimiento.calcular_eta(d, c, dest, ahora)
                eta, llega = (horas(e.minutos), seguimiento.formato_hora(e.llegada)) if e.ok else (e.error, "")
            self.tabla.insert("", "end", values=(c.id, c.nombre, c.placa, c.estado, p.texto if p.ok else "sin ubicación",
                                                 f"{p.lat:.4f}" if p.ok else "", f"{p.lon:.4f}" if p.ok else "", eta, llega))
        texto = ""
        if dest:
            cerca = seguimiento.mas_cercanos(d, dest, ahora)
            if cerca:
                m = cerca[0]
                texto = (f"Conductor más cercano a {dest}: {m.conductor.nombre} "
                         f"({horas(m.eta.minutos)}, llega {seguimiento.formato_hora(m.eta.llegada)}).")
        self.cercano.config(text=texto)

    def avanzar(self, silencioso: bool = False) -> None:
        try:
            minutos = int(_num(self.paso.get(), "Minutos por paso"))
            if not 1 <= minutos <= 1440:
                raise ValueError("Los minutos por paso deben estar entre 1 y 1440.")
        except ValueError as e:
            self.vivo.set(False)
            return self.app.avisar(str(e), True)
        llegadas = seguimiento.avanzar(self.app.d, minutos)
        self.app.ahora += timedelta(minutes=minutos)
        self.app.modificado = True
        self.app.refrescar_todo()
        if llegadas:
            self.app.mensaje("  |  ".join(llegadas))

    def _alternar_vivo(self) -> None:
        if self.vivo.get():
            self._tick()

    def _tick(self) -> None:
        if self.vivo.get():
            self.avanzar(True)
            self.after(2000, self._tick)

    def ver_mapa(self) -> None:
        self.app.abrir_mapa(None, self._destino_id() or None)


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

class PestanaMapa(ttk.Frame if tk else object):
    titulo = "Mapa"

    def __init__(self, app: "App") -> None:
        super().__init__(app.cuaderno, padding=16)
        self.app = app
        ttk.Label(self, text="Mapa de Colombia (Folium)", font=("Segoe UI", 12, "bold")).pack(anchor="w")
        ttk.Label(self, justify="left", wraplength=800, text=(
            "Se abre en el navegador. Muestra las ciudades, la red de rutas y la posición de los conductores. "
            "Las líneas unen las ciudades en línea recta: muestran la conexión, no el trazado exacto de la carretera.\n"
            "Para ver las tres rutas óptimas, calcula una en la pestaña «Rutas óptimas» y usa «Ver mapa de las rutas».\n"
            "El mapa necesita conexión a internet para cargar el fondo, y la librería folium (pip install folium).")
        ).pack(anchor="w", pady=10)
        ttk.Button(self, text="Abrir el mapa de la red y los conductores", command=lambda: app.abrir_mapa()).pack(anchor="w")

    def refrescar(self) -> None:
        pass


class PestanaPersistencia(ttk.Frame if tk else object):
    titulo = "Persistencia"

    def __init__(self, app: "App") -> None:
        super().__init__(app.cuaderno, padding=16)
        self.app = app
        ttk.Label(self, text="Persistencia de los datos", font=("Segoe UI", 12, "bold")).pack(anchor="w")
        ttk.Label(self, justify="left", wraplength=800, text=(
            "Los datos se guardan en archivos CSV (uno por entidad) dentro de una carpeta. Al abrir el programa se elige entre "
            "cargar los datos reales de esa carpeta o empezar vacío.")).pack(anchor="w", pady=8)
        self.carpeta = ttk.Label(self, font=("Segoe UI", 10))
        self.carpeta.pack(anchor="w", pady=4)
        fila = ttk.Frame(self)
        fila.pack(anchor="w", pady=8)
        ttk.Button(fila, text="Guardar en archivo", command=app.guardar).pack(side="left", padx=4)
        ttk.Button(fila, text="Cargar desde archivo", command=app.cargar_desde_dialogo).pack(side="left", padx=4)
        ttk.Button(fila, text="Iniciar vacío", command=app.iniciar_vacio).pack(side="left", padx=4)
        ttk.Button(fila, text="Exportar identificación de los estudiantes (.txt)", command=app.exportar).pack(side="left", padx=4)

    def refrescar(self) -> None:
        self.carpeta.config(text=f"Carpeta de datos: {self.app.carpeta}")


# ===================================================================== ventana principal

class App(tk.Tk if tk else object):
    def __init__(self, datos: Datos, carpeta: Path) -> None:
        super().__init__()
        self.title("PERA - Programa Estadístico de Rutas de Automóviles - Universidad Popular del Cesar")
        self.geometry("1180x740")
        self.minsize(960, 600)
        self.d = datos
        self.carpeta = Path(carpeta)
        self.fav = GasolineraFavorita()
        cargar_favorita(self.d, self.fav, self.carpeta)
        self.modificado = False
        self.ahora = datetime.now().replace(second=0, microsecond=0)

        sup = ttk.Frame(self, padding=(10, 8, 10, 0))
        sup.pack(fill="x")
        ttk.Label(sup, text="Gasolinera favorita:").pack(side="left")
        self.var_fav = tk.StringVar()
        self.c_fav = ttk.Combobox(sup, textvariable=self.var_fav, state="readonly", width=16)
        self.c_fav.pack(side="left", padx=6)
        self.c_fav.bind("<<ComboboxSelected>>", lambda _e: self.elegir_favorita())
        ttk.Label(sup, text="El combustible se calcula solo con el precio de esta gasolinera.", foreground="#666666").pack(side="left", padx=8)

        self.cuaderno = ttk.Notebook(self)
        self.cuaderno.pack(fill="both", expand=True, padx=10, pady=8)
        clases = (PestanaCiudades, PestanaRutas, PestanaPeajes, PestanaCategorias, PestanaVehiculos, PestanaConductores,
                  PestanaGrupos, PestanaInvestigadores, PestanaOptima, PestanaSeguimiento, PestanaEstadisticas, PestanaMapa,
                  PestanaPersistencia)
        self.pestanas = [c(self) for c in clases]
        for p in self.pestanas:
            self.cuaderno.add(p, text=p.titulo)
        self.barra = ttk.Label(self, text="Listo.", relief="sunken", anchor="w", padding=(8, 2))
        self.barra.pack(fill="x", side="bottom")
        self.protocol("WM_DELETE_WINDOW", self.cerrar)
        self.refrescar_todo()

    # ---- mensajes (las pruebas reemplazan avisar y confirmar para no abrir ventanas)
    def mensaje(self, texto: str) -> None:
        self.barra.config(text=texto)

    def avisar(self, texto: str, error: bool = False) -> None:
        if error:
            messagebox.showerror("PERA", texto, parent=self)
        else:
            messagebox.showinfo("PERA", texto, parent=self)

    def confirmar(self, texto: str) -> bool:
        return messagebox.askyesno("PERA", texto, parent=self)

    # ---- datos
    def refrescar_todo(self) -> None:
        marcas = [g.marca for g in self.d.gasolineras if g.activo]
        self.c_fav["values"] = marcas
        self.var_fav.set(self.fav.marca if self.fav.hay() and self.fav.marca in marcas else "")
        for p in self.pestanas:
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
            self.mensaje(f"Gasolinera favorita: {self.fav.marca}. Todo el combustible se calcula con su precio.")

    def guardar(self) -> bool:
        try:
            guardar_datos(self.d, self.carpeta)
        except OSError as e:
            self.avisar(f"No se pudo guardar: {e}", True)
            return False
        self.modificado = False
        self.mensaje(f"Datos guardados en {self.carpeta}")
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
        self.mensaje(f"Datos cargados desde {self.carpeta}")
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
            self.mensaje("Sistema vacío. Agrega datos en las pestañas de gestión.")

    def exportar(self) -> None:
        ruta = self.carpeta / "identificacion_estudiantes.txt"
        try:
            exportar_identificacion(self.d, ruta)
        except OSError as e:
            return self.avisar(f"No se pudo exportar: {e}", True)
        self.mensaje(f"Identificación guardada en {ruta}")

    def abrir_mapa(self, analisis=None, destino: str | None = None) -> None:
        try:
            webbrowser.open(publicar_mapa(construir_mapa(self.d, analisis, self.ahora, destino)))
        except RuntimeError as e:
            self.avisar(str(e), True)

    def cerrar(self) -> None:
        if self.modificado:
            r = messagebox.askyesnocancel("PERA", "Hay cambios sin guardar. ¿Guardarlos antes de salir?", parent=self)
            if r is None or (r and not self.guardar()):
                return
        self.destroy()


# ===================================================================== arranque

def elegir_modo() -> str | None:
    """Ventana inicial: cargar los datos reales o empezar con el sistema vacío."""
    raiz = tk.Tk()
    raiz.title("PERA")
    raiz.resizable(False, False)
    resultado: dict[str, str | None] = {"modo": None}

    def elegir(modo: str) -> None:
        resultado["modo"] = modo
        raiz.destroy()

    marco = ttk.Frame(raiz, padding=24)
    marco.pack()
    ttk.Label(marco, text="PERA", font=("Segoe UI", 20, "bold")).pack()
    ttk.Label(marco, text="Programa Estadístico de Rutas de Automóviles\nUniversidad Popular del Cesar", justify="center").pack(pady=(0, 14))
    ttk.Label(marco, text="¿Cómo quieres empezar?").pack(pady=(0, 8))
    ttk.Button(marco, text="Cargar los datos reales de Colombia", width=36, command=lambda: elegir("A")).pack(pady=3)
    ttk.Button(marco, text="Iniciar el sistema vacío", width=36, command=lambda: elegir("B")).pack(pady=3)
    ttk.Button(marco, text="Salir", width=36, command=raiz.destroy).pack(pady=(3, 0))
    raiz.update_idletasks()
    raiz.geometry(f"+{(raiz.winfo_screenwidth() - raiz.winfo_width()) // 2}+{(raiz.winfo_screenheight() - raiz.winfo_height()) // 3}")
    raiz.mainloop()
    return resultado["modo"]


def abrir_interfaz(args: list[str], carpeta_por_defecto: Path) -> int:
    """args: [A|B] [carpeta]. Sin A o B se muestra la ventana inicial."""
    if tk is None:
        print("Esta instalación de Python no incluye Tkinter. Usa el menú de consola:  python MJ-MG-JA.py --consola")
        return 1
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
    app.mensaje("Datos reales cargados." if modo == "A" else "Sistema vacío: agrega datos en las pestañas de gestión.")
    if avisos:
        app.avisar("Algunas filas se omitieron:\n" + "\n".join(avisos[:10]))
    app.mainloop()
    return 0


# ======================================================================
# Módulo: main
# ======================================================================
CARPETA_DATA = Path(__file__).resolve().parent / "data"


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
