#pragma once
#include "modelos.hpp"

// Reportes estadísticos en consola. Solo cuentan los registros activos.
void reporteResumen(const Datos& d);       // tabla de estadísticas descriptivas por variable
void reporteHistogramas(const Datos& d);   // histogramas ASCII
void reporteFrecuencias(const Datos& d);   // tablas de frecuencia de variables categóricas
void reporteRankings(const Datos& d);      // tramos más largos, más caros, más lentos
void reporteCompleto(const Datos& d);

void menuEstadisticas(const Datos& d);
