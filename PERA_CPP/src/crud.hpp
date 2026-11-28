#pragma once
#include <string>

#include "modelos.hpp"

// Lógica del CRUD con validación. Cada función devuelve "" si salió bien o el mensaje de error.
//  - agregar: valida y agrega.
//  - editar: reemplaza el registro con la misma clave (la clave no cambia; "activo" se conserva).
//  - estado: desactiva (borrado lógico) o reactiva; no deja desactivar si algo activo depende de él.
//  - eliminar: borrado físico; no deja eliminar si algo lo referencia (se sugiere desactivar).
namespace crud {

using Error = std::string;

// Ciudades (clave: id)
Error agregarCiudad(Datos& d, const Ciudad& c);
Error editarCiudad(Datos& d, const Ciudad& c);
Error estadoCiudad(Datos& d, const std::string& id, bool activo);
Error eliminarCiudad(Datos& d, const std::string& id);

// Rutas (clave: par de ciudades, en cualquier orden)
Error agregarRuta(Datos& d, const Ruta& r);
Error editarRuta(Datos& d, const Ruta& r);
Error estadoRuta(Datos& d, const std::string& a, const std::string& b, bool activo);
Error eliminarRuta(Datos& d, const std::string& a, const std::string& b);
// Peajes de un tramo: cantidad y costo total (categoría I).
Error editarPeajes(Datos& d, const std::string& a, const std::string& b, int peajes, long costo);

// Categorías de vehículo (clave: nombre)
Error agregarCategoria(Datos& d, const Categoria& c);
Error editarCategoria(Datos& d, const Categoria& c);
Error estadoCategoria(Datos& d, const std::string& nombre, bool activo);
Error eliminarCategoria(Datos& d, const std::string& nombre);

// Vehículos (clave: placa)
Error agregarVehiculo(Datos& d, const Vehiculo& v);
Error editarVehiculo(Datos& d, const Vehiculo& v);
Error estadoVehiculo(Datos& d, const std::string& placa, bool activo);
Error eliminarVehiculo(Datos& d, const std::string& placa);

// Conductores (clave: id)
Error agregarConductor(Datos& d, const Conductor& c);
Error editarConductor(Datos& d, const Conductor& c);
Error estadoConductor(Datos& d, const std::string& id, bool activo);
Error eliminarConductor(Datos& d, const std::string& id);
// Grupos (clave: id) e investigadores (clave: id)
Error agregarGrupo(Datos& d, const Grupo& g);
Error editarGrupo(Datos& d, const Grupo& g);
Error estadoGrupo(Datos& d, const std::string& id, bool activo);
Error eliminarGrupo(Datos& d, const std::string& id);
Error agregarInvestigador(Datos& d, const Investigador& i);
Error editarInvestigador(Datos& d, const Investigador& i);
Error estadoInvestigador(Datos& d, const std::string& id, bool activo);
Error eliminarInvestigador(Datos& d, const std::string& id);
std::string siguienteIdGrupo(const Datos& d);          // G02, G03...
std::string siguienteIdInvestigador(const Datos& d);   // I04, I05...
std::string siguienteIdConductor(const Datos& d);  // D009, D010...

}  // namespace crud
