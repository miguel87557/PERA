#pragma once
#include <cctype>
#include <iostream>
#include <string>

#include "csv.hpp"

// Lectura de datos por consola.
namespace entrada {

inline std::string leer(const std::string& pregunta) {
    std::cout << pregunta;
    std::string s;
    if (!std::getline(std::cin, s)) return "";
    return csv::recortar(s);
}

inline std::string mayus(std::string s) {
    for (auto& c : s) c = static_cast<char>(std::toupper(static_cast<unsigned char>(c)));
    return s;
}

// Pide un texto. Si ya hay un valor actual (editar), Enter lo conserva.
inline std::string campo(const std::string& etiqueta, const std::string& actual = "") {
    const std::string r = leer(etiqueta + (actual.empty() ? "" : " [" + actual + "]") + ": ");
    return r.empty() ? actual : r;
}

// Convierte texto a número; false si no es un número.
inline bool numero(const std::string& s, double& salida) {
    try { salida = csv::aDouble(s); return true; } catch (const std::exception&) { return false; }
}

}  // namespace entrada
