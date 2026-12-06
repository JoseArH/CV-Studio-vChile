@echo off
rem ===========================================================================
rem  CV Studio - Instalador de Aplicacion para Windows
rem  Doble clic para instalar CV Studio y dejar un icono limpio en tu Escritorio.
rem ===========================================================================
setlocal EnableExtensions
set "GUI_SCRIPT=%~dp0sistema\instalador_gui.ps1"

if exist "%GUI_SCRIPT%" (
  powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%GUI_SCRIPT%" -SourceDir "%~dp0."
  exit /b %ERRORLEVEL%
)

set "TMP_GUI=%TEMP%\cvstudio_instalador_gui.ps1"
powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command "[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri 'https://raw.githubusercontent.com/JoseArH/CV-Studio-vChile/main/sistema/instalador_gui.ps1' -OutFile '%TMP_GUI%' -UseBasicParsing; & '%TMP_GUI%'"
exit /b %ERRORLEVEL%
