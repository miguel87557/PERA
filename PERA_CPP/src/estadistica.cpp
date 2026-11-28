#include "estadistica.hpp"

#include <algorithm>
#include <cmath>
#include <map>

namespace {

// Percentil p (0..1) de un vector ordenado, con interpolación lineal.
double percentil(const std::vector<double>& v, double p) {
    const double pos = (static_cast<double>(v.size()) - 1) * p;
    const size_t i = static_cast<size_t>(std::floor(pos));
    const double f = pos - static_cast<double>(i);
    return i + 1 < v.size() ? v[i] + f * (v[i + 1] - v[i]) : v[i];
}

}  // namespace

Descriptivas describir(std::vector<double> v) {
    Descriptivas d;
    d.n = v.size();
    if (v.empty()) return d;
    std::sort(v.begin(), v.end());
    for (double x : v) d.suma += x;
    d.min = v.front();
    d.max = v.back();
    d.rango = d.max - d.min;
    d.media = d.suma / static_cast<double>(d.n);
    d.mediana = percentil(v, 0.5);
    d.q1 = percentil(v, 0.25);
    d.q3 = percentil(v, 0.75);
    if (d.n > 1) {
        double ss = 0;
        for (double x : v) ss += (x - d.media) * (x - d.media);
        d.varianza = ss / static_cast<double>(d.n - 1);
        d.desviacion = std::sqrt(d.varianza);
    }
    d.cv = d.media != 0 ? d.desviacion / std::fabs(d.media) * 100.0 : 0;

    size_t mejor = 1;
    for (size_t i = 0; i < v.size();) {
        size_t j = i;
        while (j < v.size() && v[j] == v[i]) ++j;
        if (j - i > mejor) { mejor = j - i; d.hayModa = true; d.moda = v[i]; }
        i = j;
    }
    return d;
}

std::vector<Intervalo> histograma(const std::vector<double>& v, int intervalos) {
    std::vector<Intervalo> r;
    if (v.empty() || intervalos < 1) return r;
    const double mn = *std::min_element(v.begin(), v.end()), mx = *std::max_element(v.begin(), v.end());
    if (mn == mx) { r.push_back({mn, mx, v.size()}); return r; }
    const double ancho = (mx - mn) / intervalos;
    for (int i = 0; i < intervalos; ++i) r.push_back({mn + i * ancho, mn + (i + 1) * ancho, 0});
    for (double x : v) {
        int k = static_cast<int>((x - mn) / ancho);
        r[static_cast<size_t>(std::min(k, intervalos - 1))].cuenta++;
    }
    return r;
}

std::vector<Frecuencia> frecuencias(const std::vector<std::string>& v) {
    std::map<std::string, size_t> cuentas;
    for (const auto& x : v) cuentas[x]++;
    std::vector<Frecuencia> r;
    for (const auto& [valor, n] : cuentas)
        r.push_back({valor, n, 100.0 * static_cast<double>(n) / static_cast<double>(v.size())});
    std::stable_sort(r.begin(), r.end(), [](const Frecuencia& a, const Frecuencia& b) { return a.cuenta > b.cuenta; });
    return r;
}
