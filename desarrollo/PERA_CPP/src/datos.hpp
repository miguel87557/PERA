#pragma once
#include <string>
#include <vector>

#include "modelos.hpp"

// Opción B: sistema sin datos.
Datos datosVacios();

// Opción A: lee los CSV de `carpeta`. Las filas con error se omiten y quedan en `avisos`.
// Lanza std::runtime_error si falta algún archivo.
Datos cargarDatos(const std::string& carpeta, std::vector<std::string>& avisos);

// Escribe los 8 CSV en `carpeta` (la crea si no existe). Lanza std::runtime_error si no puede escribir.
void guardarDatos(const Datos& d, const std::string& carpeta);

// Escribe un texto con la identificación de los estudiantes (grupos e investigadores activos).
void exportarIdentificacion(const Datos& d, const std::string& ruta);  // lanza std::runtime_error

// Revisa referencias entre entidades (rutas -> ciudades, vehículos -> categorías, etc.).
void validarReferencias(const Datos& d, std::vector<std::string>& avisos);
