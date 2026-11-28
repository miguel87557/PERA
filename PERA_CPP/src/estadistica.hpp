#pragma once
#include <cstddef>
#include <string>
#include <vector>

// Estadística descriptiva. Cuartiles por interpolación lineal (como QUARTILE.INC de Excel) y
// desviación estándar muestral (n - 1). Con 0 datos todo queda en 0; con 1 dato la desviación es 0.
struct Descriptivas {
    size_t n = 0;
    double suma = 0, min = 0, max = 0, rango = 0;
    double media = 0, mediana = 0, q1 = 0, q3 = 0;
    double varianza = 0, desviacion = 0;
    double cv = 0;          // coeficiente de variación, en %
    bool hayModa = false;   // false si ningún valor se repite
    double moda = 0;        // si hay empate, el menor
};
Descriptivas describir(std::vector<double> valores);

struct Intervalo {
    double desde = 0, hasta = 0;  // [desde, hasta); el último intervalo incluye el máximo
    size_t cuenta = 0;
};
// Intervalos de igual ancho entre el mínimo y el máximo. Si todos los valores son iguales: un solo intervalo.
std::vector<Intervalo> histograma(const std::vector<double>& valores, int intervalos);

struct Frecuencia {
    std::string valor;
    size_t cuenta = 0;
    double porcentaje = 0;
};
// Ordenada por mayor cuenta y, en empate, alfabéticamente.
std::vector<Frecuencia> frecuencias(const std::vector<std::string>& valores);
