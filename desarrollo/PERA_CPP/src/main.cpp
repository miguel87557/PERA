// PERA - Programa Estadístico de Rutas de Automóviles.
#include <algorithm>
#include <iostream>
#include <string>
#include <vector>

#include "datos.hpp"
#include "entrada.hpp"
#include "formato.hpp"
#include "listados.hpp"
#include "optimizador.hpp"
#include "reportes.hpp"
#include "seguimiento.hpp"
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

void elegirGasolinera(const Datos& d, GasolineraFavorita& fav, const std::string& carpeta) {
    if (std::none_of(d.gasolineras.begin(), d.gasolineras.end(), [](const Gasolinera& g) { return g.activo; })) {
        std::cout << "No hay gasolineras activas.\n";
        return;
    }
    listarGasolineras(d);
    const std::string m = mayus(leer("Escribe la marca de tu favorita: "));
    std::string buscada;
    for (const auto& g : d.gasolineras)
        if (mayus(g.marca) == m) buscada = g.marca;
    if (!fav.elegir(d, buscada)) { std::cout << "Marca no válida.\n"; return; }
    std::cout << "Gasolinera favorita: " << fav.marca() << ". Todo el combustible se calcula con su precio.\n";
    try {
        guardarFavorita(fav, carpeta);
    } catch (const std::exception& e) {
        std::cout << "No se pudo recordar la favorita: " << e.what() << '\n';
    }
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
        const Analisis a = analizar(d, o, t, *v, fav);
        std::vector<std::vector<std::string>> filas;
        for (const Opcion* op : {&a.corta, &a.rapida, &a.economica}) {
            const Resumen& r = op->resumen;
            filas.push_back({op->criterio, fmt::num(r.km), fmt::horas(r.minutos), std::to_string(r.peajes),
                             fmt::pesos(r.costoPeajes), fmt::pesos(r.costoCombustible), fmt::pesos(r.total())});
        }
        std::cout << "\nVehículo " << v->placa << " (" << v->categoria << ", " << v->combustible
                  << ") | Gasolinera favorita: " << fav.marca() << " a " << fmt::pesos(fav.precioGalon(d, *v)) << "/gal\n";
        tabla::imprimir("Comparación " + nombreCiudad(d, o) + " -> " + nombreCiudad(d, t),
                        {"Criterio", "Km", "Tiempo", "Peajes", "Costo peajes", "Combustible", "Total COP"}, filas);
        for (const Opcion* op : {&a.corta, &a.rapida, &a.economica})
            std::cout << op->criterio << ": " << cadena(d, op->camino) << '\n';
        std::cout << "\nRecomendaciones:\n";
        for (const auto& s : a.alertas) std::cout << "  * " << s << '\n';
    } catch (const std::exception& e) {
        std::cout << "No se pudo calcular: " << e.what() << '\n';
    }
}

void ubicaciones(const Datos& d, std::time_t ahora) {
    std::vector<std::vector<std::string>> f;
    for (const auto& c : d.conductores) {
        if (!c.activo) continue;
        const Posicion p = posicion(d, c);
        f.push_back({c.id, c.nombre, c.placa, c.estado, p.ok ? p.texto : "sin ubicación",
                     p.ok ? fmt::num(p.lat, 4) + ", " + fmt::num(p.lon, 4) : "-"});
    }
    tabla::imprimir("Ubicación de conductores a las " + formatoHora(ahora),
                    {"Id", "Conductor", "Placa", "Estado", "Dónde está", "Lat, Lon"}, f);
}

void etaConductor(const Datos& d, std::time_t ahora) {
    const std::string id = mayus(leer("Id del conductor: "));
    const Conductor* c = nullptr;
    for (const auto& x : d.conductores) if (x.activo && x.id == id) c = &x;
    if (!c) { std::cout << "Conductor no encontrado o desactivado.\n"; return; }
    const std::string destino = mayus(leer("Ciudad de destino (id): "));
    const Eta e = calcularEta(d, *c, destino, ahora);
    if (!e.ok) { std::cout << "No se pudo calcular: " << e.error << '\n'; return; }
    const std::string donde = posicion(d, *c).texto;
    std::cout << "\n" << c->nombre << (donde.rfind("en ", 0) == 0 ? " está " : " va por el tramo ") << donde << ".\n"
              << "Llega a " << nombreCiudad(d, destino) << " el " << formatoHora(e.llegada) << " (en "
              << fmt::horas(e.minutos) << ", " << fmt::num(e.km) << " km por la ruta más rápida).\n"
              << "Pasa por: " << cadena(d, Camino{true, e.ruta, 0}) << '\n';
}

void masCercano(const Datos& d, std::time_t ahora) {
    const std::string origen = mayus(leer("Ciudad donde se necesita un conductor (id): "));
    const auto lista = masCercanos(d, origen, ahora);
    if (lista.empty()) { std::cout << "No hay conductores disponibles que lleguen a esa ciudad.\n"; return; }
    std::vector<std::vector<std::string>> f;
    for (const auto& c : lista)
        f.push_back({c.conductor->id, c.conductor->nombre, c.conductor->placa, posicion(d, *c.conductor).texto,
                     fmt::horas(c.eta.minutos), fmt::num(c.eta.km), formatoHora(c.eta.llegada)});
    tabla::imprimir("Conductores más cercanos a " + nombreCiudad(d, origen) + " (sin los que están en descanso)",
                    {"Id", "Conductor", "Placa", "Dónde está", "ETA", "Km", "Llega"}, f);
    std::cout << "Recomendado: " << lista.front().conductor->nombre << " (" << fmt::horas(lista.front().eta.minutos) << ").\n";
}

void menuConductores(Datos& d, bool& modificado) {
    while (true) {
        std::cout << "\n--- Conductores en ruta ---\n1) Dónde está cada conductor\n2) ETA de un conductor a un destino\n"
                     "3) Conductor más cercano a una ciudad\n4) Avanzar el tiempo (simulación)\n0) Volver\n";
        const std::string op = leer("Opción: ");
        const std::time_t ahora = std::time(nullptr);
        if (op.empty() || op == "0") return;
        if (op == "1") ubicaciones(d, ahora);
        else if (op == "2") etaConductor(d, ahora);
        else if (op == "3") masCercano(d, ahora);
        else if (op == "4") {
            double min = 0;
            if (!entrada::numero(leer("Minutos que pasan (1 a 1440): "), min) || min < 1 || min > 1440) {
                std::cout << "Escribe un número de minutos entre 1 y 1440.\n";
                continue;
            }
            const auto eventos = avanzar(d, static_cast<int>(min));
            modificado = true;
            for (const auto& e : eventos) std::cout << "  " << e << '\n';
            if (eventos.empty()) std::cout << "  Nadie llegó a su destino todavía.\n";
            ubicaciones(d, ahora + static_cast<std::time_t>(min) * 60);
        } else std::cout << "Opción no válida.\n";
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

void exportar(const Datos& d, const std::string& carpeta) {
    const std::string ruta = carpeta + "/identificacion_estudiantes.txt";
    try {
        exportarIdentificacion(d, ruta);
        std::cout << "Identificación de los estudiantes guardada en '" << ruta << "'.\n";
    } catch (const std::exception& e) {
        std::cout << "No se pudo exportar: " << e.what() << '\n';
    }
}

void menu(Datos& d, const std::string& carpeta) {
    GasolineraFavorita fav;
    cargarFavorita(d, fav, carpeta);
    bool modificado = false;
    while (true) {
        std::cout << "\n=== PERA - Menú principal ===\n"
                  << "1) Gasolinera favorita" << (fav.hay() ? " [" + fav.marca() + "]" : " [sin elegir]") << "\n"
                  << "2) Calcular ruta y recomendaciones\n"
                  << "3) Conductores: ubicación, ETA y simulación\n"
                  << "4) Estadísticas y reportes\n"
                  << "5) Gestionar datos (agregar, editar, desactivar, eliminar)\n"
                  << "6) Ver datos y grafos\n"
                  << "7) Guardar cambios" << (modificado ? " [hay cambios sin guardar]" : "") << "\n"
                  << "8) Exportar identificación de los estudiantes (.txt)\n"
                  << "0) Salir\n";
        const std::string op = leer("Opción: ");
        if (op.empty() || op == "0") {
            if (modificado && mayus(leer("Hay cambios sin guardar. ¿Guardarlos? (s/n): ")) == "S") guardar(d, carpeta);
            return;
        }
        if (op == "1") elegirGasolinera(d, fav, carpeta);
        else if (op == "2") calcularRuta(d, fav);
        else if (op == "3") menuConductores(d, modificado);
        else if (op == "4") menuEstadisticas(d);
        else if (op == "5") menuCrud(d, modificado);
        else if (op == "6") { listarTodo(d); mostrarGrafos(d); }
        else if (op == "7") { if (guardar(d, carpeta)) modificado = false; }
        else if (op == "8") exportar(d, carpeta);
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
