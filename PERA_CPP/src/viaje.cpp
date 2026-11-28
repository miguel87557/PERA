#include "viaje.hpp"

#include <algorithm>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <stdexcept>

bool GasolineraFavorita::elegir(const Datos& d, const std::string& marca) {
    auto it = std::find_if(d.gasolineras.begin(), d.gasolineras.end(),
                           [&](const Gasolinera& g) { return g.activo && g.marca == marca; });
    if (it == d.gasolineras.end()) return false;
    marca_ = it->marca;
    return true;
}

long GasolineraFavorita::precioGalon(const Datos& d, const Vehiculo& v) const {
    if (!marca_) throw std::runtime_error("Elige tu gasolinera favorita antes de calcular combustible");
    for (const auto& g : d.gasolineras) {
        if (g.marca != *marca_ || !g.activo) continue;
        long p = v.combustible == "extra" ? g.extra : v.combustible == "acpm" ? g.acpm : g.corriente;
        if (p <= 0) throw std::runtime_error(g.marca + " no tiene precio de " + v.combustible);
        return p;
    }
    throw std::runtime_error("La gasolinera favorita '" + *marca_ + "' ya no está activa");
}

void guardarFavorita(const GasolineraFavorita& fav, const std::string& carpeta) {
    if (!fav.hay()) return;
    std::filesystem::create_directories(carpeta);
    std::ofstream out(carpeta + "/favorita.txt", std::ios::trunc);
    if (!out) throw std::runtime_error("No se pudo escribir " + carpeta + "/favorita.txt");
    out << fav.marca() << '\n';
}

void cargarFavorita(const Datos& d, GasolineraFavorita& fav, const std::string& carpeta) {
    std::ifstream in(carpeta + "/favorita.txt");
    std::string marca;
    if (in && std::getline(in, marca)) {
        while (!marca.empty() && (marca.back() == '\r' || marca.back() == ' ')) marca.pop_back();
        fav.elegir(d, marca);  // si la marca ya no existe, queda sin elegir
    }
}

const Vehiculo* buscarVehiculo(const Datos& d, const std::string& placa) {
    for (const auto& v : d.vehiculos)
        if (v.activo && v.placa == placa) return &v;
    return nullptr;
}

const Ruta* buscarRuta(const Datos& d, const std::string& a, const std::string& b) {
    for (const auto& r : d.rutas)
        if (r.activo && ((r.origen == a && r.destino == b) || (r.origen == b && r.destino == a))) return &r;
    return nullptr;
}

double factorPeaje(const Datos& d, const Vehiculo& v) {
    for (const auto& c : d.categorias)
        if (c.nombre == v.categoria) return c.factorPeaje;
    return 1.0;
}

Grafo grafoEconomico(const Datos& d, const Vehiculo& v, const GasolineraFavorita& fav) {
    if (v.kmPorGalon <= 0) throw std::runtime_error("El vehículo " + v.placa + " no tiene rendimiento km/galón");
    const double precio = static_cast<double>(fav.precioGalon(d, v));
    const double factor = factorPeaje(d, v);
    return construirGrafo(d, "Económico (COP)", [&](const Ruta& r) {
        return r.costoPeajes * factor + r.km / v.kmPorGalon * precio;
    });
}

Resumen evaluar(const Datos& d, const Camino& camino, const Vehiculo& v, const GasolineraFavorita& fav) {
    Resumen res;
    const double factor = factorPeaje(d, v);
    double peajes = 0;
    for (size_t i = 0; i + 1 < camino.nodos.size(); ++i) {
        const Ruta* r = buscarRuta(d, camino.nodos[i], camino.nodos[i + 1]);
        if (!r) throw std::runtime_error("Tramo inexistente " + camino.nodos[i] + "-" + camino.nodos[i + 1]);
        res.km += r->km;
        res.minutos += r->minutos;
        res.peajes += r->peajes;
        peajes += r->costoPeajes * factor;
    }
    res.costoPeajes = std::lround(peajes);
    if (v.kmPorGalon <= 0) throw std::runtime_error("El vehículo " + v.placa + " no tiene rendimiento km/galón");
    res.galones = res.km / v.kmPorGalon;
    res.costoCombustible = std::lround(res.galones * static_cast<double>(fav.precioGalon(d, v)));
    return res;
}
