"""Mapa de Colombia con Folium: ciudades, rutas, rutas óptimas y conductores.

Las líneas unen las ciudades en línea recta: muestran la conexión, no el trazado exacto de la carretera.
Tema oscuro "centro de control": mosaicos de OpenStreetMap oscurecidos con un filtro CSS (los mosaicos oscuros
de CARTO piden clave de API) y rutas en azul, ámbar y esmeralda.
Las tres rutas también se distinguen por el grosor de la línea y por la leyenda, no solo por el color.

Uso desde consola, para ver el mapa en el navegador:  python -m pera.mapa
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

try:
    import folium
except ImportError:  # sin folium todo funciona menos el mapa
    folium = None

from . import seguimiento
from .listados import horas
from .modelos import Datos
from .optimizador import Analisis

COLOR_CORTA, COLOR_RAPIDA, COLOR_ECONOMICA = "#38BDF8", "#F59E0B", "#00D4AA"   # azul ruta, ámbar vial, esmeralda
COLOR_ESTADO = {"en_ruta": "blue", "disponible": "green", "descanso": "gray"}
CENTRO_COLOMBIA = (6.0, -74.3)
ZOOM_COLOMBIA = 5.5


def _coords(d: Datos, ids: list[str]) -> list[tuple[float, float]]:
    por_id = {c.id: c for c in d.ciudades}
    return [(por_id[i].lat, por_id[i].lon) for i in ids if i in por_id]


def _leyenda(analisis: Analisis | None) -> str:
    filas = ""
    if analisis:
        for op, color, grosor in ((analisis.corta, COLOR_CORTA, 8), (analisis.rapida, COLOR_RAPIDA, 5),
                                  (analisis.economica, COLOR_ECONOMICA, 3)):
            filas += (f'<div><span style="display:inline-block;width:22px;height:{grosor}px;background:{color};'
                      f'vertical-align:middle;margin-right:6px"></span>{op.criterio}</div>')
    filas += '<div><i class="fa fa-car" style="margin-right:6px"></i>Conductor</div>'
    return ('<div style="position:fixed;bottom:24px;left:24px;z-index:9999;background:#161B26;color:#F1F5F9;'
            'padding:8px 12px;border:1px solid #243044;border-radius:6px;font:12px/1.6 system-ui,sans-serif">'
            f'{filas}</div>')


def construir_mapa(d: Datos, analisis: Analisis | None = None, ahora: datetime | None = None,
                   destino: str | None = None) -> folium.Map:
    """Si se pasa `analisis`, dibuja las tres rutas óptimas. Si se pasa `destino`, el popup de cada
    conductor incluye su ETA hacia esa ciudad."""
    if folium is None:
        raise RuntimeError("Falta instalar folium para ver el mapa:  pip install folium")
    ahora = ahora or datetime.now()
    m = folium.Map(location=CENTRO_COLOMBIA, zoom_start=ZOOM_COLOMBIA, zoom_snap=0.5, min_zoom=4, tiles="OpenStreetMap",
                   control_scale=True)
    activas = {c.id for c in d.ciudades if c.activo}

    # Red de rutas: líneas grises y delgadas, para que las rutas óptimas resalten.
    for r in d.rutas:
        if r.activo and r.origen in activas and r.destino in activas:
            folium.PolyLine(_coords(d, [r.origen, r.destino]), color="#64748B", weight=2, opacity=0.8,
                            tooltip=f"{r.origen} - {r.destino}: {r.km:.0f} km, {horas(r.minutos)}").add_to(m)

    # Rutas óptimas: de la más gruesa a la más fina, para que se vean aunque coincidan.
    if analisis:
        for op, color, peso in ((analisis.corta, COLOR_CORTA, 11), (analisis.rapida, COLOR_RAPIDA, 7),
                                (analisis.economica, COLOR_ECONOMICA, 3)):
            folium.PolyLine(_coords(d, op.camino.nodos), color=color, weight=peso, opacity=0.95,
                            tooltip=f"{op.criterio}: {op.resumen.km:.0f} km, {horas(op.resumen.minutos)}").add_to(m)

    for c in d.ciudades:
        if c.activo:
            folium.CircleMarker((c.lat, c.lon), radius=5, color="#94A3B8", weight=2, fill=True,
                                fill_color="#0E1117", fill_opacity=1, tooltip=f"{c.nombre} ({c.departamento})").add_to(m)

    for c in d.conductores:
        if not c.activo:
            continue
        p = seguimiento.posicion(d, c)
        if not p.ok:
            continue
        lineas = [f"<b>{c.nombre}</b> ({c.id})", f"Placa {c.placa} · {c.estado}", p.texto]
        if destino:
            e = seguimiento.calcular_eta(d, c, destino, ahora)
            lineas.append(f"Llega a {destino} el {seguimiento.formato_hora(e.llegada)} (en {horas(e.minutos)})"
                          if e.ok else f"ETA: {e.error}")
        folium.Marker((p.lat, p.lon), tooltip=f"{c.nombre}: {p.texto}", popup=folium.Popup("<br>".join(lineas), max_width=260),
                      icon=folium.Icon(color=COLOR_ESTADO.get(c.estado, "gray"), icon="car", prefix="fa")).add_to(m)

    m.get_root().header.add_child(folium.Element(
        "<style>.leaflet-tile-pane{filter:invert(1) hue-rotate(180deg) brightness(.85) contrast(.9) saturate(.5);}"
        ".leaflet-container{background:#0E1117;}</style>"))
    m.get_root().html.add_child(folium.Element(_leyenda(analisis)))
    # Si el contenedor cambia de tamaño después de cargar (pestañas, columnas), Leaflet queda descentrado:
    # al conocer el tamaño real se recalcula y se fija la vista una sola vez; después el usuario mueve el mapa libremente.
    m.get_root().script.add_child(folium.Element(
        "(function(){var mapa=%s,el=document.getElementById('%s'),fijado=false;"
        "function ajustar(){mapa.invalidateSize();if(!fijado&&el.clientWidth>0){mapa.setView([%s,%s],%s,{animate:false});fijado=true;}}"
        "if(window.ResizeObserver){new ResizeObserver(ajustar).observe(el);}window.addEventListener('load',ajustar);setTimeout(ajustar,300);})();"
        % (m.get_name(), m.get_name(), CENTRO_COLOMBIA[0], CENTRO_COLOMBIA[1], ZOOM_COLOMBIA)))
    return m


if __name__ == "__main__":
    from .datos import cargar_datos
    from .optimizador import analizar
    from .viaje import GasolineraFavorita, buscar_vehiculo

    datos = cargar_datos(Path(__file__).resolve().parent.parent / "data", [])
    fav = GasolineraFavorita()
    fav.elegir(datos, "Primax")
    salida = Path(sys.argv[1] if len(sys.argv) > 1 else "mapa_pera.html")
    construir_mapa(datos, analizar(datos, "BOG", "PEI", buscar_vehiculo(datos, "AAA101"), fav), destino="BGA").save(str(salida))
    print(f"Mapa guardado en {salida.resolve()}")
