"""PERA - Programa Estadístico de Rutas de Automóviles.

Uso:  python main.py                     abre la ventana (pregunta si cargar los datos reales o iniciar vacío)
      python main.py A | B [carpeta]     abre la ventana sin preguntar (A = datos reales, B = vacío)
      python main.py --consola [A|B] [carpeta]    menú de consola, sin ventana
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

from pera import listados, seguimiento, tabla
from pera.datos import cargar_datos, datos_vacios, exportar_identificacion, guardar_datos
from pera.grafo import grafo_distancia, grafo_peajes, grafo_tiempo
from pera.gui import abrir_interfaz
from pera.listados import horas, pesos
from pera.modelos import Datos
from pera.optimizador import analizar
from pera.ui_crud import leer, menu_crud
from pera.viaje import GasolineraFavorita, buscar_vehiculo, cargar_favorita, guardar_favorita

CARPETA_DATA = Path(__file__).resolve().parent / "data"


def preguntar_modo(args: list[str]) -> str:
    if args and args[0][:1].upper() in ("A", "B"):
        return args[0][:1].upper()
    while True:
        print("\n=== PERA - Programa Estadístico de Rutas de Automóviles ===")
        print("  A) Cargar datos reales precargados")
        print("  B) Iniciar el sistema vacío")
        try:
            op = input("Elige una opción (A/B): ").strip().upper()
        except EOFError:
            return "B"
        if op[:1] in ("A", "B"):
            return op[:1]
        print("Opción no válida. Escribe A o B.")


def nombre_ciudad(d: Datos, id_: str) -> str:
    return next((c.nombre for c in d.ciudades if c.id == id_), id_)


def elegir_gasolinera(d: Datos, fav: GasolineraFavorita, carpeta: Path) -> None:
    if not any(g.activo for g in d.gasolineras):
        print("No hay gasolineras activas.")
        return
    listados.listar_gasolineras(d)
    if fav.elegir(d, leer("Escribe la marca de tu favorita: ")):
        print(f"Gasolinera favorita: {fav.marca}. Todo el combustible se calcula con su precio.")
        try:
            guardar_favorita(fav, carpeta)
        except OSError as e:
            print(f"No se pudo recordar la favorita: {e}")
    else:
        print("Marca no válida.")


def calcular_ruta(d: Datos, fav: GasolineraFavorita) -> None:
    if not fav.hay():
        print("Primero elige tu gasolinera favorita (opción 1).")
        return
    print("Ciudades: " + " ".join(c.id for c in d.ciudades if c.activo))
    o = leer("Origen (id): ").upper()
    t = leer("Destino (id): ").upper()
    v = buscar_vehiculo(d, leer("Placa del vehículo: ").upper())
    if v is None:
        print("Vehículo no encontrado o desactivado.")
        return
    try:
        a = analizar(d, o, t, v, fav)
        opciones = [a.corta, a.rapida, a.economica]
        filas = [[op.criterio, f"{op.resumen.km:.0f}", horas(op.resumen.minutos), str(op.resumen.peajes),
                  pesos(op.resumen.costo_peajes), pesos(op.resumen.costo_combustible), pesos(op.resumen.total)]
                 for op in opciones]
        print(f"\nVehículo {v.placa} ({v.categoria}, {v.combustible}) | Gasolinera favorita: "
              f"{fav.marca} a {pesos(fav.precio_galon(d, v))}/gal")
        tabla.imprimir(f"Comparación {nombre_ciudad(d, o)} -> {nombre_ciudad(d, t)}",
                       ["Criterio", "Km", "Tiempo", "Peajes", "Costo peajes", "Combustible", "Total COP"], filas)
        for op in opciones:
            print(f"{op.criterio}: " + " -> ".join(nombre_ciudad(d, n) for n in op.camino.nodos))
        print("\nRecomendaciones:")
        for s in a.alertas:
            print(f"  * {s}")
    except ValueError as e:
        print(f"No se pudo calcular: {e}")


def ubicaciones(d: Datos, ahora: datetime) -> None:
    filas = []
    for c in d.conductores:
        if not c.activo:
            continue
        p = seguimiento.posicion(d, c)
        filas.append([c.id, c.nombre, c.placa, c.estado, p.texto if p.ok else "sin ubicación",
                      f"{p.lat:.4f}, {p.lon:.4f}" if p.ok else "-"])
    tabla.imprimir(f"Ubicación de conductores a las {seguimiento.formato_hora(ahora)}",
                   ["Id", "Conductor", "Placa", "Estado", "Dónde está", "Lat, Lon"], filas)


def eta_conductor(d: Datos, ahora: datetime) -> None:
    id_ = leer("Id del conductor: ").upper()
    c = next((x for x in d.conductores if x.activo and x.id == id_), None)
    if c is None:
        print("Conductor no encontrado o desactivado.")
        return
    destino = leer("Ciudad de destino (id): ").upper()
    e = seguimiento.calcular_eta(d, c, destino, ahora)
    if not e.ok:
        print(f"No se pudo calcular: {e.error}")
        return
    donde = seguimiento.posicion(d, c).texto
    print(f"\n{c.nombre}{' está ' if donde.startswith('en ') else ' va por el tramo '}{donde}.\n"
          f"Llega a {nombre_ciudad(d, destino)} el {seguimiento.formato_hora(e.llegada)} (en {horas(e.minutos)}, "
          f"{e.km:.0f} km por la ruta más rápida).\n"
          f"Pasa por: {' -> '.join(nombre_ciudad(d, n) for n in e.ruta)}")


def mas_cercano(d: Datos, ahora: datetime) -> None:
    origen = leer("Ciudad donde se necesita un conductor (id): ").upper()
    lista = seguimiento.mas_cercanos(d, origen, ahora)
    if not lista:
        print("No hay conductores disponibles que lleguen a esa ciudad.")
        return
    tabla.imprimir(f"Conductores más cercanos a {nombre_ciudad(d, origen)} (sin los que están en descanso)",
                   ["Id", "Conductor", "Placa", "Dónde está", "ETA", "Km", "Llega"],
                   [[x.conductor.id, x.conductor.nombre, x.conductor.placa, seguimiento.posicion(d, x.conductor).texto,
                     horas(x.eta.minutos), f"{x.eta.km:.0f}", seguimiento.formato_hora(x.eta.llegada)] for x in lista])
    print(f"Recomendado: {lista[0].conductor.nombre} ({horas(lista[0].eta.minutos)}).")


def menu_conductores(d: Datos) -> bool:
    """Devuelve True si la simulación cambió datos."""
    cambio = False
    while True:
        print("\n--- Conductores en ruta ---\n1) Dónde está cada conductor\n2) ETA de un conductor a un destino\n"
              "3) Conductor más cercano a una ciudad\n4) Avanzar el tiempo (simulación)\n0) Volver")
        op = leer("Opción: ")
        ahora = datetime.now()
        if op in ("", "0"):
            return cambio
        if op == "1":
            ubicaciones(d, ahora)
        elif op == "2":
            eta_conductor(d, ahora)
        elif op == "3":
            mas_cercano(d, ahora)
        elif op == "4":
            try:
                minutos = float(leer("Minutos que pasan (1 a 1440): "))
            except ValueError:
                minutos = 0
            if not 1 <= minutos <= 1440:
                print("Escribe un número de minutos entre 1 y 1440.")
                continue
            eventos = seguimiento.avanzar(d, int(minutos))
            cambio = True
            for e in eventos:
                print(f"  {e}")
            if not eventos:
                print("  Nadie llegó a su destino todavía.")
            ubicaciones(d, ahora + timedelta(minutes=int(minutos)))
        else:
            print("Opción no válida.")


def mostrar_grafos(d: Datos) -> None:
    gs = [grafo_distancia(d), grafo_tiempo(d), grafo_peajes(d)]
    tabla.imprimir("Grafos construidos (aristas dirigidas)", ["Grafo", "Nodos", "Aristas"],
                   [[g.nombre, str(g.nodos), str(g.aristas)] for g in gs])


def guardar(d: Datos, carpeta: Path) -> bool:
    try:
        guardar_datos(d, carpeta)
    except OSError as e:
        print(f"No se pudo guardar: {e}")
        return False
    print(f"Cambios guardados en '{carpeta}'.")
    return True


def exportar(d: Datos, carpeta: Path) -> None:
    ruta = carpeta / "identificacion_estudiantes.txt"
    try:
        exportar_identificacion(d, ruta)
        print(f"Identificación de los estudiantes guardada en '{ruta}'.")
    except OSError as e:
        print(f"No se pudo exportar: {e}")


def menu(d: Datos, carpeta: Path) -> None:
    fav = GasolineraFavorita()
    cargar_favorita(d, fav, carpeta)
    modificado = False
    while True:
        marca = f" [{fav.marca}]" if fav.hay() else " [sin elegir]"
        pendiente = " [hay cambios sin guardar]" if modificado else ""
        print("\n--- Menú PERA ---\n"
              f"1) Elegir gasolinera favorita{marca}\n"
              "2) Calcular ruta (corta / rápida / económica)\n"
              "3) Ver los 3 grafos\n"
              "4) Ver datos\n"
              "5) Gestionar datos (agregar, editar, desactivar, eliminar)\n"
              "6) Conductores: ubicación, ETA y simulación\n"
              f"7) Guardar cambios{pendiente}\n"
              "8) Exportar identificación de los estudiantes (.txt)\n"
              "0) Salir")
        op = leer("Opción: ")
        if op in ("", "0"):
            if modificado and leer("Hay cambios sin guardar. ¿Guardarlos? (s/n): ").upper() == "S":
                guardar(d, carpeta)
            return
        if op == "1":
            elegir_gasolinera(d, fav, carpeta)
        elif op == "2":
            calcular_ruta(d, fav)
        elif op == "3":
            mostrar_grafos(d)
        elif op == "4":
            listados.listar_todo(d)
        elif op == "5":
            modificado = menu_crud(d) or modificado
        elif op == "6":
            modificado = menu_conductores(d) or modificado
        elif op == "7":
            if guardar(d, carpeta):
                modificado = False
        elif op == "8":
            exportar(d, carpeta)
        else:
            print("Opción no válida.")


def main(args: list[str]) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    if "--consola" in args:
        return consola([a for a in args if a != "--consola"])
    return abrir_interfaz(args, CARPETA_DATA)


def consola(args: list[str]) -> int:
    modo = preguntar_modo(args)
    carpeta = Path(args[1]) if len(args) > 1 else CARPETA_DATA

    if modo == "A":
        avisos: list[str] = []
        try:
            datos = cargar_datos(carpeta, avisos)
        except FileNotFoundError as e:
            print(f"Error al cargar datos: {e}", file=sys.stderr)
            return 1
        print(f"\nDatos reales cargados desde '{carpeta}'.")
        for a in avisos:
            print(f"  AVISO: {a}")
    else:
        datos = datos_vacios()
        print("\nSistema iniciado vacío. Agrega ciudades, rutas y vehículos en la opción 5.")

    listados.listar_resumen(datos)
    menu(datos, carpeta)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
