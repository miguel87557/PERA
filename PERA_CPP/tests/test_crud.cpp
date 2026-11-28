// Pruebas del CRUD. Compilar y ejecutar (desde PERA_CPP):
//   g++ -std=c++17 -Wall -Wextra src/crud.cpp src/datos.cpp tests/test_crud.cpp -o test_crud.exe && .\test_crud.exe
#include <iostream>

#include "../src/crud.hpp"
#include "../src/datos.hpp"

static int fallos = 0, total = 0;
#define OK(expr)  do { ++total; std::string e_ = (expr); if (!e_.empty()) { ++fallos; std::cout << "FALLA (esperaba ok): " #expr " -> " << e_ << '\n'; } } while (0)
#define ERR(expr) do { ++total; std::string e_ = (expr); if (e_.empty()) { ++fallos; std::cout << "FALLA (esperaba error): " #expr "\n"; } } while (0)
#define CHECK(c)  do { ++total; if (!(c)) { ++fallos; std::cout << "FALLA: " #c "\n"; } } while (0)

int main() {
    std::vector<std::string> avisos;
    Datos d = cargarDatos("data", avisos);
    CHECK(avisos.empty());

    // Ciudades
    ERR(crud::agregarCiudad(d, {"bog", "X", "Y", 4, -74, true}));        // id en minúsculas
    ERR(crud::agregarCiudad(d, {"BOG", "Otra", "Y", 4, -74, true}));     // id repetido
    ERR(crud::agregarCiudad(d, {"XXX", "Bogotá", "Y", 4, -74, true}));   // nombre repetido
    ERR(crud::agregarCiudad(d, {"XXX", "Nueva", "Y", 40, -74, true}));   // latitud fuera de Colombia
    OK(crud::agregarCiudad(d, {"POP", "Popayán", "Cauca", 2.4448, -76.6147, true}));
    OK(crud::editarCiudad(d, {"POP", "Popayán", "Cauca (editado)", 2.4448, -76.6147, true}));
    CHECK(d.ciudades.back().departamento == "Cauca (editado)");

    // Rutas y peajes
    ERR(crud::agregarRuta(d, {"POP", "POP", 10, 10, 0, 0, true}));        // mismo origen y destino
    ERR(crud::agregarRuta(d, {"POP", "ZZZ", 10, 10, 0, 0, true}));        // ciudad inexistente
    ERR(crud::agregarRuta(d, {"POP", "CLO", -5, 10, 0, 0, true}));        // km negativos
    ERR(crud::agregarRuta(d, {"POP", "CLO", 140, 180, 2, 0, true}));      // peajes sin costo
    OK(crud::agregarRuta(d, {"POP", "CLO", 140, 180, 2, 20000, true}));
    ERR(crud::agregarRuta(d, {"CLO", "POP", 140, 180, 2, 20000, true}));  // duplicada (orden inverso)
    ERR(crud::editarPeajes(d, "POP", "CLO", 3, 0));
    OK(crud::editarPeajes(d, "CLO", "POP", 3, 27000));
    CHECK(d.rutas.back().peajes == 3 && d.rutas.back().costoPeajes == 27000);

    // Categorías y vehículos
    ERR(crud::agregarCategoria(d, {"moto", "Moto", "I", 0.5, true}));
    ERR(crud::agregarCategoria(d, {"MOTO", "Moto", "IX", 0.5, true}));
    OK(crud::agregarCategoria(d, {"MOTO", "Motocicleta", "I", 0.5, true}));
    ERR(crud::agregarVehiculo(d, {"AB123", "Honda", "CB", 2022, "MOTO", 90, "corriente", true}));     // placa corta
    ERR(crud::agregarVehiculo(d, {"MMM111", "Honda", "CB", 2022, "NOEXISTE", 90, "corriente", true})); // categoría
    ERR(crud::agregarVehiculo(d, {"MMM111", "Honda", "CB", 2022, "MOTO", 90, "diesel", true}));        // combustible
    ERR(crud::agregarVehiculo(d, {"MMM111", "Honda", "CB", 1950, "MOTO", 90, "corriente", true}));     // año
    OK(crud::agregarVehiculo(d, {"MMM111", "Honda", "CB", 2022, "MOTO", 90, "corriente", true}));
    ERR(crud::agregarVehiculo(d, {"MMM111", "Honda", "CB", 2022, "MOTO", 90, "corriente", true}));     // placa repetida

    // Conductores
    ERR(crud::agregarConductor(d, {"D009", "Ana", "123", "3001234567", "MMM111", "BOG", "", "", 0, "disponible", true}));  // documento corto
    ERR(crud::agregarConductor(d, {"D009", "Ana", "20000001", "2001234567", "MMM111", "BOG", "", "", 0, "disponible", true}));  // teléfono
    ERR(crud::agregarConductor(d, {"D009", "Ana", "20000001", "3001234567", "AAA101", "BOG", "", "", 0, "disponible", true}));  // placa de otro conductor
    ERR(crud::agregarConductor(d, {"D009", "Ana", "20000001", "3001234567", "MMM111", "BOG", "", "", 0, "en_ruta", true}));     // en ciudad y en_ruta
    ERR(crud::agregarConductor(d, {"D009", "Ana", "20000001", "3001234567", "MMM111", "", "BOG", "CLO", 50, "en_ruta", true})); // tramo inexistente
    CHECK(crud::siguienteIdConductor(d) == "D009");
    OK(crud::agregarConductor(d, {"D009", "Ana", "20000001", "3001234567", "MMM111", "", "POP", "CLO", 50, "en_ruta", true}));

    // Borrado lógico y dependencias
    ERR(crud::estadoVehiculo(d, "MMM111", false));    // lo usa un conductor activo
    ERR(crud::estadoRuta(d, "POP", "CLO", false));    // conductor activo en el tramo
    ERR(crud::estadoCiudad(d, "POP", false));         // conductor activo en el tramo
    OK(crud::estadoConductor(d, "D009", false));
    OK(crud::estadoRuta(d, "POP", "CLO", false));
    ERR(crud::estadoConductor(d, "D009", true));      // el tramo está desactivado
    OK(crud::estadoRuta(d, "POP", "CLO", true));
    OK(crud::estadoConductor(d, "D009", true));
    ERR(crud::estadoCategoria(d, "MOTO", false));     // hay un vehículo activo
    ERR(crud::estadoRuta(d, "POP", "CLO", true));     // ya estaba activa

    // Eliminar
    ERR(crud::eliminarCiudad(d, "POP"));              // tiene rutas
    ERR(crud::eliminarCategoria(d, "MOTO"));          // tiene vehículos
    ERR(crud::eliminarVehiculo(d, "MMM111"));         // asignado
    ERR(crud::eliminarRuta(d, "POP", "CLO"));         // conductor en el tramo
    OK(crud::eliminarConductor(d, "D009"));
    OK(crud::eliminarRuta(d, "CLO", "POP"));
    OK(crud::eliminarVehiculo(d, "MMM111"));
    OK(crud::eliminarCategoria(d, "MOTO"));
    OK(crud::eliminarCiudad(d, "POP"));
    ERR(crud::eliminarCiudad(d, "POP"));              // ya no existe

    // Guardar y volver a cargar
    guardarDatos(d, "tmp_prueba");
    std::vector<std::string> av2;
    Datos d2 = cargarDatos("tmp_prueba", av2);
    CHECK(av2.empty());
    CHECK(d2.ciudades.size() == d.ciudades.size() && d2.rutas.size() == d.rutas.size());
    CHECK(d2.conductores.size() == d.conductores.size() && d2.vehiculos.size() == d.vehiculos.size());

    std::cout << (total - fallos) << "/" << total << " pruebas pasaron\n";
    return fallos == 0 ? 0 : 1;
}
