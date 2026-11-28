// Pruebas de seguimiento, ETA y optimizador. Desde PERA_CPP:
//   g++ -std=c++17 -Wall -Wextra src/seguimiento.cpp src/optimizador.cpp src/viaje.cpp src/grafo.cpp src/datos.cpp tests/test_seguimiento.cpp -o test_seg.exe && .\test_seg.exe
#include <cmath>
#include <iostream>

#include "../src/datos.hpp"
#include "../src/optimizador.hpp"
#include "../src/seguimiento.hpp"

static int fallos = 0, total = 0;
#define CHECK(c) do { ++total; if (!(c)) { ++fallos; std::cout << "FALLA: " #c "\n"; } } while (0)

static const Conductor& cond(const Datos& d, const std::string& id) {
    for (const auto& c : d.conductores) if (c.id == id) return c;
    throw std::runtime_error("sin conductor " + id);
}

int main() {
    std::vector<std::string> avisos;
    Datos d = cargarDatos("data", avisos);
    const std::time_t t0 = 1'700'000'000;

    // ETA. D002 va BOG->TJA al 40% (tramo de 165 min): faltan 99 min.
    Eta e = calcularEta(d, cond(d, "D002"), "TJA", t0);
    CHECK(e.ok && e.minutos == 99 && e.llegada == t0 + 99 * 60);
    CHECK(std::fabs(e.km - 90.0) < 1e-9);                        // 150 km * 0.6
    e = calcularEta(d, cond(d, "D002"), "BGA", t0);               // + TJA->BGA (390 min)
    CHECK(e.ok && e.minutos == 489 && e.ruta.front() == "TJA" && e.ruta.back() == "BGA");
    e = calcularEta(d, cond(d, "D005"), "CTG", t0);               // BAQ->CTG al 25% de 120 min
    CHECK(e.ok && e.minutos == 90);
    e = calcularEta(d, cond(d, "D001"), "TJA", t0);               // detenido en BOG
    CHECK(e.ok && e.minutos == 165);
    CHECK(!calcularEta(d, cond(d, "D001"), "XXX", t0).ok);        // destino inexistente
    CHECK(calcularEta(d, cond(d, "D007"), "BGA", t0).minutos == 54 + 270);  // regresa por el mismo tramo

    // Posición
    Posicion p = posicion(d, cond(d, "D001"));
    CHECK(p.ok && p.texto == "en Bogotá");
    p = posicion(d, cond(d, "D002"));
    CHECK(p.ok && p.texto == "Bogotá -> Tunja (40%)" && p.lat > 4.711 && p.lat < 5.5353);

    // Conductores más cercanos a Bogotá: sin descanso (D006) ni desactivados (D008); D001 ya está allí.
    auto cerca = masCercanos(d, "BOG", t0);
    CHECK(!cerca.empty() && cerca.front().conductor->id == "D001" && cerca.front().eta.minutos == 0);
    for (const auto& c : cerca) CHECK(c.conductor->id != "D006" && c.conductor->id != "D008");

    // Simulación: 60 min. D007 (faltan 54) llega a CUC; D002 pasa de 40% a 76.36%; D005 de 25% a 75%.
    auto eventos = avanzar(d, 60);
    CHECK(eventos.size() == 1 && eventos[0].find("Cúcuta") != std::string::npos);
    CHECK(cond(d, "D007").ciudadActual == "CUC" && cond(d, "D007").estado == "disponible");
    CHECK(std::fabs(cond(d, "D002").avancePct - (40 + 60.0 / 165 * 100)) < 1e-9);
    CHECK(std::fabs(cond(d, "D005").avancePct - 75) < 1e-9);
    CHECK(avanzar(d, 0).empty());
    CHECK(avanzar(d, 1000).size() == 3);  // D002, D003 y D005 completan su tramo

    // Optimizador: BOG->PEI con automóvil y Primax.
    Datos d2 = cargarDatos("data", avisos);
    GasolineraFavorita fav;
    CHECK(fav.elegir(d2, "Primax"));
    const Vehiculo* auto1 = buscarVehiculo(d2, "AAA101");
    Analisis a = analizar(d2, "BOG", "PEI", *auto1, fav);
    CHECK(a.rapida.camino.nodos.size() == 4 && a.economica.camino.nodos.size() == 3);
    CHECK(a.economica.resumen.total() < a.rapida.resumen.total());
    CHECK(a.rapida.resumen.total() == 223410 && a.economica.resumen.total() == 217950);
    CHECK(a.alertas.front().rfind("Ahorro", 0) == 0);
    bool fallo = false;
    try { analizar(d2, "BOG", "BOG", *auto1, fav); } catch (const std::exception&) { fallo = true; }
    CHECK(fallo);
    GasolineraFavorita sin;
    fallo = false;
    try { analizar(d2, "BOG", "PEI", *auto1, sin); } catch (const std::exception&) { fallo = true; }
    CHECK(fallo);  // sin favorita no se calcula combustible

    std::cout << (total - fallos) << "/" << total << " pruebas pasaron\n";
    return fallos == 0 ? 0 : 1;
}
