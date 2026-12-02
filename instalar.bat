@echo off
setlocal
title Instalador - Lanzador Preventa Socios Real Madrid
set "DEST=%USERPROFILE%\rm-entradas-bot"
set "ZIP=%TEMP%\rm-entradas-bot.zip"
set "TMPD=%TEMP%\rm-entradas-bot-tmp"
set "REPO=https://github.com/Lucifer74-kali/rm-entradas-bot/archive/refs/heads/main.zip"

echo.
echo ===== Instalador del lanzador de la Preventa Socios =====
echo Carpeta de instalacion: %DEST%
echo.

echo [1/5] Comprobando Python...
set "PY="
py -3 --version >nul 2>nul && set "PY=py -3"
if not defined PY python --version >nul 2>nul && set "PY=python"
if defined PY goto :hay_python
echo Python no esta instalado. Lo instalo con winget, acepta si Windows te pregunta...
winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
py -3 --version >nul 2>nul && set "PY=py -3"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Launcher\py.exe" set "PY="%LOCALAPPDATA%\Programs\Python\Launcher\py.exe" -3"
if defined PY goto :hay_python
echo.
echo No he podido instalar Python automaticamente.
echo Instalalo desde https://www.python.org/downloads/ marcando la casilla "Add python.exe to PATH"
echo y vuelve a abrir este instalador.
pause
exit /b 1

:hay_python
%PY% --version

echo [2/5] Descargando el bot desde GitHub...
curl -L -s -o "%ZIP%" "%REPO%" || goto :err_descarga
if exist "%TMPD%" rmdir /s /q "%TMPD%"
mkdir "%TMPD%"
tar -xf "%ZIP%" -C "%TMPD%" || goto :err_descarga
if not exist "%DEST%" mkdir "%DEST%"
rem Copia encima sin borrar tu .env ni tu sesion guardada (perfil-chrome)
xcopy "%TMPD%\rm-entradas-bot-main\*" "%DEST%\" /E /Y /Q >nul
rmdir /s /q "%TMPD%"
del "%ZIP%" >nul 2>nul
cd /d "%DEST%"

echo [3/5] Instalando dependencias de Python...
%PY% -m pip install --upgrade pip >nul 2>nul
%PY% -m pip install -r requirements-lanzador.txt || goto :err_pip

echo [4/5] Instalando el navegador de Playwright...
%PY% -m playwright install chromium || goto :err_pip
if not exist ".env" copy ".env.ejemplo" ".env" >nul

rem Acceso directo en el escritorio
for /f "delims=" %%D in ('powershell -NoProfile -Command "[Environment]::GetFolderPath('Desktop')"') do set "DESK=%%D"
if defined DESK (
  > "%DESK%\Lanzador Preventa RM.bat" echo @echo off
  >> "%DESK%\Lanzador Preventa RM.bat" echo cd /d "%DEST%"
  >> "%DESK%\Lanzador Preventa RM.bat" echo call lanzador.bat
)

rem Arranque automatico con Windows: el lanzador se abre minimizado al encender el PC y entra
rem solo en cada venta para socios (no hace falta pulsar nada en Telegram).
set "INICIO=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
if exist "%INICIO%" (
  > "%INICIO%\Lanzador Preventa RM.bat" echo @echo off
  >> "%INICIO%\Lanzador Preventa RM.bat" echo cd /d "%DEST%"
  >> "%INICIO%\Lanzador Preventa RM.bat" echo start "Lanzador Preventa RM" /min lanzador.bat
  echo Arranque automatico con Windows activado.
)

echo.
echo [5/5] Se abre Chrome: INICIA SESION con tu cuenta de socio y luego cierra Chrome.
echo.
%PY% lanzador_preventa.py --login

echo.
echo ===== Listo =====
echo El lanzador se abrira solo (minimizado) cada vez que enciendas el PC.
echo Para abrirlo ahora: doble clic en "Lanzador Preventa RM" en tu escritorio.
echo IMPORTANTE: rellena en "%DEST%\.env" RM_SOCIO_1 / RM_SOCIO_PASSWORD_1 y RM_SOCIO_2 / RM_SOCIO_PASSWORD_2
echo Para probarlo ahora con Osasuna: abre "%DEST%\lanzador.bat --ahora osasuna"
pause
exit /b 0

:err_descarga
echo No he podido descargar el bot de GitHub. Revisa la conexion a internet y vuelve a intentarlo.
pause
exit /b 1

:err_pip
echo Ha fallado la instalacion de dependencias. Copia el error de arriba y pasamelo.
pause
exit /b 1
