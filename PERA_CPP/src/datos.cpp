#include "datos.hpp"

#include <algorithm>
#include <functional>
#include <stdexcept>

#include "csv.hpp"

namespace {

// Lee un archivo y convierte cada fila con `convertir`. Si una fila falla, se avisa y se omite.
void cargarArchivo(const std::string& carpeta, const std::string& archivo, size_t columnas,
                   std::vector<std::string>& avisos,
                   const std::function<void(const std::vector<std::string>&)>& convertir) {
    const auto filas = csv::leer(carpeta + "/" + archivo);
    int n = 0;
    for (const auto& f : filas) {
        ++n;
        if (f.size() < columnas) {
            avisos.push_back(archivo + " fila " + std::to_string(n) + ": faltan columnas");
            continue;
        }
        try {
            convertir(f);
        } catch (const std::exception& e) {
            avisos.push_back(archivo + " fila " + std::to_string(n) + ": " + e.what());
        }
    }
}

bool existeCiudad(const Datos& d, const std::string& id) {
    return std::any_of(d.ciudades.begin(), d.ciudades.end(),
                       [&](const Ciudad& c) { return c.id == id; });
}

}  // namespace

Datos datosVacios() { return Datos{}; }

Datos cargarDatos(const std::string& carpeta, std::vector<std::string>& avisos) {
    Datos d;

    cargarArchivo(carpeta, "ciudades.csv", 6, avisos, [&](const auto& f) {
        d.ciudades.push_back({f[0], f[1], f[2], csv::aDouble(f[3]), csv::aDouble(f[4]),
                              csv::aLong(f[5]) != 0});
    });
    cargarArchivo(carpeta, "rutas.csv", 7, avisos, [&](const auto& f) {
        Ruta r{f[0], f[1], csv::aDouble(f[2]), static_cast<int>(csv::aLong(f[3])),
               static_cast<int>(csv::aLong(f[4])), csv::aLong(f[5]), csv::aLong(f[6]) != 0};
        if (r.km <= 0 || r.minutos <= 0 || r.peajes < 0 || r.costoPeajes < 0)
            throw std::invalid_argument("valores fuera de rango en " + r.origen + "-" + r.destino);
        d.rutas.push_back(r);
    });
    cargarArchivo(carpeta, "gasolineras.csv", 5, avisos, [&](const auto& f) {
        d.gasolineras.push_back({f[0], csv::aLong(f[1]), csv::aLong(f[2]), csv::aLong(f[3]),
                                 csv::aLong(f[4]) != 0});
    });
    cargarArchivo(carpeta, "categorias.csv", 5, avisos, [&](const auto& f) {
        d.categorias.push_back({f[0], f[1], f[2], csv::aDouble(f[3]), csv::aLong(f[4]) != 0});
    });
    cargarArchivo(carpeta, "vehiculos.csv", 8, avisos, [&](const auto& f) {
        d.vehiculos.push_back({f[0], f[1], f[2], static_cast<int>(csv::aLong(f[3])), f[4],
                               csv::aDouble(f[5]), f[6], csv::aLong(f[7]) != 0});
    });
    cargarArchivo(carpeta, "conductores.csv", 11, avisos, [&](const auto& f) {
        d.conductores.push_back({f[0], f[1], f[2], f[3], f[4], f[5], f[6], f[7],
                                 csv::aDouble(f[8]), f[9], csv::aLong(f[10]) != 0});
    });

    validarReferencias(d, avisos);
    return d;
}

void validarReferencias(const Datos& d, std::vector<std::string>& avisos) {
    for (const auto& r : d.rutas) {
        if (!existeCiudad(d, r.origen))
            avisos.push_back("rutas: ciudad origen desconocida '" + r.origen + "'");
        if (!existeCiudad(d, r.destino))
            avisos.push_back("rutas: ciudad destino desconocida '" + r.destino + "'");
    }
    for (const auto& v : d.vehiculos) {
        bool ok = std::any_of(d.categorias.begin(), d.categorias.end(),
                              [&](const Categoria& c) { return c.nombre == v.categoria; });
        if (!ok) avisos.push_back("vehiculos: categoría desconocida '" + v.categoria + "' en " + v.placa);
    }
    for (const auto& c : d.conductores) {
        bool ok = std::any_of(d.vehiculos.begin(), d.vehiculos.end(),
                              [&](const Vehiculo& v) { return v.placa == c.placa; });
        if (!ok) avisos.push_back("conductores: placa desconocida '" + c.placa + "' en " + c.id);
        if (!c.ciudadActual.empty() && !existeCiudad(d, c.ciudadActual))
            avisos.push_back("conductores: ciudad desconocida '" + c.ciudadActual + "' en " + c.id);
    }
}
