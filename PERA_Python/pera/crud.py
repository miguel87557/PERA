"""Lógica del CRUD con validación. Cada función devuelve "" si salió bien o el mensaje de error.

- agregar_*: valida y agrega.
- editar_*: reemplaza el registro con la misma clave (la clave no cambia; `activo` se conserva).
- estado_*: desactiva (borrado lógico) o reactiva; no deja desactivar si algo activo depende de él.
- eliminar_*: borrado físico; no deja eliminar si algo lo referencia (se sugiere desactivar).
"""
from __future__ import annotations

import re
from dataclasses import replace
from typing import Callable, TypeVar

from .modelos import Categoria, Ciudad, Conductor, Datos, Grupo, Investigador, Ruta, Vehiculo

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
