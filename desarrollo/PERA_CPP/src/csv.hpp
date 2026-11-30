#pragma once
#include <cstdlib>
#include <fstream>
#include <stdexcept>
#include <string>
#include <vector>

// Lector CSV mínimo: separa por coma, ignora líneas vacías y las que empiezan con '#',
// y descarta la primera fila válida (encabezado). No admite comas dentro de un campo.
namespace csv {

inline std::string recortar(const std::string& s) {
    size_t a = s.find_first_not_of(" \t\r\n");
    if (a == std::string::npos) return "";
    size_t b = s.find_last_not_of(" \t\r\n");
    return s.substr(a, b - a + 1);
}

inline std::vector<std::vector<std::string>> leer(const std::string& ruta) {
    std::ifstream in(ruta, std::ios::binary);
    if (!in) throw std::runtime_error("No se pudo abrir " + ruta);
    std::vector<std::vector<std::string>> filas;
    std::string linea;
    bool primera = true, inicio = true;
    while (std::getline(in, linea)) {
        if (inicio && linea.size() >= 3 && linea.compare(0, 3, "\xEF\xBB\xBF") == 0) linea.erase(0, 3);
        inicio = false;
        linea = recortar(linea);
        if (linea.empty() || linea[0] == '#') continue;
        if (primera) { primera = false; continue; }
        std::vector<std::string> campos;
        size_t ini = 0;
        while (true) {
            size_t p = linea.find(',', ini);
            if (p == std::string::npos) { campos.push_back(recortar(linea.substr(ini))); break; }
            campos.push_back(recortar(linea.substr(ini, p - ini)));
            ini = p + 1;
        }
        filas.push_back(std::move(campos));
    }
    return filas;
}

inline double aDouble(const std::string& s) {
    char* fin = nullptr;
    double v = std::strtod(s.c_str(), &fin);
    if (s.empty() || *fin != '\0') throw std::invalid_argument("número inválido '" + s + "'");
    return v;
}

inline long aLong(const std::string& s) {
    char* fin = nullptr;
    long v = std::strtol(s.c_str(), &fin, 10);
    if (s.empty() || *fin != '\0') throw std::invalid_argument("entero inválido '" + s + "'");
    return v;
}

}  // namespace csv
