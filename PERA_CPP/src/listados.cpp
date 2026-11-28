#include "listados.hpp"

#include <algorithm>

#include "formato.hpp"
#include "tabla.hpp"

using fmt::estado;

void listarResumen(const Datos& d) {
    auto fila = [](const std::string& nombre, const auto& v) {
        const auto activos = std::count_if(v.begin(), v.end(), [](const auto& x) { return x.activo; });
        return std::vector<std::string>{nombre, std::to_string(v.size()), std::to_string(activos)};
    };
    tabla::imprimir("Resumen de datos", {"Entidad", "Registros", "Activos"},
                    {fila("Ciudades", d.ciudades), fila("Rutas", d.rutas), fila("Gasolineras", d.gasolineras),
                     fila("Categorías", d.categorias), fila("Vehículos", d.vehiculos),
                     fila("Conductores", d.conductores), fila("Grupos", d.grupos),
                     fila("Investigadores", d.investigadores)});
}

void listarCiudades(const Datos& d) {
    std::vector<std::vector<std::string>> f;
    for (const auto& c : d.ciudades)
        f.push_back({c.id, c.nombre, c.departamento, fmt::num(c.lat, 4), fmt::num(c.lon, 4), estado(c.activo)});
    tabla::imprimir("Ciudades", {"Id", "Ciudad", "Departamento", "Lat", "Lon", "Estado"}, f);
}

void listarRutas(const Datos& d) {
    std::vector<std::vector<std::string>> f;
    for (const auto& r : d.rutas)
        f.push_back({r.origen + " <-> " + r.destino, fmt::num(r.km), fmt::horas(r.minutos),
                     std::to_string(r.peajes), fmt::pesos(r.costoPeajes), estado(r.activo)});
    tabla::imprimir("Rutas (peajes cat. I)", {"Tramo", "Km", "Tiempo", "Peajes", "Costo peajes", "Estado"}, f);
}

void listarPeajes(const Datos& d) {
    std::vector<std::vector<std::string>> f;
    for (const auto& r : d.rutas)
        f.push_back({r.origen + " <-> " + r.destino, std::to_string(r.peajes), fmt::pesos(r.costoPeajes),
                     estado(r.activo)});
    tabla::imprimir("Peajes por tramo (cat. I)", {"Tramo", "Peajes", "Costo total", "Estado"}, f);
}

void listarGasolineras(const Datos& d) {
    std::vector<std::vector<std::string>> f;
    for (const auto& g : d.gasolineras)
        f.push_back({g.marca, fmt::pesos(g.corriente), fmt::pesos(g.extra), fmt::pesos(g.acpm), estado(g.activo)});
    tabla::imprimir("Gasolineras (COP por galón)", {"Marca", "Corriente", "Extra", "ACPM", "Estado"}, f);
}

void listarCategorias(const Datos& d) {
    std::vector<std::vector<std::string>> f;
    for (const auto& c : d.categorias)
        f.push_back({c.nombre, c.descripcion, c.categoriaPeaje, fmt::num(c.factorPeaje, 2), estado(c.activo)});
    tabla::imprimir("Categorías de vehículo", {"Categoría", "Descripción", "Peaje", "Factor", "Estado"}, f);
}

void listarVehiculos(const Datos& d) {
    std::vector<std::vector<std::string>> f;
    for (const auto& v : d.vehiculos)
        f.push_back({v.placa, v.marca + " " + v.modelo, std::to_string(v.anio), v.categoria,
                     fmt::num(v.kmPorGalon, 1), v.combustible, estado(v.activo)});
    tabla::imprimir("Vehículos", {"Placa", "Vehículo", "Año", "Categoría", "Km/gal", "Combustible", "Estado"}, f);
}

void listarConductores(const Datos& d) {
    std::vector<std::vector<std::string>> f;
    for (const auto& c : d.conductores) {
        const std::string ubic = c.ciudadActual.empty()
            ? c.tramoOrigen + "->" + c.tramoDestino + " (" + fmt::num(c.avancePct) + "%)"
            : "en " + c.ciudadActual;
        f.push_back({c.id, c.nombre, c.documento, c.telefono, c.placa, ubic, c.estado, estado(c.activo)});
    }
    tabla::imprimir("Conductores", {"Id", "Nombre", "Documento", "Teléfono", "Placa", "Ubicación", "Estado", "Registro"}, f);
}

void listarGrupos(const Datos& d) {
    std::vector<std::vector<std::string>> f;
    for (const auto& g : d.grupos) f.push_back({g.id, g.nombre, g.curso, estado(g.activo)});
    tabla::imprimir("Grupos", {"Id", "Nombre", "Curso", "Estado"}, f);
}

void listarInvestigadores(const Datos& d) {
    std::vector<std::vector<std::string>> f;
    for (const auto& i : d.investigadores) f.push_back({i.id, i.nombre, i.iniciales, i.grupo, estado(i.activo)});
    tabla::imprimir("Investigadores", {"Id", "Nombre", "Iniciales", "Grupo", "Estado"}, f);
}

void listarTodo(const Datos& d) {
    listarResumen(d);
    listarCiudades(d);
    listarRutas(d);
    listarGasolineras(d);
    listarCategorias(d);
    listarVehiculos(d);
    listarConductores(d);
    listarGrupos(d);
    listarInvestigadores(d);
}
