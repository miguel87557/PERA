#include "ui_crud.hpp"

#include <algorithm>
#include <functional>
#include <iostream>
#include <optional>

#include "crud.hpp"
#include "entrada.hpp"
#include "formato.hpp"
#include "listados.hpp"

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
