#pragma once
#include <ctime>
#include <string>
#include <vector>

#include "modelos.hpp"

// Ubicación de un conductor: en una ciudad, o en un tramo con % de avance (posición en línea recta
// entre las dos ciudades del tramo, aproximada).
struct Posicion {
    bool ok = false;
    double lat = 0, lon = 0;
    std::string texto;  // "en Bogotá" o "Bogotá -> Tunja (40%)"
};
Posicion posicion(const Datos& d, const Conductor& c);

// Tiempo estimado de llegada (ETA) por la ruta más rápida desde donde está el conductor.
struct Eta {
    bool ok = false;
    std::string error;
    int minutos = 0;                 // minutos restantes, redondeados al minuto
    double km = 0;                   // km restantes
    std::vector<std::string> ruta;   // ids de ciudades desde la siguiente parada hasta el destino
    std::time_t llegada = 0;
};
Eta calcularEta(const Datos& d, const Conductor& c, const std::string& destino, std::time_t ahora);

// Simula el paso del tiempo: los conductores en_ruta avanzan por su tramo; al completarlo quedan
// disponibles en la ciudad de llegada. Devuelve un texto por cada llegada.
std::vector<std::string> avanzar(Datos& d, int minutos);

struct Candidato {
    const Conductor* conductor;
    Eta eta;
};
// Conductores activos (sin los que están en descanso) ordenados por menor ETA hacia `origen`.
std::vector<Candidato> masCercanos(const Datos& d, const std::string& origen, std::time_t ahora);

std::string formatoHora(std::time_t t);  // dd/mm HH:MM, hora local
