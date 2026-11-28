#pragma once
#include <string>
#include <vector>

#include "viaje.hpp"

// Compara la ruta más corta, la más rápida y la más económica (peajes + combustible de la
// gasolinera favorita) y genera alertas y recomendaciones para reducir costos y mejorar la movilidad.
struct Opcion {
    std::string criterio;
    Camino camino;
    Resumen resumen;
};

struct Analisis {
    Opcion corta, rapida, economica;
    std::vector<std::string> alertas;
};

// Lanza std::runtime_error si no hay ruta, si falta la favorita o si el vehículo no tiene rendimiento.
Analisis analizar(const Datos& d, const std::string& origen, const std::string& destino,
                  const Vehiculo& v, const GasolineraFavorita& fav);
