@echo off
rem ===========================================================================
rem  CV Studio - Generar archivo .env de acceso por Tier (Tier 1 o Tier 2)
rem
rem  Lee tus claves desde tu archivo .env local y genera un archivo .env listo
rem  para enviar por privado a una persona de confianza:
rem    - Tier 1: Acceso completo (SenseNova + Gemini + Tavily + PIN Mapeo Laboral)
rem    - Tier 2: Acceso conocidos (solo SenseNova; Mapeo Laboral bloqueado)
rem
rem  El archivo generado queda en dist_release\ (ignorado por .gitignore).
rem ===========================================================================
setlocal EnableExtensions
cd /d "%~dp0.."
title CV Studio - Generar Llaves por Tier
chcp 65001 >nul 2>nul

echo ============================================================
echo   CV STUDIO - Generador de archivo .env por Tier
echo ============================================================
echo.
echo   1) Tier 1 (Confianza total: SenseNova + Mapeo Laboral Gemini/Tavily)
echo   2) Tier 2 (Conocidos: solo IA SenseNova, sin Mapeo Laboral)
echo.
set /p "CHOICE=Elige una opcion (1 o 2): "

set "PY=python"
where py >nul 2>nul && set "PY=py -3"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"

%PY% -c "import os, pathlib, sys; from services.local_ai import _load_dotenv_key; ch = sys.argv[1].strip(); out_dir = pathlib.Path('dist_release'); out_dir.mkdir(exist_ok=True); sn = _load_dotenv_key('SENSENOVA_API_KEY'); gm = _load_dotenv_key('GEMINI_API_KEY'); tv = _load_dotenv_key('TAVILY_API_KEY'); pw = _load_dotenv_key('JOB_SEARCH_PASSWORD'); lines = ['# CV Studio - Archivo privado de acceso (.env)', '# Copiar en la carpeta de CV Studio o en %%LOCALAPPDATA%%\\CVStudio\\.env', '']; lines += ([f'SENSENOVA_API_KEY={sn}', f'GEMINI_API_KEY={gm}', f'TAVILY_API_KEY={tv}', f'JOB_SEARCH_PASSWORD={pw}'] if ch == '1' else [f'SENSENOVA_API_KEY={sn}']); name = 'Tier1_Completo.env' if ch == '1' else 'Tier2_SenseNova.env'; dest = out_dir / name; dest.write_text('\n'.join(lines) + '\n', encoding='utf-8'); print(f'\n  [OK] Archivo creado en: {dest.resolve()}\n  Instruccion para la otra persona:\n    Renombralo a \".env\" y colocalo en su carpeta CV Studio (o en %%LOCALAPPDATA%%\\CVStudio\\.env).\n    Las actualizaciones automaticas NUNCA borraran este archivo.\n')" "%CHOICE%"

pause
endlocal
