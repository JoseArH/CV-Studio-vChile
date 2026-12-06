@echo off
rem ===========================================================================
rem  CV Studio - Acero & Corte Laser
rem  Lanzador portable: detecta Python en el PC (PATH o rutas estandar),
rem  repara/crea un entorno .venv local, instala librerias faltantes desde
rem  vendor\wheels u online desde PyPI, e inicia la aplicacion.
rem
rem  Uso normal:      doble clic
rem  Otro puerto:     Iniciar_App_CV.bat --port 5051
rem  Sin navegador:   Iniciar_App_CV.bat --no-browser
rem  Solo comprobar:  Iniciar_App_CV.bat --check
rem ===========================================================================
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0.."
title CV Studio - Acero ^& Corte Laser
chcp 65001 >nul 2>nul

echo ============================================================
echo   CV STUDIO - Acero ^& Corte Laser
echo   Modo portable: deteccion e instalacion automatica
echo ============================================================
echo.

set "PY_EXE="
set "PY_ARGS="
set "USING_VENV="

rem ------------------------------------------------ 1) .venv local (si existe)
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
  if errorlevel 1 (
    echo   [i] Entorno .venv copiado de otro PC no compatible; recreando...
    rmdir /s /q ".venv" >nul 2>nul
  ) else (
    set "PY_EXE=.venv\Scripts\python.exe"
    set "USING_VENV=1"
  )
)

rem ------------------------------------------------ 2) Python Launcher (py -3)
if not defined PY_EXE (
  where py >nul 2>nul
  if not errorlevel 1 (
    py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
    if not errorlevel 1 (
      set "PY_EXE=py"
      set "PY_ARGS=-3"
    )
  )
)

rem ------------------------------------------------ 3) python en PATH
if not defined PY_EXE (
  for /f "delims=" %%I in ('where python 2^>nul') do (
    if not defined PY_EXE (
      "%%~I" -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
      if not errorlevel 1 set "PY_EXE=%%~I"
    )
  )
)

rem ------------------------------------------------ 4) Rutas estandar Windows
if not defined PY_EXE (
  for %%D in ("%LocalAppData%\Programs\Python" "%ProgramFiles%" "%ProgramFiles(x86)%" "C:") do (
    if not defined PY_EXE if exist "%%~D" (
      for /d %%P in ("%%~D\Python3*") do (
        if not defined PY_EXE if exist "%%~P\python.exe" (
          "%%~P\python.exe" -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
          if not errorlevel 1 set "PY_EXE=%%~P\python.exe"
        )
      )
    )
  )
)

if not defined PY_EXE (
  echo   [ERROR] No se encontro Python 3.10 o superior en este equipo.
  echo.
  echo   Instala Python una sola vez desde:
  echo     https://www.python.org/downloads/windows/
  echo.
  echo   Marca "Add python.exe to PATH" y vuelve a abrir Iniciar_App_CV.bat.
  echo.
  call :pause_if_needed
  exit /b 1
)

rem ------------------------------------------------ 5) Verificar dependencias
"%PY_EXE%" %PY_ARGS% services\bootstrap_env.py --check >nul 2>nul
if not errorlevel 1 goto :deps_ok

echo   [i] Faltan librerias en este equipo; instalando automaticamente...
if not defined USING_VENV (
  "%PY_EXE%" %PY_ARGS% -m venv .venv >nul 2>nul
  if not errorlevel 1 (
    set "PY_EXE=.venv\Scripts\python.exe"
    set "PY_ARGS="
    set "USING_VENV=1"
  ) else (
    echo   [AVISO] No se pudo crear .venv; instalando en el Python detectado.
  )
)

"%PY_EXE%" %PY_ARGS% services\bootstrap_env.py --ensure
if errorlevel 1 (
  echo.
  echo   [ERROR] No se pudieron instalar todas las librerias necesarias.
  echo   Verifica tu conexion a internet o ejecuta Preparar_Pendrive.bat
  echo   en un PC con acceso a internet antes de copiar la carpeta.
  echo.
  call :pause_if_needed
  exit /b 1
)

:deps_ok
if /i "%~1"=="--check" (
  "%PY_EXE%" %PY_ARGS% services\bootstrap_env.py --check
  set "CHK_CODE=%ERRORLEVEL%"
  if "%CHK_CODE%"=="0" echo   [OK] Python y librerias listos para usar en este PC.
  exit /b %CHK_CODE%
)

rem ------------------------------------------------ 6) Acceso directo + servidor
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0crear_acceso_directo.ps1" >nul 2>nul
echo   [OK] Entorno verificado. Iniciando servidor en http://127.0.0.1:5050
echo   Pulsa Ctrl+C o cierra esta ventana para detener la app.
echo.
"%PY_EXE%" %PY_ARGS% app.py %*
set "EXITCODE=%ERRORLEVEL%"
if not "%EXITCODE%"=="0" (
  echo.
  echo   [AVISO] El servidor termino con codigo %EXITCODE%.
  echo   - Si el puerto 5050 esta ocupado, ejecuta: Iniciar_App_CV.bat --port 5051
  echo   - Para exportar PDF necesitas Microsoft Edge o Google Chrome instalado.
  echo.
  call :pause_if_needed
)
endlocal
exit /b %EXITCODE%

:pause_if_needed
if defined CV_NO_PAUSE exit /b 0
pause
exit /b 0
