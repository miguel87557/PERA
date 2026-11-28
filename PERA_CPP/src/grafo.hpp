#pragma once
#include <functional>
#include <string>
#include <unordered_map>
#include <vector>

#include "modelos.hpp"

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
