"""PERA - Dashboard web.  Desde PERA_Python:  streamlit run app.py

(Con el entorno virtual:  .venv\\Scripts\\streamlit run app.py)
"""
from __future__ import annotations

import os
from dataclasses import asdict
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components

from pera import crud, seguimiento
from pera.datos import cargar_datos, datos_vacios, guardar_datos, texto_identificacion
from pera.estadistica import describir, frecuencias, histograma
from pera.listados import horas, pesos
from pera.mapa import construir_mapa
from pera.modelos import Categoria, Ciudad, Conductor, Datos, Grupo, Investigador, Ruta, Vehiculo
from pera.optimizador import analizar
from pera.reportes import categorias, tabla_descriptiva, variables
from pera.viaje import GasolineraFavorita, cargar_favorita, guardar_favorita

# PERA_DATA permite usar otra carpeta de datos (las pruebas usan una copia temporal).
CARPETA = Path(os.environ.get("PERA_DATA") or Path(__file__).resolve().parent / "data")
ESMERALDA, AMBAR, AZUL_RUTA = "#00D4AA", "#F59E0B", "#38BDF8"   # tema oscuro: acento, peajes y rutas
SUPERFICIE, TEXTO, GRILLA = "#0E1117", "#CBD5E1", "#243044"

st.set_page_config(page_title="PERA", page_icon=":material/route:", layout="wide")


# ---------------------------------------------------------------- estado y arranque

def iniciar(modo: str) -> None:
    st.session_state.d = cargar_datos(CARPETA, []) if modo == "A" else datos_vacios()
    st.session_state.fav = GasolineraFavorita()
    cargar_favorita(st.session_state.d, st.session_state.fav, CARPETA)
    st.session_state.ahora = datetime.now().replace(second=0, microsecond=0)
    st.session_state.modificado = False
    st.session_state.mensaje = ""


def pantalla_inicio() -> None:
    st.title("PERA")
    st.subheader("Programa Estadístico de Rutas de Automóviles")
    st.write("Elige cómo empezar.")
    a, b = st.columns(2)
    if a.button("Cargar datos reales de Colombia", type="primary", width="stretch"):
        iniciar("A")
        st.rerun()
    if b.button("Iniciar el sistema vacío", width="stretch"):
        iniciar("B")
        st.rerun()
    st.caption("Los datos reales son 27 capitales con carretera, 39 tramos, 5 gasolineras y una flota de ejemplo. "
               "Distancias, tiempos, peajes y precios son valores aproximados de referencia.")


if "d" not in st.session_state:
    pantalla_inicio()
    st.stop()

d: Datos = st.session_state.d
fav: GasolineraFavorita = st.session_state.fav


def marcar_cambio(mensaje: str) -> None:
    st.session_state.modificado = True
    st.session_state.mensaje = mensaje


def mostrar_mensaje() -> None:
    if st.session_state.mensaje:
        st.success(st.session_state.mensaje)
        st.session_state.mensaje = ""


def df(lista: list) -> pd.DataFrame:
    return pd.DataFrame([asdict(x) for x in lista])


def mostrar_mapa(m, alto: int, clave: str) -> None:
    """Inserta el mapa de Folium tal cual (sin streamlit-folium): el propio mapa se centra sobre Colombia."""
    html = m.get_root().render()
    if hasattr(st, "iframe"):          # Streamlit reciente: components.html quedó obsoleto
        st.iframe(html, height=alto + 4)
    else:
        components.html(html, height=alto + 4)


# ---------------------------------------------------------------- gráficos (una serie: sin leyenda)

def estilo(fig: go.Figure, titulo_y: str, titulo_x: str = "") -> go.Figure:
    fig.update_layout(margin=dict(l=8, r=8, t=24, b=8), height=320, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      font=dict(color=TEXTO, size=12), bargap=0.18, showlegend=False,
                      xaxis=dict(title=titulo_x, showgrid=False, linecolor="#334155", tickfont=dict(color=TEXTO)),
                      yaxis=dict(title=titulo_y, gridcolor=GRILLA, zeroline=False, tickfont=dict(color=TEXTO)))
    return fig


def grafico_histograma(nombre: str, valores: list[float], decimales: int, intervalos: int) -> go.Figure:
    h = histograma(valores, intervalos)
    etiquetas = [f"{i.desde:.{decimales}f} a {i.hasta:.{decimales}f}" for i in h]
    fig = go.Figure(go.Bar(x=etiquetas, y=[i.cuenta for i in h], marker=dict(color=ESMERALDA, cornerradius=4),
                           text=[i.cuenta for i in h], textposition="outside", cliponaxis=False,
                           hovertemplate="Intervalo %{x}<br>%{y} registros<extra></extra>"))
    return estilo(fig, "Cantidad", nombre)


def grafico_barras(nombre: str, valores: list[str]) -> go.Figure:
    f = frecuencias(valores)
    fig = go.Figure(go.Bar(x=[x.valor for x in f], y=[x.cuenta for x in f], marker=dict(color=ESMERALDA, cornerradius=4),
                           text=[f"{x.porcentaje:.0f}%" for x in f], textposition="outside", cliponaxis=False,
                           hovertemplate="%{x}<br>%{y} registros<extra></extra>"))
    return estilo(fig, "Cantidad", nombre)


def grafico_costos(a) -> go.Figure:
    ops = [a.corta, a.rapida, a.economica]
    fig = go.Figure()
    for nombre, color, campo in (("Peajes", AMBAR, "costo_peajes"), ("Combustible", AZUL_RUTA, "costo_combustible")):
        fig.add_bar(name=nombre, x=[o.criterio for o in ops], y=[getattr(o.resumen, campo) for o in ops],
                    marker=dict(color=color, line=dict(color=SUPERFICIE, width=2)),
                    hovertemplate=f"{nombre}: " + "$%{y:,.0f}<extra></extra>")
    fig.update_layout(barmode="stack")
    estilo(fig, "COP")
    fig.update_layout(showlegend=True, legend=dict(orientation="h", y=1.15, x=0))
    return fig


# ---------------------------------------------------------------- barra lateral

with st.sidebar:
    st.header("PERA")
    marcas = [g.marca for g in d.gasolineras if g.activo]
    if marcas:
        opciones = ["Sin elegir"] + marcas
        actual = fav.marca if fav.hay() and fav.marca in marcas else "Sin elegir"
        elegida = st.selectbox("Gasolinera favorita", opciones, index=opciones.index(actual),
                               help="El combustible se calcula solo con el precio de esta gasolinera.")
        if elegida != actual and elegida != "Sin elegir":
            fav.elegir(d, elegida)
            guardar_favorita(fav, CARPETA)
            st.rerun()
        if fav.hay():
            st.caption(f"Combustible calculado solo con precios de {fav.marca}.")
    else:
        st.info("No hay gasolineras activas.")
    st.divider()
    if st.button("Guardar cambios" + (" (hay cambios)" if st.session_state.modificado else ""), width="stretch"):
        try:
            guardar_datos(d, CARPETA)
            st.session_state.modificado = False
            st.session_state.mensaje = f"Cambios guardados en {CARPETA.name}/"
            st.rerun()
        except OSError as e:
            st.error(f"No se pudo guardar: {e}")
    st.download_button("Descargar identificación (.txt)", texto_identificacion(d),
                       file_name="identificacion_estudiantes.txt", mime="text/plain", width="stretch",
                       disabled=not d.grupos)
    if st.button("Volver al inicio", width="stretch"):
        del st.session_state["d"]
        st.rerun()

st.title("PERA · Rutas de automóviles en Colombia")
mostrar_mensaje()
# Secciones en vez de pestañas: un mapa creado en una pestaña oculta se dibuja mal (tamaño cero).
SECCIONES = ["Resumen", "Estadísticas", "Rutas óptimas", "Conductores", "Gestionar datos"]
seccion = st.radio("Sección", SECCIONES, horizontal=True, label_visibility="collapsed", key="seccion")

# ---------------------------------------------------------------- Resumen
if seccion == "Resumen":
    if d.vacio():
        st.info("El sistema está vacío. Agrega ciudades, rutas y vehículos en «Gestionar datos».")
    activos = lambda lista: sum(1 for x in lista if x.activo)  # noqa: E731
    c = st.columns(5)
    c[0].metric("Ciudades", activos(d.ciudades))
    c[1].metric("Rutas", activos(d.rutas))
    c[2].metric("Km de red", f"{sum(r.km for r in d.rutas if r.activo):,.0f}".replace(",", "."))
    c[3].metric("Vehículos", activos(d.vehiculos))
    c[4].metric("Conductores", activos(d.conductores))
    st.write("")
    st.dataframe(pd.DataFrame(
        [{"Entidad": n, "Registros": len(x), "Activos": activos(x)} for n, x in (
            ("Ciudades", d.ciudades), ("Rutas", d.rutas), ("Gasolineras", d.gasolineras),
            ("Categorías", d.categorias), ("Vehículos", d.vehiculos), ("Conductores", d.conductores))]),
        hide_index=True, width="stretch")
    st.caption("Mapa de la red. Las líneas unen las ciudades en línea recta; no son el trazado exacto de la carretera.")
    mostrar_mapa(construir_mapa(d), 480, "mapa_resumen")

# ---------------------------------------------------------------- Estadísticas
if seccion == "Estadísticas":
    if d.vacio():
        st.info("No hay datos para calcular estadísticas.")
    else:
        st.subheader("Estadísticas descriptivas")
        st.caption("Registros activos. Desviación estándar muestral (n − 1); cuartiles por interpolación lineal.")
        tabla = pd.DataFrame(tabla_descriptiva(d))
        st.dataframe(tabla, hide_index=True, width="stretch", column_config={
            c: st.column_config.NumberColumn(format="%.1f") for c in ("Mín", "Q1", "Mediana", "Media", "Q3", "Máx", "Desv.", "CV %", "Moda")})
        vs = [v for v in variables(d) if v.valores]
        g1, g2 = st.columns(2)
        with g1:
            st.subheader("Histograma")
            v = st.selectbox("Variable", vs, format_func=lambda x: x.nombre, key="var_hist")
            n = st.slider("Intervalos", 3, 10, 5)
            st.plotly_chart(grafico_histograma(v.nombre, v.valores, v.decimales, n), width="stretch")
            s = describir(v.valores)
            st.caption(f"n = {s.n} · media {s.media:,.1f} · mediana {s.mediana:,.1f} · desviación {s.desviacion:,.1f}")
        with g2:
            st.subheader("Diagrama de barras")
            cats = {k: x for k, x in categorias(d).items() if x}
            if cats:
                k = st.selectbox("Variable", list(cats), key="var_barras")
                st.plotly_chart(grafico_barras(k, cats[k]), width="stretch")
                st.dataframe(pd.DataFrame([{"Valor": f.valor, "Cantidad": f.cuenta, "%": round(f.porcentaje, 1)}
                                           for f in frecuencias(cats[k])]), hide_index=True, width="stretch")

# ---------------------------------------------------------------- Rutas óptimas
if seccion == "Rutas óptimas":
    ciudades = [c for c in d.ciudades if c.activo]
    flota = [v for v in d.vehiculos if v.activo]
    if len(ciudades) < 2 or not flota:
        st.info("Se necesitan al menos dos ciudades y un vehículo activos.")
    elif not fav.hay():
        st.warning("Elige tu gasolinera favorita en la barra lateral: el combustible se calcula solo con su precio.")
    else:
        a, b, c3 = st.columns(3)
        nombre = {x.id: x.nombre for x in ciudades}
        o = a.selectbox("Origen", list(nombre), format_func=nombre.get, index=0)
        t = b.selectbox("Destino", list(nombre), format_func=nombre.get, index=min(8, len(nombre) - 1))
        v = c3.selectbox("Vehículo", flota, format_func=lambda x: f"{x.placa} · {x.marca} {x.modelo} ({x.categoria})")
        try:
            an = analizar(d, o, t, v, fav)
        except ValueError as e:
            st.error(str(e))
        else:
            st.dataframe(pd.DataFrame([{
                "Criterio": op.criterio, "Km": round(op.resumen.km), "Tiempo": horas(op.resumen.minutos),
                "Peajes": op.resumen.peajes, "Costo peajes": pesos(op.resumen.costo_peajes),
                "Combustible": pesos(op.resumen.costo_combustible), "Total COP": pesos(op.resumen.total),
                "Ruta": " → ".join(nombre.get(n, n) for n in op.camino.nodos)} for op in (an.corta, an.rapida, an.economica)]),
                hide_index=True, width="stretch")
            mostrar_mapa(construir_mapa(d, an, st.session_state.ahora), 480, f"mapa_ruta_{o}_{t}_{v.placa}")
            st.caption("Las líneas unen las ciudades en línea recta; no son el trazado exacto de la carretera.")
            izq, der = st.columns(2)
            with izq:
                st.subheader("Costo por criterio")
                st.plotly_chart(grafico_costos(an), width="stretch")
            with der:
                st.subheader("Recomendaciones")
                for s in an.alertas:
                    st.markdown(f"- {s}")

# ---------------------------------------------------------------- Conductores
if seccion == "Conductores":
    st.caption("Los conductores en ruta avanzan por su tramo. La hora es simulada.")
    k1, k2, k3, k4 = st.columns([1, 1, 1, 2])
    paso = k1.number_input("Minutos por paso", 1, 1440, 30)
    if k2.button("Avanzar un paso", width="stretch"):
        for e in seguimiento.avanzar(d, int(paso)):
            st.toast(e)
        st.session_state.ahora += timedelta(minutes=int(paso))
        marcar_cambio("")
        st.rerun()
    vivo = k3.toggle("En vivo", help="Avanza solo, un paso cada 2 segundos.", key="vivo")
    nombres = {c.id: c.nombre for c in d.ciudades if c.activo}
    destino = k4.selectbox("ETA hacia", ["(ninguno)"] + list(nombres), format_func=lambda x: nombres.get(x, x))

    @st.fragment(run_every=2 if vivo else None)
    def panel() -> None:
        if vivo:
            for e in seguimiento.avanzar(d, int(paso)):
                st.toast(e)
            st.session_state.ahora += timedelta(minutes=int(paso))
            st.session_state.modificado = True
        ahora = st.session_state.ahora
        st.markdown(f"**Hora simulada: {seguimiento.formato_hora(ahora)}**")
        dest = None if destino == "(ninguno)" else destino
        filas = []
        for c in d.conductores:
            if not c.activo:
                continue
            p = seguimiento.posicion(d, c)
            fila = {"Id": c.id, "Conductor": c.nombre, "Placa": c.placa, "Estado": c.estado,
                    "Dónde está": p.texto if p.ok else "sin ubicación"}
            if dest:
                e = seguimiento.calcular_eta(d, c, dest, ahora)
                fila["ETA"] = horas(e.minutos) if e.ok else e.error
                fila["Llega"] = seguimiento.formato_hora(e.llegada) if e.ok else ""
            filas.append(fila)
        if not filas:
            st.info("No hay conductores activos.")
            return
        mostrar_mapa(construir_mapa(d, None, ahora, dest), 460, "mapa_conductores")
        st.dataframe(pd.DataFrame(filas), hide_index=True, width="stretch")
        if dest:
            cerca = seguimiento.mas_cercanos(d, dest, ahora)
            if cerca:
                m = cerca[0]
                st.success(f"Conductor más cercano a {nombres[dest]}: {m.conductor.nombre} "
                           f"({horas(m.eta.minutos)}, llega {seguimiento.formato_hora(m.eta.llegada)}).")

    panel()

# ---------------------------------------------------------------- Gestionar datos (CRUD)


def f_ciudad(p: Ciudad | None, k: str) -> Ciudad | None:
    with st.form(k):
        id_ = st.text_input("Id (2 a 4 letras)", p.id if p else "", disabled=p is not None).upper()
        nombre = st.text_input("Nombre", p.nombre if p else "")
        depto = st.text_input("Departamento", p.departamento if p else "")
        lat = st.number_input("Latitud", -90.0, 90.0, p.lat if p else 4.0, format="%.4f")
        lon = st.number_input("Longitud", -180.0, 180.0, p.lon if p else -74.0, format="%.4f")
        if st.form_submit_button("Guardar"):
            return Ciudad(p.id if p else id_, nombre.strip(), depto.strip(), lat, lon, p.activo if p else True)
    return None


def f_ruta(p: Ruta | None, k: str) -> Ruta | None:
    ids = [c.id for c in d.ciudades]
    with st.form(k):
        o = st.selectbox("Origen", ids, index=ids.index(p.origen) if p and p.origen in ids else 0, disabled=p is not None) if ids else ""
        t = st.selectbox("Destino", ids, index=ids.index(p.destino) if p and p.destino in ids else 0, disabled=p is not None) if ids else ""
        km = st.number_input("Km", 0.0, 100000.0, p.km if p else 100.0)
        mi = st.number_input("Minutos", 0, 100000, p.minutos if p else 120)
        pe = st.number_input("Peajes", 0, 1000, p.peajes if p else 0)
        co = st.number_input("Costo total de peajes (COP, categoría I)", 0, 100000000, p.costo_peajes if p else 0, step=1000)
        if st.form_submit_button("Guardar"):
            return Ruta(p.origen if p else o, p.destino if p else t, km, int(mi), int(pe), int(co), p.activo if p else True)
    return None


def f_peajes(p: Ruta | None, k: str) -> Ruta | None:
    return f_ruta(p, k)


def f_categoria(p: Categoria | None, k: str) -> Categoria | None:
    with st.form(k):
        n = st.text_input("Nombre (ej. MOTO)", p.nombre if p else "", disabled=p is not None).upper()
        desc = st.text_input("Descripción", p.descripcion if p else "")
        tipos = ["I", "II", "III", "IV", "V", "VI", "VII"]
        tp = st.selectbox("Categoría de peaje", tipos, index=tipos.index(p.categoria_peaje) if p and p.categoria_peaje in tipos else 0)
        fa = st.number_input("Factor de peaje (categoría I = 1.0)", 0.0, 100.0, p.factor_peaje if p else 1.0, step=0.1)
        if st.form_submit_button("Guardar"):
            return Categoria(p.nombre if p else n, desc.strip(), tp, fa, p.activo if p else True)
    return None


def f_vehiculo(p: Vehiculo | None, k: str) -> Vehiculo | None:
    cats = [c.nombre for c in d.categorias]
    combs = ["corriente", "extra", "acpm"]
    with st.form(k):
        pl = st.text_input("Placa (ej. ABC123)", p.placa if p else "", disabled=p is not None).upper()
        ma = st.text_input("Marca", p.marca if p else "")
        mo = st.text_input("Modelo", p.modelo if p else "")
        an = st.number_input("Año", 1900, 2100, p.anio if p else 2022)
        ca = st.selectbox("Categoría", cats, index=cats.index(p.categoria) if p and p.categoria in cats else 0) if cats else ""
        km = st.number_input("Km por galón", 0.0, 1000.0, p.km_por_galon if p else 30.0)
        co = st.selectbox("Combustible", combs, index=combs.index(p.combustible) if p and p.combustible in combs else 0)
        if st.form_submit_button("Guardar"):
            return Vehiculo(p.placa if p else pl, ma.strip(), mo.strip(), int(an), ca, km, co, p.activo if p else True)
    return None


def f_conductor(p: Conductor | None, k: str) -> Conductor | None:
    ids = [c.id for c in d.ciudades]
    placas = [v.placa for v in d.vehiculos]
    estados = ["disponible", "en_ruta", "descanso"]
    with st.form(k):
        nombre = st.text_input("Nombre", p.nombre if p else "")
        doc = st.text_input("Documento", p.documento if p else "")
        tel = st.text_input("Teléfono (10 números, empieza por 3)", p.telefono if p else "")
        pl = st.selectbox("Vehículo", placas, index=placas.index(p.placa) if p and p.placa in placas else 0) if placas else ""
        donde = st.radio("Ubicación", ["En una ciudad", "En un tramo"], index=0 if (not p or p.ciudad_actual) else 1, horizontal=True)
        ciudad = st.selectbox("Ciudad actual", ids, index=ids.index(p.ciudad_actual) if p and p.ciudad_actual in ids else 0) if ids else ""
        to = st.selectbox("Tramo: origen", ids, index=ids.index(p.tramo_origen) if p and p.tramo_origen in ids else 0) if ids else ""
        td = st.selectbox("Tramo: destino", ids, index=ids.index(p.tramo_destino) if p and p.tramo_destino in ids else 0) if ids else ""
        av = st.slider("Avance del tramo (%)", 0, 100, int(p.avance_pct) if p else 0)
        es = st.selectbox("Estado", estados, index=estados.index(p.estado) if p else 0)
        if st.form_submit_button("Guardar"):
            en_ciudad = donde == "En una ciudad"
            return Conductor(p.id if p else crud.siguiente_id_conductor(d), nombre.strip(), doc.strip(), tel.strip(), pl,
                             ciudad if en_ciudad else "", "" if en_ciudad else to, "" if en_ciudad else td,
                             0.0 if en_ciudad else float(av), es, p.activo if p else True)
    return None


def f_grupo(p: Grupo | None, k: str) -> Grupo | None:
    with st.form(k):
        nombre = st.text_input("Nombre del grupo", p.nombre if p else "")
        curso = st.text_input("Curso", p.curso if p else "Estructura de datos 2026-2")
        if st.form_submit_button("Guardar"):
            return Grupo(p.id if p else crud.siguiente_id_grupo(d), nombre.strip(), curso.strip(), p.activo if p else True)
    return None


def f_investigador(p: Investigador | None, k: str) -> Investigador | None:
    ids = [g.id for g in d.grupos]
    with st.form(k):
        nombre = st.text_input("Nombre completo", p.nombre if p else "")
        ini = st.text_input("Iniciales (ej. MG)", p.iniciales if p else "").upper()
        grupo = st.selectbox("Grupo", ids, index=ids.index(p.grupo) if p and p.grupo in ids else 0) if ids else ""
        if st.form_submit_button("Guardar"):
            return Investigador(p.id if p else crud.siguiente_id_investigador(d), nombre.strip(), ini.strip(), grupo,
                                p.activo if p else True)
    return None


def par(clave: str) -> tuple[str, str]:
    a, b = clave.split("|")
    return a, b


# nombre -> (lista, clave, etiqueta, formulario, agregar, editar, estado, eliminar)
ENTIDADES = {
    "Ciudades": (lambda: d.ciudades, lambda x: x.id, lambda x: f"{x.id} · {x.nombre}", f_ciudad, crud.agregar_ciudad,
                 crud.editar_ciudad, crud.estado_ciudad, crud.eliminar_ciudad),
    "Rutas": (lambda: d.rutas, lambda x: f"{x.origen}|{x.destino}", lambda x: f"{x.origen} ↔ {x.destino} · {x.km:.0f} km", f_ruta,
              crud.agregar_ruta, crud.editar_ruta, lambda dd, k, a: crud.estado_ruta(dd, *par(k), a),
              lambda dd, k: crud.eliminar_ruta(dd, *par(k))),
    "Peajes de un tramo": (lambda: d.rutas, lambda x: f"{x.origen}|{x.destino}",
                           lambda x: f"{x.origen} ↔ {x.destino} · {x.peajes} peajes", f_peajes, None,
                           lambda dd, r: crud.editar_peajes(dd, r.origen, r.destino, r.peajes, r.costo_peajes), None, None),
    "Categorías de vehículo": (lambda: d.categorias, lambda x: x.nombre, lambda x: f"{x.nombre} · {x.descripcion}", f_categoria,
                               crud.agregar_categoria, crud.editar_categoria, crud.estado_categoria, crud.eliminar_categoria),
    "Vehículos": (lambda: d.vehiculos, lambda x: x.placa, lambda x: f"{x.placa} · {x.marca} {x.modelo}", f_vehiculo,
                  crud.agregar_vehiculo, crud.editar_vehiculo, crud.estado_vehiculo, crud.eliminar_vehiculo),
    "Conductores": (lambda: d.conductores, lambda x: x.id, lambda x: f"{x.id} · {x.nombre}", f_conductor,
                    crud.agregar_conductor, crud.editar_conductor, crud.estado_conductor, crud.eliminar_conductor),
    "Grupos": (lambda: d.grupos, lambda x: x.id, lambda x: f"{x.id} · {x.nombre}", f_grupo,
               crud.agregar_grupo, crud.editar_grupo, crud.estado_grupo, crud.eliminar_grupo),
    "Investigadores": (lambda: d.investigadores, lambda x: x.id, lambda x: f"{x.id} · {x.iniciales} · {x.nombre}",
                       f_investigador, crud.agregar_investigador, crud.editar_investigador, crud.estado_investigador,
                       crud.eliminar_investigador),
}


def aplicar(err: str, ok: str) -> None:
    if err:
        st.error(err)
    else:
        marcar_cambio(ok)
        st.rerun()


if seccion == "Gestionar datos":
    nombre_ent = st.radio("Entidad", list(ENTIDADES), horizontal=True, label_visibility="collapsed")
    lista_f, clave_f, etiqueta_f, formulario, f_agregar, f_editar, f_estado, f_eliminar = ENTIDADES[nombre_ent]
    registros = lista_f()
    if registros:
        st.dataframe(df(registros), hide_index=True, width="stretch", height=240)
    else:
        st.info(f"No hay registros en «{nombre_ent}».")
    acciones = [a for a, f in (("Agregar", f_agregar), ("Editar", f_editar), ("Desactivar o reactivar", f_estado),
                               ("Eliminar", f_eliminar)) if f]
    sub = st.tabs(acciones)
    for tab, accion in zip(sub, acciones):
        with tab:
            if accion == "Agregar":
                nuevo = formulario(None, f"agregar_{nombre_ent}")
                if nuevo:
                    aplicar(f_agregar(d, nuevo), f"{nombre_ent}: registro agregado")
                continue
            if not registros:
                st.caption("Nada que seleccionar todavía.")
                continue
            claves = {clave_f(x): x for x in registros}
            sel = st.selectbox("Registro", list(claves), format_func=lambda k: etiqueta_f(claves[k]), key=f"sel_{accion}_{nombre_ent}")
            x = claves[sel]
            if accion == "Editar":
                nuevo = formulario(x, f"editar_{nombre_ent}_{sel}")
                if nuevo:
                    aplicar(f_editar(d, nuevo), f"{nombre_ent}: registro actualizado")
            elif accion == "Desactivar o reactivar":
                texto = "Reactivar" if not x.activo else "Desactivar"
                st.write(f"Estado actual: **{'activo' if x.activo else 'inactivo'}**")
                if st.button(texto, key=f"estado_{nombre_ent}_{sel}"):
                    aplicar(f_estado(d, sel, not x.activo), f"{nombre_ent}: registro {'reactivado' if not x.activo else 'desactivado'}")
            elif accion == "Eliminar":
                st.warning("Eliminar borra el registro para siempre. Si solo quieres sacarlo de uso, desactívalo.")
                ok = st.checkbox("Sí, eliminar definitivamente", key=f"conf_{nombre_ent}_{sel}")
                if st.button("Eliminar", disabled=not ok, key=f"elim_{nombre_ent}_{sel}"):
                    aplicar(f_eliminar(d, sel), f"{nombre_ent}: registro eliminado")
