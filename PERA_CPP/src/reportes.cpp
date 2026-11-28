#include "reportes.hpp"

#include <algorithm>
#include <functional>
#include <iostream>
#include <string>
#include <utility>
#include <vector>

#include "entrada.hpp"
#include "estadistica.hpp"
#include "formato.hpp"
#include "tabla.hpp"

namespace {

struct Variable {
    std::string nombre;
    std::vector<double> valores;
    int decimales;
};

std::vector<const Ruta*> rutasActivas(const Datos& d) {
    std::vector<const Ruta*> r;
    for (const auto& x : d.rutas) if (x.activo) r.push_back(&x);
    return r;
}

std::vector<Variable> variables(const Datos& d) {
    Variable km{"Ruta: distancia (km)", {}, 0}, min{"Ruta: tiempo (min)", {}, 0},
             vel{"Ruta: velocidad media (km/h)", {}, 1}, pea{"Ruta: peajes (cantidad)", {}, 1},
             cos{"Ruta: costo de peajes (COP)", {}, 0}, cpk{"Ruta: peajes por km (COP/km)", {}, 0},
             rend{"Vehículo: rendimiento (km/gal)", {}, 1}, anio{"Vehículo: año", {}, 0},
             pco{"Gasolina corriente (COP/gal)", {}, 0}, pex{"Gasolina extra (COP/gal)", {}, 0},
             pac{"ACPM (COP/gal)", {}, 0}, ava{"Conductores en ruta: avance (%)", {}, 1};
    for (const Ruta* r : rutasActivas(d)) {
        km.valores.push_back(r->km);
        min.valores.push_back(r->minutos);
        vel.valores.push_back(r->km / (r->minutos / 60.0));
        pea.valores.push_back(r->peajes);
        cos.valores.push_back(static_cast<double>(r->costoPeajes));
        cpk.valores.push_back(static_cast<double>(r->costoPeajes) / r->km);
    }
    for (const auto& v : d.vehiculos) if (v.activo) { rend.valores.push_back(v.kmPorGalon); anio.valores.push_back(v.anio); }
    for (const auto& g : d.gasolineras) if (g.activo) {
        pco.valores.push_back(static_cast<double>(g.corriente));
        pex.valores.push_back(static_cast<double>(g.extra));
        pac.valores.push_back(static_cast<double>(g.acpm));
    }
    for (const auto& c : d.conductores) if (c.activo && c.ciudadActual.empty()) ava.valores.push_back(c.avancePct);
    return {km, min, vel, pea, cos, cpk, rend, anio, pco, pex, pac, ava};
}

std::string barra(size_t cuenta, size_t maximo, size_t ancho = 30) {
    return std::string(maximo ? (cuenta * ancho + maximo - 1) / maximo : 0, '#');
}

void histograma(const Variable& v, int intervalos) {
    const auto h = ::histograma(v.valores, intervalos);
    if (h.empty()) { std::cout << "\n" << v.nombre << ": sin datos.\n"; return; }
    size_t maximo = 0;
    for (const auto& i : h) maximo = std::max(maximo, i.cuenta);
    std::vector<std::vector<std::string>> f;
    for (size_t k = 0; k < h.size(); ++k) {
        const std::string cierre = k + 1 == h.size() ? "]" : ")";
        f.push_back({"[" + fmt::num(h[k].desde, v.decimales) + " - " + fmt::num(h[k].hasta, v.decimales) + cierre,
                     std::to_string(h[k].cuenta), barra(h[k].cuenta, maximo)});
    }
    tabla::imprimir("Histograma: " + v.nombre, {"Intervalo", "Cantidad", ""}, f);
}

void tablaFrecuencias(const std::string& titulo, const std::vector<std::string>& valores) {
    if (valores.empty()) { std::cout << "\n" << titulo << ": sin datos.\n"; return; }
    std::vector<std::vector<std::string>> f;
    const auto fr = frecuencias(valores);
    for (const auto& x : fr) f.push_back({x.valor, std::to_string(x.cuenta), fmt::num(x.porcentaje, 1) + "%", barra(x.cuenta, fr[0].cuenta, 20)});
    tabla::imprimir(titulo, {"Valor", "Cantidad", "%", ""}, f);
}

void ranking(const std::string& titulo, const Datos& d, const std::function<double(const Ruta&)>& medida,
             bool mayorPrimero, const std::function<std::string(double)>& texto, size_t cuantos = 5) {
    auto rs = rutasActivas(d);
    std::stable_sort(rs.begin(), rs.end(), [&](const Ruta* a, const Ruta* b) {
        return mayorPrimero ? medida(*a) > medida(*b) : medida(*a) < medida(*b);
    });
    std::vector<std::vector<std::string>> f;
    for (size_t i = 0; i < rs.size() && i < cuantos; ++i)
        f.push_back({std::to_string(i + 1), rs[i]->origen + " <-> " + rs[i]->destino, texto(medida(*rs[i]))});
    tabla::imprimir(titulo, {"#", "Tramo", "Valor"}, f);
}

}  // namespace

void reporteResumen(const Datos& d) {
    std::vector<std::vector<std::string>> f;
    for (const auto& v : variables(d)) {
        if (v.valores.empty()) { f.push_back({v.nombre, "0", "-", "-", "-", "-", "-", "-", "-", "-", "-"}); continue; }
        const Descriptivas s = describir(v.valores);
        const int k = v.decimales;
        f.push_back({v.nombre, std::to_string(s.n), fmt::num(s.min, k), fmt::num(s.q1, k), fmt::num(s.mediana, k),
                     fmt::num(s.media, k), fmt::num(s.q3, k), fmt::num(s.max, k), fmt::num(s.desviacion, k + 1),
                     fmt::num(s.cv, 1) + "%", s.hayModa ? fmt::num(s.moda, k) : "-"});
    }
    tabla::imprimir("Estadísticas descriptivas (registros activos; desviación muestral)",
                    {"Variable", "n", "Mín", "Q1", "Mediana", "Media", "Q3", "Máx", "Desv.", "CV", "Moda"}, f);
}

void reporteHistogramas(const Datos& d) {
    const auto vs = variables(d);
    histograma(vs[0], 5);  // km
    histograma(vs[4], 5);  // costo peajes
    histograma(vs[2], 4);  // velocidad
    histograma(vs[6], 4);  // rendimiento
}

void reporteFrecuencias(const Datos& d) {
    std::vector<std::string> categoria, combustible, estado, peajes;
    for (const auto& v : d.vehiculos) if (v.activo) { categoria.push_back(v.categoria); combustible.push_back(v.combustible); }
    for (const auto& c : d.conductores) if (c.activo) estado.push_back(c.estado);
    for (const Ruta* r : rutasActivas(d)) peajes.push_back(std::to_string(r->peajes) + (r->peajes == 1 ? " peaje" : " peajes"));
    tablaFrecuencias("Vehículos por categoría", categoria);
    tablaFrecuencias("Vehículos por combustible", combustible);
    tablaFrecuencias("Conductores por estado", estado);
    tablaFrecuencias("Rutas por cantidad de peajes", peajes);
}

void reporteRankings(const Datos& d) {
    ranking("Tramos más largos", d, [](const Ruta& r) { return r.km; }, true,
            [](double v) { return fmt::num(v) + " km"; });
    ranking("Tramos con más costo de peajes", d, [](const Ruta& r) { return static_cast<double>(r.costoPeajes); }, true,
            [](double v) { return fmt::pesos(static_cast<long>(v)); });
    ranking("Tramos más lentos (posibles cuellos de botella)", d,
            [](const Ruta& r) { return r.km / (r.minutos / 60.0); }, false,
            [](double v) { return fmt::num(v, 1) + " km/h"; });
    ranking("Tramos donde el peaje pesa más por km", d,
            [](const Ruta& r) { return static_cast<double>(r.costoPeajes) / r.km; }, true,
            [](double v) { return fmt::pesos(static_cast<long>(v + 0.5)) + " por km"; });
}

void reporteCompleto(const Datos& d) {
    reporteResumen(d);
    reporteHistogramas(d);
    reporteFrecuencias(d);
    reporteRankings(d);
}

void menuEstadisticas(const Datos& d) {
    if (d.vacio()) { std::cout << "No hay datos: carga los datos reales o agrega registros primero.\n"; return; }
    while (true) {
        std::cout << "\n--- Estadísticas y reportes ---\n1) Estadísticas descriptivas\n2) Histogramas\n"
                     "3) Tablas de frecuencia\n4) Rankings de tramos\n5) Reporte completo\n0) Volver\n";
        const std::string op = entrada::leer("Opción: ");
        if (op.empty() || op == "0") return;
        if (op == "1") reporteResumen(d);
        else if (op == "2") reporteHistogramas(d);
        else if (op == "3") reporteFrecuencias(d);
        else if (op == "4") reporteRankings(d);
        else if (op == "5") reporteCompleto(d);
        else std::cout << "Opción no válida.\n";
    }
}
