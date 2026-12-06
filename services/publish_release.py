"""Asistente seguro para publicar una nueva versión de CV Studio en GitHub.

Uso interactivo:
    python services/publish_release.py
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from services.updater import load_local_version_info, normalize_repo_slug, parse_version

FORBIDDEN_STAGED_PREFIXES = (
    "data/",
    "docs/fotos_originales/",
    "docs/capturas/",
    "dist_release/",
    "claves_privadas/",
)
FORBIDDEN_EXACT = {".env", "cv studio.lnk", "docs/actualizacion_cv_studio.zip"}


def _run_git(args: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(BASE_DIR),
        text=True,
        capture_output=True,
        check=check,
    )


def _suggest_next_version(current: str) -> str:
    parts = list(parse_version(current))
    while len(parts) < 3:
        parts.append(0)
    parts[-1] += 1
    return ".".join(str(p) for p in parts[:3])


def _detect_origin_repo() -> str:
    r = _run_git(["remote", "get-url", "origin"], check=False)
    if r.returncode != 0:
        return ""
    return normalize_repo_slug(r.stdout.strip())


def _audit_staged_files() -> list[str]:
    r = _run_git(["diff", "--cached", "--name-only"], check=False)
    if r.returncode != 0:
        return []
    bad: list[str] = []
    for raw in r.stdout.splitlines():
        norm = raw.strip().replace("\\", "/")
        low = norm.lower()
        if not norm:
            continue
        if low in FORBIDDEN_EXACT or any(low.startswith(pref) for pref in FORBIDDEN_STAGED_PREFIXES):
            bad.append(norm)
        elif low.endswith(".pdf") or (low.endswith(".env") and low != ".env.example"):
            bad.append(norm)
    return bad


def main() -> int:
    print("============================================================")
    print("  CV STUDIO — Publicar nueva actualización en GitHub")
    print("============================================================\n")

    if not (BASE_DIR / ".git").is_dir():
        print("  [i] Esta carpeta aún no tiene repositorio Git inicializado.")
        ans = input("  ¿Deseas inicializar Git ahora? (S/n): ").strip().lower()
        if ans in ("n", "no"):
            print("  Cancelado.")
            return 0
        _run_git(["init", "-b", "main"], check=True)
        print("  [OK] Repositorio Git inicializado en rama 'main'.\n")

    info = load_local_version_info(BASE_DIR)
    current_ver = str(info.get("version") or "2.0.0")
    branch = str(info.get("branch") or "main")
    repo = normalize_repo_slug(info.get("repo") or _detect_origin_repo())

    if not repo:
        raw_repo = input("  URL o 'usuario/repo' de tu repositorio público en GitHub: ").strip()
        repo = normalize_repo_slug(raw_repo)
        if not repo:
            print("  [ERROR] Debes indicar un repositorio válido (ej. usuario/cv-studio).")
            return 1
        origin_url = f"https://github.com/{repo}.git"
        r = _run_git(["remote", "get-url", "origin"], check=False)
        if r.returncode != 0:
            _run_git(["remote", "add", "origin", origin_url], check=True)
        print(f"  [OK] Repositorio enlazado: {origin_url}\n")

    suggested = _suggest_next_version(current_ver)
    print(f"  Versión actual local: v{current_ver}")
    new_ver = input(f"  Nueva versión a publicar [{suggested}]: ").strip().lstrip("vV") or suggested

    rec_raw = input("  ¿Marcar como 'Se recomienda actualizar'? (S/n): ").strip().lower()
    recommended = rec_raw not in ("n", "no")

    notes = input("  Resumen breve de los cambios para el usuario: ").strip()
    if not notes:
        notes = f"Mejoras y correcciones en versión {new_ver}."

    new_payload = {
        "version": new_ver,
        "recommended": recommended,
        "notes": notes,
        "repo": repo,
        "branch": branch,
    }
    (BASE_DIR / "version.json").write_text(
        json.dumps(new_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print("\n  [OK] version.json actualizado.")

    _run_git(["add", "-A"], check=True)
    bad = _audit_staged_files()
    if bad:
        print("\n  [ALERTA DE SEGURIDAD] Se detectaron archivos privados en staging:")
        for item in bad:
            print(f"    - {item}")
        print("  Publicación detenida para proteger tus datos/claves. Revisa .gitignore.")
        _run_git(["reset"], check=False)
        return 1

    commit_msg = f"Release v{new_ver}: {notes}"
    c = _run_git(["commit", "-m", commit_msg], check=False)
    if c.returncode != 0 and "nothing to commit" not in (c.stdout + c.stderr).lower():
        print("  [ERROR] No se pudo crear el commit:")
        print(c.stderr or c.stdout)
        return 1
    print(f"  [OK] Commit listo: {commit_msg}")

    _run_git(["tag", "-f", f"v{new_ver}"], check=False)

    print(f"\n  Subiendo rama '{branch}' y etiqueta 'v{new_ver}' a GitHub ({repo})...")
    p = _run_git(["push", "-u", "origin", branch], check=False)
    if p.returncode != 0:
        print("  [AVISO] No se pudo completar 'git push' automáticamente:")
        print(p.stderr or p.stdout)
        print("\n  Asegúrate de haber creado el repositorio en GitHub e iniciado sesión en Git.")
        return 1

    _run_git(["push", "origin", f"v{new_ver}", "--force"], check=False)
    print(f"\n  [LISTO] Versión v{new_ver} publicada en https://github.com/{repo}")
    print("  La próxima vez que abran CV Studio, aparecerá el aviso de actualización en la esquina.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
