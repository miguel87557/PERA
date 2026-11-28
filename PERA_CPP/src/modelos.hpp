#pragma once
#include <string>
#include <vector>

// Entidades de PERA. "activo" es el borrado lógico (false = desactivado, no se elimina).

struct Ciudad {
    std::string id, nombre, departamento;
    double lat = 0, lon = 0;
    bool activo = true;
};

struct Ruta {  // un tramo vale en ambos sentidos
    std::string origen, destino;
    double km = 0;
    int minutos = 0;
    int peajes = 0;
    long costoPeajes = 0;  // COP, categoría I
    bool activo = true;
};

struct Gasolinera {
    std::string marca;
    long corriente = 0, extra = 0, acpm = 0;  // COP por galón
    bool activo = true;
};

struct Categoria {
    std::string nombre, descripcion, categoriaPeaje;
    double factorPeaje = 1.0;
    bool activo = true;
};

struct Vehiculo {
    std::string placa, marca, modelo;
    int anio = 0;
    std::string categoria;
    double kmPorGalon = 0;
    std::string combustible;  // corriente | extra | acpm
    bool activo = true;
};

struct Conductor {
    std::string id, nombre, documento, telefono, placa;
    std::string ciudadActual;                   // vacío si va en un tramo
    std::string tramoOrigen, tramoDestino;      // tramo actual
    double avancePct = 0;
    std::string estado;                         // disponible | en_ruta | descanso
    bool activo = true;
};

struct Datos {
    std::vector<Ciudad> ciudades;
    std::vector<Ruta> rutas;
    std::vector<Gasolinera> gasolineras;
    std::vector<Categoria> categorias;
    std::vector<Vehiculo> vehiculos;
    std::vector<Conductor> conductores;

    bool vacio() const {
        return ciudades.empty() && rutas.empty() && gasolineras.empty() &&
               categorias.empty() && vehiculos.empty() && conductores.empty();
    }
};
