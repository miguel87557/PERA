#pragma once
#include <algorithm>
#include <iostream>
#include <string>
#include <vector>

// Tablas ASCII. Cuenta caracteres UTF-8 (no bytes) para que las tildes no desalineen columnas.
namespace tabla {

inline size_t ancho(const std::string& s) {
    size_t n = 0;
    for (unsigned char c : s)
        if ((c & 0xC0) != 0x80) ++n;
    return n;
}

inline void imprimir(const std::string& titulo, const std::vector<std::string>& cab,
                     const std::vector<std::vector<std::string>>& filas) {
    std::vector<size_t> w(cab.size());
    for (size_t i = 0; i < cab.size(); ++i) w[i] = ancho(cab[i]);
    for (const auto& f : filas)
        for (size_t i = 0; i < f.size() && i < w.size(); ++i) w[i] = std::max(w[i], ancho(f[i]));

    auto linea = [&] {
        std::cout << '+';
        for (size_t x : w) std::cout << std::string(x + 2, '-') << '+';
        std::cout << '\n';
    };
    auto fila = [&](const std::vector<std::string>& f) {
        std::cout << '|';
        for (size_t i = 0; i < w.size(); ++i) {
            const std::string& c = i < f.size() ? f[i] : std::string();
            std::cout << ' ' << c << std::string(w[i] - ancho(c), ' ') << " |";
        }
        std::cout << '\n';
    };

    std::cout << "\n" << titulo << "\n";
    linea();
    fila(cab);
    linea();
    for (const auto& f : filas) fila(f);
    linea();
}

}  // namespace tabla
