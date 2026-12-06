@echo off
rem ===========================================================================
rem  CV Studio - Crear acceso directo moderno en Escritorio, Menu Inicio y raiz
rem ===========================================================================
setlocal
chcp 65001 >nul 2>nul
echo ============================================================
echo   CV STUDIO - Instalando acceso directo de aplicacion
echo ============================================================
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0crear_acceso_directo.ps1" -Desktop -StartMenu
echo.
echo   [OK] Ya puedes abrir CV Studio desde tu Escritorio o Menu Inicio.
echo.
pause
endlocal
