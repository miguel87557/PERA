"""Tablas ASCII para la consola."""
from __future__ import annotations


def imprimir(titulo: str, cabecera: list[str], filas: list[list[str]]) -> None:
    anchos = [len(c) for c in cabecera]
    for f in filas:
        for i, celda in enumerate(f):
            anchos[i] = max(anchos[i], len(celda))
    linea = "+" + "+".join("-" * (w + 2) for w in anchos) + "+"

    def fila(celdas: list[str]) -> str:
        return "|" + "|".join(f" {c.ljust(w)} " for c, w in zip(celdas, anchos)) + "|"

    print(f"\n{titulo}")
    print(linea)
    print(fila(cabecera))
    print(linea)
    for f in filas:
        print(fila(f))
    print(linea)
