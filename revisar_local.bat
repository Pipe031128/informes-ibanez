@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
title Informes Los Ibanez - revision local
set "PASO="
set "QUE=GENERARON LOS INFORMES"
echo Generando los informes SIN cifrar para revisarlos en este equipo...
where python >nul 2>&1
if errorlevel 1 goto sin_python
python "%~dp0src\resumen.py" --inicio

echo.
echo [0/1] Revisando los archivos de Datos (nombres, fechas, copias, nomina)...
python "%~dp0src\revisar_datos.py"
if errorlevel 1 (
  set "PASO=revision"
  goto error
)

echo.
echo [1/1] Calculando y generando los informes sin cifrar...
python "%~dp0src\generar.py"
if errorlevel 1 (
  set "PASO=generar"
  goto error
)
start "" "%~dp0revision\index.html"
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
python "%~dp0src\resumen.py" --modo local --resultado %RESULTADO% --paso "%PASO%"

:fin
echo.
pause
