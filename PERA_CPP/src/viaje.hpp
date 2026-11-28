#pragma once
#include <optional>
#include <string>

#include "grafo.hpp"
#include "modelos.hpp"

// Gasolinera favorita: el costo de combustible se calcula SOLO con el precio de esta estación.
// Sin favorita elegida, los cálculos de combustible se rechazan (lanzan std::runtime_error).
class GasolineraFavorita {
public:
    // Devuelve false si la marca no existe o está desactivada.
    bool elegir(const Datos& d, const std::string& marca);
    bool hay() const { return marca_.has_value(); }
    const std::string& marca() const { return *marca_; }

    // COP por galón del combustible del vehículo en la estación favorita.
    long precioGalon(const Datos& d, const Vehiculo& v) const;

private:
    std::optional<std::string> marca_;
};

// La favorita se guarda en `carpeta`/favorita.txt para recordarla al abrir el programa.
void guardarFavorita(const GasolineraFavorita& fav, const std::string& carpeta);  // lanza runtime_error
void cargarFavorita(const Datos& d, GasolineraFavorita& fav, const std::string& carpeta);  // sin archivo: no hace nada

const Vehiculo* buscarVehiculo(const Datos& d, const std::string& placa);  // solo activos
const Ruta* buscarRuta(const Datos& d, const std::string& a, const std::string& b);
double factorPeaje(const Datos& d, const Vehiculo& v);  // 1.0 si la categoría no existe

// Peajes (con factor de categoría) + combustible a precio de la favorita, en COP.
Grafo grafoEconomico(const Datos& d, const Vehiculo& v, const GasolineraFavorita& fav);

struct Resumen {
    double km = 0;
    int minutos = 0;
    int peajes = 0;
    long costoPeajes = 0;
    double galones = 0;
    long costoCombustible = 0;
    long total() const { return costoPeajes + costoCombustible; }
};

// Suma los tramos de `camino` (lista de ids de ciudades).
Resumen evaluar(const Datos& d, const Camino& camino, const Vehiculo& v, const GasolineraFavorita& fav);
