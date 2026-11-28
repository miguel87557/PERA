"""PERA - Programa Estadístico de Rutas de Automóviles.
Universidad Popular del Cesar - Estructura de datos - Parcial 3
Autores: MG, MJ, JA

Programa en Python con dos formas de uso:
  python MG-MJ-JA.py              menú de consola (pregunta si cargar los datos reales o iniciar vacío)
  streamlit run MG-MJ-JA.py       dashboard web con estadísticas, histogramas, barras y mapa de Colombia (Folium)
El dashboard necesita:  pip install -r requirements.txt   (streamlit, plotly, folium, pandas)
Los datos se leen y se guardan en la carpeta data/ (archivos CSV), junto a este archivo.
Este archivo reúne los módulos del proyecto en uno solo; se genera con tools/generar_entrega.py.
"""
from __future__ import annotations

import csv
import heapq
import math
import os
import re
import sys
import types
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
except ImportError:  # sin folium solo falta el mapa del dashboard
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
# Dashboard web (se abre con: streamlit run MG-MJ-JA.py)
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
