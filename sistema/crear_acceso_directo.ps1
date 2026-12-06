param(
  [switch]$Desktop,
  [switch]$StartMenu
)

# Crea/actualiza "CV Studio.lnk" (sin consola, con icono moderno multi-resolución).
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = Split-Path -Parent $here
$pyw = $null
$venv = Join-Path $root ".venv\Scripts\pythonw.exe"
if (Test-Path $venv) { $pyw = $venv }
if (-not $pyw) {
  foreach ($cmd in @(@("py","-3"), @("python"))) {
    try {
      $exe = & $cmd[0] @($cmd[1..9] | Where-Object { $_ }) -c "import sys;print(sys.executable)" 2>$null
      if ($exe) { $c = Join-Path (Split-Path $exe) "pythonw.exe"; if (Test-Path $c) { $pyw = $c; break } }
    } catch {}
  }
}
if (-not $pyw) { Write-Host "No se encontro Python 3.10+. Instalalo desde python.org"; exit 1 }

$ws = New-Object -ComObject WScript.Shell
$iconPath = (Join-Path $here "cv_studio.ico") + ",0"
$launcherArg = '"' + (Join-Path $here "launcher.pyw") + '"'

function New-CvShortcut([string]$destPath) {
  $lnk = $ws.CreateShortcut($destPath)
  $lnk.TargetPath = $pyw
  $lnk.Arguments = $launcherArg
  $lnk.WorkingDirectory = $root
  $lnk.IconLocation = $iconPath
  $lnk.Description = "CV Studio - Editor de Curriculum ATS y Visual"
  $lnk.Save()
}

$rootLnk = Join-Path $root "CV Studio.lnk"
New-CvShortcut $rootLnk
Write-Host "Acceso directo en carpeta listo: $rootLnk"

if ($Desktop) {
  $desk = [Environment]::GetFolderPath("Desktop")
  if ($desk -and (Test-Path $desk)) {
    $deskLnk = Join-Path $desk "CV Studio.lnk"
    New-CvShortcut $deskLnk
    Write-Host "Acceso directo en Escritorio listo: $deskLnk"
  }
}

if ($StartMenu) {
  $programs = [Environment]::GetFolderPath("Programs")
  if ($programs -and (Test-Path $programs)) {
    $smLnk = Join-Path $programs "CV Studio.lnk"
    New-CvShortcut $smLnk
    Write-Host "Acceso directo en Menu Inicio listo: $smLnk"
  }
}
