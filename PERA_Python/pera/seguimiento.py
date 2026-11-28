"""Ubicación de conductores, ETA y simulación del paso del tiempo."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .grafo import dijkstra, grafo_tiempo
from .modelos import Conductor, Datos
from .viaje import buscar_ruta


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
