"""Entidades de PERA. `activo` es el borrado lógico (False = desactivado, no se elimina)."""
from __future__ import annotations

from dataclasses import dataclass, field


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
