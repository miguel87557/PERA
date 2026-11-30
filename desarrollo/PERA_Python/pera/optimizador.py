"""Compara ruta más corta, más rápida y más económica, y genera alertas y recomendaciones."""
from __future__ import annotations

from dataclasses import dataclass, field

from .grafo import Camino, dijkstra, grafo_distancia, grafo_tiempo
from .listados import horas, pesos
from .modelos import Datos, Vehiculo
from .viaje import GasolineraFavorita, Resumen, evaluar, factor_peaje, grafo_economico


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
