param(
  [string]$SourceDir = "",
  [string]$InstallDir = "",
  [switch]$SilentTest
)

# ==============================================================================
#  CV Studio - Asistente Grafico de Instalacion para Windows
#  Instala CV Studio en %LOCALAPPDATA%\CVStudio\app, configura Python/.venv,
#  protege datos previos y .env, y deja un unico icono limpio en el Escritorio.
# ==============================================================================

$ErrorActionPreference = "Stop"

$RepoZipUrl = "https://github.com/JoseArH/CV-Studio-vChile/archive/refs/heads/main.zip"
$DefaultInstallRoot = Join-Path $env:LOCALAPPDATA "CVStudio\app"
if (-not $InstallDir) { $InstallDir = $DefaultInstallRoot }
$UserEnvTarget = Join-Path $env:LOCALAPPDATA "CVStudio\.env"

$ProtectedTop = @("data", ".env", ".venv", "venv", "vendor", ".git", "dist_release", "__pycache__", ".pytest_cache")

function Find-Python310 {
  param([string]$TargetAppDir)
  $venvPy = Join-Path $TargetAppDir ".venv\Scripts\python.exe"
  if (Test-Path $venvPy) {
    & $venvPy -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" 2>$null
    if ($LASTEXITCODE -eq 0) { return @{ Exe = $venvPy; Args = @(); IsVenv = $true } }
  }
  $pyCmd = Get-Command py -ErrorAction SilentlyContinue
  if ($pyCmd) {
    & py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" 2>$null
    if ($LASTEXITCODE -eq 0) { return @{ Exe = "py"; Args = @("-3"); IsVenv = $false } }
  }
  $pythonCmd = Get-Command python -ErrorAction SilentlyContinue
  if ($pythonCmd) {
    & python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" 2>$null
    if ($LASTEXITCODE -eq 0) { return @{ Exe = $pythonCmd.Source; Args = @(); IsVenv = $false } }
  }
  foreach ($base in @("$env:LocalAppData\Programs\Python", $env:ProgramFiles, ${env:ProgramFiles(x86)}, "C:\")) {
    if ($base -and (Test-Path $base)) {
      $dirs = Get-ChildItem -Path $base -Directory -Filter "Python3*" -ErrorAction SilentlyContinue | Sort-Object Name -Descending
      foreach ($d in $dirs) {
        $cand = Join-Path $d.FullName "python.exe"
        if (Test-Path $cand) {
          & $cand -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" 2>$null
          if ($LASTEXITCODE -eq 0) { return @{ Exe = $cand; Args = @(); IsVenv = $false } }
        }
      }
    }
  }
  return $null
}

function Copy-AppTree {
  param(
    [string]$FromDir,
    [string]$ToDir
  )
  if (-not (Test-Path $ToDir)) {
    New-Item -ItemType Directory -Path $ToDir -Force | Out-Null
  }
  $fromFull = (Resolve-Path $FromDir).Path.TrimEnd('\', '/')
  Get-ChildItem -Path $fromFull -Recurse -File | ForEach-Object {
    $rel = $_.FullName.Substring($fromFull.Length).TrimStart('\', '/')
    $top = ($rel -split '[\\/]')[0].ToLowerInvariant()
    if ($ProtectedTop -contains $top) { return }
    $low = $rel.ToLowerInvariant()
    if ($low.EndsWith(".env") -and ($low -ne ".env.example")) { return }
    if ($low.EndsWith(".pdf") -or $low.EndsWith(".lnk") -or $low.EndsWith(".xlsx")) { return }
    $dst = Join-Path $ToDir $rel
    $dstDir = Split-Path -Parent $dst
    if (-not (Test-Path $dstDir)) {
      New-Item -ItemType Directory -Path $dstDir -Force | Out-Null
    }
    Copy-Item -Path $_.FullName -Destination $dst -Force
  }

  # Si el usuario dejo un archivo .env junto al instalador, respaldarlo en %LOCALAPPDATA%\CVStudio\.env
  $srcEnv = Join-Path $fromFull ".env"
  if ((Test-Path $srcEnv) -and (-not (Test-Path $UserEnvTarget))) {
    $envDir = Split-Path -Parent $UserEnvTarget
    if (-not (Test-Path $envDir)) { New-Item -ItemType Directory -Path $envDir -Force | Out-Null }
    Copy-Item -Path $srcEnv -Destination $UserEnvTarget -Force
  }
}

function Resolve-SourcePayload {
  param([string]$CandidateDir, [scriptblock]$Report)
  if ($CandidateDir -and (Test-Path (Join-Path $CandidateDir "app.py")) -and (Test-Path (Join-Path $CandidateDir "version.json"))) {
    return @{ Path = $CandidateDir; TempRoot = $null }
  }
  & $Report 12 "Descargando la última versión de CV Studio desde GitHub..."
  $tmpRoot = Join-Path ([IO.Path]::GetTempPath()) ("cvstudio_install_" + [Guid]::NewGuid().ToString("N"))
  New-Item -ItemType Directory -Path $tmpRoot -Force | Out-Null
  $zipFile = Join-Path $tmpRoot "cvstudio.zip"
  [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
  Invoke-WebRequest -Uri $RepoZipUrl -OutFile $zipFile -UseBasicParsing
  & $Report 28 "Descomprimiendo archivos de la aplicación..."
  $extractDir = Join-Path $tmpRoot "extracted"
  Expand-Archive -Path $zipFile -DestinationPath $extractDir -Force
  $appMatch = Get-ChildItem -Path $extractDir -Filter "app.py" -Recurse -File | Select-Object -First 1
  if (-not $appMatch) {
    throw "No se encontró una copia válida de CV Studio en el paquete descargado."
  }
  return @{ Path = $appMatch.Directory.FullName; TempRoot = $tmpRoot }
}

function Run-Installation {
  param(
    [bool]$MakeDesktop,
    [bool]$MakeStartMenu,
    [scriptblock]$Report
  )

  & $Report 8 "Preparando archivos de CV Studio..."
  $payload = Resolve-SourcePayload -CandidateDir $SourceDir -Report $Report
  try {
    & $Report 35 "Instalando archivos de aplicación (tus datos previos se conservan)..."
    Copy-AppTree -FromDir $payload.Path -ToDir $InstallDir
  } finally {
    if ($payload.TempRoot -and (Test-Path $payload.TempRoot)) {
      Remove-Item -Path $payload.TempRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
  }

  & $Report 52 "Verificando Python 3.10+ en este computador..."
  $pyInfo = Find-Python310 -TargetAppDir $InstallDir
  if (-not $pyInfo) {
    $winget = Get-Command winget -ErrorAction SilentlyContinue
    if ($winget) {
      & $Report 58 "Instalando Python 3.12 automáticamente (puede tardar 1-2 minutos)..."
      $null = Start-Process -FilePath "winget" -ArgumentList "install","--id","Python.Python.3.12","-e","--source","winget","--accept-package-agreements","--accept-source-agreements","--silent" -Wait -PassThru -WindowStyle Hidden
      $pyInfo = Find-Python310 -TargetAppDir $InstallDir
    }
  }
  if (-not $pyInfo) {
    throw "NO_PYTHON"
  }

  $venvPy = Join-Path $InstallDir ".venv\Scripts\python.exe"
  if (-not $pyInfo.IsVenv) {
    & $Report 68 "Creando entorno privado de la aplicación (.venv)..."
    $vArgs = @()
    $vArgs += $pyInfo.Args
    $vArgs += @("-m", "venv", (Join-Path $InstallDir ".venv"))
    $vp = Start-Process -FilePath $pyInfo.Exe -ArgumentList $vArgs -WorkingDirectory $InstallDir -Wait -PassThru -WindowStyle Hidden
    if (($vp.ExitCode -eq 0) -and (Test-Path $venvPy)) {
      $pyInfo = @{ Exe = $venvPy; Args = @(); IsVenv = $true }
    }
  }

  & $Report 78 "Instalando librerías necesarias (Flask, PDF, imágenes)..."
  $bArgs = @()
  $bArgs += $pyInfo.Args
  $bArgs += @((Join-Path $InstallDir "services\bootstrap_env.py"), "--ensure")
  $bp = Start-Process -FilePath $pyInfo.Exe -ArgumentList $bArgs -WorkingDirectory $InstallDir -Wait -PassThru -WindowStyle Hidden
  if ($bp.ExitCode -ne 0) {
    throw "No se pudieron instalar las librerías de Python. Verifica tu conexión a internet e inténtalo nuevamente."
  }

  & $Report 92 "Creando acceso directo de aplicación..."
  $scScript = Join-Path $InstallDir "sistema\crear_acceso_directo.ps1"
  $scArgs = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $scScript)
  if ($MakeDesktop) { $scArgs += "-Desktop" }
  if ($MakeStartMenu) { $scArgs += "-StartMenu" }
  Start-Process -FilePath "powershell" -ArgumentList $scArgs -WorkingDirectory $InstallDir -Wait -WindowStyle Hidden

  & $Report 100 "¡Instalación completada con éxito!"
}

if ($SilentTest) {
  Run-Installation -MakeDesktop $false -MakeStartMenu $false -Report {
    param($pct, $msg)
    Write-Output "[$pct%] $msg"
  }
  exit 0
}

# ==============================================================================
#  INTERFAZ GRÁFICA NATIVA DE WINDOWS (WinForms)
# ==============================================================================
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()

$form = New-Object System.Windows.Forms.Form
$form.Text = "Instalador de CV Studio"
$form.Size = New-Object System.Drawing.Size(520, 360)
$form.StartPosition = "CenterScreen"
$form.FormBorderStyle = "FixedDialog"
$form.MaximizeBox = $false
$form.MinimizeBox = $true
$form.BackColor = [System.Drawing.Color]::FromArgb(15, 23, 42)
$form.ForeColor = [System.Drawing.Color]::FromArgb(241, 245, 249)
$form.Font = New-Object System.Drawing.Font("Segoe UI", 9.5)

$icoCandidate = if ($SourceDir) { Join-Path $SourceDir "sistema\cv_studio.ico" } else { "" }
if ($icoCandidate -and (Test-Path $icoCandidate)) {
  try { $form.Icon = New-Object System.Drawing.Icon($icoCandidate) } catch {}
}

$header = New-Object System.Windows.Forms.Panel
$header.Dock = "Top"
$header.Height = 86
$header.BackColor = [System.Drawing.Color]::FromArgb(17, 34, 64)
$form.Controls.Add($header)

$pngCandidate = if ($SourceDir) { Join-Path $SourceDir "static\img\cv_studio_icon.png" } else { "" }
if ($pngCandidate -and (Test-Path $pngCandidate)) {
  $pic = New-Object System.Windows.Forms.PictureBox
  $pic.Location = New-Object System.Drawing.Point(20, 15)
  $pic.Size = New-Object System.Drawing.Size(56, 56)
  $pic.SizeMode = "Zoom"
  try { $pic.Image = [System.Drawing.Image]::FromFile($pngCandidate) } catch {}
  $header.Controls.Add($pic)
}

$lblTitle = New-Object System.Windows.Forms.Label
$lblTitle.Text = "CV Studio"
$lblTitle.Font = New-Object System.Drawing.Font("Segoe UI Semibold", 16)
$lblTitle.ForeColor = [System.Drawing.Color]::White
$lblTitle.Location = New-Object System.Drawing.Point(88, 16)
$lblTitle.AutoSize = $true
$header.Controls.Add($lblTitle)

$lblSub = New-Object System.Windows.Forms.Label
$lblSub.Text = "Asistente de instalación rápida para Windows"
$lblSub.Font = New-Object System.Drawing.Font("Segoe UI", 9.5)
$lblSub.ForeColor = [System.Drawing.Color]::FromArgb(148, 163, 184)
$lblSub.Location = New-Object System.Drawing.Point(90, 48)
$lblSub.AutoSize = $true
$header.Controls.Add($lblSub)

$lblDesc = New-Object System.Windows.Forms.Label
$lblDesc.Text = "Se instalará CV Studio en tu equipo y quedará un único icono listo en tu Escritorio. Después podrás borrar la carpeta descargada sin perder nada."
$lblDesc.Location = New-Object System.Drawing.Point(24, 102)
$lblDesc.Size = New-Object System.Drawing.Size(458, 44)
$lblDesc.ForeColor = [System.Drawing.Color]::FromArgb(203, 213, 225)
$form.Controls.Add($lblDesc)

$chkDesktop = New-Object System.Windows.Forms.CheckBox
$chkDesktop.Text = "Crear acceso directo en el Escritorio (Recomendado)"
$chkDesktop.Checked = $true
$chkDesktop.Location = New-Object System.Drawing.Point(26, 152)
$chkDesktop.AutoSize = $true
$form.Controls.Add($chkDesktop)

$chkStart = New-Object System.Windows.Forms.CheckBox
$chkStart.Text = "Agregar CV Studio al Menú Inicio"
$chkStart.Checked = $true
$chkStart.Location = New-Object System.Drawing.Point(26, 178)
$chkStart.AutoSize = $true
$form.Controls.Add($chkStart)

$chkLaunch = New-Object System.Windows.Forms.CheckBox
$chkLaunch.Text = "Abrir CV Studio al finalizar la instalación"
$chkLaunch.Checked = $true
$chkLaunch.Location = New-Object System.Drawing.Point(26, 204)
$chkLaunch.AutoSize = $true
$form.Controls.Add($chkLaunch)

$lblStatus = New-Object System.Windows.Forms.Label
$lblStatus.Text = "Listo para instalar en: $InstallDir"
$lblStatus.Location = New-Object System.Drawing.Point(24, 236)
$lblStatus.Size = New-Object System.Drawing.Size(458, 22)
$lblStatus.ForeColor = [System.Drawing.Color]::FromArgb(56, 189, 248)
$form.Controls.Add($lblStatus)

$progress = New-Object System.Windows.Forms.ProgressBar
$progress.Location = New-Object System.Drawing.Point(24, 260)
$progress.Size = New-Object System.Drawing.Size(456, 14)
$progress.Minimum = 0
$progress.Maximum = 100
$progress.Value = 0
$form.Controls.Add($progress)

$btnInstall = New-Object System.Windows.Forms.Button
$btnInstall.Text = "Instalar ahora"
$btnInstall.Location = New-Object System.Drawing.Point(264, 286)
$btnInstall.Size = New-Object System.Drawing.Size(124, 32)
$btnInstall.BackColor = [System.Drawing.Color]::FromArgb(6, 182, 212)
$btnInstall.ForeColor = [System.Drawing.Color]::FromArgb(15, 23, 42)
$btnInstall.FlatStyle = "Flat"
$btnInstall.Font = New-Object System.Drawing.Font("Segoe UI Semibold", 9.5)
$btnInstall.FlatAppearance.BorderSize = 0
$form.Controls.Add($btnInstall)

$btnCancel = New-Object System.Windows.Forms.Button
$btnCancel.Text = "Cancelar"
$btnCancel.Location = New-Object System.Drawing.Point(396, 286)
$btnCancel.Size = New-Object System.Drawing.Size(84, 32)
$btnCancel.BackColor = [System.Drawing.Color]::FromArgb(30, 41, 59)
$btnCancel.ForeColor = [System.Drawing.Color]::White
$btnCancel.FlatStyle = "Flat"
$btnCancel.FlatAppearance.BorderColor = [System.Drawing.Color]::FromArgb(71, 85, 105)
$form.Controls.Add($btnCancel)

$script:InstallDone = $false

$btnCancel.Add_Click({
  $form.Close()
})

$btnInstall.Add_Click({
  if ($script:InstallDone) {
    $form.Close()
    return
  }
  $btnInstall.Enabled = $false
  $btnCancel.Enabled = $false
  $chkDesktop.Enabled = $false
  $chkStart.Enabled = $false
  $chkLaunch.Enabled = $false

  $report = {
    param($pct, $msg)
    $progress.Value = [Math]::Min(100, [Math]::Max(0, [int]$pct))
    $lblStatus.Text = $msg
    [System.Windows.Forms.Application]::DoEvents()
  }

  try {
    Run-Installation -MakeDesktop $chkDesktop.Checked -MakeStartMenu $chkStart.Checked -Report $report
    $script:InstallDone = $true
    $btnInstall.Text = "Finalizar"
    $btnInstall.Enabled = $true
    $lblDesc.Text = "¡Listo! CV Studio quedó instalado como aplicación. Ya puedes cerrar este asistente, borrar la carpeta de Descargas y abrirlo desde el icono en tu Escritorio."
    if ($chkLaunch.Checked) {
      $lnk = Join-Path $InstallDir "CV Studio.lnk"
      if (Test-Path $lnk) {
        Start-Process -FilePath $lnk
      }
    }
  } catch {
    $errMsg = $_.Exception.Message
    if ($errMsg -eq "NO_PYTHON") {
      $lblStatus.Text = "Falta Python 3.10+ en este computador."
      $res = [System.Windows.Forms.MessageBox]::Show(
        "CV Studio necesita Python 3.10 o superior instalado una sola vez.`n`n¿Deseas abrir la página oficial de Python para instalarlo? (Recuerda marcar 'Add python.exe to PATH' y luego volver a ejecutar este instalador).",
        "Python requerido - CV Studio",
        [System.Windows.Forms.MessageBoxButtons]::YesNo,
        [System.Windows.Forms.MessageBoxIcon]::Information
      )
      if ($res -eq [System.Windows.Forms.DialogResult]::Yes) {
        Start-Process "https://www.python.org/downloads/windows/"
      }
    } else {
      $lblStatus.Text = "Error en la instalación."
      [System.Windows.Forms.MessageBox]::Show(
        "No se pudo completar la instalación:`n`n$errMsg",
        "Error - CV Studio",
        [System.Windows.Forms.MessageBoxButtons]::OK,
        [System.Windows.Forms.MessageBoxIcon]::Error
      ) | Out-Null
    }
    $btnInstall.Enabled = $true
    $btnCancel.Enabled = $true
    $chkDesktop.Enabled = $true
    $chkStart.Enabled = $true
    $chkLaunch.Enabled = $true
  }
})

[void]$form.ShowDialog()
