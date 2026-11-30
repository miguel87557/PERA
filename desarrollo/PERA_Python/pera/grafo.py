"""Grafo ponderado con listas de adyacencia (estructura propia) y Dijkstra."""
from __future__ import annotations

import heapq
from dataclasses import dataclass, field
from typing import Callable

from .modelos import Datos, Ruta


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
