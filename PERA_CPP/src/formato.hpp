#pragma once
#include <iomanip>
#include <sstream>
#include <string>

// Formatos de texto para tablas y mensajes.
namespace fmt {

inline std::string num(double v, int dec = 0) {
    std::ostringstream os;
    os << std::fixed << std::setprecision(dec) << v;
    return os.str();
}

// Miles con punto, estilo colombiano: 1234567 -> $1.234.567
inline std::string pesos(long v) {
    std::string s = std::to_string(v), r;
    int c = 0;
    for (int i = static_cast<int>(s.size()) - 1; i >= 0; --i) {
        r.insert(r.begin(), s[i]);
        if (++c % 3 == 0 && i > 0 && s[i - 1] != '-') r.insert(r.begin(), '.');
    }
    return "$" + r;
}

inline std::string horas(int minutos) {
    return std::to_string(minutos / 60) + " h " + std::to_string(minutos % 60) + " min";
}

inline std::string estado(bool activo) { return activo ? "activo" : "inactivo"; }

}  // namespace fmt
