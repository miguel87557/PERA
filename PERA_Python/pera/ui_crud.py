"""Menú interactivo del CRUD. `menu_crud` devuelve True si algo cambió."""
from __future__ import annotations

from typing import Callable

from . import crud, listados
from .modelos import Categoria, Ciudad, Conductor, Datos, Grupo, Investigador, Ruta, Vehiculo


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
