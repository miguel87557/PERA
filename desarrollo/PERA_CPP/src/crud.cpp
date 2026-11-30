#include "crud.hpp"

#include <algorithm>
#include <functional>
#include <vector>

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
