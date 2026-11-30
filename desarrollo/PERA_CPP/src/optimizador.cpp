#include "optimizador.hpp"

#include <cmath>
#include <stdexcept>

#include "formato.hpp"

namespace {

Opcion resolver(const Datos& d, const Grafo& g, const std::string& criterio, const std::string& o,
                const std::string& t, const Vehiculo& v, const GasolineraFavorita& fav) {
    Opcion op;
    op.criterio = criterio;
    op.camino = dijkstra(g, o, t);
    if (!op.camino.existe) throw std::runtime_error("No hay ruta entre " + o + " y " + t + " (o una ciudad no existe)");
    op.resumen = evaluar(d, op.camino, v, fav);
    return op;
}

}  // namespace

Analisis analizar(const Datos& d, const std::string& origen, const std::string& destino,
                  const Vehiculo& v, const GasolineraFavorita& fav) {
    if (origen == destino) throw std::runtime_error("El origen y el destino son la misma ciudad");
    Analisis a;
    a.economica = resolver(d, grafoEconomico(d, v, fav), "Más económica", origen, destino, v, fav);
    a.corta = resolver(d, grafoDistancia(d), "Más corta", origen, destino, v, fav);
    a.rapida = resolver(d, grafoTiempo(d), "Más rápida", origen, destino, v, fav);

    const Resumen &re = a.economica.resumen, &rr = a.rapida.resumen;
    // 1. Ahorro de la ruta económica frente a la rápida.
    if (a.economica.camino.nodos != a.rapida.camino.nodos && re.total() < rr.total()) {
        const long ahorro = rr.total() - re.total();
        const long pct = std::lround(100.0 * static_cast<double>(ahorro) / static_cast<double>(rr.total()));
        a.alertas.push_back("Ahorro: la ruta más económica cuesta " + fmt::pesos(ahorro) + " menos (" +
                            std::to_string(pct) + "%) que la más rápida, y tarda " +
                            fmt::horas(re.minutos - rr.minutos) + " más.");
    } else {
        a.alertas.push_back("La ruta más rápida ya es la más económica para este vehículo: no hay ahorro por cambiar de ruta.");
    }
    // 2. Peso de los peajes.
    const double peso = rr.total() > 0 ? 100.0 * static_cast<double>(rr.costoPeajes) / static_cast<double>(rr.total()) : 0;
    if (peso >= 40) {
        a.alertas.push_back("Los peajes son el " + fmt::num(peso) + "% del costo de la ruta más rápida (" +
                            fmt::pesos(rr.costoPeajes) + "). Revisa si una ruta con menos peajes te conviene.");
    }
    const double factor = factorPeaje(d, v);
    if (factor >= 2) {
        a.alertas.push_back("La categoría " + v.categoria + " paga " + fmt::num(factor, 1) +
                            " veces la tarifa de peajes de un automóvil: confirma las tarifas antes de salir.");
    }
    // 3. Descanso del conductor.
    if (rr.minutos > 480) {
        a.alertas.push_back("Viaje de " + fmt::horas(rr.minutos) + ": planea pasar la noche en una ciudad del camino o llevar un conductor de relevo.");
    } else if (rr.minutos > 300) {
        a.alertas.push_back("Viaje de " + fmt::horas(rr.minutos) + ": haz una parada de descanso cada 4 horas de manejo.");
    }
    // 4. Costo por kilómetro de la ruta económica.
    if (re.km > 0) {
        a.alertas.push_back("Costo de la ruta económica: " + fmt::pesos(std::lround(static_cast<double>(re.total()) / re.km)) +
                            " por km, con " + fmt::num(re.galones, 1) + " galones de " + v.combustible +
                            " a precio de " + fav.marca() + ".");
    }
    return a;
}
