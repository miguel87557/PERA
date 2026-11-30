#include "grafo.hpp"

#include <algorithm>
#include <limits>
#include <queue>
#include <utility>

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
