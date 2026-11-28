// Pruebas de estadística. Desde PERA_CPP:
//   g++ -std=c++17 -Wall -Wextra src/estadistica.cpp tests/test_estadistica.cpp -o test_est.exe && .\test_est.exe
#include <cmath>
#include <iostream>

#include "../src/estadistica.hpp"

static int fallos = 0, total = 0;
#define CHECK(c) do { ++total; if (!(c)) { ++fallos; std::cout << "FALLA: " #c "\n"; } } while (0)
static bool casi(double a, double b) { return std::fabs(a - b) < 1e-9; }

int main() {
    // Datos clásicos: 2 4 4 4 5 5 7 9
    Descriptivas d = describir({9, 4, 5, 2, 4, 7, 5, 4});
    CHECK(d.n == 8 && casi(d.suma, 40) && casi(d.min, 2) && casi(d.max, 9) && casi(d.rango, 7));
    CHECK(casi(d.media, 5) && casi(d.mediana, 4.5));
    CHECK(casi(d.q1, 4) && casi(d.q3, 5.5));
    CHECK(casi(d.varianza, 32.0 / 7) && casi(d.desviacion, std::sqrt(32.0 / 7)));
    CHECK(casi(d.cv, std::sqrt(32.0 / 7) / 5 * 100));
    CHECK(d.hayModa && casi(d.moda, 4));

    // Cantidad impar y sin moda
    d = describir({10, 30, 20});
    CHECK(casi(d.mediana, 20) && !d.hayModa && casi(d.q1, 15) && casi(d.q3, 25));

    // Empate de modas: gana el menor
    d = describir({3, 3, 1, 1, 2});
    CHECK(d.hayModa && casi(d.moda, 1));

    // Casos límite
    d = describir({});
    CHECK(d.n == 0 && casi(d.media, 0) && casi(d.desviacion, 0));
    d = describir({7});
    CHECK(d.n == 1 && casi(d.media, 7) && casi(d.desviacion, 0) && casi(d.mediana, 7) && !d.hayModa);
    d = describir({0, 0});
    CHECK(casi(d.cv, 0));  // media 0: no se divide

    // Histograma
    auto h = histograma({1, 2, 3, 4, 5, 6, 7, 8, 9, 10}, 3);
    CHECK(h.size() == 3 && h[0].cuenta + h[1].cuenta + h[2].cuenta == 10);
    CHECK(casi(h.front().desde, 1) && casi(h.back().hasta, 10) && h[2].cuenta >= 3);  // el máximo cae en el último
    h = histograma({5, 5, 5}, 4);
    CHECK(h.size() == 1 && h[0].cuenta == 3);
    CHECK(histograma({}, 3).empty() && histograma({1, 2}, 0).empty());

    // Frecuencias
    auto f = frecuencias({"b", "a", "b", "c", "a", "b"});
    CHECK(f.size() == 3 && f[0].valor == "b" && f[0].cuenta == 3 && casi(f[0].porcentaje, 50));
    CHECK(f[1].valor == "a" && f[2].valor == "c");  // empate 2 vs 1 no aplica; a(2) antes que c(1)
    f = frecuencias({"y", "x"});
    CHECK(f[0].valor == "x");  // empate: alfabético

    std::cout << (total - fallos) << "/" << total << " pruebas pasaron\n";
    return fallos == 0 ? 0 : 1;
}
