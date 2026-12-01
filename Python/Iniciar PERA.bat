@echo off
rem Doble clic para abrir PERA en Windows (necesita Python instalado; si tienes PERA.exe, usa ese).
cd /d "%~dp0"
where pyw >nul 2>nul && (start "" pyw MJ-MG-JA.py A & exit /b 0)
where pythonw >nul 2>nul && (start "" pythonw MJ-MG-JA.py A & exit /b 0)
echo No se encontro Python. Instalalo desde https://www.python.org/downloads/ (marca "Add python.exe to PATH")
echo o usa el ejecutable PERA.exe, que no necesita nada instalado.
pause
