@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
title Informes Los Ibanez - generar y publicar
echo ==================================================
echo   Informes mensuales - Supermercados Los Ibanez
echo ==================================================
where python >nul 2>&1
if errorlevel 1 (
  echo No se encontro Python en este equipo.
  goto error
)

echo.
echo [1/4] Calculando y generando los 9 informes cifrados...
echo       Se le pedira la clave. No se guarda en ningun archivo.
python "%~dp0src\generar.py" --cifrar
if errorlevel 1 goto error

echo.
echo [2/4] Probando los informes (totales, privacidad, cifrado)...
python "%~dp0tests\probar.py"
if errorlevel 1 goto error

echo.
echo [3/4] Guardando los informes en git...
git -C "%~dp0." add docs
git -C "%~dp0." diff --cached --quiet
if not errorlevel 1 (
  echo No hay cambios en los informes. No hay nada que publicar.
  goto fin
)
git -C "%~dp0." commit -m "Informes actualizados %date%"
if errorlevel 1 goto error

echo.
echo [4/4] Publicando en GitHub Pages...
git -C "%~dp0." remote get-url origin >nul 2>&1
if errorlevel 1 (
  echo Todavia no hay repositorio remoto de GitHub configurado.
  echo Los informes quedaron listos en la carpeta docs, pero NO se publicaron.
  goto fin
)
git -C "%~dp0." push -u origin main
if errorlevel 1 goto error
echo.
echo Listo: informes publicados. GitHub Pages tarda 1 o 2 minutos en actualizarse.
goto fin

:error
echo.
echo *** Hubo un error. No se publico nada. Revise los mensajes de arriba. ***

:fin
echo.
pause
