"""Estadística descriptiva. Mismas reglas que PERA_CPP: cuartiles por interpolación lineal
(como QUARTILE.INC de Excel) y desviación estándar muestral (n - 1)."""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass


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
