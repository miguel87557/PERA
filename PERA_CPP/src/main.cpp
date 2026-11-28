// PERA - Programa Estadístico de Rutas de Automóviles (Loop 1.1: carga de datos).
#include <algorithm>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <string>

#include <cctype>

#include "csv.hpp"
#include "datos.hpp"
#include "tabla.hpp"
#include "viaje.hpp"

#ifdef _WIN32
#include <windows.h>
#endif

namespace {

std::string num(double v, int dec = 0) {
    std::ostringstream os;
    os << std::fixed << std::setprecision(dec) << v;
    return os.str();
}

// Miles con punto, estilo colombiano: 1234567 -> 1.234.567
std::string pesos(long v) {
    std::string s = std::to_string(v), r;
    int c = 0;
    for (int i = static_cast<int>(s.size()) - 1; i >= 0; --i) {
        r.insert(r.begin(), s[i]);
        if (++c % 3 == 0 && i > 0) r.insert(r.begin(), '.');
    }
    return "$" + r;
}

std::string horas(int minutos) {
    return std::to_string(minutos / 60) + " h " + std::to_string(minutos % 60) + " min";
}

std::string estado(bool activo) { return activo ? "activo" : "inactivo"; }

char preguntarModo(int argc, char** argv) {
    if (argc > 1 && (argv[1][0] == 'A' || argv[1][0] == 'a')) return 'A';
    if (argc > 1 && (argv[1][0] == 'B' || argv[1][0] == 'b')) return 'B';
    while (true) {
        std::cout << "\n=== PERA - Programa Estadístico de Rutas de Automóviles ===\n"
                     "  A) Cargar datos reales precargados\n"
                     "  B) Iniciar el sistema vacío\n"
                     "Elige una opción (A/B): ";
        std::string linea;
        if (!std::getline(std::cin, linea)) return 'B';
        if (!linea.empty() && (linea[0] == 'A' || linea[0] == 'a')) return 'A';
        if (!linea.empty() && (linea[0] == 'B' || linea[0] == 'b')) return 'B';
        std::cout << "Opción no válida. Escribe A o B.\n";
    }
}

void resumen(const Datos& d) {
    tabla::imprimir("Resumen de datos cargados", {"Entidad", "Registros", "Activos"},
        {{"Ciudades", std::to_string(d.ciudades.size()),
          std::to_string(std::count_if(d.ciudades.begin(), d.ciudades.end(), [](auto& x) { return x.activo; }))},
         {"Rutas", std::to_string(d.rutas.size()),
          std::to_string(std::count_if(d.rutas.begin(), d.rutas.end(), [](auto& x) { return x.activo; }))},
         {"Gasolineras", std::to_string(d.gasolineras.size()),
          std::to_string(std::count_if(d.gasolineras.begin(), d.gasolineras.end(), [](auto& x) { return x.activo; }))},
         {"Categorías", std::to_string(d.categorias.size()),
          std::to_string(std::count_if(d.categorias.begin(), d.categorias.end(), [](auto& x) { return x.activo; }))},
         {"Vehículos", std::to_string(d.vehiculos.size()),
          std::to_string(std::count_if(d.vehiculos.begin(), d.vehiculos.end(), [](auto& x) { return x.activo; }))},
         {"Conductores", std::to_string(d.conductores.size()),
          std::to_string(std::count_if(d.conductores.begin(), d.conductores.end(), [](auto& x) { return x.activo; }))}});
}

void detalle(const Datos& d) {
    std::vector<std::vector<std::string>> f;
    for (const auto& c : d.ciudades)
        f.push_back({c.id, c.nombre, c.departamento, num(c.lat, 4), num(c.lon, 4), estado(c.activo)});
    tabla::imprimir("Ciudades", {"Id", "Ciudad", "Departamento", "Lat", "Lon", "Estado"}, f);

    f.clear();
    for (const auto& r : d.rutas)
        f.push_back({r.origen + " <-> " + r.destino, num(r.km), horas(r.minutos),
                     std::to_string(r.peajes), pesos(r.costoPeajes), estado(r.activo)});
    tabla::imprimir("Rutas (cat. I)", {"Tramo", "Km", "Tiempo", "Peajes", "Costo peajes", "Estado"}, f);

    f.clear();
    for (const auto& g : d.gasolineras)
        f.push_back({g.marca, pesos(g.corriente), pesos(g.extra), pesos(g.acpm), estado(g.activo)});
    tabla::imprimir("Gasolineras (COP por galón)", {"Marca", "Corriente", "Extra", "ACPM", "Estado"}, f);

    f.clear();
    for (const auto& v : d.vehiculos)
        f.push_back({v.placa, v.marca + " " + v.modelo, v.categoria, num(v.kmPorGalon, 1),
                     v.combustible, estado(v.activo)});
    tabla::imprimir("Vehículos", {"Placa", "Vehículo", "Categoría", "Km/gal", "Combustible", "Estado"}, f);

    f.clear();
    for (const auto& c : d.conductores) {
        std::string ubic = c.ciudadActual.empty()
            ? c.tramoOrigen + "->" + c.tramoDestino + " (" + num(c.avancePct) + "%)"
            : "en " + c.ciudadActual;
        f.push_back({c.id, c.nombre, c.placa, ubic, c.estado, estado(c.activo)});
    }
    tabla::imprimir("Conductores", {"Id", "Nombre", "Placa", "Ubicación", "Estado", "Registro"}, f);
}

std::string leer(const std::string& pregunta) {
    std::cout << pregunta;
    std::string s;
    if (!std::getline(std::cin, s)) return "";
    s = csv::recortar(s);
    return s;
}

std::string mayus(std::string s) {
    for (auto& c : s) c = static_cast<char>(std::toupper(static_cast<unsigned char>(c)));
    return s;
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
    std::vector<std::vector<std::string>> f;
    for (const auto& g : d.gasolineras)
        if (g.activo) f.push_back({g.marca, pesos(g.corriente), pesos(g.extra), pesos(g.acpm)});
    if (f.empty()) { std::cout << "No hay gasolineras activas.\n"; return; }
    tabla::imprimir("Gasolineras (COP por galón)", {"Marca", "Corriente", "Extra", "ACPM"}, f);
    const std::string m = leer("Escribe la marca de tu favorita: ");
    std::string buscada;
    for (const auto& g : d.gasolineras)
        if (mayus(g.marca) == mayus(m)) buscada = g.marca;
    if (!fav.elegir(d, buscada)) std::cout << "Marca no válida.\n";
    else std::cout << "Gasolinera favorita: " << fav.marca() << ". Todo el combustible se calcula con su precio.\n";
}

void calcularRuta(const Datos& d, const GasolineraFavorita& fav) {
    if (!fav.hay()) { std::cout << "Primero elige tu gasolinera favorita (opción 1).\n"; return; }
    std::string ids;
    for (const auto& c : d.ciudades) if (c.activo) ids += c.id + " ";
    std::cout << "Ciudades: " << ids << "\n";
    const std::string o = mayus(leer("Origen (id): ")), t = mayus(leer("Destino (id): "));
    const std::string placa = mayus(leer("Placa del vehículo: "));
    const Vehiculo* v = buscarVehiculo(d, placa);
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
            filas.push_back({cr.titulo, num(r.km), horas(r.minutos), std::to_string(r.peajes),
                             pesos(r.costoPeajes), pesos(r.costoCombustible), pesos(r.total())});
            detalleRutas.push_back(std::string(cr.titulo) + ": " + cadena(d, c));
        }
        std::cout << "\nVehículo " << v->placa << " (" << v->categoria << ", " << v->combustible
                  << ") | Gasolinera favorita: " << fav.marca() << " a " << pesos(fav.precioGalon(d, *v)) << "/gal\n";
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

void menu(const Datos& d) {
    GasolineraFavorita fav;
    while (true) {
        std::cout << "\n--- Menú PERA ---\n"
                  << "1) Elegir gasolinera favorita" << (fav.hay() ? " [" + fav.marca() + "]" : " [sin elegir]") << "\n"
                  << "2) Calcular ruta (corta / rápida / económica)\n"
                  << "3) Ver los 3 grafos\n"
                  << "4) Ver datos\n"
                  << "0) Salir\n";
        const std::string op = leer("Opción: ");
        if (op.empty() || op == "0") return;
        if (op == "1") elegirGasolinera(d, fav);
        else if (op == "2") calcularRuta(d, fav);
        else if (op == "3") mostrarGrafos(d);
        else if (op == "4") { resumen(d); detalle(d); }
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
        std::cout << "\nSistema iniciado vacío. Agrega ciudades, rutas y vehículos desde el CRUD (Loop 2.1).\n";
    }

    resumen(datos);
    menu(datos);
    return 0;
}
