@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
title Informes Los Ibanez - revision local
echo Generando los informes SIN cifrar para revisarlos en este equipo...
python "%~dp0src\generar.py"
if errorlevel 1 (
  echo *** Hubo un error al generar los informes. ***
  pause
  exit /b 1
)
start "" "%~dp0revision\index.html"
