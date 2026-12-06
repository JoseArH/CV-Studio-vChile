@echo off
rem ===========================================================================
rem  CV Studio - Publicar nueva actualizacion en GitHub
rem  Actualiza version.json, verifica que no se suban datos ni claves (.env),
rem  hace commit + tag + push a GitHub para que aparezca el aviso automatico.
rem ===========================================================================
setlocal EnableExtensions
cd /d "%~dp0.."
title CV Studio - Publicar Actualizacion
chcp 65001 >nul 2>nul

set "PYW=pythonw"
if exist ".venv\Scripts\pythonw.exe" set "PYW=.venv\Scripts\pythonw.exe"

where %PYW% >nul 2>nul
if %ERRORLEVEL%==0 (
  start "" %PYW% services\publish_release_gui.py
  exit /b 0
)

set "PY=python"
where py >nul 2>nul && set "PY=py -3"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"

%PY% services\publish_release.py
pause
endlocal
