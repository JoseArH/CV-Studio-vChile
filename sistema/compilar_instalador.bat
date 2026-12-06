@echo off
rem ===========================================================================
rem  CV Studio - Compilar CV_Studio_Instalador.exe (nativo C# / .NET WinForms)
rem ===========================================================================
setlocal
cd /d "%~dp0.."
set "CSC=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if not exist "%CSC%" (
  echo [ERROR] No se encontro csc.exe en %CSC%
  exit /b 1
)
"%CSC%" /nologo /target:winexe /optimize+ /codepage:65001 /win32icon:sistema\cv_studio.ico /r:System.Windows.Forms.dll /r:System.Drawing.dll /r:System.IO.Compression.FileSystem.dll /out:CV_Studio_Instalador.exe sistema\instalador_src\Program.cs
if errorlevel 1 (
  echo [ERROR] Fallo la compilacion.
  exit /b 1
)
echo [OK] Compilado: CV_Studio_Instalador.exe
endlocal
