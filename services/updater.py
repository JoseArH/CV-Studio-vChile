"""Verificador y actualizador seguro desde GitHub para CV Studio.

Principios de seguridad y protección de datos:
- Consulta silenciosamente `version.json` en el repositorio público de GitHub
  (sin gastar cuota de la API REST y sin fallar si no hay internet).
- Solo descarga paquetes desde dominios oficiales de GitHub.
- NUNCA sobrescribe ni elimina `data/`, `.env`, `.venv/`, `vendor/`, `.git/`,
  ni archivos personales (`.pdf`, `.xlsx`, `.lnk`).
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests

BASE_DIR = Path(__file__).resolve().parent.parent
VERSION_FILE = BASE_DIR / "version.json"

ALLOWED_DOWNLOAD_HOSTS = {
    "github.com",
    "codeload.github.com",
    "objects.githubusercontent.com",
    "raw.githubusercontent.com",
}

# Carpetas y archivos de nivel superior que JAMÁS se tocan durante una actualización.
PROTECTED_TOP_LEVEL = {
    "data",
    ".env",
    ".venv",
    "venv",
    "vendor",
    ".git",
    "dist_release",
    "claves_privadas",
    "__pycache__",
    ".pytest_cache",
}

PROTECTED_ROOT_EXTENSIONS = {".pdf", ".xlsx", ".env", ".sc", ".lnk", ".exe"}

_CACHE_TTL_SEC = 90.0  # 1.5 minutos
_LAST_CHECK_CACHE: tuple[float, dict[str, Any]] | None = None
_MAX_ZIP_BYTES = 50 * 1024 * 1024  # 50 MB


class UpdateError(RuntimeError):
    """Error controlado durante la verificación o aplicación de una actualización."""


def parse_version(raw: Any) -> tuple[int, ...]:
    """Convierte 'v2.1.3' o '2.1' en una tupla comparable (2, 1, 3)."""
    text = str(raw or "").strip().lstrip("vV")
    nums = [int(m) for m in re.findall(r"\d+", text)]
    return tuple(nums) if nums else (0,)


def is_newer_version(remote: Any, local: Any) -> bool:
    """True si la versión remota es estrictamente mayor que la local."""
    r = list(parse_version(remote))
    l = list(parse_version(local))
    size = max(len(r), len(l))
    r.extend([0] * (size - len(r)))
    l.extend([0] * (size - len(l)))
    return tuple(r) > tuple(l)


def normalize_repo_slug(raw: Any) -> str:
    """Acepta 'usuario/repo' o 'https://github.com/usuario/repo(.git)' y devuelve 'usuario/repo'."""
    text = str(raw or "").strip()
    if not text:
        return ""
    if text.startswith("http://") or text.startswith("https://"):
        parsed = urlparse(text)
        if (parsed.hostname or "").lower() not in {"github.com", "www.github.com"}:
            return ""
        parts = [p for p in parsed.path.strip("/").split("/") if p]
        if len(parts) >= 2:
            owner, repo = parts[0], parts[1]
            if repo.endswith(".git"):
                repo = repo[:-4]
            return f"{owner}/{repo}"
        return ""
    if re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", text):
        return text[:-4] if text.endswith(".git") else text
    return ""


def load_local_version_info(base_dir: Path | None = None) -> dict[str, Any]:
    root = Path(base_dir) if base_dir is not None else BASE_DIR
    vfile = root / "version.json"
    defaults: dict[str, Any] = {
        "version": "2.0.0",
        "recommended": False,
        "notes": "",
        "repo": "",
        "branch": "main",
    }
    if not vfile.is_file():
        return defaults
    try:
        loaded = json.loads(vfile.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            defaults.update({k: v for k, v in loaded.items() if v is not None})
    except (OSError, ValueError):
        pass
    return defaults


def _validate_download_url(url: str) -> str:
    parsed = urlparse(str(url or "").strip())
    if parsed.scheme != "https":
        raise UpdateError("La URL de descarga debe usar HTTPS.")
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_DOWNLOAD_HOSTS:
        raise UpdateError(f"Host de descarga no permitido: {host}")
    return str(url).strip()


def clear_update_cache() -> None:
    global _LAST_CHECK_CACHE
    _LAST_CHECK_CACHE = None


def check_for_updates(force: bool = False, base_dir: Path | None = None) -> dict[str, Any]:
    """Consulta si existe una versión nueva en GitHub sin bloquear ni fallar si no hay red."""
    global _LAST_CHECK_CACHE
    now = time.time()
    if not force and _LAST_CHECK_CACHE and (now - _LAST_CHECK_CACHE[0]) < _CACHE_TTL_SEC:
        return dict(_LAST_CHECK_CACHE[1])

    local_info = load_local_version_info(base_dir=base_dir)
    current_version = str(local_info.get("version") or "2.0.0").strip()
    repo_raw = os.environ.get("CV_UPDATE_REPO") or local_info.get("repo") or ""
    repo = normalize_repo_slug(repo_raw)
    branch = str(os.environ.get("CV_UPDATE_BRANCH") or local_info.get("branch") or "main").strip() or "main"

    if not repo:
        result = {
            "ok": True,
            "configured": False,
            "currentVersion": current_version,
            "latestVersion": current_version,
            "updateAvailable": False,
            "recommended": False,
            "notes": "",
            "repo": "",
            "branch": branch,
            "checkedAt": dt.datetime.now().strftime("%H:%M:%S"),
            "message": "Repositorio de actualizaciones aún no configurado en version.json.",
        }
        _LAST_CHECK_CACHE = (now, result)
        return dict(result)

    # 1) Consulta GitHub Contents API (sin caché de 5 min: detecta releases al instante)
    #    y cae a raw.githubusercontent.com como respaldo si se supera el límite horario.
    remote_info: dict[str, Any] | None = None
    last_err = ""
    api_url = f"https://api.github.com/repos/{repo}/contents/version.json?ref={branch}"
    try:
        resp = requests.get(
            api_url,
            timeout=4.5,
            headers={
                "Accept": "application/vnd.github+json",
                "Cache-Control": "no-cache",
                "User-Agent": f"CV-Studio/{current_version}",
            },
        )
        if resp.status_code == 200:
            body = resp.json()
            raw_b64 = body.get("content") if isinstance(body, dict) else None
            if raw_b64:
                decoded = base64.b64decode(raw_b64).decode("utf-8")
                parsed = json.loads(decoded)
                if isinstance(parsed, dict) and parsed.get("version"):
                    remote_info = parsed
        else:
            last_err = f"API HTTP {resp.status_code}"
    except Exception as exc:
        last_err = str(exc)

    if not remote_info:
        raw_url = f"https://raw.githubusercontent.com/{repo}/{branch}/version.json?t={int(now)}"
        try:
            resp = requests.get(
                raw_url,
                timeout=4.5,
                headers={"Cache-Control": "no-cache", "User-Agent": f"CV-Studio/{current_version}"},
            )
            if resp.status_code == 200:
                parsed = resp.json()
                if isinstance(parsed, dict) and parsed.get("version"):
                    remote_info = parsed
            else:
                last_err = f"HTTP {resp.status_code}"
        except Exception as exc:
            last_err = str(exc)

    if not remote_info:
        result = {
            "ok": False,
            "configured": True,
            "offline": True,
            "currentVersion": current_version,
            "latestVersion": current_version,
            "updateAvailable": False,
            "recommended": False,
            "notes": "",
            "repo": repo,
            "branch": branch,
            "releaseUrl": f"https://github.com/{repo}",
            "checkedAt": dt.datetime.now().strftime("%H:%M:%S"),
            "error": f"No se pudo comprobar actualizaciones ({last_err or 'sin conexión'}).",
        }
        return result

    latest_version = str(remote_info.get("version") or current_version).strip()
    update_available = is_newer_version(latest_version, current_version)
    recommended = bool(remote_info.get("recommended", True)) if update_available else False
    notes = str(remote_info.get("notes") or "").strip()

    custom_dl = str(remote_info.get("downloadUrl") or "").strip()
    if custom_dl:
        try:
            download_url = _validate_download_url(custom_dl)
        except UpdateError:
            download_url = f"https://github.com/{repo}/archive/refs/heads/{branch}.zip"
    else:
        download_url = f"https://github.com/{repo}/archive/refs/heads/{branch}.zip"

    result = {
        "ok": True,
        "configured": True,
        "offline": False,
        "currentVersion": current_version,
        "latestVersion": latest_version,
        "updateAvailable": update_available,
        "recommended": recommended,
        "notes": notes,
        "repo": repo,
        "branch": branch,
        "downloadUrl": download_url,
        "releaseUrl": f"https://github.com/{repo}",
        "checkedAt": dt.datetime.now().strftime("%H:%M:%S"),
    }
    _LAST_CHECK_CACHE = (now, result)
    return dict(result)


def _is_protected_relpath(rel_parts: tuple[str, ...]) -> bool:
    if not rel_parts:
        return True
    top = rel_parts[0].lower()
    if top in PROTECTED_TOP_LEVEL:
        return True
    if any(p in ("..", "") for p in rel_parts):
        return True
    if len(rel_parts) == 1:
        suffix = Path(rel_parts[0]).suffix.lower()
        if suffix in PROTECTED_ROOT_EXTENSIONS:
            return True
    # Nunca incluir archivos .env en ningún subdirectorio
    if rel_parts[-1].lower() == ".env" or rel_parts[-1].lower().endswith(".env"):
        if rel_parts[-1].lower() != ".env.example":
            return True
    return False


def stage_zip_update(zip_path: Path, staging_dir: Path) -> Path:
    """Valida un ZIP de actualización y extrae únicamente los archivos seguros de la app."""
    files_dir = staging_dir / "files"
    if files_dir.exists():
        shutil.rmtree(files_dir, ignore_errors=True)
    files_dir.mkdir(parents=True, exist_ok=True)

    try:
        zf = zipfile.ZipFile(zip_path, "r")
    except zipfile.BadZipFile as exc:
        raise UpdateError("El archivo descargado no es un ZIP válido.") from exc

    with zf:
        names = [n for n in zf.namelist() if n and not n.endswith("/")]
        if not names:
            raise UpdateError("El paquete de actualización está vacío.")

        # Detecta carpeta envolvente típica de GitHub (ej. 'cv-studio-main/app.py')
        first_parts = {Path(n).parts[0] for n in names if Path(n).parts}
        strip_prefix = len(first_parts) == 1 and any(
            len(Path(n).parts) >= 2 and Path(n).parts[1] == "app.py" for n in names
        )

        extracted_relpaths: set[str] = set()
        for info in zf.infolist():
            if info.is_dir():
                continue
            raw_parts = Path(info.filename).parts
            rel_parts = raw_parts[1:] if strip_prefix else raw_parts
            if not rel_parts or _is_protected_relpath(rel_parts):
                continue
            target = (files_dir / Path(*rel_parts)).resolve()
            if not str(target).startswith(str(files_dir.resolve())):
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
            extracted_relpaths.add("/".join(rel_parts))

    if "app.py" not in extracted_relpaths or "version.json" not in extracted_relpaths:
        raise UpdateError("El paquete descargado no contiene una estructura válida de CV Studio.")

    return files_dir


def download_and_stage_update(download_url: str) -> Path:
    """Descarga el ZIP desde GitHub y lo deja validado en una carpeta temporal."""
    url = _validate_download_url(download_url)
    staging_root = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "CVStudio" / "update_staging"
    staging_root.mkdir(parents=True, exist_ok=True)
    zip_path = staging_root / "update.zip"

    try:
        with requests.get(url, stream=True, timeout=30, headers={"User-Agent": "CV-Studio-Updater"}) as resp:
            if resp.status_code != 200:
                raise UpdateError(f"No se pudo descargar la actualización (HTTP {resp.status_code}).")
            total = 0
            with open(zip_path, "wb") as out:
                for chunk in resp.iter_content(chunk_size=65536):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > _MAX_ZIP_BYTES:
                        raise UpdateError("El paquete de actualización supera el límite permitido.")
                    out.write(chunk)
    except UpdateError:
        raise
    except Exception as exc:
        raise UpdateError(f"Error de red al descargar la actualización: {exc}") from exc

    return stage_zip_update(zip_path, staging_root)


def apply_staged_files_directly(staged_files_dir: Path, target_dir: Path) -> int:
    """Copia archivos preparados al directorio destino respetando siempre rutas protegidas."""
    copied = 0
    for src in staged_files_dir.rglob("*"):
        if not src.is_file():
            continue
        rel = src.relative_to(staged_files_dir)
        if _is_protected_relpath(rel.parts):
            continue
        dst = target_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        copied += 1
    return copied


def launch_external_updater(
    staged_files_dir: Path,
    base_dir: Path | None = None,
    port: int = 5050,
) -> Path:
    """Lanza un script PowerShell independiente que espera a que este servidor cierre,
    copia los archivos nuevos (respetando data/ y .env), verifica librerías y relanza la app.
    """
    root = (Path(base_dir) if base_dir is not None else BASE_DIR).resolve()
    staged = Path(staged_files_dir).resolve()
    staging_root = staged.parent
    script_path = staging_root / "apply_update.ps1"
    log_path = staging_root / "update.log"
    current_pid = os.getpid()

    py_exe = Path(sys.executable)
    py_console = py_exe.with_name("python.exe")
    if not py_console.exists():
        py_console = py_exe
    pyw_exe = py_exe.with_name("pythonw.exe")
    if not pyw_exe.exists():
        pyw_exe = py_console

    # Script PowerShell robusto: espera salida del PID, copia respetando data/.env, instala deps y relanza.
    ps_script = f"""$ErrorActionPreference = 'Continue'
$log = '{str(log_path).replace("'", "''")}'
"=== CV Studio Updater $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ===" | Out-File -FilePath $log -Encoding utf8

# 1. Esperar a que termine el servidor Python actual
$waitCount = 0
while ($waitCount -lt 30) {{
  $proc = Get-Process -Id {current_pid} -ErrorAction SilentlyContinue
  if (-not $proc) {{ break }}
  Start-Sleep -Milliseconds 400
  $waitCount++
}}
Start-Sleep -Milliseconds 600

$src = '{str(staged).replace("'", "''")}'
$dst = '{str(root).replace("'", "''")}'
$protected = @('data', '.env', '.venv', 'venv', 'vendor', '.git', 'dist_release', '__pycache__', '.pytest_cache')

# 2. Copiar solo archivos de codigo, respetando siempre data/ y .env
Get-ChildItem -Path $src -Recurse -File | ForEach-Object {{
  $rel = $_.FullName.Substring($src.Length).TrimStart('\\', '/')
  $top = ($rel -split '[\\\\/]')[0].ToLowerInvariant()
  if ($protected -contains $top) {{ return }}
  if ($rel.ToLowerInvariant().EndsWith('.env') -and ($rel.ToLowerInvariant() -ne '.env.example')) {{ return }}
  $targetFile = Join-Path $dst $rel
  $targetDir = Split-Path -Parent $targetFile
  if (-not (Test-Path $targetDir)) {{ New-Item -ItemType Directory -Path $targetDir -Force | Out-Null }}
  try {{
    Copy-Item -Path $_.FullName -Destination $targetFile -Force
  }} catch {{
    "Error copiando $rel : $_" | Out-File -FilePath $log -Append -Encoding utf8
  }}
}}
"Archivos copiados correctamente." | Out-File -FilePath $log -Append -Encoding utf8

# 3. Verificar dependencias si requirements.txt cambio
Set-Location $dst
& '{str(py_console).replace("'", "''")}' 'services\\bootstrap_env.py' --ensure 2>&1 | Out-File -FilePath $log -Append -Encoding utf8

# 4. Actualizar acceso directo
$shortcutScript = Join-Path $dst 'sistema\\crear_acceso_directo.ps1'
if (Test-Path $shortcutScript) {{
  powershell -NoProfile -ExecutionPolicy Bypass -File $shortcutScript 2>&1 | Out-File -FilePath $log -Append -Encoding utf8
}}

# 5. Relanzar servidor via launcher.pyw (redirige stdout/stderr para que pythonw no falle)
Start-Process -FilePath '{str(pyw_exe).replace("'", "''")}' -ArgumentList 'sistema\\launcher.pyw','--no-browser','--port','{int(port)}' -WorkingDirectory $dst
"Servidor relanzado en puerto {int(port)}." | Out-File -FilePath $log -Append -Encoding utf8
"""
    script_path.write_text(ps_script, encoding="utf-8")

    # CREATE_NO_WINDOW (sin DETACHED_PROCESS, que es incompatible en Windows)
    creationflags = 0x08000000
    subprocess.Popen(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File", str(script_path)],
        creationflags=creationflags,
        close_fds=True,
    )
    return script_path
