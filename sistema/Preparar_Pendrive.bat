@echo off
rem ===========================================================================
rem  CV Studio - Preparar paquete OFFLINE para otro PC / pendrive
rem
rem  Ejecuta este archivo UNA VEZ en un PC con internet. Descarga las
rem  librerias (wheels) dentro de vendor\wheels para que Iniciar_App_CV.bat
rem  pueda instalarlas en otro PC SIN internet.
rem
rem  Uso:
rem    Preparar_Pendrive.bat          -> descarga para este mismo Python
rem    Preparar_Pendrive.bat 3.12     -> descarga para Python 3.12 (64 bits)
rem
rem  Importante: el PC de destino necesita Python 3.10+ instalado y, para
rem  usar el paquete offline, idealmente la misma version menor (3.12, etc.).
rem ===========================================================================
setlocal EnableExtensions
cd /d "%~dp0.."
title CV Studio - Preparar paquete offline
chcp 65001 >nul 2>nul

echo ============================================================
echo   CV STUDIO - Preparar paquete offline (vendor\wheels)
echo ============================================================
echo.

set "PY="
where py >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if not defined PY (
  where python >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  echo   [ERROR] No se encontro Python. Instalalo y vuelve a intentarlo.
  pause
  exit /b 1
)

set "TARGET_VERSION=%~1"
if not exist "vendor\wheels" mkdir "vendor\wheels"

echo   Python de trabajo:
%PY% --version
echo.

if "%TARGET_VERSION%"=="" (
  echo   Descargando wheels para este equipo...
  %PY% -m pip download -r requirements.txt -d "vendor\wheels" --only-binary=:all:
) else (
  echo   Descargando wheels para Python %TARGET_VERSION% (Windows 64 bits)...
  for /f "tokens=1,2 delims=." %%a in ("%TARGET_VERSION%") do (
    set "PYTAG=cp%%a%%b"
  )
  %PY% -m pip download -r requirements.txt -d "vendor\wheels" --only-binary=:all: --platform win_amd64 --implementation cp --python-version %TARGET_VERSION% --abi %PYTAG%
)
if errorlevel 1 (
  echo.
  echo   [ERROR] No se pudieron descargar todas las wheels.
  echo   Revisa tu conexion a internet e intentalo de nuevo.
  echo.
  pause
  exit /b 1
)

echo.
echo   [OK] Paquete offline preparado en vendor\wheels
echo.
echo   Ahora puedes copiar TODA la carpeta a un pendrive. En el otro PC:
echo     1) Instala Python 3.10+ una sola vez (python.org, "Add to PATH").
echo     2) Doble clic en Iniciar_App_CV.bat
echo   El lanzador detectara vendor\wheels e instalara sin internet.
echo.
echo   Nota: las wheels son especificas de la version de Python y de
echo   Windows de 64 bits. Si el otro PC usa otra version, ejecuta:
echo     Preparar_Pendrive.bat 3.11   (o la version que tenga)
echo.
pause
endlocal
exit /b 0
