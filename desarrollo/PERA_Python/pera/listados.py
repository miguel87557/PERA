"""Formatos y tablas ASCII de cada entidad."""
from __future__ import annotations

from . import tabla
from .modelos import Datos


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
