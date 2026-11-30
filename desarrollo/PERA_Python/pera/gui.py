"""Interfaz de escritorio de PERA con Tkinter (viene con Python, no hay que instalar nada).

Al ejecutar el programa se abre una ventana con pestañas: gestión de datos (ciudades, rutas, peajes, categorías,
vehículos, conductores, grupos e investigadores), rutas óptimas, seguimiento de conductores, estadísticas con
histogramas y diagramas de barras, mapa de Colombia (Folium, se abre en el navegador) y persistencia.
"""
from __future__ import annotations

import functools
import http.server
import math
import socketserver
import tempfile
import threading
import webbrowser
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
except ImportError:  # Python sin Tk: la consola sigue funcionando
    tk = None

from . import crud, listados, seguimiento
from .datos import cargar_datos, datos_vacios, exportar_identificacion, guardar_datos
from .estadistica import describir, frecuencias, histograma
from .listados import horas, pesos
from .mapa import construir_mapa
from .modelos import Categoria, Ciudad, Conductor, Datos, Grupo, Investigador, Ruta, Vehiculo
from .optimizador import analizar
from .reportes import categorias, tabla_descriptiva, variables
from .viaje import GasolineraFavorita, buscar_vehiculo, cargar_favorita, guardar_favorita

AZUL, NARANJA = "#2a78d6", "#eb6834"
ESTADOS_CONDUCTOR = ["disponible", "en_ruta", "descanso"]
TIPOS_PEAJE = ["I", "II", "III", "IV", "V", "VI", "VII"]
COMBUSTIBLES = ["corriente", "extra", "acpm"]


class _ManejadorMapa(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args) -> None:  # sin mensajes en la consola
        pass


_servidor_mapa = None


def publicar_mapa(mapa) -> str:
    """Guarda el mapa de Folium y lo sirve por un servidor local; devuelve la dirección para abrirlo en el navegador.

    Un archivo abierto directamente (file://) no envía la cabecera Referer y OpenStreetMap bloquea sus teselas
    ("403 Access blocked"); por http://127.0.0.1 el fondo del mapa carga bien."""
    global _servidor_mapa
    carpeta = Path(tempfile.gettempdir()) / "pera_mapa"
    carpeta.mkdir(exist_ok=True)
    mapa.save(str(carpeta / "pera_mapa.html"))
    if _servidor_mapa is None:
        manejador = functools.partial(_ManejadorMapa, directory=str(carpeta))
        _servidor_mapa = socketserver.ThreadingTCPServer(("127.0.0.1", 0), manejador)
        _servidor_mapa.daemon_threads = True
        threading.Thread(target=_servidor_mapa.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{_servidor_mapa.server_address[1]}/pera_mapa.html"


def _num(texto: str, etiqueta: str) -> float:
    try:
        return float(texto.strip().replace(",", "."))
    except ValueError:
        raise ValueError(f"'{etiqueta}' debe ser un número") from None


def _estado(activo: bool) -> str:
    return "activo" if activo else "inactivo"


# ===================================================================== gráficos con Canvas

def _paso_eje(maximo: float, enteros: bool) -> float:
    """Paso 'bonito' (1, 2, 2.5, 5, 10 por una potencia de 10) para unas 4 marcas del eje."""
    bruto = maximo / 4 if maximo > 0 else 1.0
    base = 10 ** math.floor(math.log10(bruto))
    paso = next(m * base for m in (1, 2, 2.5, 5, 10) if bruto <= m * base * (1 + 1e-9))
    return max(1.0, math.ceil(paso)) if enteros else paso


def dibujar_barras(canvas: "tk.Canvas", etiquetas: list[str], valores: list[float], color: str = AZUL,
                   rotulos: list[str] | None = None) -> None:
    """Diagrama de barras sencillo: ejes, rejilla suave, valor sobre cada barra y etiqueta debajo."""
    canvas.delete("all")
    w, h = max(canvas.winfo_width(), 260), max(canvas.winfo_height(), 160)
    if not valores:
        canvas.create_text(w / 2, h / 2, text="Sin datos", fill="#666666")
        return
    izq, der, arriba, abajo = 46, 12, 20, 36
    enteros = all(float(v).is_integer() for v in valores)
    paso = _paso_eje(max(valores) or 1.0, enteros)
    maximo = paso * math.ceil((max(valores) or 1.0) / paso)
    area_h = h - arriba - abajo
    for i in range(int(round(maximo / paso)) + 1):        # rejilla y marcas del eje y
        y = arriba + area_h - area_h * (i * paso) / maximo
        canvas.create_line(izq, y, w - der, y, fill="#e3e3e3")
        canvas.create_text(izq - 6, y, text=f"{i * paso:,.0f}" if enteros or paso >= 1 else f"{i * paso:g}",
                           anchor="e", fill="#555555", font=("Segoe UI", 8))
    canvas.create_line(izq, arriba, izq, arriba + area_h, fill="#999999")
    canvas.create_line(izq, arriba + area_h, w - der, arriba + area_h, fill="#999999")
    ancho = (w - izq - der) / len(valores)
    for i, (v, et) in enumerate(zip(valores, etiquetas)):
        x0 = izq + i * ancho + ancho * 0.18
        x1 = izq + (i + 1) * ancho - ancho * 0.18
        y1 = arriba + area_h
        y0 = y1 - area_h * v / maximo
        canvas.create_rectangle(x0, y0, x1, y1, fill=color, outline="")
        texto = rotulos[i] if rotulos else f"{v:g}"
        canvas.create_text((x0 + x1) / 2, y0 - 8, text=texto, fill="#333333", font=("Segoe UI", 8))
        canvas.create_text((x0 + x1) / 2, y1 + 6, text=et if len(et) <= 14 else et[:13] + "…", anchor="n",
                           fill="#333333", font=("Segoe UI", 8))


# ===================================================================== pestañas de gestión (CRUD)

class PestanaCrud(ttk.Frame if tk else object):
    """Formulario + botones + tabla. Cada entidad define sus campos y cómo convertirlos en un objeto;
    la lógica y las validaciones están en crud.py."""

    titulo = ""
    campos: list[tuple[str, str, int]] = []          # (clave, etiqueta, ancho)
    columnas: list[tuple[str, int]] = []             # (encabezado, ancho)
    solo_modificar = False

    def __init__(self, app: "App") -> None:
        super().__init__(app.cuaderno, padding=8)
        self.app = app
        self.widgets: dict[str, ttk.Entry | ttk.Combobox] = {}
        form = ttk.Frame(self)
        form.pack(fill="x")
        for i, (clave, etiqueta, ancho) in enumerate(self.campos):
            fila, col = divmod(i, 4)
            ttk.Label(form, text=etiqueta + ":").grid(row=fila, column=col * 2, sticky="e", padx=(10, 3), pady=4)
            opciones = self.opciones(clave)
            w = ttk.Entry(form, width=ancho) if opciones is None else ttk.Combobox(form, width=ancho, state="readonly", values=opciones)
            w.grid(row=fila, column=col * 2 + 1, sticky="w", pady=4)
            self.widgets[clave] = w

        botones = ttk.Frame(self)
        botones.pack(fill="x", pady=(8, 6))
        if not self.solo_modificar:
            ttk.Button(botones, text="Crear", command=self.crear).pack(side="left", padx=4)
        ttk.Button(botones, text="Modificar", command=self.modificar).pack(side="left", padx=4)
        if not self.solo_modificar:
            self.boton_estado = ttk.Button(botones, text="Desactivar", command=self.cambiar_estado)
            self.boton_estado.pack(side="left", padx=4)
            ttk.Button(botones, text="Eliminar", command=self.eliminar).pack(side="left", padx=4)
        ttk.Button(botones, text="Limpiar", command=self.limpiar).pack(side="left", padx=4)
        ttk.Button(botones, text="Guardar en archivo", command=app.guardar).pack(side="left", padx=(24, 4))
        ttk.Button(botones, text="Cargar desde archivo", command=app.cargar_desde_dialogo).pack(side="left", padx=4)

        marco = ttk.Frame(self)
        marco.pack(fill="both", expand=True)
        self.tabla = ttk.Treeview(marco, columns=[f"c{i}" for i in range(len(self.columnas))], show="headings", selectmode="browse")
        for i, (texto, ancho) in enumerate(self.columnas):
            self.tabla.heading(f"c{i}", text=texto)
            self.tabla.column(f"c{i}", width=ancho, anchor="center")
        barra = ttk.Scrollbar(marco, orient="vertical", command=self.tabla.yview)
        self.tabla.configure(yscrollcommand=barra.set)
        self.tabla.pack(side="left", fill="both", expand=True)
        barra.pack(side="right", fill="y")
        self.tabla.bind("<<TreeviewSelect>>", lambda _e: self.al_seleccionar())

    # ---- lo que define cada entidad
    def opciones(self, clave: str) -> list[str] | None:
        return None

    def registros(self) -> list:
        return []

    def clave(self, obj) -> str:
        raise NotImplementedError

    def fila(self, obj) -> tuple:
        raise NotImplementedError

    def a_form(self, obj) -> dict[str, str]:
        raise NotImplementedError

    def construir(self, v: dict[str, str], existente):
        raise NotImplementedError

    def op_agregar(self, obj) -> str:
        raise NotImplementedError

    def op_editar(self, obj) -> str:
        raise NotImplementedError

    def op_estado(self, clave: str, activo: bool) -> str:
        raise NotImplementedError

    def op_eliminar(self, clave: str) -> str:
        raise NotImplementedError

    # ---- comportamiento común
    def valores(self) -> dict[str, str]:
        return {k: w.get().strip() for k, w in self.widgets.items()}

    def poner(self, valores: dict[str, str]) -> None:
        for k, w in self.widgets.items():
            if isinstance(w, ttk.Combobox):
                w.set(valores.get(k, ""))
            else:
                w.delete(0, "end")
                w.insert(0, valores.get(k, ""))

    def seleccionado(self):
        sel = self.tabla.selection()
        if not sel:
            return None
        return next((o for o in self.registros() if self.clave(o) == sel[0]), None)

    def refrescar(self) -> None:
        previo = self.tabla.selection()
        self.tabla.delete(*self.tabla.get_children())
        for o in self.registros():
            self.tabla.insert("", "end", iid=self.clave(o), values=self.fila(o))
        for k, w in self.widgets.items():
            if isinstance(w, ttk.Combobox):
                w["values"] = self.opciones(k) or []
        if previo and self.tabla.exists(previo[0]):
            self.tabla.selection_set(previo[0])
        self.actualizar_boton_estado()

    def actualizar_boton_estado(self) -> None:
        if not self.solo_modificar:
            sel = self.seleccionado()
            self.boton_estado.config(text="Reactivar" if sel is not None and not sel.activo else "Desactivar")

    def al_seleccionar(self) -> None:
        sel = self.seleccionado()
        if sel is not None:
            self.poner(self.a_form(sel))
        self.actualizar_boton_estado()

    def limpiar(self) -> None:
        self.tabla.selection_remove(*self.tabla.selection())
        self.poner({})
        self.actualizar_boton_estado()

    def _terminar(self, error: str, ok: str) -> None:
        if error:
            self.app.avisar(error, True)
        else:
            self.app.cambio(ok)

    def crear(self) -> None:
        try:
            obj = self.construir(self.valores(), None)
        except ValueError as e:
            return self.app.avisar(str(e), True)
        self._terminar(self.op_agregar(obj), f"{self.titulo}: registro creado")

    def modificar(self) -> None:
        existente = self.seleccionado()
        if existente is None:
            return self.app.avisar("Selecciona primero un registro de la tabla.", True)
        try:
            obj = self.construir(self.valores(), existente)
        except ValueError as e:
            return self.app.avisar(str(e), True)
        self._terminar(self.op_editar(obj), f"{self.titulo}: registro modificado")

    def cambiar_estado(self) -> None:
        sel = self.seleccionado()
        if sel is None:
            return self.app.avisar("Selecciona primero un registro de la tabla.", True)
        activar = not sel.activo
        self._terminar(self.op_estado(self.clave(sel), activar),
                       f"{self.titulo}: registro {'reactivado' if activar else 'desactivado'}")

    def eliminar(self) -> None:
        sel = self.seleccionado()
        if sel is None:
            return self.app.avisar("Selecciona primero un registro de la tabla.", True)
        if self.app.confirmar(f"¿Eliminar {self.clave(sel)} para siempre?\nSi solo quieres sacarlo de uso, desactívalo."):
            self._terminar(self.op_eliminar(self.clave(sel)), f"{self.titulo}: registro eliminado")


def _ids_ciudades(app: "App") -> list[str]:
    return [c.id for c in app.d.ciudades]


class PestanaCiudades(PestanaCrud):
    titulo = "Ciudades"
    campos = [("id", "Id", 8), ("nombre", "Nombre", 20), ("departamento", "Departamento", 20), ("lat", "Latitud", 10), ("lon", "Longitud", 10)]
    columnas = [("Id", 60), ("Ciudad", 160), ("Departamento", 160), ("Latitud", 80), ("Longitud", 80), ("Estado", 80)]

    def registros(self): return self.app.d.ciudades
    def clave(self, o): return o.id
    def fila(self, o): return (o.id, o.nombre, o.departamento, f"{o.lat:.4f}", f"{o.lon:.4f}", _estado(o.activo))
    def a_form(self, o): return {"id": o.id, "nombre": o.nombre, "departamento": o.departamento, "lat": f"{o.lat}", "lon": f"{o.lon}"}

    def construir(self, v, e):
        return Ciudad(e.id if e else v["id"].upper(), v["nombre"], v["departamento"], _num(v["lat"], "Latitud"),
                      _num(v["lon"], "Longitud"), e.activo if e else True)

    def op_agregar(self, o): return crud.agregar_ciudad(self.app.d, o)
    def op_editar(self, o): return crud.editar_ciudad(self.app.d, o)
    def op_estado(self, k, a): return crud.estado_ciudad(self.app.d, k, a)
    def op_eliminar(self, k): return crud.eliminar_ciudad(self.app.d, k)


class PestanaRutas(PestanaCrud):
    titulo = "Rutas"
    campos = [("origen", "Origen", 8), ("destino", "Destino", 8), ("km", "Km", 8), ("minutos", "Minutos", 8),
              ("peajes", "Peajes", 8), ("costo", "Costo peajes (COP)", 12)]
    columnas = [("Origen", 70), ("Destino", 70), ("Km", 70), ("Tiempo", 100), ("Peajes", 70), ("Costo peajes", 110), ("Estado", 80)]

    def opciones(self, clave): return _ids_ciudades(self.app) if clave in ("origen", "destino") else None
    def registros(self): return self.app.d.rutas
    def clave(self, o): return f"{o.origen}|{o.destino}"
    def fila(self, o): return (o.origen, o.destino, f"{o.km:g}", horas(o.minutos), o.peajes, pesos(o.costo_peajes), _estado(o.activo))
    def a_form(self, o): return {"origen": o.origen, "destino": o.destino, "km": f"{o.km:g}", "minutos": str(o.minutos),
                                 "peajes": str(o.peajes), "costo": str(o.costo_peajes)}

    def construir(self, v, e):
        return Ruta(e.origen if e else v["origen"], e.destino if e else v["destino"], _num(v["km"], "Km"),
                    int(_num(v["minutos"], "Minutos")), int(_num(v["peajes"] or "0", "Peajes")),
                    int(_num(v["costo"] or "0", "Costo de peajes")), e.activo if e else True)

    def op_agregar(self, o): return crud.agregar_ruta(self.app.d, o)
    def op_editar(self, o): return crud.editar_ruta(self.app.d, o)
    def op_estado(self, k, a): return crud.estado_ruta(self.app.d, *k.split("|"), a)
    def op_eliminar(self, k): return crud.eliminar_ruta(self.app.d, *k.split("|"))


class PestanaPeajes(PestanaRutas):
    """Peajes de cada tramo (cantidad y costo total para categoría I). Solo se modifican, no se crean aquí."""
    titulo = "Peajes"
    campos = [("origen", "Origen", 8), ("destino", "Destino", 8), ("peajes", "Peajes", 8), ("costo", "Costo peajes (COP)", 12)]
    columnas = [("Origen", 80), ("Destino", 80), ("Peajes", 80), ("Costo total", 130), ("Estado", 80)]
    solo_modificar = True

    def opciones(self, clave): return None
    def fila(self, o): return (o.origen, o.destino, o.peajes, pesos(o.costo_peajes), _estado(o.activo))
    def a_form(self, o): return {"origen": o.origen, "destino": o.destino, "peajes": str(o.peajes), "costo": str(o.costo_peajes)}

    def construir(self, v, e):
        if e is None:
            raise ValueError("Selecciona primero un tramo de la tabla.")
        return Ruta(e.origen, e.destino, e.km, e.minutos, int(_num(v["peajes"] or "0", "Peajes")),
                    int(_num(v["costo"] or "0", "Costo de peajes")), e.activo)

    def op_editar(self, o): return crud.editar_peajes(self.app.d, o.origen, o.destino, o.peajes, o.costo_peajes)


class PestanaCategorias(PestanaCrud):
    titulo = "Categorías"
    campos = [("nombre", "Nombre", 14), ("descripcion", "Descripción", 22), ("tipo", "Categoría de peaje", 8), ("factor", "Factor de peaje", 8)]
    columnas = [("Categoría", 120), ("Descripción", 220), ("Peaje", 70), ("Factor", 70), ("Estado", 80)]

    def opciones(self, clave): return TIPOS_PEAJE if clave == "tipo" else None
    def registros(self): return self.app.d.categorias
    def clave(self, o): return o.nombre
    def fila(self, o): return (o.nombre, o.descripcion, o.categoria_peaje, f"{o.factor_peaje:.2f}", _estado(o.activo))
    def a_form(self, o): return {"nombre": o.nombre, "descripcion": o.descripcion, "tipo": o.categoria_peaje, "factor": f"{o.factor_peaje}"}

    def construir(self, v, e):
        return Categoria(e.nombre if e else v["nombre"].upper(), v["descripcion"], v["tipo"],
                         _num(v["factor"], "Factor de peaje"), e.activo if e else True)

    def op_agregar(self, o): return crud.agregar_categoria(self.app.d, o)
    def op_editar(self, o): return crud.editar_categoria(self.app.d, o)
    def op_estado(self, k, a): return crud.estado_categoria(self.app.d, k, a)
    def op_eliminar(self, k): return crud.eliminar_categoria(self.app.d, k)


class PestanaVehiculos(PestanaCrud):
    titulo = "Vehículos"
    campos = [("placa", "Placa", 9), ("marca", "Marca", 12), ("modelo", "Modelo", 12), ("anio", "Año", 6),
              ("categoria", "Categoría", 12), ("kmgal", "Km por galón", 8), ("combustible", "Combustible", 10)]
    columnas = [("Placa", 80), ("Vehículo", 170), ("Año", 60), ("Categoría", 100), ("Km/gal", 70), ("Combustible", 90), ("Estado", 80)]

    def opciones(self, clave):
        return [c.nombre for c in self.app.d.categorias] if clave == "categoria" else COMBUSTIBLES if clave == "combustible" else None

    def registros(self): return self.app.d.vehiculos
    def clave(self, o): return o.placa
    def fila(self, o): return (o.placa, f"{o.marca} {o.modelo}", o.anio, o.categoria, f"{o.km_por_galon:g}", o.combustible, _estado(o.activo))
    def a_form(self, o): return {"placa": o.placa, "marca": o.marca, "modelo": o.modelo, "anio": str(o.anio),
                                 "categoria": o.categoria, "kmgal": f"{o.km_por_galon:g}", "combustible": o.combustible}

    def construir(self, v, e):
        return Vehiculo(e.placa if e else v["placa"].upper(), v["marca"], v["modelo"], int(_num(v["anio"], "Año")),
                        v["categoria"], _num(v["kmgal"], "Km por galón"), v["combustible"], e.activo if e else True)

    def op_agregar(self, o): return crud.agregar_vehiculo(self.app.d, o)
    def op_editar(self, o): return crud.editar_vehiculo(self.app.d, o)
    def op_estado(self, k, a): return crud.estado_vehiculo(self.app.d, k, a)
    def op_eliminar(self, k): return crud.eliminar_vehiculo(self.app.d, k)


class PestanaConductores(PestanaCrud):
    titulo = "Conductores"
    campos = [("id", "Id", 7), ("nombre", "Nombre", 18), ("documento", "Documento", 12), ("telefono", "Teléfono", 12),
              ("placa", "Vehículo", 9), ("ciudad", "Ciudad actual", 8), ("t_origen", "Tramo origen", 8),
              ("t_destino", "Tramo destino", 8), ("avance", "Avance %", 7), ("estado", "Estado", 11)]
    columnas = [("Id", 55), ("Nombre", 150), ("Documento", 90), ("Placa", 70), ("Dónde está", 190), ("Estado", 90), ("Registro", 80)]

    def opciones(self, clave):
        if clave == "placa":
            return [v.placa for v in self.app.d.vehiculos]
        if clave in ("ciudad", "t_origen", "t_destino"):
            return [""] + _ids_ciudades(self.app)
        return ESTADOS_CONDUCTOR if clave == "estado" else None

    def registros(self): return self.app.d.conductores
    def clave(self, o): return o.id

    def fila(self, o):
        p = seguimiento.posicion(self.app.d, o)
        return (o.id, o.nombre, o.documento, o.placa, p.texto if p.ok else "sin ubicación", o.estado, _estado(o.activo))

    def a_form(self, o):
        return {"id": o.id, "nombre": o.nombre, "documento": o.documento, "telefono": o.telefono, "placa": o.placa,
                "ciudad": o.ciudad_actual, "t_origen": o.tramo_origen, "t_destino": o.tramo_destino,
                "avance": f"{o.avance_pct:g}", "estado": o.estado}

    def construir(self, v, e):
        id_ = e.id if e else (v["id"].upper() or crud.siguiente_id_conductor(self.app.d))
        en_ciudad = bool(v["ciudad"])
        avance = 0.0 if en_ciudad else _num(v["avance"] or "0", "Avance")
        return Conductor(id_, v["nombre"], v["documento"], v["telefono"], v["placa"], v["ciudad"],
                         "" if en_ciudad else v["t_origen"], "" if en_ciudad else v["t_destino"], avance, v["estado"],
                         e.activo if e else True)

    def op_agregar(self, o): return crud.agregar_conductor(self.app.d, o)
    def op_editar(self, o): return crud.editar_conductor(self.app.d, o)
    def op_estado(self, k, a): return crud.estado_conductor(self.app.d, k, a)
    def op_eliminar(self, k): return crud.eliminar_conductor(self.app.d, k)


class PestanaGrupos(PestanaCrud):
    titulo = "Grupos"
    campos = [("id", "Id", 7), ("nombre", "Nombre del grupo", 24), ("curso", "Curso", 34)]
    columnas = [("Id", 70), ("Nombre", 220), ("Curso", 300), ("Estado", 80)]

    def registros(self): return self.app.d.grupos
    def clave(self, o): return o.id
    def fila(self, o): return (o.id, o.nombre, o.curso, _estado(o.activo))
    def a_form(self, o): return {"id": o.id, "nombre": o.nombre, "curso": o.curso}

    def construir(self, v, e):
        return Grupo(e.id if e else (v["id"].upper() or crud.siguiente_id_grupo(self.app.d)), v["nombre"], v["curso"],
                     e.activo if e else True)

    def op_agregar(self, o): return crud.agregar_grupo(self.app.d, o)
    def op_editar(self, o): return crud.editar_grupo(self.app.d, o)
    def op_estado(self, k, a): return crud.estado_grupo(self.app.d, k, a)
    def op_eliminar(self, k): return crud.eliminar_grupo(self.app.d, k)


class PestanaInvestigadores(PestanaCrud):
    titulo = "Investigadores"
    campos = [("id", "Id", 7), ("nombre", "Nombre completo", 26), ("iniciales", "Iniciales", 7), ("grupo", "Grupo", 8)]
    columnas = [("Id", 70), ("Nombre", 240), ("Iniciales", 80), ("Grupo", 80), ("Estado", 80)]

    def opciones(self, clave): return [g.id for g in self.app.d.grupos] if clave == "grupo" else None
    def registros(self): return self.app.d.investigadores
    def clave(self, o): return o.id
    def fila(self, o): return (o.id, o.nombre, o.iniciales, o.grupo, _estado(o.activo))
    def a_form(self, o): return {"id": o.id, "nombre": o.nombre, "iniciales": o.iniciales, "grupo": o.grupo}

    def construir(self, v, e):
        return Investigador(e.id if e else (v["id"].upper() or crud.siguiente_id_investigador(self.app.d)), v["nombre"],
                            v["iniciales"].upper(), v["grupo"], e.activo if e else True)

    def op_agregar(self, o): return crud.agregar_investigador(self.app.d, o)
    def op_editar(self, o): return crud.editar_investigador(self.app.d, o)
    def op_estado(self, k, a): return crud.estado_investigador(self.app.d, k, a)
    def op_eliminar(self, k): return crud.eliminar_investigador(self.app.d, k)


# ===================================================================== rutas óptimas

class PestanaOptima(ttk.Frame if tk else object):
    titulo = "Rutas óptimas"

    def __init__(self, app: "App") -> None:
        super().__init__(app.cuaderno, padding=8)
        self.app = app
        sup = ttk.Frame(self)
        sup.pack(fill="x")
        self.origen, self.destino, self.vehiculo = tk.StringVar(), tk.StringVar(), tk.StringVar()
        ttk.Label(sup, text="Origen:").grid(row=0, column=0, padx=(8, 3), pady=4)
        self.c_origen = ttk.Combobox(sup, textvariable=self.origen, state="readonly", width=22)
        self.c_origen.grid(row=0, column=1)
        ttk.Label(sup, text="Destino:").grid(row=0, column=2, padx=(12, 3))
        self.c_destino = ttk.Combobox(sup, textvariable=self.destino, state="readonly", width=22)
        self.c_destino.grid(row=0, column=3)
        ttk.Label(sup, text="Vehículo:").grid(row=0, column=4, padx=(12, 3))
        self.c_vehiculo = ttk.Combobox(sup, textvariable=self.vehiculo, state="readonly", width=38)
        self.c_vehiculo.grid(row=0, column=5)
        ttk.Button(sup, text="Calcular", command=self.calcular).grid(row=0, column=6, padx=12)
        ttk.Button(sup, text="Ver mapa de las rutas", command=self.ver_mapa).grid(row=0, column=7)

        cols = ["Criterio", "Km", "Tiempo", "Peajes", "Costo peajes", "Combustible", "Total COP", "Ruta"]
        self.tabla = ttk.Treeview(self, columns=cols, show="headings", height=4, selectmode="none")
        for c, a in zip(cols, (110, 60, 90, 60, 100, 100, 100, 420)):
            self.tabla.heading(c, text=c)
            self.tabla.column(c, width=a, anchor="center" if c != "Ruta" else "w")
        self.tabla.pack(fill="x", pady=8)
        ttk.Label(self, text="Recomendaciones", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        self.texto = tk.Text(self, height=12, wrap="word", state="disabled", relief="flat", background="#f4f4f4",
                             font=("Segoe UI", 10), spacing3=4, padx=8, pady=8)
        self.texto.pack(fill="both", expand=True, pady=(4, 0))
        self.analisis = None

    def _nombre(self, id_: str) -> str:
        return next((c.nombre for c in self.app.d.ciudades if c.id == id_), id_)

    def refrescar(self) -> None:
        ciudades = [f"{c.id} - {c.nombre}" for c in self.app.d.ciudades if c.activo]
        self.c_origen["values"] = ciudades
        self.c_destino["values"] = ciudades
        self.c_vehiculo["values"] = [f"{v.placa} · {v.marca} {v.modelo} ({v.categoria})" for v in self.app.d.vehiculos if v.activo]
        for var, valores, por_defecto in ((self.origen, ciudades, "BOG"), (self.destino, ciudades, "PEI"), (self.vehiculo, self.c_vehiculo["values"], "")):
            if var.get() not in valores:
                var.set(next((v for v in valores if v.startswith(por_defecto)), valores[0] if valores else ""))

    def calcular(self) -> None:
        if not self.app.fav.hay():
            return self.app.avisar("Elige tu gasolinera favorita (arriba): el combustible se calcula solo con su precio.", True)
        try:
            o, t = self.origen.get().split(" - ")[0], self.destino.get().split(" - ")[0]
            v = buscar_vehiculo(self.app.d, self.vehiculo.get().split(" · ")[0])
            if v is None:
                raise ValueError("Elige un vehículo activo.")
            a = analizar(self.app.d, o, t, v, self.app.fav)
        except ValueError as e:
            return self.app.avisar(str(e), True)
        self.analisis = a
        self.tabla.delete(*self.tabla.get_children())
        for op in (a.corta, a.rapida, a.economica):
            r = op.resumen
            self.tabla.insert("", "end", values=(op.criterio, f"{r.km:.0f}", horas(r.minutos), r.peajes, pesos(r.costo_peajes),
                                                 pesos(r.costo_combustible), pesos(r.total),
                                                 " → ".join(self._nombre(n) for n in op.camino.nodos)))
        self.texto.config(state="normal")
        self.texto.delete("1.0", "end")
        self.texto.insert("end", f"Vehículo {v.placa} ({v.categoria}, {v.combustible}) con la gasolinera {self.app.fav.marca} "
                                 f"a {pesos(self.app.fav.precio_galon(self.app.d, v))} por galón.\n\n")
        for s in a.alertas:
            self.texto.insert("end", f"•  {s}\n\n")
        self.texto.config(state="disabled")
        self.app.mensaje(f"Ruta calculada: {self._nombre(o)} → {self._nombre(t)}")

    def ver_mapa(self) -> None:
        if self.analisis is None:
            return self.app.avisar("Primero calcula una ruta.", True)
        self.app.abrir_mapa(self.analisis)


# ===================================================================== seguimiento de conductores

class PestanaSeguimiento(ttk.Frame if tk else object):
    titulo = "Conductores en ruta"

    def __init__(self, app: "App") -> None:
        super().__init__(app.cuaderno, padding=8)
        self.app = app
        sup = ttk.Frame(self)
        sup.pack(fill="x")
        self.hora = ttk.Label(sup, font=("Segoe UI", 10, "bold"))
        self.hora.grid(row=0, column=0, columnspan=3, sticky="w", padx=8, pady=4)
        ttk.Label(sup, text="Minutos por paso:").grid(row=1, column=0, padx=(8, 3))
        self.paso = ttk.Entry(sup, width=6)
        self.paso.insert(0, "30")
        self.paso.grid(row=1, column=1)
        ttk.Button(sup, text="Avanzar", command=self.avanzar).grid(row=1, column=2, padx=8)
        self.vivo = tk.BooleanVar(value=False)
        ttk.Checkbutton(sup, text="En vivo (cada 2 s)", variable=self.vivo, command=self._alternar_vivo).grid(row=1, column=3, padx=8)
        ttk.Label(sup, text="ETA hacia:").grid(row=1, column=4, padx=(20, 3))
        self.destino = tk.StringVar()
        self.c_destino = ttk.Combobox(sup, textvariable=self.destino, state="readonly", width=24)
        self.c_destino.grid(row=1, column=5)
        ttk.Button(sup, text="Calcular ETA", command=self.refrescar).grid(row=1, column=6, padx=8)
        ttk.Button(sup, text="Ver mapa", command=self.ver_mapa).grid(row=1, column=7)

        cols = ["Id", "Conductor", "Placa", "Estado", "Dónde está", "Latitud", "Longitud", "ETA", "Llega"]
        self.tabla = ttk.Treeview(self, columns=cols, show="headings", selectmode="none")
        for c, a in zip(cols, (50, 150, 70, 90, 220, 80, 80, 110, 100)):
            self.tabla.heading(c, text=c)
            self.tabla.column(c, width=a, anchor="center")
        self.tabla.pack(fill="both", expand=True, pady=8)
        self.cercano = ttk.Label(self, text="", font=("Segoe UI", 10))
        self.cercano.pack(anchor="w")

    def _destino_id(self) -> str:
        return self.destino.get().split(" - ")[0] if self.destino.get() else ""

    def refrescar(self) -> None:
        d, ahora = self.app.d, self.app.ahora
        ciudades = [f"{c.id} - {c.nombre}" for c in d.ciudades if c.activo]
        self.c_destino["values"] = [""] + ciudades
        self.hora.config(text=f"Hora simulada: {seguimiento.formato_hora(ahora)}")
        dest = self._destino_id()
        self.tabla.delete(*self.tabla.get_children())
        for c in d.conductores:
            if not c.activo:
                continue
            p = seguimiento.posicion(d, c)
            eta, llega = "", ""
            if dest:
                e = seguimiento.calcular_eta(d, c, dest, ahora)
                eta, llega = (horas(e.minutos), seguimiento.formato_hora(e.llegada)) if e.ok else (e.error, "")
            self.tabla.insert("", "end", values=(c.id, c.nombre, c.placa, c.estado, p.texto if p.ok else "sin ubicación",
                                                 f"{p.lat:.4f}" if p.ok else "", f"{p.lon:.4f}" if p.ok else "", eta, llega))
        texto = ""
        if dest:
            cerca = seguimiento.mas_cercanos(d, dest, ahora)
            if cerca:
                m = cerca[0]
                texto = (f"Conductor más cercano a {dest}: {m.conductor.nombre} "
                         f"({horas(m.eta.minutos)}, llega {seguimiento.formato_hora(m.eta.llegada)}).")
        self.cercano.config(text=texto)

    def avanzar(self, silencioso: bool = False) -> None:
        try:
            minutos = int(_num(self.paso.get(), "Minutos por paso"))
            if not 1 <= minutos <= 1440:
                raise ValueError("Los minutos por paso deben estar entre 1 y 1440.")
        except ValueError as e:
            self.vivo.set(False)
            return self.app.avisar(str(e), True)
        llegadas = seguimiento.avanzar(self.app.d, minutos)
        self.app.ahora += timedelta(minutes=minutos)
        self.app.modificado = True
        self.app.refrescar_todo()
        if llegadas:
            self.app.mensaje("  |  ".join(llegadas))

    def _alternar_vivo(self) -> None:
        if self.vivo.get():
            self._tick()

    def _tick(self) -> None:
        if self.vivo.get():
            self.avanzar(True)
            self.after(2000, self._tick)

    def ver_mapa(self) -> None:
        self.app.abrir_mapa(None, self._destino_id() or None)


# ===================================================================== estadísticas

class PestanaEstadisticas(ttk.Frame if tk else object):
    titulo = "Estadísticas"

    def __init__(self, app: "App") -> None:
        super().__init__(app.cuaderno, padding=8)
        self.app = app
        cols = ["Variable", "n", "Mín", "Q1", "Mediana", "Media", "Q3", "Máx", "Desv.", "CV %", "Moda"]
        self.tabla = ttk.Treeview(self, columns=cols, show="headings", height=12, selectmode="none")
        for c, a in zip(cols, (230, 40, 70, 70, 80, 80, 70, 80, 80, 60, 70)):
            self.tabla.heading(c, text=c)
            self.tabla.column(c, width=a, anchor="w" if c == "Variable" else "center")
        self.tabla.pack(fill="x")
        ttk.Label(self, text="Registros activos · desviación estándar muestral (n − 1) · cuartiles por interpolación lineal",
                  foreground="#666666").pack(anchor="w", pady=(2, 6))

        graficos = ttk.Frame(self)
        graficos.pack(fill="both", expand=True)
        graficos.columnconfigure((0, 1), weight=1, uniform="g")
        graficos.rowconfigure(1, weight=1)
        # histograma
        izq = ttk.Frame(graficos)
        izq.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        ttk.Label(izq, text="Histograma", font=("Segoe UI", 10, "bold")).pack(side="left")
        self.var_hist = tk.StringVar()
        self.c_hist = ttk.Combobox(izq, textvariable=self.var_hist, state="readonly", width=30)
        self.c_hist.pack(side="left", padx=6)
        self.intervalos = tk.IntVar(value=5)
        ttk.Spinbox(izq, from_=3, to=10, width=4, textvariable=self.intervalos, command=self.dibujar).pack(side="left")
        ttk.Label(izq, text="intervalos").pack(side="left", padx=3)
        self.lienzo_hist = tk.Canvas(graficos, background="white", highlightthickness=1, highlightbackground="#cccccc")
        self.lienzo_hist.grid(row=1, column=0, sticky="nsew", padx=(0, 6))
        # barras
        der = ttk.Frame(graficos)
        der.grid(row=0, column=1, sticky="ew", padx=(6, 0))
        ttk.Label(der, text="Diagrama de barras", font=("Segoe UI", 10, "bold")).pack(side="left")
        self.var_barras = tk.StringVar()
        self.c_barras = ttk.Combobox(der, textvariable=self.var_barras, state="readonly", width=30)
        self.c_barras.pack(side="left", padx=6)
        self.lienzo_barras = tk.Canvas(graficos, background="white", highlightthickness=1, highlightbackground="#cccccc")
        self.lienzo_barras.grid(row=1, column=1, sticky="nsew", padx=(6, 0))
        for w in (self.c_hist, self.c_barras):
            w.bind("<<ComboboxSelected>>", lambda _e: self.dibujar())
        for lienzo in (self.lienzo_hist, self.lienzo_barras):
            lienzo.bind("<Configure>", lambda _e: self.dibujar())

    def refrescar(self) -> None:
        d = self.app.d
        self.tabla.delete(*self.tabla.get_children())
        for f, v in zip(tabla_descriptiva(d), variables(d)):      # mismo orden: v da los decimales de cada variable
            sep = "" if "año" in f["Variable"] else ","

            def n(x, k=v.decimales):
                return "-" if x is None or f["n"] == 0 else f"{x:{sep}.{k}f}"
            self.tabla.insert("", "end", values=(f["Variable"], f["n"], n(f["Mín"]), n(f["Q1"]), n(f["Mediana"]), n(f["Media"]),
                                                 n(f["Q3"]), n(f["Máx"]), n(f["Desv."], v.decimales + 1),
                                                 n(f["CV %"], 1) if f["n"] else "-", n(f["Moda"])))
        nombres = [v.nombre for v in variables(d) if v.valores]
        self.c_hist["values"] = nombres
        if self.var_hist.get() not in nombres:
            self.var_hist.set(nombres[0] if nombres else "")
        cats = [k for k, v in categorias(d).items() if v]
        self.c_barras["values"] = cats
        if self.var_barras.get() not in cats:
            self.var_barras.set(cats[0] if cats else "")
        self.dibujar()

    def dibujar(self) -> None:
        d = self.app.d
        v = next((x for x in variables(d) if x.nombre == self.var_hist.get() and x.valores), None)
        if v is None:
            dibujar_barras(self.lienzo_hist, [], [])
        else:
            try:
                bins = histograma(v.valores, max(3, min(10, int(self.intervalos.get()))))
            except (ValueError, tk.TclError):
                bins = histograma(v.valores, 5)
            dibujar_barras(self.lienzo_hist, [f"{i.desde:.{v.decimales}f}-{i.hasta:.{v.decimales}f}" for i in bins],
                           [float(i.cuenta) for i in bins], AZUL)
        cats = categorias(d).get(self.var_barras.get(), [])
        if cats:
            fr = frecuencias(cats)
            dibujar_barras(self.lienzo_barras, [f.valor for f in fr], [float(f.cuenta) for f in fr], NARANJA,
                           [f"{f.cuenta} ({f.porcentaje:.0f}%)" for f in fr])
        else:
            dibujar_barras(self.lienzo_barras, [], [])


# ===================================================================== mapa y persistencia

class PestanaMapa(ttk.Frame if tk else object):
    titulo = "Mapa"

    def __init__(self, app: "App") -> None:
        super().__init__(app.cuaderno, padding=16)
        self.app = app
        ttk.Label(self, text="Mapa de Colombia (Folium)", font=("Segoe UI", 12, "bold")).pack(anchor="w")
        ttk.Label(self, justify="left", wraplength=800, text=(
            "Se abre en el navegador. Muestra las ciudades, la red de rutas y la posición de los conductores. "
            "Las líneas unen las ciudades en línea recta: muestran la conexión, no el trazado exacto de la carretera.\n"
            "Para ver las tres rutas óptimas, calcula una en la pestaña «Rutas óptimas» y usa «Ver mapa de las rutas».\n"
            "El mapa necesita conexión a internet para cargar el fondo, y la librería folium (pip install folium).")
        ).pack(anchor="w", pady=10)
        ttk.Button(self, text="Abrir el mapa de la red y los conductores", command=lambda: app.abrir_mapa()).pack(anchor="w")

    def refrescar(self) -> None:
        pass


class PestanaPersistencia(ttk.Frame if tk else object):
    titulo = "Persistencia"

    def __init__(self, app: "App") -> None:
        super().__init__(app.cuaderno, padding=16)
        self.app = app
        ttk.Label(self, text="Persistencia de los datos", font=("Segoe UI", 12, "bold")).pack(anchor="w")
        ttk.Label(self, justify="left", wraplength=800, text=(
            "Los datos se guardan en archivos CSV (uno por entidad) dentro de una carpeta. Al abrir el programa se elige entre "
            "cargar los datos reales de esa carpeta o empezar vacío.")).pack(anchor="w", pady=8)
        self.carpeta = ttk.Label(self, font=("Segoe UI", 10))
        self.carpeta.pack(anchor="w", pady=4)
        fila = ttk.Frame(self)
        fila.pack(anchor="w", pady=8)
        ttk.Button(fila, text="Guardar en archivo", command=app.guardar).pack(side="left", padx=4)
        ttk.Button(fila, text="Cargar desde archivo", command=app.cargar_desde_dialogo).pack(side="left", padx=4)
        ttk.Button(fila, text="Iniciar vacío", command=app.iniciar_vacio).pack(side="left", padx=4)
        ttk.Button(fila, text="Exportar identificación de los estudiantes (.txt)", command=app.exportar).pack(side="left", padx=4)

    def refrescar(self) -> None:
        self.carpeta.config(text=f"Carpeta de datos: {self.app.carpeta}")


# ===================================================================== ventana principal

class App(tk.Tk if tk else object):
    def __init__(self, datos: Datos, carpeta: Path) -> None:
        super().__init__()
        self.title("PERA - Programa Estadístico de Rutas de Automóviles - Universidad Popular del Cesar")
        self.geometry("1180x740")
        self.minsize(960, 600)
        self.d = datos
        self.carpeta = Path(carpeta)
        self.fav = GasolineraFavorita()
        cargar_favorita(self.d, self.fav, self.carpeta)
        self.modificado = False
        self.ahora = datetime.now().replace(second=0, microsecond=0)

        sup = ttk.Frame(self, padding=(10, 8, 10, 0))
        sup.pack(fill="x")
        ttk.Label(sup, text="Gasolinera favorita:").pack(side="left")
        self.var_fav = tk.StringVar()
        self.c_fav = ttk.Combobox(sup, textvariable=self.var_fav, state="readonly", width=16)
        self.c_fav.pack(side="left", padx=6)
        self.c_fav.bind("<<ComboboxSelected>>", lambda _e: self.elegir_favorita())
        ttk.Label(sup, text="El combustible se calcula solo con el precio de esta gasolinera.", foreground="#666666").pack(side="left", padx=8)

        self.cuaderno = ttk.Notebook(self)
        self.cuaderno.pack(fill="both", expand=True, padx=10, pady=8)
        clases = (PestanaCiudades, PestanaRutas, PestanaPeajes, PestanaCategorias, PestanaVehiculos, PestanaConductores,
                  PestanaGrupos, PestanaInvestigadores, PestanaOptima, PestanaSeguimiento, PestanaEstadisticas, PestanaMapa,
                  PestanaPersistencia)
        self.pestanas = [c(self) for c in clases]
        for p in self.pestanas:
            self.cuaderno.add(p, text=p.titulo)
        self.barra = ttk.Label(self, text="Listo.", relief="sunken", anchor="w", padding=(8, 2))
        self.barra.pack(fill="x", side="bottom")
        self.protocol("WM_DELETE_WINDOW", self.cerrar)
        self.refrescar_todo()

    # ---- mensajes (las pruebas reemplazan avisar y confirmar para no abrir ventanas)
    def mensaje(self, texto: str) -> None:
        self.barra.config(text=texto)

    def avisar(self, texto: str, error: bool = False) -> None:
        if error:
            messagebox.showerror("PERA", texto, parent=self)
        else:
            messagebox.showinfo("PERA", texto, parent=self)

    def confirmar(self, texto: str) -> bool:
        return messagebox.askyesno("PERA", texto, parent=self)

    # ---- datos
    def refrescar_todo(self) -> None:
        marcas = [g.marca for g in self.d.gasolineras if g.activo]
        self.c_fav["values"] = marcas
        self.var_fav.set(self.fav.marca if self.fav.hay() and self.fav.marca in marcas else "")
        for p in self.pestanas:
            p.refrescar()

    def cambio(self, texto: str) -> None:
        self.modificado = True
        self.refrescar_todo()
        self.mensaje(texto)

    def elegir_favorita(self) -> None:
        if self.fav.elegir(self.d, self.var_fav.get()):
            try:
                guardar_favorita(self.fav, self.carpeta)
            except OSError as e:
                self.avisar(f"No se pudo recordar la favorita: {e}", True)
            self.mensaje(f"Gasolinera favorita: {self.fav.marca}. Todo el combustible se calcula con su precio.")

    def guardar(self) -> bool:
        try:
            guardar_datos(self.d, self.carpeta)
        except OSError as e:
            self.avisar(f"No se pudo guardar: {e}", True)
            return False
        self.modificado = False
        self.mensaje(f"Datos guardados en {self.carpeta}")
        return True

    def cargar_desde(self, carpeta: Path) -> bool:
        avisos: list[str] = []
        try:
            nuevo = cargar_datos(carpeta, avisos)
        except FileNotFoundError as e:
            self.avisar(str(e), True)
            return False
        self.d, self.carpeta = nuevo, Path(carpeta)
        self.fav = GasolineraFavorita()
        cargar_favorita(self.d, self.fav, self.carpeta)
        self.modificado = False
        self.refrescar_todo()
        self.mensaje(f"Datos cargados desde {self.carpeta}")
        if avisos:
            self.avisar("Algunas filas se omitieron:\n" + "\n".join(avisos[:10]))
        return True

    def cargar_desde_dialogo(self) -> None:
        carpeta = filedialog.askdirectory(parent=self, title="Carpeta con los archivos CSV", initialdir=str(self.carpeta))
        if carpeta:
            self.cargar_desde(Path(carpeta))

    def iniciar_vacio(self) -> None:
        if self.confirmar("¿Empezar con el sistema vacío? Los datos en pantalla se descartan (los archivos no se borran)."):
            self.d = datos_vacios()
            self.fav = GasolineraFavorita()
            self.modificado = False
            self.refrescar_todo()
            self.mensaje("Sistema vacío. Agrega datos en las pestañas de gestión.")

    def exportar(self) -> None:
        ruta = self.carpeta / "identificacion_estudiantes.txt"
        try:
            exportar_identificacion(self.d, ruta)
        except OSError as e:
            return self.avisar(f"No se pudo exportar: {e}", True)
        self.mensaje(f"Identificación guardada en {ruta}")

    def abrir_mapa(self, analisis=None, destino: str | None = None) -> None:
        try:
            webbrowser.open(publicar_mapa(construir_mapa(self.d, analisis, self.ahora, destino)))
        except RuntimeError as e:
            self.avisar(str(e), True)

    def cerrar(self) -> None:
        if self.modificado:
            r = messagebox.askyesnocancel("PERA", "Hay cambios sin guardar. ¿Guardarlos antes de salir?", parent=self)
            if r is None or (r and not self.guardar()):
                return
        self.destroy()


# ===================================================================== arranque

def elegir_modo() -> str | None:
    """Ventana inicial: cargar los datos reales o empezar con el sistema vacío."""
    raiz = tk.Tk()
    raiz.title("PERA")
    raiz.resizable(False, False)
    resultado: dict[str, str | None] = {"modo": None}

    def elegir(modo: str) -> None:
        resultado["modo"] = modo
        raiz.destroy()

    marco = ttk.Frame(raiz, padding=24)
    marco.pack()
    ttk.Label(marco, text="PERA", font=("Segoe UI", 20, "bold")).pack()
    ttk.Label(marco, text="Programa Estadístico de Rutas de Automóviles\nUniversidad Popular del Cesar", justify="center").pack(pady=(0, 14))
    ttk.Label(marco, text="¿Cómo quieres empezar?").pack(pady=(0, 8))
    ttk.Button(marco, text="Cargar los datos reales de Colombia", width=36, command=lambda: elegir("A")).pack(pady=3)
    ttk.Button(marco, text="Iniciar el sistema vacío", width=36, command=lambda: elegir("B")).pack(pady=3)
    ttk.Button(marco, text="Salir", width=36, command=raiz.destroy).pack(pady=(3, 0))
    raiz.update_idletasks()
    raiz.geometry(f"+{(raiz.winfo_screenwidth() - raiz.winfo_width()) // 2}+{(raiz.winfo_screenheight() - raiz.winfo_height()) // 3}")
    raiz.mainloop()
    return resultado["modo"]


def abrir_interfaz(args: list[str], carpeta_por_defecto: Path) -> int:
    """args: [A|B] [carpeta]. Sin A o B se muestra la ventana inicial."""
    if tk is None:
        print("Esta instalación de Python no incluye Tkinter. Usa el menú de consola:  python MJ-MG-JA.py --consola")
        return 1
    modo = args[0].upper() if args and args[0].upper() in ("A", "B") else None
    carpeta = Path(args[1]) if len(args) > 1 else carpeta_por_defecto
    modo = modo or elegir_modo()
    if modo is None:
        return 0
    datos = datos_vacios()
    avisos: list[str] = []
    if modo == "A":
        try:
            datos = cargar_datos(carpeta, avisos)
        except FileNotFoundError as e:
            raiz = tk.Tk()
            raiz.withdraw()
            messagebox.showerror("PERA", f"{e}\n\nEjecuta el programa desde la carpeta que contiene data/.")
            return 1
    app = App(datos, carpeta)
    app.mensaje("Datos reales cargados." if modo == "A" else "Sistema vacío: agrega datos en las pestañas de gestión.")
    if avisos:
        app.avisar("Algunas filas se omitieron:\n" + "\n".join(avisos[:10]))
    app.mainloop()
    return 0
