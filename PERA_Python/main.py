"""PERA - Programa Estadístico de Rutas de Automóviles (Loop 1.1: carga de datos).

Uso:  python main.py            (pregunta A o B)
      python main.py A          (datos reales)   |   python main.py B  (sistema vacío)
      python main.py A <carpeta_data>
"""
from __future__ import annotations

import sys
from pathlib import Path

from pera import tabla
from pera.datos import cargar_datos, datos_vacios
from pera.grafo import dijkstra, grafo_distancia, grafo_peajes, grafo_tiempo
from pera.modelos import Datos
from pera.viaje import GasolineraFavorita, buscar_vehiculo, evaluar, grafo_economico

CARPETA_DATA = Path(__file__).resolve().parent / "data"


def pesos(v: int) -> str:
    return "$" + f"{v:,}".replace(",", ".")


def horas(minutos: int) -> str:
    return f"{minutos // 60} h {minutos % 60} min"


def estado(activo: bool) -> str:
    return "activo" if activo else "inactivo"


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


def resumen(d: Datos) -> None:
    def fila(nombre: str, lista: list) -> list[str]:
        return [nombre, str(len(lista)), str(sum(1 for x in lista if x.activo))]

    tabla.imprimir("Resumen de datos cargados", ["Entidad", "Registros", "Activos"], [
        fila("Ciudades", d.ciudades), fila("Rutas", d.rutas),
        fila("Gasolineras", d.gasolineras), fila("Categorías", d.categorias),
        fila("Vehículos", d.vehiculos), fila("Conductores", d.conductores)])


def detalle(d: Datos) -> None:
    tabla.imprimir("Ciudades", ["Id", "Ciudad", "Departamento", "Lat", "Lon", "Estado"],
                   [[c.id, c.nombre, c.departamento, f"{c.lat:.4f}", f"{c.lon:.4f}", estado(c.activo)]
                    for c in d.ciudades])
    tabla.imprimir("Rutas (cat. I)", ["Tramo", "Km", "Tiempo", "Peajes", "Costo peajes", "Estado"],
                   [[f"{r.origen} <-> {r.destino}", f"{r.km:.0f}", horas(r.minutos),
                     str(r.peajes), pesos(r.costo_peajes), estado(r.activo)] for r in d.rutas])
    tabla.imprimir("Gasolineras (COP por galón)", ["Marca", "Corriente", "Extra", "ACPM", "Estado"],
                   [[g.marca, pesos(g.corriente), pesos(g.extra), pesos(g.acpm), estado(g.activo)]
                    for g in d.gasolineras])
    tabla.imprimir("Vehículos", ["Placa", "Vehículo", "Categoría", "Km/gal", "Combustible", "Estado"],
                   [[v.placa, f"{v.marca} {v.modelo}", v.categoria, f"{v.km_por_galon:.1f}",
                     v.combustible, estado(v.activo)] for v in d.vehiculos])
    filas = []
    for c in d.conductores:
        ubic = (f"en {c.ciudad_actual}" if c.ciudad_actual
                else f"{c.tramo_origen}->{c.tramo_destino} ({c.avance_pct:.0f}%)")
        filas.append([c.id, c.nombre, c.placa, ubic, c.estado, estado(c.activo)])
    tabla.imprimir("Conductores", ["Id", "Nombre", "Placa", "Ubicación", "Estado", "Registro"], filas)


def leer(pregunta: str) -> str:
    try:
        return input(pregunta).strip()
    except EOFError:
        return ""


def nombre_ciudad(d: Datos, id_: str) -> str:
    return next((c.nombre for c in d.ciudades if c.id == id_), id_)


def elegir_gasolinera(d: Datos, fav: GasolineraFavorita) -> None:
    activas = [g for g in d.gasolineras if g.activo]
    if not activas:
        print("No hay gasolineras activas.")
        return
    tabla.imprimir("Gasolineras (COP por galón)", ["Marca", "Corriente", "Extra", "ACPM"],
                   [[g.marca, pesos(g.corriente), pesos(g.extra), pesos(g.acpm)] for g in activas])
    if fav.elegir(d, leer("Escribe la marca de tu favorita: ")):
        print(f"Gasolinera favorita: {fav.marca}. Todo el combustible se calcula con su precio.")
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
        criterios = [("Más corta", grafo_distancia(d)), ("Más rápida", grafo_tiempo(d)),
                     ("Más económica", grafo_economico(d, v, fav))]
        filas, rutas = [], []
        for titulo, g in criterios:
            c = dijkstra(g, o, t)
            if not c.existe:
                print(f"No hay ruta entre {o} y {t} (o una ciudad no existe).")
                return
            r = evaluar(d, c, v, fav)
            filas.append([titulo, f"{r.km:.0f}", horas(r.minutos), str(r.peajes),
                          pesos(r.costo_peajes), pesos(r.costo_combustible), pesos(r.total)])
            rutas.append(f"{titulo}: " + " -> ".join(nombre_ciudad(d, n) for n in c.nodos))
        print(f"\nVehículo {v.placa} ({v.categoria}, {v.combustible}) | Gasolinera favorita: "
              f"{fav.marca} a {pesos(fav.precio_galon(d, v))}/gal")
        tabla.imprimir(f"Comparación {nombre_ciudad(d, o)} -> {nombre_ciudad(d, t)}",
                       ["Criterio", "Km", "Tiempo", "Peajes", "Costo peajes", "Combustible", "Total COP"],
                       filas)
        print("\n".join(rutas))
    except ValueError as e:
        print(f"No se pudo calcular: {e}")


def mostrar_grafos(d: Datos) -> None:
    gs = [grafo_distancia(d), grafo_tiempo(d), grafo_peajes(d)]
    tabla.imprimir("Grafos construidos (aristas dirigidas)", ["Grafo", "Nodos", "Aristas"],
                   [[g.nombre, str(g.nodos), str(g.aristas)] for g in gs])


def menu(d: Datos) -> None:
    fav = GasolineraFavorita()
    while True:
        marca = f" [{fav.marca}]" if fav.hay() else " [sin elegir]"
        print("\n--- Menú PERA ---\n"
              f"1) Elegir gasolinera favorita{marca}\n"
              "2) Calcular ruta (corta / rápida / económica)\n"
              "3) Ver los 3 grafos\n4) Ver datos\n0) Salir")
        op = leer("Opción: ")
        if op in ("", "0"):
            return
        if op == "1":
            elegir_gasolinera(d, fav)
        elif op == "2":
            calcular_ruta(d, fav)
        elif op == "3":
            mostrar_grafos(d)
        elif op == "4":
            resumen(d)
            detalle(d)
        else:
            print("Opción no válida.")


def main(args: list[str]) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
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
        print("\nSistema iniciado vacío. Agrega ciudades, rutas y vehículos desde el CRUD (Loop 2.1).")

    resumen(datos)
    menu(datos)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
