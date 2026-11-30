// ============================================================================
// PERA - Programa Estadístico de Rutas de Automóviles
// Universidad Popular del Cesar - Estructura de datos - Parcial 3
// Autores: MG, MJ, JA
//
// Programa en C++ (versión C++17, sin librerías externas).
//   Compilar:  g++ -std=c++17 -O2 MG-MJ-JA.cpp -o pera.exe
//   Ejecutar:  pera.exe            (pregunta si cargar los datos reales o iniciar vacío)
//              pera.exe A [carpeta_data]     datos reales      pera.exe B   sistema vacío
// Los datos se leen y se guardan en la carpeta data/ (archivos CSV).
// Este archivo reúne los módulos del proyecto en uno solo; se genera con tools/generar_entrega.py.
// ============================================================================
#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstddef>
#include <cstdlib>
#include <ctime>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iomanip>
#include <iostream>
#include <limits>
#include <map>
#include <optional>
#include <queue>
#include <sstream>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

// ======================================================================
// Módulo: modelos.hpp
// ======================================================================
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

// Datos del equipo que entrega el trabajo.
struct Grupo {
    std::string id, nombre, curso;
    bool activo = true;
};

struct Investigador {
    std::string id, nombre, iniciales, grupo;  // grupo = id del grupo al que pertenece
    bool activo = true;
};

struct Datos {
    std::vector<Ciudad> ciudades;
    std::vector<Ruta> rutas;
    std::vector<Gasolinera> gasolineras;
    std::vector<Categoria> categorias;
    std::vector<Vehiculo> vehiculos;
    std::vector<Conductor> conductores;
    std::vector<Grupo> grupos;
    std::vector<Investigador> investigadores;

    bool vacio() const {
        return ciudades.empty() && rutas.empty() && gasolineras.empty() &&
               categorias.empty() && vehiculos.empty() && conductores.empty() &&
               grupos.empty() && investigadores.empty();
    }
};

// ======================================================================
// Módulo: csv.hpp
// ======================================================================
// Lector CSV mínimo: separa por coma, ignora líneas vacías y las que empiezan con '#',
// y descarta la primera fila válida (encabezado). No admite comas dentro de un campo.
namespace csv {

inline std::string recortar(const std::string& s) {
    size_t a = s.find_first_not_of(" \t\r\n");
    if (a == std::string::npos) return "";
    size_t b = s.find_last_not_of(" \t\r\n");
    return s.substr(a, b - a + 1);
}

inline std::vector<std::vector<std::string>> leer(const std::string& ruta) {
    std::ifstream in(ruta, std::ios::binary);
    if (!in) throw std::runtime_error("No se pudo abrir " + ruta);
    std::vector<std::vector<std::string>> filas;
    std::string linea;
    bool primera = true, inicio = true;
    while (std::getline(in, linea)) {
        if (inicio && linea.size() >= 3 && linea.compare(0, 3, "\xEF\xBB\xBF") == 0) linea.erase(0, 3);
        inicio = false;
        linea = recortar(linea);
        if (linea.empty() || linea[0] == '#') continue;
        if (primera) { primera = false; continue; }
        std::vector<std::string> campos;
        size_t ini = 0;
        while (true) {
            size_t p = linea.find(',', ini);
            if (p == std::string::npos) { campos.push_back(recortar(linea.substr(ini))); break; }
            campos.push_back(recortar(linea.substr(ini, p - ini)));
            ini = p + 1;
        }
        filas.push_back(std::move(campos));
    }
    return filas;
}

inline double aDouble(const std::string& s) {
    char* fin = nullptr;
    double v = std::strtod(s.c_str(), &fin);
    if (s.empty() || *fin != '\0') throw std::invalid_argument("número inválido '" + s + "'");
    return v;
}

inline long aLong(const std::string& s) {
    char* fin = nullptr;
    long v = std::strtol(s.c_str(), &fin, 10);
    if (s.empty() || *fin != '\0') throw std::invalid_argument("entero inválido '" + s + "'");
    return v;
}

}  // namespace csv

// ======================================================================
// Módulo: tabla.hpp
// ======================================================================
// Tablas ASCII. Cuenta caracteres UTF-8 (no bytes) para que las tildes no desalineen columnas.
namespace tabla {

inline size_t ancho(const std::string& s) {
    size_t n = 0;
    for (unsigned char c : s)
        if ((c & 0xC0) != 0x80) ++n;
    return n;
}

inline void imprimir(const std::string& titulo, const std::vector<std::string>& cab,
                     const std::vector<std::vector<std::string>>& filas) {
    std::vector<size_t> w(cab.size());
    for (size_t i = 0; i < cab.size(); ++i) w[i] = ancho(cab[i]);
    for (const auto& f : filas)
        for (size_t i = 0; i < f.size() && i < w.size(); ++i) w[i] = std::max(w[i], ancho(f[i]));

    auto linea = [&] {
        std::cout << '+';
        for (size_t x : w) std::cout << std::string(x + 2, '-') << '+';
        std::cout << '\n';
    };
    auto fila = [&](const std::vector<std::string>& f) {
        std::cout << '|';
        for (size_t i = 0; i < w.size(); ++i) {
            const std::string& c = i < f.size() ? f[i] : std::string();
            std::cout << ' ' << c << std::string(w[i] - ancho(c), ' ') << " |";
        }
        std::cout << '\n';
    };

    std::cout << "\n" << titulo << "\n";
    linea();
    fila(cab);
    linea();
    for (const auto& f : filas) fila(f);
    linea();
}

}  // namespace tabla

// ======================================================================
// Módulo: formato.hpp
// ======================================================================
// Formatos de texto para tablas y mensajes.
namespace fmt {

inline std::string num(double v, int dec = 0) {
    std::ostringstream os;
    os << std::fixed << std::setprecision(dec) << v;
    return os.str();
}

// Miles con punto, estilo colombiano: 1234567 -> $1.234.567
inline std::string pesos(long v) {
    std::string s = std::to_string(v), r;
    int c = 0;
    for (int i = static_cast<int>(s.size()) - 1; i >= 0; --i) {
        r.insert(r.begin(), s[i]);
        if (++c % 3 == 0 && i > 0 && s[i - 1] != '-') r.insert(r.begin(), '.');
    }
    return "$" + r;
}

inline std::string horas(int minutos) {
    return std::to_string(minutos / 60) + " h " + std::to_string(minutos % 60) + " min";
}

inline std::string estado(bool activo) { return activo ? "activo" : "inactivo"; }

}  // namespace fmt

// ======================================================================
// Módulo: entrada.hpp
// ======================================================================
// Lectura de datos por consola.
namespace entrada {

inline std::string leer(const std::string& pregunta) {
    std::cout << pregunta;
    std::string s;
    if (!std::getline(std::cin, s)) return "";
    return csv::recortar(s);
}

inline std::string mayus(std::string s) {
    for (auto& c : s) c = static_cast<char>(std::toupper(static_cast<unsigned char>(c)));
    return s;
}

// Pide un texto. Si ya hay un valor actual (editar), Enter lo conserva.
inline std::string campo(const std::string& etiqueta, const std::string& actual = "") {
    const std::string r = leer(etiqueta + (actual.empty() ? "" : " [" + actual + "]") + ": ");
    return r.empty() ? actual : r;
}

// Convierte texto a número; false si no es un número.
inline bool numero(const std::string& s, double& salida) {
    try { salida = csv::aDouble(s); return true; } catch (const std::exception&) { return false; }
}

}  // namespace entrada

// ======================================================================
// Módulo: estadistica.hpp
// ======================================================================
// Estadística descriptiva. Cuartiles por interpolación lineal (como QUARTILE.INC de Excel) y
// desviación estándar muestral (n - 1). Con 0 datos todo queda en 0; con 1 dato la desviación es 0.
struct Descriptivas {
    size_t n = 0;
    double suma = 0, min = 0, max = 0, rango = 0;
    double media = 0, mediana = 0, q1 = 0, q3 = 0;
    double varianza = 0, desviacion = 0;
    double cv = 0;          // coeficiente de variación, en %
    bool hayModa = false;   // false si ningún valor se repite
    double moda = 0;        // si hay empate, el menor
};
Descriptivas describir(std::vector<double> valores);

struct Intervalo {
    double desde = 0, hasta = 0;  // [desde, hasta); el último intervalo incluye el máximo
    size_t cuenta = 0;
};
// Intervalos de igual ancho entre el mínimo y el máximo. Si todos los valores son iguales: un solo intervalo.
std::vector<Intervalo> histograma(const std::vector<double>& valores, int intervalos);

struct Frecuencia {
    std::string valor;
    size_t cuenta = 0;
    double porcentaje = 0;
};
// Ordenada por mayor cuenta y, en empate, alfabéticamente.
std::vector<Frecuencia> frecuencias(const std::vector<std::string>& valores);

// ======================================================================
// Módulo: grafo.hpp
// ======================================================================
// Grafo ponderado con listas de adyacencia (estructura propia, sin librerías de grafos).
struct Arista {
    int destino;
    double peso;
};

class Grafo {
public:
    explicit Grafo(std::string nombre = "") : nombre_(std::move(nombre)) {}

    void agregarNodo(const std::string& id);
    // Agrega la arista a->b y, si `bidireccional`, también b->a.
    void agregarArista(const std::string& a, const std::string& b, double peso, bool bidireccional);

    int indice(const std::string& id) const;  // -1 si no existe
    const std::string& id(int i) const { return ids_[i]; }
    const std::vector<Arista>& vecinos(int i) const { return ady_[i]; }
    int nodos() const { return static_cast<int>(ids_.size()); }
    int aristas() const;  // aristas dirigidas
    const std::string& nombre() const { return nombre_; }

private:
    std::string nombre_;
    std::vector<std::string> ids_;
    std::unordered_map<std::string, int> indices_;
    std::vector<std::vector<Arista>> ady_;
};

struct Camino {
    bool existe = false;
    std::vector<std::string> nodos;  // ids de ciudades, de origen a destino
    double total = 0;                // suma de pesos del grafo usado
};

// Ruta de menor peso. Si origen o destino no existen en el grafo, `existe` queda en false.
Camino dijkstra(const Grafo& g, const std::string& origen, const std::string& destino);

// Construye un grafo con las ciudades y rutas activas. `peso` decide qué mide cada tramo.
Grafo construirGrafo(const Datos& d, const std::string& nombre,
                     const std::function<double(const Ruta&)>& peso);

Grafo grafoDistancia(const Datos& d);                       // km
Grafo grafoTiempo(const Datos& d);                          // minutos
Grafo grafoPeajes(const Datos& d, double factorPeaje);      // COP de peajes

// ======================================================================
// Módulo: viaje.hpp
// ======================================================================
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

// ======================================================================
// Módulo: datos.hpp
// ======================================================================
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

// ======================================================================
// Módulo: crud.hpp
// ======================================================================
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

// ======================================================================
// Módulo: seguimiento.hpp
// ======================================================================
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

// ======================================================================
// Módulo: optimizador.hpp
// ======================================================================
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

// ======================================================================
// Módulo: listados.hpp
// ======================================================================
// Tablas ASCII de cada entidad.
void listarResumen(const Datos& d);
void listarCiudades(const Datos& d);
void listarRutas(const Datos& d);
void listarPeajes(const Datos& d);
void listarGasolineras(const Datos& d);
void listarCategorias(const Datos& d);
void listarVehiculos(const Datos& d);
void listarConductores(const Datos& d);
void listarGrupos(const Datos& d);
void listarInvestigadores(const Datos& d);
void listarTodo(const Datos& d);

// ======================================================================
// Módulo: reportes.hpp
// ======================================================================
// Reportes estadísticos en consola. Solo cuentan los registros activos.
void reporteResumen(const Datos& d);       // tabla de estadísticas descriptivas por variable
void reporteHistogramas(const Datos& d);   // histogramas ASCII
void reporteFrecuencias(const Datos& d);   // tablas de frecuencia de variables categóricas
void reporteRankings(const Datos& d);      // tramos más largos, más caros, más lentos
void reporteCompleto(const Datos& d);

void menuEstadisticas(const Datos& d);

// ======================================================================
// Módulo: ui_crud.hpp
// ======================================================================
// Menú interactivo del CRUD. Pone `modificado` en true si algo cambió.
void menuCrud(Datos& d, bool& modificado);

// ======================================================================
// Módulo: estadistica.cpp
// ======================================================================
namespace {

// Percentil p (0..1) de un vector ordenado, con interpolación lineal.
double percentil(const std::vector<double>& v, double p) {
    const double pos = (static_cast<double>(v.size()) - 1) * p;
    const size_t i = static_cast<size_t>(std::floor(pos));
    const double f = pos - static_cast<double>(i);
    return i + 1 < v.size() ? v[i] + f * (v[i + 1] - v[i]) : v[i];
}

}  // namespace

Descriptivas describir(std::vector<double> v) {
    Descriptivas d;
    d.n = v.size();
    if (v.empty()) return d;
    std::sort(v.begin(), v.end());
    for (double x : v) d.suma += x;
    d.min = v.front();
    d.max = v.back();
    d.rango = d.max - d.min;
    d.media = d.suma / static_cast<double>(d.n);
    d.mediana = percentil(v, 0.5);
    d.q1 = percentil(v, 0.25);
    d.q3 = percentil(v, 0.75);
    if (d.n > 1) {
        double ss = 0;
        for (double x : v) ss += (x - d.media) * (x - d.media);
        d.varianza = ss / static_cast<double>(d.n - 1);
        d.desviacion = std::sqrt(d.varianza);
    }
    d.cv = d.media != 0 ? d.desviacion / std::fabs(d.media) * 100.0 : 0;

    size_t mejor = 1;
    for (size_t i = 0; i < v.size();) {
        size_t j = i;
        while (j < v.size() && v[j] == v[i]) ++j;
        if (j - i > mejor) { mejor = j - i; d.hayModa = true; d.moda = v[i]; }
        i = j;
    }
    return d;
}

std::vector<Intervalo> histograma(const std::vector<double>& v, int intervalos) {
    std::vector<Intervalo> r;
    if (v.empty() || intervalos < 1) return r;
    const double mn = *std::min_element(v.begin(), v.end()), mx = *std::max_element(v.begin(), v.end());
    if (mn == mx) { r.push_back({mn, mx, v.size()}); return r; }
    const double ancho = (mx - mn) / intervalos;
    for (int i = 0; i < intervalos; ++i) r.push_back({mn + i * ancho, mn + (i + 1) * ancho, 0});
    for (double x : v) {
        int k = static_cast<int>((x - mn) / ancho);
        r[static_cast<size_t>(std::min(k, intervalos - 1))].cuenta++;
    }
    return r;
}

std::vector<Frecuencia> frecuencias(const std::vector<std::string>& v) {
    std::map<std::string, size_t> cuentas;
    for (const auto& x : v) cuentas[x]++;
    std::vector<Frecuencia> r;
    for (const auto& [valor, n] : cuentas)
        r.push_back({valor, n, 100.0 * static_cast<double>(n) / static_cast<double>(v.size())});
    std::stable_sort(r.begin(), r.end(), [](const Frecuencia& a, const Frecuencia& b) { return a.cuenta > b.cuenta; });
    return r;
}

// ======================================================================
// Módulo: grafo.cpp
// ======================================================================
void Grafo::agregarNodo(const std::string& id) {
    if (indices_.count(id)) return;
    indices_[id] = static_cast<int>(ids_.size());
    ids_.push_back(id);
    ady_.emplace_back();
}

void Grafo::agregarArista(const std::string& a, const std::string& b, double peso, bool bidireccional) {
    agregarNodo(a);
    agregarNodo(b);
    const int i = indices_[a], j = indices_[b];
    ady_[i].push_back({j, peso});
    if (bidireccional) ady_[j].push_back({i, peso});
}

int Grafo::indice(const std::string& id) const {
    auto it = indices_.find(id);
    return it == indices_.end() ? -1 : it->second;
}

int Grafo::aristas() const {
    int n = 0;
    for (const auto& v : ady_) n += static_cast<int>(v.size());
    return n;
}

Camino dijkstra(const Grafo& g, const std::string& origen, const std::string& destino) {
    Camino res;
    const int s = g.indice(origen), t = g.indice(destino);
    if (s < 0 || t < 0) return res;

    const double INF = std::numeric_limits<double>::infinity();
    std::vector<double> dist(g.nodos(), INF);
    std::vector<int> previo(g.nodos(), -1);
    using Par = std::pair<double, int>;
    std::priority_queue<Par, std::vector<Par>, std::greater<Par>> cola;

    dist[s] = 0;
    cola.push({0, s});
    while (!cola.empty()) {
        auto [d, u] = cola.top();
        cola.pop();
        if (d > dist[u]) continue;
        if (u == t) break;
        for (const Arista& a : g.vecinos(u)) {
            const double nd = d + a.peso;
            if (nd < dist[a.destino]) {
                dist[a.destino] = nd;
                previo[a.destino] = u;
                cola.push({nd, a.destino});
            }
        }
    }
    if (dist[t] == INF) return res;

    for (int v = t; v != -1; v = previo[v]) res.nodos.push_back(g.id(v));
    std::reverse(res.nodos.begin(), res.nodos.end());
    res.existe = true;
    res.total = dist[t];
    return res;
}

Grafo construirGrafo(const Datos& d, const std::string& nombre,
                     const std::function<double(const Ruta&)>& peso) {
    Grafo g(nombre);
    auto activa = [&](const std::string& id) {
        return std::any_of(d.ciudades.begin(), d.ciudades.end(),
                           [&](const Ciudad& c) { return c.id == id && c.activo; });
    };
    for (const auto& c : d.ciudades)
        if (c.activo) g.agregarNodo(c.id);
    for (const auto& r : d.rutas)
        if (r.activo && activa(r.origen) && activa(r.destino))
            g.agregarArista(r.origen, r.destino, peso(r), true);
    return g;
}

Grafo grafoDistancia(const Datos& d) {
    return construirGrafo(d, "Distancia (km)", [](const Ruta& r) { return r.km; });
}

Grafo grafoTiempo(const Datos& d) {
    return construirGrafo(d, "Tiempo (min)", [](const Ruta& r) { return static_cast<double>(r.minutos); });
}

Grafo grafoPeajes(const Datos& d, double factorPeaje) {
    return construirGrafo(d, "Peajes (COP)",
                          [factorPeaje](const Ruta& r) { return r.costoPeajes * factorPeaje; });
}

// ======================================================================
// Módulo: viaje.cpp
// ======================================================================
bool GasolineraFavorita::elegir(const Datos& d, const std::string& marca) {
    auto it = std::find_if(d.gasolineras.begin(), d.gasolineras.end(),
                           [&](const Gasolinera& g) { return g.activo && g.marca == marca; });
    if (it == d.gasolineras.end()) return false;
    marca_ = it->marca;
    return true;
}

long GasolineraFavorita::precioGalon(const Datos& d, const Vehiculo& v) const {
    if (!marca_) throw std::runtime_error("Elige tu gasolinera favorita antes de calcular combustible");
    for (const auto& g : d.gasolineras) {
        if (g.marca != *marca_ || !g.activo) continue;
        long p = v.combustible == "extra" ? g.extra : v.combustible == "acpm" ? g.acpm : g.corriente;
        if (p <= 0) throw std::runtime_error(g.marca + " no tiene precio de " + v.combustible);
        return p;
    }
    throw std::runtime_error("La gasolinera favorita '" + *marca_ + "' ya no está activa");
}

void guardarFavorita(const GasolineraFavorita& fav, const std::string& carpeta) {
    if (!fav.hay()) return;
    std::filesystem::create_directories(carpeta);
    std::ofstream out(carpeta + "/favorita.txt", std::ios::trunc);
    if (!out) throw std::runtime_error("No se pudo escribir " + carpeta + "/favorita.txt");
    out << fav.marca() << '\n';
}

void cargarFavorita(const Datos& d, GasolineraFavorita& fav, const std::string& carpeta) {
    std::ifstream in(carpeta + "/favorita.txt");
    std::string marca;
    if (in && std::getline(in, marca)) {
        while (!marca.empty() && (marca.back() == '\r' || marca.back() == ' ')) marca.pop_back();
        fav.elegir(d, marca);  // si la marca ya no existe, queda sin elegir
    }
}

const Vehiculo* buscarVehiculo(const Datos& d, const std::string& placa) {
    for (const auto& v : d.vehiculos)
        if (v.activo && v.placa == placa) return &v;
    return nullptr;
}

const Ruta* buscarRuta(const Datos& d, const std::string& a, const std::string& b) {
    for (const auto& r : d.rutas)
        if (r.activo && ((r.origen == a && r.destino == b) || (r.origen == b && r.destino == a))) return &r;
    return nullptr;
}

double factorPeaje(const Datos& d, const Vehiculo& v) {
    for (const auto& c : d.categorias)
        if (c.nombre == v.categoria) return c.factorPeaje;
    return 1.0;
}

Grafo grafoEconomico(const Datos& d, const Vehiculo& v, const GasolineraFavorita& fav) {
    if (v.kmPorGalon <= 0) throw std::runtime_error("El vehículo " + v.placa + " no tiene rendimiento km/galón");
    const double precio = static_cast<double>(fav.precioGalon(d, v));
    const double factor = factorPeaje(d, v);
    return construirGrafo(d, "Económico (COP)", [&](const Ruta& r) {
        return r.costoPeajes * factor + r.km / v.kmPorGalon * precio;
    });
}

Resumen evaluar(const Datos& d, const Camino& camino, const Vehiculo& v, const GasolineraFavorita& fav) {
    Resumen res;
    const double factor = factorPeaje(d, v);
    double peajes = 0;
    for (size_t i = 0; i + 1 < camino.nodos.size(); ++i) {
        const Ruta* r = buscarRuta(d, camino.nodos[i], camino.nodos[i + 1]);
        if (!r) throw std::runtime_error("Tramo inexistente " + camino.nodos[i] + "-" + camino.nodos[i + 1]);
        res.km += r->km;
        res.minutos += r->minutos;
        res.peajes += r->peajes;
        peajes += r->costoPeajes * factor;
    }
    res.costoPeajes = std::lround(peajes);
    if (v.kmPorGalon <= 0) throw std::runtime_error("El vehículo " + v.placa + " no tiene rendimiento km/galón");
    res.galones = res.km / v.kmPorGalon;
    res.costoCombustible = std::lround(res.galones * static_cast<double>(fav.precioGalon(d, v)));
    return res;
}

// ======================================================================
// Módulo: datos.cpp
// ======================================================================
namespace {

// Lee un archivo y convierte cada fila con `convertir`. Si una fila falla, se avisa y se omite.
void cargarArchivo(const std::string& carpeta, const std::string& archivo, size_t columnas,
                   std::vector<std::string>& avisos,
                   const std::function<void(const std::vector<std::string>&)>& convertir) {
    const auto filas = csv::leer(carpeta + "/" + archivo);
    int n = 0;
    for (const auto& f : filas) {
        ++n;
        if (f.size() < columnas) {
            avisos.push_back(archivo + " fila " + std::to_string(n) + ": faltan columnas");
            continue;
        }
        try {
            convertir(f);
        } catch (const std::exception& e) {
            avisos.push_back(archivo + " fila " + std::to_string(n) + ": " + e.what());
        }
    }
}

bool existeCiudad(const Datos& d, const std::string& id) {
    return std::any_of(d.ciudades.begin(), d.ciudades.end(),
                       [&](const Ciudad& c) { return c.id == id; });
}

}  // namespace

Datos datosVacios() { return Datos{}; }

Datos cargarDatos(const std::string& carpeta, std::vector<std::string>& avisos) {
    Datos d;

    cargarArchivo(carpeta, "ciudades.csv", 6, avisos, [&](const auto& f) {
        d.ciudades.push_back({f[0], f[1], f[2], csv::aDouble(f[3]), csv::aDouble(f[4]),
                              csv::aLong(f[5]) != 0});
    });
    cargarArchivo(carpeta, "rutas.csv", 7, avisos, [&](const auto& f) {
        Ruta r{f[0], f[1], csv::aDouble(f[2]), static_cast<int>(csv::aLong(f[3])),
               static_cast<int>(csv::aLong(f[4])), csv::aLong(f[5]), csv::aLong(f[6]) != 0};
        if (r.km <= 0 || r.minutos <= 0 || r.peajes < 0 || r.costoPeajes < 0)
            throw std::invalid_argument("valores fuera de rango en " + r.origen + "-" + r.destino);
        d.rutas.push_back(r);
    });
    cargarArchivo(carpeta, "gasolineras.csv", 5, avisos, [&](const auto& f) {
        d.gasolineras.push_back({f[0], csv::aLong(f[1]), csv::aLong(f[2]), csv::aLong(f[3]),
                                 csv::aLong(f[4]) != 0});
    });
    cargarArchivo(carpeta, "categorias.csv", 5, avisos, [&](const auto& f) {
        d.categorias.push_back({f[0], f[1], f[2], csv::aDouble(f[3]), csv::aLong(f[4]) != 0});
    });
    cargarArchivo(carpeta, "vehiculos.csv", 8, avisos, [&](const auto& f) {
        d.vehiculos.push_back({f[0], f[1], f[2], static_cast<int>(csv::aLong(f[3])), f[4],
                               csv::aDouble(f[5]), f[6], csv::aLong(f[7]) != 0});
    });
    cargarArchivo(carpeta, "conductores.csv", 11, avisos, [&](const auto& f) {
        d.conductores.push_back({f[0], f[1], f[2], f[3], f[4], f[5], f[6], f[7],
                                 csv::aDouble(f[8]), f[9], csv::aLong(f[10]) != 0});
    });

    cargarArchivo(carpeta, "grupos.csv", 4, avisos, [&](const auto& f) {
        d.grupos.push_back({f[0], f[1], f[2], csv::aLong(f[3]) != 0});
    });
    cargarArchivo(carpeta, "investigadores.csv", 5, avisos, [&](const auto& f) {
        d.investigadores.push_back({f[0], f[1], f[2], f[3], csv::aLong(f[4]) != 0});
    });

    validarReferencias(d, avisos);
    return d;
}

void guardarDatos(const Datos& d, const std::string& carpeta) {
    std::filesystem::create_directories(carpeta);
    auto escribir = [&](const std::string& archivo, const std::string& cabecera, auto&& filas) {
        std::ofstream out(carpeta + "/" + archivo, std::ios::binary | std::ios::trunc);
        if (!out) throw std::runtime_error("No se pudo escribir " + carpeta + "/" + archivo);
        out << "# Archivo generado por PERA\n" << cabecera << '\n';
        for (const auto& linea : filas) out << linea << '\n';
        if (!out) throw std::runtime_error("Error al escribir " + archivo);
    };
    auto n = [](double v) { std::ostringstream os; os << std::setprecision(10) << v; return os.str(); };
    auto b = [](bool v) { return std::string(v ? "1" : "0"); };
    auto s = [](long v) { return std::to_string(v); };

    std::vector<std::string> f;
    for (const auto& c : d.ciudades)
        f.push_back(c.id + "," + c.nombre + "," + c.departamento + "," + n(c.lat) + "," + n(c.lon) + "," + b(c.activo));
    escribir("ciudades.csv", "id,nombre,departamento,lat,lon,activo", f);

    f.clear();
    for (const auto& r : d.rutas)
        f.push_back(r.origen + "," + r.destino + "," + n(r.km) + "," + s(r.minutos) + "," + s(r.peajes) + "," +
                    s(r.costoPeajes) + "," + b(r.activo));
    escribir("rutas.csv", "origen,destino,km,minutos,peajes,costo_peajes_cop,activo", f);

    f.clear();
    for (const auto& g : d.gasolineras)
        f.push_back(g.marca + "," + s(g.corriente) + "," + s(g.extra) + "," + s(g.acpm) + "," + b(g.activo));
    escribir("gasolineras.csv", "marca,corriente_cop_gal,extra_cop_gal,acpm_cop_gal,activo", f);

    f.clear();
    for (const auto& c : d.categorias)
        f.push_back(c.nombre + "," + c.descripcion + "," + c.categoriaPeaje + "," + n(c.factorPeaje) + "," + b(c.activo));
    escribir("categorias.csv", "categoria,descripcion,categoria_peaje,factor_peaje,activo", f);

    f.clear();
    for (const auto& v : d.vehiculos)
        f.push_back(v.placa + "," + v.marca + "," + v.modelo + "," + s(v.anio) + "," + v.categoria + "," +
                    n(v.kmPorGalon) + "," + v.combustible + "," + b(v.activo));
    escribir("vehiculos.csv", "placa,marca,modelo,anio,categoria,km_por_galon,combustible,activo", f);

    f.clear();
    for (const auto& c : d.conductores)
        f.push_back(c.id + "," + c.nombre + "," + c.documento + "," + c.telefono + "," + c.placa + "," +
                    c.ciudadActual + "," + c.tramoOrigen + "," + c.tramoDestino + "," + n(c.avancePct) + "," +
                    c.estado + "," + b(c.activo));
    escribir("conductores.csv",
             "id,nombre,documento,telefono,placa,ciudad_actual,tramo_origen,tramo_destino,avance_pct,estado,activo", f);

    f.clear();
    for (const auto& g : d.grupos) f.push_back(g.id + "," + g.nombre + "," + g.curso + "," + b(g.activo));
    escribir("grupos.csv", "id,nombre,curso,activo", f);

    f.clear();
    for (const auto& i : d.investigadores)
        f.push_back(i.id + "," + i.nombre + "," + i.iniciales + "," + i.grupo + "," + b(i.activo));
    escribir("investigadores.csv", "id,nombre,iniciales,grupo,activo", f);
}

void exportarIdentificacion(const Datos& d, const std::string& ruta) {
    std::ofstream out(ruta, std::ios::binary | std::ios::trunc);
    if (!out) throw std::runtime_error("No se pudo escribir " + ruta);
    out << "PERA - Programa Estadístico de Rutas de Automóviles\n"
           "Universidad Popular del Cesar - Estructura de datos - Parcial 3\n\n";
    for (const auto& g : d.grupos) {
        if (!g.activo) continue;
        out << g.nombre << " (" << g.id << ") - " << g.curso << "\n";
        for (const auto& i : d.investigadores)
            if (i.activo && i.grupo == g.id) out << "  " << i.iniciales << " - " << i.nombre << " (" << i.id << ")\n";
        out << "\n";
    }
    if (!out) throw std::runtime_error("Error al escribir " + ruta);
}

void validarReferencias(const Datos& d, std::vector<std::string>& avisos) {
    for (const auto& r : d.rutas) {
        if (!existeCiudad(d, r.origen))
            avisos.push_back("rutas: ciudad origen desconocida '" + r.origen + "'");
        if (!existeCiudad(d, r.destino))
            avisos.push_back("rutas: ciudad destino desconocida '" + r.destino + "'");
    }
    for (const auto& v : d.vehiculos) {
        bool ok = std::any_of(d.categorias.begin(), d.categorias.end(),
                              [&](const Categoria& c) { return c.nombre == v.categoria; });
        if (!ok) avisos.push_back("vehiculos: categoría desconocida '" + v.categoria + "' en " + v.placa);
    }
    for (const auto& i : d.investigadores) {
        bool ok = std::any_of(d.grupos.begin(), d.grupos.end(), [&](const Grupo& g) { return g.id == i.grupo; });
        if (!ok) avisos.push_back("investigadores: grupo desconocido '" + i.grupo + "' en " + i.id);
    }
    for (const auto& c : d.conductores) {
        bool ok = std::any_of(d.vehiculos.begin(), d.vehiculos.end(),
                              [&](const Vehiculo& v) { return v.placa == c.placa; });
        if (!ok) avisos.push_back("conductores: placa desconocida '" + c.placa + "' en " + c.id);
        if (!c.ciudadActual.empty() && !existeCiudad(d, c.ciudadActual))
            avisos.push_back("conductores: ciudad desconocida '" + c.ciudadActual + "' en " + c.id);
    }
}

// ======================================================================
// Módulo: crud.cpp
// ======================================================================
namespace crud {
namespace {

template <class V, class P>
bool hay(const V& v, P p) { return std::any_of(v.begin(), v.end(), p); }

bool texto(const std::string& s, size_t min, size_t max, const std::function<bool(char)>& ok) {
    return s.size() >= min && s.size() <= max && std::all_of(s.begin(), s.end(), ok);
}
bool mayus(char c) { return c >= 'A' && c <= 'Z'; }
bool digito(char c) { return c >= '0' && c <= '9'; }
bool mayusODigito(char c) { return mayus(c) || digito(c) || c == '_'; }

bool mismoTramo(const Ruta& r, const std::string& a, const std::string& b) {
    return (r.origen == a && r.destino == b) || (r.origen == b && r.destino == a);
}
bool enTramo(const Conductor& c, const std::string& a, const std::string& b) {
    return c.ciudadActual.empty() && ((c.tramoOrigen == a && c.tramoDestino == b) ||
                                      (c.tramoOrigen == b && c.tramoDestino == a));
}
bool ciudadActiva(const Datos& d, const std::string& id) {
    return hay(d.ciudades, [&](const Ciudad& c) { return c.id == id && c.activo; });
}
bool tramoActivo(const Datos& d, const std::string& a, const std::string& b) {
    return hay(d.rutas, [&](const Ruta& r) { return r.activo && mismoTramo(r, a, b); });
}

// ---------- Validadores: `nuevo` = true al agregar (revisa que la clave no exista) ----------

Error validar(const Datos& d, const Ciudad& c, bool nuevo) {
    if (!texto(c.id, 2, 4, mayus)) return "El id de la ciudad son de 2 a 4 letras mayúsculas (ejemplo: BOG)";
    if (c.nombre.empty()) return "Escribe el nombre de la ciudad";
    if (c.departamento.empty()) return "Escribe el departamento";
    if (c.lat < -4.3 || c.lat > 13.5) return "La latitud debe estar entre -4.3 y 13.5 (Colombia)";
    if (c.lon < -79.1 || c.lon > -66.8) return "La longitud debe estar entre -79.1 y -66.8 (Colombia)";
    if (nuevo && hay(d.ciudades, [&](const Ciudad& x) { return x.id == c.id; }))
        return "Ya existe una ciudad con id " + c.id;
    if (hay(d.ciudades, [&](const Ciudad& x) { return x.id != c.id && x.nombre == c.nombre; }))
        return "Ya existe una ciudad llamada " + c.nombre;
    return "";
}

Error validar(const Datos& d, const Ruta& r, bool nuevo) {
    if (r.origen == r.destino) return "El origen y el destino deben ser distintos";
    if (!ciudadActiva(d, r.origen)) return "La ciudad origen no existe o está desactivada: " + r.origen;
    if (!ciudadActiva(d, r.destino)) return "La ciudad destino no existe o está desactivada: " + r.destino;
    if (r.km <= 0 || r.km > 3000) return "Los km deben ser mayores que 0 y no pasar de 3000";
    if (r.minutos <= 0 || r.minutos > 7200) return "El tiempo debe ser de 1 a 7200 minutos";
    if (r.peajes < 0 || r.peajes > 50) return "Los peajes deben ser de 0 a 50";
    if (r.costoPeajes < 0) return "El costo de peajes no puede ser negativo";
    if ((r.peajes == 0) != (r.costoPeajes == 0))
        return "Si hay peajes el costo debe ser mayor que 0, y si no hay peajes el costo debe ser 0";
    if (nuevo && hay(d.rutas, [&](const Ruta& x) { return mismoTramo(x, r.origen, r.destino); }))
        return "Ya existe una ruta entre " + r.origen + " y " + r.destino;
    return "";
}

Error validar(const Datos& d, const Categoria& c, bool nuevo) {
    static const char* const tipos[] = {"I", "II", "III", "IV", "V", "VI", "VII"};
    if (!texto(c.nombre, 3, 20, mayusODigito))
        return "El nombre de la categoría son de 3 a 20 letras mayúsculas, números o _ (ejemplo: CAMION_2E)";
    if (c.descripcion.empty()) return "Escribe la descripción de la categoría";
    if (std::none_of(std::begin(tipos), std::end(tipos), [&](const char* t) { return c.categoriaPeaje == t; }))
        return "La categoría de peaje debe ser I, II, III, IV, V, VI o VII";
    if (c.factorPeaje <= 0 || c.factorPeaje > 10) return "El factor de peaje debe ser mayor que 0 y no pasar de 10";
    if (nuevo && hay(d.categorias, [&](const Categoria& x) { return x.nombre == c.nombre; }))
        return "Ya existe la categoría " + c.nombre;
    return "";
}

Error validar(const Datos& d, const Vehiculo& v, bool nuevo) {
    if (!(v.placa.size() == 6 && texto(v.placa.substr(0, 3), 3, 3, mayus) &&
          texto(v.placa.substr(3, 2), 2, 2, digito) && (digito(v.placa[5]) || mayus(v.placa[5]))))
        return "La placa son 3 letras mayúsculas y 3 números (ejemplo: ABC123)";
    if (v.marca.empty() || v.modelo.empty()) return "Escribe la marca y el modelo";
    if (v.anio < 1980 || v.anio > 2027) return "El año debe estar entre 1980 y 2027";
    if (v.kmPorGalon < 1 || v.kmPorGalon > 100) return "El rendimiento debe estar entre 1 y 100 km por galón";
    if (v.combustible != "corriente" && v.combustible != "extra" && v.combustible != "acpm")
        return "El combustible debe ser corriente, extra o acpm";
    if (!hay(d.categorias, [&](const Categoria& c) { return c.nombre == v.categoria && (c.activo || !v.activo); }))
        return "La categoría no existe o está desactivada: " + v.categoria;
    if (nuevo && hay(d.vehiculos, [&](const Vehiculo& x) { return x.placa == v.placa; }))
        return "Ya existe un vehículo con placa " + v.placa;
    return "";
}

Error validar(const Datos& d, const Conductor& c, bool nuevo) {
    if (!(c.id.size() == 4 && mayus(c.id[0]) && texto(c.id.substr(1), 3, 3, digito)))
        return "El id del conductor es una letra y 3 números (ejemplo: D009)";
    if (c.nombre.empty()) return "Escribe el nombre del conductor";
    if (!texto(c.documento, 6, 10, digito)) return "El documento son de 6 a 10 números";
    if (!(c.telefono.size() == 10 && c.telefono[0] == '3' && texto(c.telefono, 10, 10, digito)))
        return "El teléfono son 10 números y empieza por 3";
    if (c.estado != "disponible" && c.estado != "en_ruta" && c.estado != "descanso")
        return "El estado debe ser disponible, en_ruta o descanso";
    if (nuevo && hay(d.conductores, [&](const Conductor& x) { return x.id == c.id; }))
        return "Ya existe un conductor con id " + c.id;
    if (hay(d.conductores, [&](const Conductor& x) { return x.id != c.id && x.documento == c.documento; }))
        return "Ya hay un conductor con el documento " + c.documento;
    if (!hay(d.vehiculos, [&](const Vehiculo& v) { return v.placa == c.placa && (v.activo || !c.activo); }))
        return "El vehículo no existe o está desactivado: " + c.placa;
    if (c.activo && hay(d.conductores, [&](const Conductor& x) {
            return x.id != c.id && x.activo && x.placa == c.placa; }))
        return "El vehículo " + c.placa + " ya lo tiene otro conductor activo";
    if (!c.ciudadActual.empty()) {
        if (!c.tramoOrigen.empty() || !c.tramoDestino.empty()) return "Elige una ciudad o un tramo, no los dos";
        if (!ciudadActiva(d, c.ciudadActual)) return "La ciudad actual no existe o está desactivada: " + c.ciudadActual;
        if (c.avancePct != 0) return "Un conductor detenido en una ciudad tiene avance 0";
        if (c.estado == "en_ruta") return "Un conductor en ciudad no puede estar en_ruta";
    } else {
        if (!tramoActivo(d, c.tramoOrigen, c.tramoDestino))
            return "No hay una ruta activa entre " + c.tramoOrigen + " y " + c.tramoDestino;
        if (c.avancePct < 0 || c.avancePct > 100) return "El avance debe estar entre 0 y 100";
        if (c.estado != "en_ruta") return "Un conductor en un tramo debe estar en_ruta";
    }
    return "";
}

Error validar(const Datos& d, const Grupo& g, bool nuevo) {
    if (!(g.id.size() >= 3 && g.id.size() <= 4 && g.id[0] == 'G' && texto(g.id.substr(1), 2, 3, digito)))
        return "El id del grupo es una G y 2 o 3 números (ejemplo: G01)";
    if (g.nombre.empty()) return "Escribe el nombre del grupo";
    if (g.curso.empty()) return "Escribe el curso del grupo";
    if (nuevo && hay(d.grupos, [&](const Grupo& x) { return x.id == g.id; })) return "Ya existe un grupo con id " + g.id;
    if (hay(d.grupos, [&](const Grupo& x) { return x.id != g.id && x.nombre == g.nombre; }))
        return "Ya existe un grupo llamado " + g.nombre;
    return "";
}

Error validar(const Datos& d, const Investigador& i, bool nuevo) {
    if (!(i.id.size() >= 3 && i.id.size() <= 4 && i.id[0] == 'I' && texto(i.id.substr(1), 2, 3, digito)))
        return "El id del investigador es una I y 2 o 3 números (ejemplo: I01)";
    if (i.nombre.empty()) return "Escribe el nombre del investigador";
    if (!texto(i.iniciales, 2, 3, mayus)) return "Las iniciales son 2 o 3 letras mayúsculas (ejemplo: MG)";
    if (!hay(d.grupos, [&](const Grupo& g) { return g.id == i.grupo && (g.activo || !i.activo); }))
        return "El grupo no existe o está desactivado: " + i.grupo;
    if (nuevo && hay(d.investigadores, [&](const Investigador& x) { return x.id == i.id; }))
        return "Ya existe un investigador con id " + i.id;
    if (hay(d.investigadores, [&](const Investigador& x) {
            return x.id != i.id && x.grupo == i.grupo && x.iniciales == i.iniciales; }))
        return "Ya hay un integrante con las iniciales " + i.iniciales + " en ese grupo";
    return "";
}

// ---------- Operaciones genéricas ----------

template <class E>
using Validador = Error (*)(const Datos&, const E&, bool);

template <class E>
Error agregar(Datos& d, std::vector<E>& v, const E& e, Validador<E> val) {
    if (Error r = val(d, e, true); !r.empty()) return r;
    v.push_back(e);
    return "";
}

template <class E, class P>
Error editar(Datos& d, std::vector<E>& v, E nuevo, P mismo, Validador<E> val) {
    auto it = std::find_if(v.begin(), v.end(), mismo);
    if (it == v.end()) return "No existe ese registro";
    nuevo.activo = it->activo;
    if (Error r = val(d, nuevo, false); !r.empty()) return r;
    *it = nuevo;
    return "";
}

template <class E, class P, class Dep>
Error cambiarEstado(Datos& d, std::vector<E>& v, P mismo, bool activo, Validador<E> val, Dep dependencias) {
    auto it = std::find_if(v.begin(), v.end(), mismo);
    if (it == v.end()) return "No existe ese registro";
    if (it->activo == activo) return activo ? "Ya está activo" : "Ya está desactivado";
    if (activo) {
        E copia = *it;
        copia.activo = true;
        if (Error r = val(d, copia, false); !r.empty()) return r;  // las referencias deben seguir vigentes
    } else if (Error r = dependencias(d, *it); !r.empty()) {
        return r;
    }
    it->activo = activo;
    return "";
}

template <class E, class P, class Dep>
Error eliminarGen(Datos& d, std::vector<E>& v, P mismo, Dep referencias) {
    auto it = std::find_if(v.begin(), v.end(), mismo);
    if (it == v.end()) return "No existe ese registro";
    if (Error r = referencias(d, *it); !r.empty()) return r + ". Desactívalo en vez de eliminarlo";
    v.erase(it);
    return "";
}

}  // namespace

// ---------- Ciudades ----------

Error agregarCiudad(Datos& d, const Ciudad& c) { return agregar<Ciudad>(d, d.ciudades, c, validar); }
Error editarCiudad(Datos& d, const Ciudad& c) {
    return editar<Ciudad>(d, d.ciudades, c, [&](const Ciudad& x) { return x.id == c.id; }, validar);
}
Error estadoCiudad(Datos& d, const std::string& id, bool activo) {
    return cambiarEstado<Ciudad>(d, d.ciudades, [&](const Ciudad& x) { return x.id == id; }, activo, validar,
        [](const Datos& dd, const Ciudad& c) -> Error {
            if (hay(dd.conductores, [&](const Conductor& k) {
                    return k.activo && (k.ciudadActual == c.id || k.tramoOrigen == c.id || k.tramoDestino == c.id); }))
                return "Hay conductores activos en " + c.nombre;
            return "";
        });
}
Error eliminarCiudad(Datos& d, const std::string& id) {
    return eliminarGen(d, d.ciudades, [&](const Ciudad& x) { return x.id == id; },
        [](const Datos& dd, const Ciudad& c) -> Error {
            if (hay(dd.rutas, [&](const Ruta& r) { return r.origen == c.id || r.destino == c.id; }))
                return c.nombre + " tiene rutas";
            if (hay(dd.conductores, [&](const Conductor& k) {
                    return k.ciudadActual == c.id || k.tramoOrigen == c.id || k.tramoDestino == c.id; }))
                return c.nombre + " tiene conductores";
            return "";
        });
}

// ---------- Rutas ----------

Error agregarRuta(Datos& d, const Ruta& r) { return agregar<Ruta>(d, d.rutas, r, validar); }
Error editarRuta(Datos& d, const Ruta& r) {
    return editar<Ruta>(d, d.rutas, r, [&](const Ruta& x) { return mismoTramo(x, r.origen, r.destino); }, validar);
}
Error estadoRuta(Datos& d, const std::string& a, const std::string& b, bool activo) {
    return cambiarEstado<Ruta>(d, d.rutas, [&](const Ruta& x) { return mismoTramo(x, a, b); }, activo, validar,
        [](const Datos& dd, const Ruta& r) -> Error {
            if (hay(dd.conductores, [&](const Conductor& k) { return k.activo && enTramo(k, r.origen, r.destino); }))
                return "Hay conductores activos en ese tramo";
            return "";
        });
}
Error eliminarRuta(Datos& d, const std::string& a, const std::string& b) {
    return eliminarGen(d, d.rutas, [&](const Ruta& x) { return mismoTramo(x, a, b); },
        [](const Datos& dd, const Ruta& r) -> Error {
            if (hay(dd.conductores, [&](const Conductor& k) { return enTramo(k, r.origen, r.destino); }))
                return "Hay conductores en ese tramo";
            return "";
        });
}
Error editarPeajes(Datos& d, const std::string& a, const std::string& b, int peajes, long costo) {
    auto it = std::find_if(d.rutas.begin(), d.rutas.end(), [&](const Ruta& x) { return mismoTramo(x, a, b); });
    if (it == d.rutas.end()) return "No existe esa ruta";
    Ruta nueva = *it;
    nueva.peajes = peajes;
    nueva.costoPeajes = costo;
    return editarRuta(d, nueva);
}

// ---------- Categorías ----------

Error agregarCategoria(Datos& d, const Categoria& c) { return agregar<Categoria>(d, d.categorias, c, validar); }
Error editarCategoria(Datos& d, const Categoria& c) {
    return editar<Categoria>(d, d.categorias, c, [&](const Categoria& x) { return x.nombre == c.nombre; }, validar);
}
Error estadoCategoria(Datos& d, const std::string& nombre, bool activo) {
    return cambiarEstado<Categoria>(d, d.categorias, [&](const Categoria& x) { return x.nombre == nombre; }, activo,
        validar, [](const Datos& dd, const Categoria& c) -> Error {
            if (hay(dd.vehiculos, [&](const Vehiculo& v) { return v.activo && v.categoria == c.nombre; }))
                return "Hay vehículos activos en la categoría " + c.nombre;
            return "";
        });
}
Error eliminarCategoria(Datos& d, const std::string& nombre) {
    return eliminarGen(d, d.categorias, [&](const Categoria& x) { return x.nombre == nombre; },
        [](const Datos& dd, const Categoria& c) -> Error {
            if (hay(dd.vehiculos, [&](const Vehiculo& v) { return v.categoria == c.nombre; }))
                return "Hay vehículos en la categoría " + c.nombre;
            return "";
        });
}

// ---------- Vehículos ----------

Error agregarVehiculo(Datos& d, const Vehiculo& v) { return agregar<Vehiculo>(d, d.vehiculos, v, validar); }
Error editarVehiculo(Datos& d, const Vehiculo& v) {
    return editar<Vehiculo>(d, d.vehiculos, v, [&](const Vehiculo& x) { return x.placa == v.placa; }, validar);
}
Error estadoVehiculo(Datos& d, const std::string& placa, bool activo) {
    return cambiarEstado<Vehiculo>(d, d.vehiculos, [&](const Vehiculo& x) { return x.placa == placa; }, activo,
        validar, [](const Datos& dd, const Vehiculo& v) -> Error {
            if (hay(dd.conductores, [&](const Conductor& c) { return c.activo && c.placa == v.placa; }))
                return "El vehículo " + v.placa + " lo usa un conductor activo";
            return "";
        });
}
Error eliminarVehiculo(Datos& d, const std::string& placa) {
    return eliminarGen(d, d.vehiculos, [&](const Vehiculo& x) { return x.placa == placa; },
        [](const Datos& dd, const Vehiculo& v) -> Error {
            if (hay(dd.conductores, [&](const Conductor& c) { return c.placa == v.placa; }))
                return "El vehículo " + v.placa + " está asignado a un conductor";
            return "";
        });
}

// ---------- Conductores ----------

Error agregarConductor(Datos& d, const Conductor& c) { return agregar<Conductor>(d, d.conductores, c, validar); }
Error editarConductor(Datos& d, const Conductor& c) {
    return editar<Conductor>(d, d.conductores, c, [&](const Conductor& x) { return x.id == c.id; }, validar);
}
Error estadoConductor(Datos& d, const std::string& id, bool activo) {
    return cambiarEstado<Conductor>(d, d.conductores, [&](const Conductor& x) { return x.id == id; }, activo, validar,
        [](const Datos&, const Conductor&) -> Error { return ""; });
}
Error eliminarConductor(Datos& d, const std::string& id) {
    return eliminarGen(d, d.conductores, [&](const Conductor& x) { return x.id == id; },
        [](const Datos&, const Conductor&) -> Error { return ""; });
}

// ---------- Grupos e investigadores ----------

Error agregarGrupo(Datos& d, const Grupo& g) { return agregar<Grupo>(d, d.grupos, g, validar); }
Error editarGrupo(Datos& d, const Grupo& g) {
    return editar<Grupo>(d, d.grupos, g, [&](const Grupo& x) { return x.id == g.id; }, validar);
}
Error estadoGrupo(Datos& d, const std::string& id, bool activo) {
    return cambiarEstado<Grupo>(d, d.grupos, [&](const Grupo& x) { return x.id == id; }, activo, validar,
        [](const Datos& dd, const Grupo& g) -> Error {
            if (hay(dd.investigadores, [&](const Investigador& i) { return i.activo && i.grupo == g.id; }))
                return "El grupo " + g.id + " tiene investigadores activos";
            return "";
        });
}
Error eliminarGrupo(Datos& d, const std::string& id) {
    return eliminarGen(d, d.grupos, [&](const Grupo& x) { return x.id == id; },
        [](const Datos& dd, const Grupo& g) -> Error {
            if (hay(dd.investigadores, [&](const Investigador& i) { return i.grupo == g.id; }))
                return "El grupo " + g.id + " tiene investigadores";
            return "";
        });
}

Error agregarInvestigador(Datos& d, const Investigador& i) { return agregar<Investigador>(d, d.investigadores, i, validar); }
Error editarInvestigador(Datos& d, const Investigador& i) {
    return editar<Investigador>(d, d.investigadores, i, [&](const Investigador& x) { return x.id == i.id; }, validar);
}
Error estadoInvestigador(Datos& d, const std::string& id, bool activo) {
    return cambiarEstado<Investigador>(d, d.investigadores, [&](const Investigador& x) { return x.id == id; }, activo,
        validar, [](const Datos&, const Investigador&) -> Error { return ""; });
}
Error eliminarInvestigador(Datos& d, const std::string& id) {
    return eliminarGen(d, d.investigadores, [&](const Investigador& x) { return x.id == id; },
        [](const Datos&, const Investigador&) -> Error { return ""; });
}

static std::string siguienteId(char letra, size_t digitos, const std::vector<std::string>& ids) {
    int mayor = 0;
    for (const auto& id : ids)
        if (id.size() > 1 && id[0] == letra && texto(id.substr(1), 1, 4, digito)) mayor = std::max(mayor, std::stoi(id.substr(1)));
    std::string n = std::to_string(mayor + 1);
    return std::string(1, letra) + std::string(digitos > n.size() ? digitos - n.size() : 0, '0') + n;
}

std::string siguienteIdGrupo(const Datos& d) {
    std::vector<std::string> ids;
    for (const auto& g : d.grupos) ids.push_back(g.id);
    return siguienteId('G', 2, ids);
}

std::string siguienteIdInvestigador(const Datos& d) {
    std::vector<std::string> ids;
    for (const auto& i : d.investigadores) ids.push_back(i.id);
    return siguienteId('I', 2, ids);
}

std::string siguienteIdConductor(const Datos& d) {
    int mayor = 0;
    for (const auto& c : d.conductores)
        if (c.id.size() == 4 && c.id[0] == 'D' && texto(c.id.substr(1), 3, 3, digito))
            mayor = std::max(mayor, std::stoi(c.id.substr(1)));
    std::string n = std::to_string(mayor + 1);
    return "D" + std::string(3 - std::min<size_t>(3, n.size()), '0') + n;
}

}  // namespace crud

// ======================================================================
// Módulo: seguimiento.cpp
// ======================================================================
namespace {

const Ciudad* ciudad(const Datos& d, const std::string& id) {
    for (const auto& c : d.ciudades)
        if (c.id == id) return &c;
    return nullptr;
}

int redondear(double minutos) { return static_cast<int>(std::floor(minutos + 0.5)); }

}  // namespace

Posicion posicion(const Datos& d, const Conductor& c) {
    Posicion p;
    if (!c.ciudadActual.empty()) {
        const Ciudad* x = ciudad(d, c.ciudadActual);
        if (!x) return p;
        p = {true, x->lat, x->lon, "en " + x->nombre};
        return p;
    }
    const Ciudad *a = ciudad(d, c.tramoOrigen), *b = ciudad(d, c.tramoDestino);
    if (!a || !b) return p;
    const double f = c.avancePct / 100.0;
    p.ok = true;
    p.lat = a->lat + (b->lat - a->lat) * f;
    p.lon = a->lon + (b->lon - a->lon) * f;
    char pct[16];
    std::snprintf(pct, sizeof pct, "%.0f", c.avancePct);
    p.texto = a->nombre + " -> " + b->nombre + " (" + pct + "%)";
    return p;
}

Eta calcularEta(const Datos& d, const Conductor& c, const std::string& destino, std::time_t ahora) {
    Eta e;
    const Ciudad* fin = ciudad(d, destino);
    if (!fin || !fin->activo) { e.error = "El destino no existe o está desactivado: " + destino; return e; }

    double minutos = 0, km = 0;
    std::string inicio = c.ciudadActual;
    if (inicio.empty()) {
        const Ruta* r = buscarRuta(d, c.tramoOrigen, c.tramoDestino);
        if (!r) { e.error = "El tramo actual del conductor no existe o está desactivado"; return e; }
        const double falta = 1.0 - c.avancePct / 100.0;
        minutos = r->minutos * falta;
        km = r->km * falta;
        inicio = c.tramoDestino;
    }
    const Camino cam = dijkstra(grafoTiempo(d), inicio, destino);
    if (!cam.existe) { e.error = "No hay ruta hacia " + destino + " desde " + inicio; return e; }
    for (size_t i = 0; i + 1 < cam.nodos.size(); ++i) {
        const Ruta* r = buscarRuta(d, cam.nodos[i], cam.nodos[i + 1]);
        if (r) km += r->km;
    }
    e.ok = true;
    e.minutos = redondear(minutos + cam.total);
    e.km = km;
    e.ruta = cam.nodos;
    e.llegada = ahora + static_cast<std::time_t>(e.minutos) * 60;
    return e;
}

std::vector<std::string> avanzar(Datos& d, int minutos) {
    std::vector<std::string> eventos;
    if (minutos <= 0) return eventos;
    for (auto& c : d.conductores) {
        if (!c.activo || !c.ciudadActual.empty() || c.estado != "en_ruta") continue;
        const Ruta* r = buscarRuta(d, c.tramoOrigen, c.tramoDestino);
        if (!r) continue;
        c.avancePct += static_cast<double>(minutos) / r->minutos * 100.0;
        if (c.avancePct >= 100.0 - 1e-9) {
            const Ciudad* x = ciudad(d, c.tramoDestino);
            eventos.push_back(c.nombre + " (" + c.id + ") llegó a " + (x ? x->nombre : c.tramoDestino));
            c.ciudadActual = c.tramoDestino;
            c.tramoOrigen.clear();
            c.tramoDestino.clear();
            c.avancePct = 0;
            c.estado = "disponible";
        }
    }
    return eventos;
}

std::vector<Candidato> masCercanos(const Datos& d, const std::string& origen, std::time_t ahora) {
    std::vector<Candidato> lista;
    for (const auto& c : d.conductores) {
        if (!c.activo || c.estado == "descanso") continue;
        Eta e = calcularEta(d, c, origen, ahora);
        if (e.ok) lista.push_back({&c, e});
    }
    std::stable_sort(lista.begin(), lista.end(),
                     [](const Candidato& a, const Candidato& b) { return a.eta.minutos < b.eta.minutos; });
    return lista;
}

std::string formatoHora(std::time_t t) {
    char buf[32];
    std::tm* tm = std::localtime(&t);
    std::strftime(buf, sizeof buf, "%d/%m %H:%M", tm);
    return buf;
}

// ======================================================================
// Módulo: optimizador.cpp
// ======================================================================
namespace {

Opcion resolver(const Datos& d, const Grafo& g, const std::string& criterio, const std::string& o,
                const std::string& t, const Vehiculo& v, const GasolineraFavorita& fav) {
    Opcion op;
    op.criterio = criterio;
    op.camino = dijkstra(g, o, t);
    if (!op.camino.existe) throw std::runtime_error("No hay ruta entre " + o + " y " + t + " (o una ciudad no existe)");
    op.resumen = evaluar(d, op.camino, v, fav);
    return op;
}

}  // namespace

Analisis analizar(const Datos& d, const std::string& origen, const std::string& destino,
                  const Vehiculo& v, const GasolineraFavorita& fav) {
    if (origen == destino) throw std::runtime_error("El origen y el destino son la misma ciudad");
    Analisis a;
    a.economica = resolver(d, grafoEconomico(d, v, fav), "Más económica", origen, destino, v, fav);
    a.corta = resolver(d, grafoDistancia(d), "Más corta", origen, destino, v, fav);
    a.rapida = resolver(d, grafoTiempo(d), "Más rápida", origen, destino, v, fav);

    const Resumen &re = a.economica.resumen, &rr = a.rapida.resumen;
    // 1. Ahorro de la ruta económica frente a la rápida.
    if (a.economica.camino.nodos != a.rapida.camino.nodos && re.total() < rr.total()) {
        const long ahorro = rr.total() - re.total();
        const long pct = std::lround(100.0 * static_cast<double>(ahorro) / static_cast<double>(rr.total()));
        a.alertas.push_back("Ahorro: la ruta más económica cuesta " + fmt::pesos(ahorro) + " menos (" +
                            std::to_string(pct) + "%) que la más rápida, y tarda " +
                            fmt::horas(re.minutos - rr.minutos) + " más.");
    } else {
        a.alertas.push_back("La ruta más rápida ya es la más económica para este vehículo: no hay ahorro por cambiar de ruta.");
    }
    // 2. Peso de los peajes.
    const double peso = rr.total() > 0 ? 100.0 * static_cast<double>(rr.costoPeajes) / static_cast<double>(rr.total()) : 0;
    if (peso >= 40) {
        a.alertas.push_back("Los peajes son el " + fmt::num(peso) + "% del costo de la ruta más rápida (" +
                            fmt::pesos(rr.costoPeajes) + "). Revisa si una ruta con menos peajes te conviene.");
    }
    const double factor = factorPeaje(d, v);
    if (factor >= 2) {
        a.alertas.push_back("La categoría " + v.categoria + " paga " + fmt::num(factor, 1) +
                            " veces la tarifa de peajes de un automóvil: confirma las tarifas antes de salir.");
    }
    // 3. Descanso del conductor.
    if (rr.minutos > 480) {
        a.alertas.push_back("Viaje de " + fmt::horas(rr.minutos) + ": planea pasar la noche en una ciudad del camino o llevar un conductor de relevo.");
    } else if (rr.minutos > 300) {
        a.alertas.push_back("Viaje de " + fmt::horas(rr.minutos) + ": haz una parada de descanso cada 4 horas de manejo.");
    }
    // 4. Costo por kilómetro de la ruta económica.
    if (re.km > 0) {
        a.alertas.push_back("Costo de la ruta económica: " + fmt::pesos(std::lround(static_cast<double>(re.total()) / re.km)) +
                            " por km, con " + fmt::num(re.galones, 1) + " galones de " + v.combustible +
                            " a precio de " + fav.marca() + ".");
    }
    return a;
}

// ======================================================================
// Módulo: listados.cpp
// ======================================================================
using fmt::estado;

void listarResumen(const Datos& d) {
    auto fila = [](const std::string& nombre, const auto& v) {
        const auto activos = std::count_if(v.begin(), v.end(), [](const auto& x) { return x.activo; });
        return std::vector<std::string>{nombre, std::to_string(v.size()), std::to_string(activos)};
    };
    tabla::imprimir("Resumen de datos", {"Entidad", "Registros", "Activos"},
                    {fila("Ciudades", d.ciudades), fila("Rutas", d.rutas), fila("Gasolineras", d.gasolineras),
                     fila("Categorías", d.categorias), fila("Vehículos", d.vehiculos),
                     fila("Conductores", d.conductores), fila("Grupos", d.grupos),
                     fila("Investigadores", d.investigadores)});
}

void listarCiudades(const Datos& d) {
    std::vector<std::vector<std::string>> f;
    for (const auto& c : d.ciudades)
        f.push_back({c.id, c.nombre, c.departamento, fmt::num(c.lat, 4), fmt::num(c.lon, 4), estado(c.activo)});
    tabla::imprimir("Ciudades", {"Id", "Ciudad", "Departamento", "Lat", "Lon", "Estado"}, f);
}

void listarRutas(const Datos& d) {
    std::vector<std::vector<std::string>> f;
    for (const auto& r : d.rutas)
        f.push_back({r.origen + " <-> " + r.destino, fmt::num(r.km), fmt::horas(r.minutos),
                     std::to_string(r.peajes), fmt::pesos(r.costoPeajes), estado(r.activo)});
    tabla::imprimir("Rutas (peajes cat. I)", {"Tramo", "Km", "Tiempo", "Peajes", "Costo peajes", "Estado"}, f);
}

void listarPeajes(const Datos& d) {
    std::vector<std::vector<std::string>> f;
    for (const auto& r : d.rutas)
        f.push_back({r.origen + " <-> " + r.destino, std::to_string(r.peajes), fmt::pesos(r.costoPeajes),
                     estado(r.activo)});
    tabla::imprimir("Peajes por tramo (cat. I)", {"Tramo", "Peajes", "Costo total", "Estado"}, f);
}

void listarGasolineras(const Datos& d) {
    std::vector<std::vector<std::string>> f;
    for (const auto& g : d.gasolineras)
        f.push_back({g.marca, fmt::pesos(g.corriente), fmt::pesos(g.extra), fmt::pesos(g.acpm), estado(g.activo)});
    tabla::imprimir("Gasolineras (COP por galón)", {"Marca", "Corriente", "Extra", "ACPM", "Estado"}, f);
}

void listarCategorias(const Datos& d) {
    std::vector<std::vector<std::string>> f;
    for (const auto& c : d.categorias)
        f.push_back({c.nombre, c.descripcion, c.categoriaPeaje, fmt::num(c.factorPeaje, 2), estado(c.activo)});
    tabla::imprimir("Categorías de vehículo", {"Categoría", "Descripción", "Peaje", "Factor", "Estado"}, f);
}

void listarVehiculos(const Datos& d) {
    std::vector<std::vector<std::string>> f;
    for (const auto& v : d.vehiculos)
        f.push_back({v.placa, v.marca + " " + v.modelo, std::to_string(v.anio), v.categoria,
                     fmt::num(v.kmPorGalon, 1), v.combustible, estado(v.activo)});
    tabla::imprimir("Vehículos", {"Placa", "Vehículo", "Año", "Categoría", "Km/gal", "Combustible", "Estado"}, f);
}

void listarConductores(const Datos& d) {
    std::vector<std::vector<std::string>> f;
    for (const auto& c : d.conductores) {
        const std::string ubic = c.ciudadActual.empty()
            ? c.tramoOrigen + "->" + c.tramoDestino + " (" + fmt::num(c.avancePct) + "%)"
            : "en " + c.ciudadActual;
        f.push_back({c.id, c.nombre, c.documento, c.telefono, c.placa, ubic, c.estado, estado(c.activo)});
    }
    tabla::imprimir("Conductores", {"Id", "Nombre", "Documento", "Teléfono", "Placa", "Ubicación", "Estado", "Registro"}, f);
}

void listarGrupos(const Datos& d) {
    std::vector<std::vector<std::string>> f;
    for (const auto& g : d.grupos) f.push_back({g.id, g.nombre, g.curso, estado(g.activo)});
    tabla::imprimir("Grupos", {"Id", "Nombre", "Curso", "Estado"}, f);
}

void listarInvestigadores(const Datos& d) {
    std::vector<std::vector<std::string>> f;
    for (const auto& i : d.investigadores) f.push_back({i.id, i.nombre, i.iniciales, i.grupo, estado(i.activo)});
    tabla::imprimir("Investigadores", {"Id", "Nombre", "Iniciales", "Grupo", "Estado"}, f);
}

void listarTodo(const Datos& d) {
    listarResumen(d);
    listarCiudades(d);
    listarRutas(d);
    listarGasolineras(d);
    listarCategorias(d);
    listarVehiculos(d);
    listarConductores(d);
    listarGrupos(d);
    listarInvestigadores(d);
}

// ======================================================================
// Módulo: reportes.cpp
// ======================================================================
namespace {

struct Variable {
    std::string nombre;
    std::vector<double> valores;
    int decimales;
};

std::vector<const Ruta*> rutasActivas(const Datos& d) {
    std::vector<const Ruta*> r;
    for (const auto& x : d.rutas) if (x.activo) r.push_back(&x);
    return r;
}

std::vector<Variable> variables(const Datos& d) {
    Variable km{"Ruta: distancia (km)", {}, 0}, min{"Ruta: tiempo (min)", {}, 0},
             vel{"Ruta: velocidad media (km/h)", {}, 1}, pea{"Ruta: peajes (cantidad)", {}, 1},
             cos{"Ruta: costo de peajes (COP)", {}, 0}, cpk{"Ruta: peajes por km (COP/km)", {}, 0},
             rend{"Vehículo: rendimiento (km/gal)", {}, 1}, anio{"Vehículo: año", {}, 0},
             pco{"Gasolina corriente (COP/gal)", {}, 0}, pex{"Gasolina extra (COP/gal)", {}, 0},
             pac{"ACPM (COP/gal)", {}, 0}, ava{"Conductores en ruta: avance (%)", {}, 1};
    for (const Ruta* r : rutasActivas(d)) {
        km.valores.push_back(r->km);
        min.valores.push_back(r->minutos);
        vel.valores.push_back(r->km / (r->minutos / 60.0));
        pea.valores.push_back(r->peajes);
        cos.valores.push_back(static_cast<double>(r->costoPeajes));
        cpk.valores.push_back(static_cast<double>(r->costoPeajes) / r->km);
    }
    for (const auto& v : d.vehiculos) if (v.activo) { rend.valores.push_back(v.kmPorGalon); anio.valores.push_back(v.anio); }
    for (const auto& g : d.gasolineras) if (g.activo) {
        pco.valores.push_back(static_cast<double>(g.corriente));
        pex.valores.push_back(static_cast<double>(g.extra));
        pac.valores.push_back(static_cast<double>(g.acpm));
    }
    for (const auto& c : d.conductores) if (c.activo && c.ciudadActual.empty()) ava.valores.push_back(c.avancePct);
    return {km, min, vel, pea, cos, cpk, rend, anio, pco, pex, pac, ava};
}

std::string barra(size_t cuenta, size_t maximo, size_t ancho = 30) {
    return std::string(maximo ? (cuenta * ancho + maximo - 1) / maximo : 0, '#');
}

void histograma(const Variable& v, int intervalos) {
    const auto h = ::histograma(v.valores, intervalos);
    if (h.empty()) { std::cout << "\n" << v.nombre << ": sin datos.\n"; return; }
    size_t maximo = 0;
    for (const auto& i : h) maximo = std::max(maximo, i.cuenta);
    std::vector<std::vector<std::string>> f;
    for (size_t k = 0; k < h.size(); ++k) {
        const std::string cierre = k + 1 == h.size() ? "]" : ")";
        f.push_back({"[" + fmt::num(h[k].desde, v.decimales) + " - " + fmt::num(h[k].hasta, v.decimales) + cierre,
                     std::to_string(h[k].cuenta), barra(h[k].cuenta, maximo)});
    }
    tabla::imprimir("Histograma: " + v.nombre, {"Intervalo", "Cantidad", ""}, f);
}

void tablaFrecuencias(const std::string& titulo, const std::vector<std::string>& valores) {
    if (valores.empty()) { std::cout << "\n" << titulo << ": sin datos.\n"; return; }
    std::vector<std::vector<std::string>> f;
    const auto fr = frecuencias(valores);
    for (const auto& x : fr) f.push_back({x.valor, std::to_string(x.cuenta), fmt::num(x.porcentaje, 1) + "%", barra(x.cuenta, fr[0].cuenta, 20)});
    tabla::imprimir(titulo, {"Valor", "Cantidad", "%", ""}, f);
}

void ranking(const std::string& titulo, const Datos& d, const std::function<double(const Ruta&)>& medida,
             bool mayorPrimero, const std::function<std::string(double)>& texto, size_t cuantos = 5) {
    auto rs = rutasActivas(d);
    std::stable_sort(rs.begin(), rs.end(), [&](const Ruta* a, const Ruta* b) {
        return mayorPrimero ? medida(*a) > medida(*b) : medida(*a) < medida(*b);
    });
    std::vector<std::vector<std::string>> f;
    for (size_t i = 0; i < rs.size() && i < cuantos; ++i)
        f.push_back({std::to_string(i + 1), rs[i]->origen + " <-> " + rs[i]->destino, texto(medida(*rs[i]))});
    tabla::imprimir(titulo, {"#", "Tramo", "Valor"}, f);
}

}  // namespace

void reporteResumen(const Datos& d) {
    std::vector<std::vector<std::string>> f;
    for (const auto& v : variables(d)) {
        if (v.valores.empty()) { f.push_back({v.nombre, "0", "-", "-", "-", "-", "-", "-", "-", "-", "-"}); continue; }
        const Descriptivas s = describir(v.valores);
        const int k = v.decimales;
        f.push_back({v.nombre, std::to_string(s.n), fmt::num(s.min, k), fmt::num(s.q1, k), fmt::num(s.mediana, k),
                     fmt::num(s.media, k), fmt::num(s.q3, k), fmt::num(s.max, k), fmt::num(s.desviacion, k + 1),
                     fmt::num(s.cv, 1) + "%", s.hayModa ? fmt::num(s.moda, k) : "-"});
    }
    tabla::imprimir("Estadísticas descriptivas (registros activos; desviación muestral)",
                    {"Variable", "n", "Mín", "Q1", "Mediana", "Media", "Q3", "Máx", "Desv.", "CV", "Moda"}, f);
}

void reporteHistogramas(const Datos& d) {
    const auto vs = variables(d);
    histograma(vs[0], 5);  // km
    histograma(vs[4], 5);  // costo peajes
    histograma(vs[2], 4);  // velocidad
    histograma(vs[6], 4);  // rendimiento
}

void reporteFrecuencias(const Datos& d) {
    std::vector<std::string> categoria, combustible, estado, peajes;
    for (const auto& v : d.vehiculos) if (v.activo) { categoria.push_back(v.categoria); combustible.push_back(v.combustible); }
    for (const auto& c : d.conductores) if (c.activo) estado.push_back(c.estado);
    for (const Ruta* r : rutasActivas(d)) peajes.push_back(std::to_string(r->peajes) + (r->peajes == 1 ? " peaje" : " peajes"));
    tablaFrecuencias("Vehículos por categoría", categoria);
    tablaFrecuencias("Vehículos por combustible", combustible);
    tablaFrecuencias("Conductores por estado", estado);
    tablaFrecuencias("Rutas por cantidad de peajes", peajes);
}

void reporteRankings(const Datos& d) {
    ranking("Tramos más largos", d, [](const Ruta& r) { return r.km; }, true,
            [](double v) { return fmt::num(v) + " km"; });
    ranking("Tramos con más costo de peajes", d, [](const Ruta& r) { return static_cast<double>(r.costoPeajes); }, true,
            [](double v) { return fmt::pesos(static_cast<long>(v)); });
    ranking("Tramos más lentos (posibles cuellos de botella)", d,
            [](const Ruta& r) { return r.km / (r.minutos / 60.0); }, false,
            [](double v) { return fmt::num(v, 1) + " km/h"; });
    ranking("Tramos donde el peaje pesa más por km", d,
            [](const Ruta& r) { return static_cast<double>(r.costoPeajes) / r.km; }, true,
            [](double v) { return fmt::pesos(static_cast<long>(v + 0.5)) + " por km"; });
}

void reporteCompleto(const Datos& d) {
    reporteResumen(d);
    reporteHistogramas(d);
    reporteFrecuencias(d);
    reporteRankings(d);
}

void menuEstadisticas(const Datos& d) {
    if (d.vacio()) { std::cout << "No hay datos: carga los datos reales o agrega registros primero.\n"; return; }
    while (true) {
        std::cout << "\n--- Estadísticas y reportes ---\n1) Estadísticas descriptivas\n2) Histogramas\n"
                     "3) Tablas de frecuencia\n4) Rankings de tramos\n5) Reporte completo\n0) Volver\n";
        const std::string op = entrada::leer("Opción: ");
        if (op.empty() || op == "0") return;
        if (op == "1") reporteResumen(d);
        else if (op == "2") reporteHistogramas(d);
        else if (op == "3") reporteFrecuencias(d);
        else if (op == "4") reporteRankings(d);
        else if (op == "5") reporteCompleto(d);
        else std::cout << "Opción no válida.\n";
    }
}

// ======================================================================
// Módulo: ui_crud.cpp
// ======================================================================
using entrada::campo;
using entrada::leer;
using entrada::mayus;

namespace {

template <class V, class P>
const typename V::value_type* buscar(const V& v, P p) {
    auto it = std::find_if(v.begin(), v.end(), p);
    return it == v.end() ? nullptr : &*it;
}

// Pide un número. Si hay valor actual, Enter lo conserva. false si no es número.
bool pedirNum(const std::string& etiqueta, double& valor, bool tieneActual, int decimales = 0) {
    const std::string s = campo(etiqueta, tieneActual ? fmt::num(valor, decimales) : "");
    if (!entrada::numero(s, valor)) {
        std::cout << "'" << etiqueta << "' debe ser un número.\n";
        return false;
    }
    return true;
}

void resultado(const crud::Error& e, bool& modificado, const std::string& ok) {
    if (e.empty()) { modificado = true; std::cout << ok << '\n'; }
    else std::cout << "No se pudo: " << e << '\n';
}

bool confirmar(const std::string& pregunta) {
    const std::string r = mayus(leer(pregunta + " (s/n): "));
    return r == "S" || r == "SI";
}

// ---------- Formularios: `p` es el registro actual al editar (la clave no se vuelve a pedir) ----------

std::optional<Ciudad> formCiudad(const Ciudad* p) {
    Ciudad c = p ? *p : Ciudad{};
    if (!p) c.id = mayus(leer("Id (2 a 4 letras, ej. POP): "));
    c.nombre = campo("Nombre", c.nombre);
    c.departamento = campo("Departamento", c.departamento);
    if (!pedirNum("Latitud", c.lat, p != nullptr, 4) || !pedirNum("Longitud", c.lon, p != nullptr, 4))
        return std::nullopt;
    return c;
}

std::optional<Ruta> formRuta(const Ruta* p) {
    Ruta r = p ? *p : Ruta{};
    if (!p) {
        r.origen = mayus(leer("Ciudad origen (id): "));
        r.destino = mayus(leer("Ciudad destino (id): "));
    }
    double km = r.km, min = r.minutos, pe = r.peajes, costo = static_cast<double>(r.costoPeajes);
    if (!pedirNum("Km", km, p != nullptr, 0) || !pedirNum("Minutos", min, p != nullptr) ||
        !pedirNum("Peajes", pe, p != nullptr) || !pedirNum("Costo total de peajes (COP, cat. I)", costo, p != nullptr))
        return std::nullopt;
    r.km = km; r.minutos = static_cast<int>(min); r.peajes = static_cast<int>(pe); r.costoPeajes = static_cast<long>(costo);
    return r;
}

std::optional<Categoria> formCategoria(const Categoria* p) {
    Categoria c = p ? *p : Categoria{};
    if (!p) c.nombre = mayus(leer("Nombre (ej. MOTO): "));
    c.descripcion = campo("Descripción", c.descripcion);
    c.categoriaPeaje = mayus(campo("Categoría de peaje (I a VII)", c.categoriaPeaje));
    if (!pedirNum("Factor de peaje (cat. I = 1.0)", c.factorPeaje, p != nullptr, 2)) return std::nullopt;
    return c;
}

std::optional<Vehiculo> formVehiculo(const Vehiculo* p) {
    Vehiculo v = p ? *p : Vehiculo{};
    if (!p) v.placa = mayus(leer("Placa (ej. ABC123): "));
    v.marca = campo("Marca", v.marca);
    v.modelo = campo("Modelo", v.modelo);
    double anio = v.anio;
    if (!pedirNum("Año", anio, p != nullptr)) return std::nullopt;
    v.anio = static_cast<int>(anio);
    v.categoria = mayus(campo("Categoría", v.categoria));
    if (!pedirNum("Km por galón", v.kmPorGalon, p != nullptr, 1)) return std::nullopt;
    std::string comb = campo("Combustible (corriente, extra o acpm)", v.combustible);
    for (auto& ch : comb) ch = static_cast<char>(std::tolower(static_cast<unsigned char>(ch)));
    v.combustible = comb;
    return v;
}

std::optional<Conductor> formConductor(const Datos& d, const Conductor* p) {
    Conductor c = p ? *p : Conductor{};
    c.id = p ? p->id : crud::siguienteIdConductor(d);
    if (!p) std::cout << "Id asignado: " << c.id << '\n';
    c.nombre = campo("Nombre", c.nombre);
    c.documento = campo("Documento", c.documento);
    c.telefono = campo("Teléfono (10 números)", c.telefono);
    c.placa = mayus(campo("Placa del vehículo", c.placa));
    c.ciudadActual = mayus(campo("Ciudad actual (id; deja vacío si va en un tramo)", c.ciudadActual));
    if (c.ciudadActual.empty()) {
        c.tramoOrigen = mayus(campo("Tramo: ciudad origen", c.tramoOrigen));
        c.tramoDestino = mayus(campo("Tramo: ciudad destino", c.tramoDestino));
        if (!pedirNum("Avance del tramo (0 a 100 %)", c.avancePct, p != nullptr)) return std::nullopt;
        c.estado = campo("Estado", "en_ruta");
    } else {
        c.tramoOrigen.clear(); c.tramoDestino.clear(); c.avancePct = 0;
        c.estado = campo("Estado (disponible o descanso)", p && p->estado != "en_ruta" ? p->estado : "disponible");
    }
    return c;
}

std::optional<Grupo> formGrupo(const Datos& d, const Grupo* p) {
    Grupo g = p ? *p : Grupo{};
    g.id = p ? p->id : crud::siguienteIdGrupo(d);
    if (!p) std::cout << "Id asignado: " << g.id << '\n';
    g.nombre = campo("Nombre del grupo", g.nombre);
    g.curso = campo("Curso", g.curso);
    return g;
}

std::optional<Investigador> formInvestigador(const Datos& d, const Investigador* p) {
    Investigador i = p ? *p : Investigador{};
    i.id = p ? p->id : crud::siguienteIdInvestigador(d);
    if (!p) std::cout << "Id asignado: " << i.id << '\n';
    i.nombre = campo("Nombre completo", i.nombre);
    i.iniciales = mayus(campo("Iniciales (ej. MG)", i.iniciales));
    i.grupo = mayus(campo("Id del grupo (ej. G01)", i.grupo));
    return i;
}

// ---------- Menú genérico por entidad ----------

struct Entidad {
    std::string titulo;
    std::function<void()> listar, agregar, editar, estado, eliminar;
};

void menuEntidad(const Entidad& e) {
    while (true) {
        std::cout << "\n--- " << e.titulo << " ---\n1) Listar\n2) Agregar\n3) Editar\n"
                     "4) Desactivar o reactivar\n5) Eliminar\n0) Volver\n";
        const std::string op = leer("Opción: ");
        if (op.empty() || op == "0") return;
        if (op == "1") e.listar();
        else if (op == "2") e.agregar();
        else if (op == "3") e.editar();
        else if (op == "4") e.estado();
        else if (op == "5") e.eliminar();
        else std::cout << "Opción no válida.\n";
    }
}

// Pregunta si desactiva o reactiva; devuelve false si cancela.
bool pedirAccion(bool& activar) {
    const std::string r = mayus(leer("¿Desactivar (d) o reactivar (r)? "));
    if (r != "D" && r != "R") { std::cout << "Escribe d o r.\n"; return false; }
    activar = r == "R";
    return true;
}

}  // namespace

void menuCrud(Datos& d, bool& mod) {
    const Entidad ciudades{"Ciudades", [&] { listarCiudades(d); },
        [&] { if (auto c = formCiudad(nullptr)) resultado(crud::agregarCiudad(d, *c), mod, "Ciudad agregada"); },
        [&] {
            const std::string id = mayus(leer("Id de la ciudad a editar: "));
            const Ciudad* p = buscar(d.ciudades, [&](const Ciudad& x) { return x.id == id; });
            if (!p) { std::cout << "No existe esa ciudad.\n"; return; }
            const Ciudad actual = *p;
            if (auto c = formCiudad(&actual)) resultado(crud::editarCiudad(d, *c), mod, "Ciudad actualizada");
        },
        [&] {
            const std::string id = mayus(leer("Id de la ciudad: "));
            bool activar;
            if (pedirAccion(activar)) resultado(crud::estadoCiudad(d, id, activar), mod, activar ? "Ciudad reactivada" : "Ciudad desactivada");
        },
        [&] {
            const std::string id = mayus(leer("Id de la ciudad a eliminar: "));
            if (confirmar("Se elimina " + id + " para siempre")) resultado(crud::eliminarCiudad(d, id), mod, "Ciudad eliminada");
        }};

    const auto pedirTramo = [&](std::string& a, std::string& b) {
        a = mayus(leer("Ciudad origen (id): "));
        b = mayus(leer("Ciudad destino (id): "));
    };
    const Entidad rutas{"Rutas", [&] { listarRutas(d); },
        [&] { if (auto r = formRuta(nullptr)) resultado(crud::agregarRuta(d, *r), mod, "Ruta agregada"); },
        [&] {
            std::string a, b; pedirTramo(a, b);
            const Ruta* p = buscar(d.rutas, [&](const Ruta& x) { return (x.origen == a && x.destino == b) || (x.origen == b && x.destino == a); });
            if (!p) { std::cout << "No existe esa ruta.\n"; return; }
            const Ruta actual = *p;
            if (auto r = formRuta(&actual)) resultado(crud::editarRuta(d, *r), mod, "Ruta actualizada");
        },
        [&] {
            std::string a, b; pedirTramo(a, b);
            bool activar;
            if (pedirAccion(activar)) resultado(crud::estadoRuta(d, a, b, activar), mod, activar ? "Ruta reactivada" : "Ruta desactivada");
        },
        [&] {
            std::string a, b; pedirTramo(a, b);
            if (confirmar("Se elimina la ruta " + a + "-" + b + " para siempre")) resultado(crud::eliminarRuta(d, a, b), mod, "Ruta eliminada");
        }};

    const Entidad categorias{"Categorías de vehículo", [&] { listarCategorias(d); },
        [&] { if (auto c = formCategoria(nullptr)) resultado(crud::agregarCategoria(d, *c), mod, "Categoría agregada"); },
        [&] {
            const std::string n = mayus(leer("Nombre de la categoría a editar: "));
            const Categoria* p = buscar(d.categorias, [&](const Categoria& x) { return x.nombre == n; });
            if (!p) { std::cout << "No existe esa categoría.\n"; return; }
            const Categoria actual = *p;
            if (auto c = formCategoria(&actual)) resultado(crud::editarCategoria(d, *c), mod, "Categoría actualizada");
        },
        [&] {
            const std::string n = mayus(leer("Nombre de la categoría: "));
            bool activar;
            if (pedirAccion(activar)) resultado(crud::estadoCategoria(d, n, activar), mod, activar ? "Categoría reactivada" : "Categoría desactivada");
        },
        [&] {
            const std::string n = mayus(leer("Nombre de la categoría a eliminar: "));
            if (confirmar("Se elimina " + n + " para siempre")) resultado(crud::eliminarCategoria(d, n), mod, "Categoría eliminada");
        }};

    const Entidad vehiculos{"Vehículos", [&] { listarVehiculos(d); },
        [&] { if (auto v = formVehiculo(nullptr)) resultado(crud::agregarVehiculo(d, *v), mod, "Vehículo agregado"); },
        [&] {
            const std::string pl = mayus(leer("Placa del vehículo a editar: "));
            const Vehiculo* p = buscar(d.vehiculos, [&](const Vehiculo& x) { return x.placa == pl; });
            if (!p) { std::cout << "No existe ese vehículo.\n"; return; }
            const Vehiculo actual = *p;
            if (auto v = formVehiculo(&actual)) resultado(crud::editarVehiculo(d, *v), mod, "Vehículo actualizado");
        },
        [&] {
            const std::string pl = mayus(leer("Placa del vehículo: "));
            bool activar;
            if (pedirAccion(activar)) resultado(crud::estadoVehiculo(d, pl, activar), mod, activar ? "Vehículo reactivado" : "Vehículo desactivado");
        },
        [&] {
            const std::string pl = mayus(leer("Placa del vehículo a eliminar: "));
            if (confirmar("Se elimina " + pl + " para siempre")) resultado(crud::eliminarVehiculo(d, pl), mod, "Vehículo eliminado");
        }};

    const Entidad conductores{"Conductores", [&] { listarConductores(d); },
        [&] { if (auto c = formConductor(d, nullptr)) resultado(crud::agregarConductor(d, *c), mod, "Conductor agregado"); },
        [&] {
            const std::string id = mayus(leer("Id del conductor a editar: "));
            const Conductor* p = buscar(d.conductores, [&](const Conductor& x) { return x.id == id; });
            if (!p) { std::cout << "No existe ese conductor.\n"; return; }
            const Conductor actual = *p;
            if (auto c = formConductor(d, &actual)) resultado(crud::editarConductor(d, *c), mod, "Conductor actualizado");
        },
        [&] {
            const std::string id = mayus(leer("Id del conductor: "));
            bool activar;
            if (pedirAccion(activar)) resultado(crud::estadoConductor(d, id, activar), mod, activar ? "Conductor reactivado" : "Conductor desactivado");
        },
        [&] {
            const std::string id = mayus(leer("Id del conductor a eliminar: "));
            if (confirmar("Se elimina " + id + " para siempre")) resultado(crud::eliminarConductor(d, id), mod, "Conductor eliminado");
        }};

    const Entidad grupos{"Grupos", [&] { listarGrupos(d); },
        [&] { if (auto g = formGrupo(d, nullptr)) resultado(crud::agregarGrupo(d, *g), mod, "Grupo agregado"); },
        [&] {
            const std::string id = mayus(leer("Id del grupo a editar: "));
            const Grupo* p = buscar(d.grupos, [&](const Grupo& x) { return x.id == id; });
            if (!p) { std::cout << "No existe ese grupo.\n"; return; }
            const Grupo actual = *p;
            if (auto g = formGrupo(d, &actual)) resultado(crud::editarGrupo(d, *g), mod, "Grupo actualizado");
        },
        [&] {
            const std::string id = mayus(leer("Id del grupo: "));
            bool activar;
            if (pedirAccion(activar)) resultado(crud::estadoGrupo(d, id, activar), mod, activar ? "Grupo reactivado" : "Grupo desactivado");
        },
        [&] {
            const std::string id = mayus(leer("Id del grupo a eliminar: "));
            if (confirmar("Se elimina " + id + " para siempre")) resultado(crud::eliminarGrupo(d, id), mod, "Grupo eliminado");
        }};

    const Entidad investigadores{"Investigadores", [&] { listarInvestigadores(d); },
        [&] { if (auto i = formInvestigador(d, nullptr)) resultado(crud::agregarInvestigador(d, *i), mod, "Investigador agregado"); },
        [&] {
            const std::string id = mayus(leer("Id del investigador a editar: "));
            const Investigador* p = buscar(d.investigadores, [&](const Investigador& x) { return x.id == id; });
            if (!p) { std::cout << "No existe ese investigador.\n"; return; }
            const Investigador actual = *p;
            if (auto i = formInvestigador(d, &actual)) resultado(crud::editarInvestigador(d, *i), mod, "Investigador actualizado");
        },
        [&] {
            const std::string id = mayus(leer("Id del investigador: "));
            bool activar;
            if (pedirAccion(activar)) resultado(crud::estadoInvestigador(d, id, activar), mod, activar ? "Investigador reactivado" : "Investigador desactivado");
        },
        [&] {
            const std::string id = mayus(leer("Id del investigador a eliminar: "));
            if (confirmar("Se elimina " + id + " para siempre")) resultado(crud::eliminarInvestigador(d, id), mod, "Investigador eliminado");
        }};

    while (true) {
        std::cout << "\n=== Gestión de datos (CRUD) ===\n1) Ciudades\n2) Rutas\n3) Peajes de un tramo\n"
                     "4) Categorías de vehículo\n5) Vehículos\n6) Conductores\n7) Grupos\n8) Investigadores\n0) Volver\n";
        const std::string op = leer("Opción: ");
        if (op.empty() || op == "0") return;
        if (op == "1") menuEntidad(ciudades);
        else if (op == "2") menuEntidad(rutas);
        else if (op == "3") {
            listarPeajes(d);
            std::string a, b; pedirTramo(a, b);
            double pe = 0, costo = 0;
            if (pedirNum("Peajes", pe, false) && pedirNum("Costo total de peajes (COP, cat. I)", costo, false))
                resultado(crud::editarPeajes(d, a, b, static_cast<int>(pe), static_cast<long>(costo)), mod, "Peajes actualizados");
        }
        else if (op == "4") menuEntidad(categorias);
        else if (op == "5") menuEntidad(vehiculos);
        else if (op == "6") menuEntidad(conductores);
        else if (op == "7") menuEntidad(grupos);
        else if (op == "8") menuEntidad(investigadores);
        else std::cout << "Opción no válida.\n";
    }
}

// ======================================================================
// Módulo: main.cpp
// ======================================================================
// PERA - Programa Estadístico de Rutas de Automóviles.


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
