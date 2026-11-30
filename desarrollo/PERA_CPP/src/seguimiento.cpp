#include "seguimiento.hpp"

#include <algorithm>
#include <cmath>

#include "grafo.hpp"
#include "viaje.hpp"

namespace {

const Ciudad* ciudad(const Datos& d, const std::string& id) {
    for (const auto& c : d.ciudades)
        if (c.id == id) return &c;
    return nullptr;
}

int redondear(double minutos) { return static_cast<int>(std::floor(minutos + 0.5)); }

}  // namespace

Posicion posicion(const Datos& d, const Conductor& c) {
    Posicion p;
    if (!c.ciudadActual.empty()) {
        const Ciudad* x = ciudad(d, c.ciudadActual);
        if (!x) return p;
        p = {true, x->lat, x->lon, "en " + x->nombre};
        return p;
    }
    const Ciudad *a = ciudad(d, c.tramoOrigen), *b = ciudad(d, c.tramoDestino);
    if (!a || !b) return p;
    const double f = c.avancePct / 100.0;
    p.ok = true;
    p.lat = a->lat + (b->lat - a->lat) * f;
    p.lon = a->lon + (b->lon - a->lon) * f;
    char pct[16];
    std::snprintf(pct, sizeof pct, "%.0f", c.avancePct);
    p.texto = a->nombre + " -> " + b->nombre + " (" + pct + "%)";
    return p;
}

Eta calcularEta(const Datos& d, const Conductor& c, const std::string& destino, std::time_t ahora) {
    Eta e;
    const Ciudad* fin = ciudad(d, destino);
    if (!fin || !fin->activo) { e.error = "El destino no existe o está desactivado: " + destino; return e; }

    double minutos = 0, km = 0;
    std::string inicio = c.ciudadActual;
    if (inicio.empty()) {
        const Ruta* r = buscarRuta(d, c.tramoOrigen, c.tramoDestino);
        if (!r) { e.error = "El tramo actual del conductor no existe o está desactivado"; return e; }
        const double falta = 1.0 - c.avancePct / 100.0;
        minutos = r->minutos * falta;
        km = r->km * falta;
        inicio = c.tramoDestino;
    }
    const Camino cam = dijkstra(grafoTiempo(d), inicio, destino);
    if (!cam.existe) { e.error = "No hay ruta hacia " + destino + " desde " + inicio; return e; }
    for (size_t i = 0; i + 1 < cam.nodos.size(); ++i) {
        const Ruta* r = buscarRuta(d, cam.nodos[i], cam.nodos[i + 1]);
        if (r) km += r->km;
    }
    e.ok = true;
    e.minutos = redondear(minutos + cam.total);
    e.km = km;
    e.ruta = cam.nodos;
    e.llegada = ahora + static_cast<std::time_t>(e.minutos) * 60;
    return e;
}

std::vector<std::string> avanzar(Datos& d, int minutos) {
    std::vector<std::string> eventos;
    if (minutos <= 0) return eventos;
    for (auto& c : d.conductores) {
        if (!c.activo || !c.ciudadActual.empty() || c.estado != "en_ruta") continue;
        const Ruta* r = buscarRuta(d, c.tramoOrigen, c.tramoDestino);
        if (!r) continue;
        c.avancePct += static_cast<double>(minutos) / r->minutos * 100.0;
        if (c.avancePct >= 100.0 - 1e-9) {
            const Ciudad* x = ciudad(d, c.tramoDestino);
            eventos.push_back(c.nombre + " (" + c.id + ") llegó a " + (x ? x->nombre : c.tramoDestino));
            c.ciudadActual = c.tramoDestino;
            c.tramoOrigen.clear();
            c.tramoDestino.clear();
            c.avancePct = 0;
            c.estado = "disponible";
        }
    }
    return eventos;
}

std::vector<Candidato> masCercanos(const Datos& d, const std::string& origen, std::time_t ahora) {
    std::vector<Candidato> lista;
    for (const auto& c : d.conductores) {
        if (!c.activo || c.estado == "descanso") continue;
        Eta e = calcularEta(d, c, origen, ahora);
        if (e.ok) lista.push_back({&c, e});
    }
    std::stable_sort(lista.begin(), lista.end(),
                     [](const Candidato& a, const Candidato& b) { return a.eta.minutos < b.eta.minutos; });
    return lista;
}

std::string formatoHora(std::time_t t) {
    char buf[32];
    std::tm* tm = std::localtime(&t);
    std::strftime(buf, sizeof buf, "%d/%m %H:%M", tm);
    return buf;
}
