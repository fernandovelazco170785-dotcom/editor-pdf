@echo off
rem Abre Pliego con doble clic: arranca Pliego en este equipo sin ventana y abre el navegador.
rem Pliego se cierra solo poco despues de cerrar su pestana.
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo No encuentro la carpeta .venv de Pliego.
  echo Sigue los pasos de "Como abrir Pliego en Windows" del README y vuelve a intentarlo.
  pause
  exit /b 1
)
if not exist "web\index.html" (
  echo Falta preparar la pantalla de Pliego.
  echo Abre PowerShell en esta carpeta y ejecuta: npm.cmd run build
  pause
  exit /b 1
)
rem El puerto 5193 es el mismo de siempre: asi el navegador conserva tus firmas guardadas y permisos.
start "" ".venv\Scripts\pythonw.exe" app.py --port 5193
