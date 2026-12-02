@echo off
REM Doble clic para dejar el lanzador vigilando. Para iniciar sesion la primera vez:
REM   lanzador.bat --login
cd /d "%~dp0"
python lanzador_preventa.py %*
pause
