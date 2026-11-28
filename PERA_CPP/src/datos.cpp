#include "datos.hpp"

#include <algorithm>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iomanip>
#include <sstream>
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

    cargarArchivo(carpeta, "grupos.csv", 4, avisos, [&](const auto& f) {
        d.grupos.push_back({f[0], f[1], f[2], csv::aLong(f[3]) != 0});
    });
    cargarArchivo(carpeta, "investigadores.csv", 5, avisos, [&](const auto& f) {
        d.investigadores.push_back({f[0], f[1], f[2], f[3], csv::aLong(f[4]) != 0});
    });

    validarReferencias(d, avisos);
    return d;
}

void guardarDatos(const Datos& d, const std::string& carpeta) {
    std::filesystem::create_directories(carpeta);
    auto escribir = [&](const std::string& archivo, const std::string& cabecera, auto&& filas) {
        std::ofstream out(carpeta + "/" + archivo, std::ios::binary | std::ios::trunc);
        if (!out) throw std::runtime_error("No se pudo escribir " + carpeta + "/" + archivo);
        out << "# Archivo generado por PERA\n" << cabecera << '\n';
        for (const auto& linea : filas) out << linea << '\n';
        if (!out) throw std::runtime_error("Error al escribir " + archivo);
    };
    auto n = [](double v) { std::ostringstream os; os << std::setprecision(10) << v; return os.str(); };
    auto b = [](bool v) { return std::string(v ? "1" : "0"); };
    auto s = [](long v) { return std::to_string(v); };

    std::vector<std::string> f;
    for (const auto& c : d.ciudades)
        f.push_back(c.id + "," + c.nombre + "," + c.departamento + "," + n(c.lat) + "," + n(c.lon) + "," + b(c.activo));
    escribir("ciudades.csv", "id,nombre,departamento,lat,lon,activo", f);

    f.clear();
    for (const auto& r : d.rutas)
        f.push_back(r.origen + "," + r.destino + "," + n(r.km) + "," + s(r.minutos) + "," + s(r.peajes) + "," +
                    s(r.costoPeajes) + "," + b(r.activo));
    escribir("rutas.csv", "origen,destino,km,minutos,peajes,costo_peajes_cop,activo", f);

    f.clear();
    for (const auto& g : d.gasolineras)
        f.push_back(g.marca + "," + s(g.corriente) + "," + s(g.extra) + "," + s(g.acpm) + "," + b(g.activo));
    escribir("gasolineras.csv", "marca,corriente_cop_gal,extra_cop_gal,acpm_cop_gal,activo", f);

    f.clear();
    for (const auto& c : d.categorias)
        f.push_back(c.nombre + "," + c.descripcion + "," + c.categoriaPeaje + "," + n(c.factorPeaje) + "," + b(c.activo));
    escribir("categorias.csv", "categoria,descripcion,categoria_peaje,factor_peaje,activo", f);

    f.clear();
    for (const auto& v : d.vehiculos)
        f.push_back(v.placa + "," + v.marca + "," + v.modelo + "," + s(v.anio) + "," + v.categoria + "," +
                    n(v.kmPorGalon) + "," + v.combustible + "," + b(v.activo));
    escribir("vehiculos.csv", "placa,marca,modelo,anio,categoria,km_por_galon,combustible,activo", f);

    f.clear();
    for (const auto& c : d.conductores)
        f.push_back(c.id + "," + c.nombre + "," + c.documento + "," + c.telefono + "," + c.placa + "," +
                    c.ciudadActual + "," + c.tramoOrigen + "," + c.tramoDestino + "," + n(c.avancePct) + "," +
                    c.estado + "," + b(c.activo));
    escribir("conductores.csv",
             "id,nombre,documento,telefono,placa,ciudad_actual,tramo_origen,tramo_destino,avance_pct,estado,activo", f);

    f.clear();
    for (const auto& g : d.grupos) f.push_back(g.id + "," + g.nombre + "," + g.curso + "," + b(g.activo));
    escribir("grupos.csv", "id,nombre,curso,activo", f);

    f.clear();
    for (const auto& i : d.investigadores)
        f.push_back(i.id + "," + i.nombre + "," + i.iniciales + "," + i.grupo + "," + b(i.activo));
    escribir("investigadores.csv", "id,nombre,iniciales,grupo,activo", f);
}

void exportarIdentificacion(const Datos& d, const std::string& ruta) {
    std::ofstream out(ruta, std::ios::binary | std::ios::trunc);
    if (!out) throw std::runtime_error("No se pudo escribir " + ruta);
    out << "PERA - Programa Estadístico de Rutas de Automóviles\n"
           "Universidad Popular del Cesar - Estructura de datos - Parcial 3\n\n";
    for (const auto& g : d.grupos) {
        if (!g.activo) continue;
        out << g.nombre << " (" << g.id << ") - " << g.curso << "\n";
        for (const auto& i : d.investigadores)
            if (i.activo && i.grupo == g.id) out << "  " << i.iniciales << " - " << i.nombre << " (" << i.id << ")\n";
        out << "\n";
    }
    if (!out) throw std::runtime_error("Error al escribir " + ruta);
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
    for (const auto& i : d.investigadores) {
        bool ok = std::any_of(d.grupos.begin(), d.grupos.end(), [&](const Grupo& g) { return g.id == i.grupo; });
        if (!ok) avisos.push_back("investigadores: grupo desconocido '" + i.grupo + "' en " + i.id);
    }
    for (const auto& c : d.conductores) {
        bool ok = std::any_of(d.vehiculos.begin(), d.vehiculos.end(),
                              [&](const Vehiculo& v) { return v.placa == c.placa; });
        if (!ok) avisos.push_back("conductores: placa desconocida '" + c.placa + "' en " + c.id);
        if (!c.ciudadActual.empty() && !existeCiudad(d, c.ciudadActual))
            avisos.push_back("conductores: ciudad desconocida '" + c.ciudadActual + "' en " + c.id);
    }
}
