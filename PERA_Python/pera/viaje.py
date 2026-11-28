"""Gasolinera favorita y costos de viaje.

El costo de combustible se calcula SOLO con el precio de la gasolinera favorita.
Sin favorita elegida, los cálculos de combustible se rechazan (ValueError).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .grafo import Camino, Grafo, construir_grafo
from .modelos import Datos, Ruta, Vehiculo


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
