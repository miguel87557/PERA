#!/bin/bash
# Doble clic para abrir PERA en macOS (necesita Python 3 con Tk; si tienes PERA.app, usa esa).
cd "$(dirname "$0")"
if command -v python3 >/dev/null 2>&1; then
  exec python3 MJ-MG-JA.py A
fi
osascript -e 'display dialog "No se encontro Python 3. Instalalo desde python.org o usa PERA.app." buttons {"OK"}'
