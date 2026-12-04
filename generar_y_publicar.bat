@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
title Informes Los Ibanez - generar y publicar
set "PASO="
set "QUE=PUBLICO"
echo ==================================================
echo   Informes mensuales - Supermercados Los Ibanez
echo ==================================================
where python >nul 2>&1
if errorlevel 1 goto sin_python
python "%~dp0src\resumen.py" --inicio

echo.
echo [0/4] Revisando los archivos de Datos (nombres, fechas, copias, nomina)...
python "%~dp0src\revisar_datos.py"
if errorlevel 1 (
  set "PASO=revision"
  goto error
)

echo.
echo [1/4] Calculando y generando los 9 informes cifrados...
echo       Se le pedira la clave. No se guarda en ningun archivo.
python "%~dp0src\generar.py" --cifrar
if errorlevel 1 (
  set "PASO=generar"
  goto error
)

echo.
echo [2/4] Probando los informes (totales, privacidad, cifrado)...
python "%~dp0tests\probar.py"
if errorlevel 1 (
  set "PASO=pruebas"
  goto error
)

echo.
echo [3/4] Guardando los informes en git...
git -C "%~dp0." add docs
git -C "%~dp0." diff --cached --quiet
if not errorlevel 1 (
  set "RESULTADO=sin_cambios"
  goto resumen
)
git -C "%~dp0." commit -m "Informes actualizados %date%"
if errorlevel 1 (
  set "PASO=commit"
  goto error
)

echo.
echo [4/4] Publicando en GitHub Pages...
git -C "%~dp0." remote get-url origin >nul 2>&1
if errorlevel 1 (
  set "RESULTADO=sin_remoto"
  goto resumen
)
git -C "%~dp0." push -u origin main
if errorlevel 1 (
  set "PASO=push"
  goto error
)
set "RESULTADO=ok"
goto resumen

:sin_python
powershell -NoProfile -Command "Write-Host ''; Write-Host '   NO SE %QUE%: no se encontro Python en este equipo.   ' -ForegroundColor White -BackgroundColor DarkRed; Write-Host '   Instale Python 3 y vuelva a intentar.'"
echo NO SE %QUE%: no se encontro Python en este equipo.> "%~dp0ultimo_resultado.txt"
goto fin

:error
set "RESULTADO=error"

:resumen
rem Recuadro final (rojo / amarillo / verde); tambien queda en ultimo_resultado.txt
python "%~dp0src\resumen.py" --modo publicar --resultado %RESULTADO% --paso "%PASO%"

:fin
echo.
pause
