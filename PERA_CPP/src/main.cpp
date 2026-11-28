// PERA - Programa Estadístico de Rutas de Automóviles.
#include <algorithm>
#include <iostream>
#include <string>
#include <vector>

#include "datos.hpp"
#include "entrada.hpp"
#include "formato.hpp"
#include "listados.hpp"
#include "tabla.hpp"
#include "ui_crud.hpp"
#include "viaje.hpp"

#ifdef _WIN32
#include <windows.h>
#endif

using entrada::leer;
using entrada::mayus;

namespace {

char preguntarModo(int argc, char** argv) {
    if (argc > 1 && (argv[1][0] == 'A' || argv[1][0] == 'a')) return 'A';
    if (argc > 1 && (argv[1][0] == 'B' || argv[1][0] == 'b')) return 'B';
    while (true) {
        std::cout << "\n=== PERA - Programa Estadístico de Rutas de Automóviles ===\n"
                     "  A) Cargar datos reales precargados\n"
                     "  B) Iniciar el sistema vacío\n";
        std::string linea = leer("Elige una opción (A/B): ");
        if (std::cin.eof() && linea.empty()) return 'B';
        linea = mayus(linea);
        if (linea == "A" || linea == "B") return linea[0];
        std::cout << "Opción no válida. Escribe A o B.\n";
    }
}

std::string nombreCiudad(const Datos& d, const std::string& id) {
    for (const auto& c : d.ciudades)
        if (c.id == id) return c.nombre;
    return id;
}

std::string cadena(const Datos& d, const Camino& c) {
    std::string s;
    for (size_t i = 0; i < c.nodos.size(); ++i) s += (i ? " -> " : "") + nombreCiudad(d, c.nodos[i]);
    return s;
}

void elegirGasolinera(const Datos& d, GasolineraFavorita& fav) {
    if (std::none_of(d.gasolineras.begin(), d.gasolineras.end(), [](const Gasolinera& g) { return g.activo; })) {
        std::cout << "No hay gasolineras activas.\n";
        return;
    }
    listarGasolineras(d);
    const std::string m = mayus(leer("Escribe la marca de tu favorita: "));
    std::string buscada;
    for (const auto& g : d.gasolineras)
        if (mayus(g.marca) == m) buscada = g.marca;
    if (!fav.elegir(d, buscada)) std::cout << "Marca no válida.\n";
    else std::cout << "Gasolinera favorita: " << fav.marca() << ". Todo el combustible se calcula con su precio.\n";
}

void calcularRuta(const Datos& d, const GasolineraFavorita& fav) {
    if (!fav.hay()) { std::cout << "Primero elige tu gasolinera favorita (opción 1).\n"; return; }
    std::string ids;
    for (const auto& c : d.ciudades) if (c.activo) ids += c.id + " ";
    std::cout << "Ciudades: " << ids << "\n";
    const std::string o = mayus(leer("Origen (id): ")), t = mayus(leer("Destino (id): "));
    const Vehiculo* v = buscarVehiculo(d, mayus(leer("Placa del vehículo: ")));
    if (!v) { std::cout << "Vehículo no encontrado o desactivado.\n"; return; }

    try {
        const Grafo gd = grafoDistancia(d), gt = grafoTiempo(d), ge = grafoEconomico(d, *v, fav);
        const struct { const char* titulo; const Grafo* g; } criterios[] = {
            {"Más corta", &gd}, {"Más rápida", &gt}, {"Más económica", &ge}};
        std::vector<std::vector<std::string>> filas;
        std::vector<std::string> detalleRutas;
        for (const auto& cr : criterios) {
            const Camino c = dijkstra(*cr.g, o, t);
            if (!c.existe) { std::cout << "No hay ruta entre " << o << " y " << t << " (o una ciudad no existe).\n"; return; }
            const Resumen r = evaluar(d, c, *v, fav);
            filas.push_back({cr.titulo, fmt::num(r.km), fmt::horas(r.minutos), std::to_string(r.peajes),
                             fmt::pesos(r.costoPeajes), fmt::pesos(r.costoCombustible), fmt::pesos(r.total())});
            detalleRutas.push_back(std::string(cr.titulo) + ": " + cadena(d, c));
        }
        std::cout << "\nVehículo " << v->placa << " (" << v->categoria << ", " << v->combustible
                  << ") | Gasolinera favorita: " << fav.marca() << " a " << fmt::pesos(fav.precioGalon(d, *v)) << "/gal\n";
        tabla::imprimir("Comparación " + nombreCiudad(d, o) + " -> " + nombreCiudad(d, t),
                        {"Criterio", "Km", "Tiempo", "Peajes", "Costo peajes", "Combustible", "Total COP"}, filas);
        for (const auto& s : detalleRutas) std::cout << s << '\n';
    } catch (const std::exception& e) {
        std::cout << "No se pudo calcular: " << e.what() << '\n';
    }
}

void mostrarGrafos(const Datos& d) {
    const Grafo gs[] = {grafoDistancia(d), grafoTiempo(d), grafoPeajes(d, 1.0)};
    std::vector<std::vector<std::string>> f;
    for (const auto& g : gs) f.push_back({g.nombre(), std::to_string(g.nodos()), std::to_string(g.aristas())});
    tabla::imprimir("Grafos construidos (aristas dirigidas)", {"Grafo", "Nodos", "Aristas"}, f);
}

bool guardar(const Datos& d, const std::string& carpeta) {
    try {
        guardarDatos(d, carpeta);
        std::cout << "Cambios guardados en '" << carpeta << "'.\n";
        return true;
    } catch (const std::exception& e) {
        std::cout << "No se pudo guardar: " << e.what() << '\n';
        return false;
    }
}

void menu(Datos& d, const std::string& carpeta) {
    GasolineraFavorita fav;
    bool modificado = false;
    while (true) {
        std::cout << "\n--- Menú PERA ---\n"
                  << "1) Elegir gasolinera favorita" << (fav.hay() ? " [" + fav.marca() + "]" : " [sin elegir]") << "\n"
                  << "2) Calcular ruta (corta / rápida / económica)\n"
                  << "3) Ver los 3 grafos\n"
                  << "4) Ver datos\n"
                  << "5) Gestionar datos (agregar, editar, desactivar, eliminar)\n"
                  << "6) Guardar cambios" << (modificado ? " [hay cambios sin guardar]" : "") << "\n"
                  << "0) Salir\n";
        const std::string op = leer("Opción: ");
        if (op.empty() || op == "0") {
            if (modificado && mayus(leer("Hay cambios sin guardar. ¿Guardarlos? (s/n): ")) == "S") guardar(d, carpeta);
            return;
        }
        if (op == "1") elegirGasolinera(d, fav);
        else if (op == "2") calcularRuta(d, fav);
        else if (op == "3") mostrarGrafos(d);
        else if (op == "4") listarTodo(d);
        else if (op == "5") menuCrud(d, modificado);
        else if (op == "6") { if (guardar(d, carpeta)) modificado = false; }
        else std::cout << "Opción no válida.\n";
    }
}

}  // namespace

int main(int argc, char** argv) {
#ifdef _WIN32
    SetConsoleOutputCP(CP_UTF8);
#endif
    const char modo = preguntarModo(argc, argv);
    const std::string carpeta = argc > 2 ? argv[2] : "data";

    Datos datos;
    if (modo == 'A') {
        std::vector<std::string> avisos;
        try {
            datos = cargarDatos(carpeta, avisos);
        } catch (const std::exception& e) {
            std::cerr << "Error al cargar datos: " << e.what()
                      << "\nEjecuta PERA desde la carpeta PERA_CPP o pasa la ruta: pera.exe A <carpeta_data>\n";
            return 1;
        }
        std::cout << "\nDatos reales cargados desde '" << carpeta << "'.\n";
        for (const auto& a : avisos) std::cout << "  AVISO: " << a << '\n';
    } else {
        datos = datosVacios();
        std::cout << "\nSistema iniciado vacío. Agrega ciudades, rutas y vehículos en la opción 5.\n";
    }

    listarResumen(datos);
    menu(datos, carpeta);
    return 0;
}
