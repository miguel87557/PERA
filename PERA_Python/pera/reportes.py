"""Datos para los reportes estadísticos (la presentación la hace main.py o el dashboard).
Solo cuentan los registros activos."""
from __future__ import annotations

from dataclasses import dataclass

from .estadistica import describir
from .modelos import Datos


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
