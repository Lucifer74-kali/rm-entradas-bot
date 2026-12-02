@echo off
REM Doble clic para dejar el lanzador vigilando. Para iniciar sesion la primera vez:
REM   lanzador.bat --login
cd /d "%~dp0"
set "PY=python"
py -3 --version >nul 2>nul && set "PY=py -3"
%PY% lanzador_preventa.py %*
pause
