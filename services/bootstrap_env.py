"""Automatic cross-PC dependency detector & installer (100% Python stdlib)."""

from __future__ import annotations

import argparse
from importlib import metadata, util
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
REQUIREMENTS_FILE = ROOT_DIR / "requirements.txt"
WHEELS_DIR = ROOT_DIR / "vendor" / "wheels"

IMPORT_MAP = {
    "flask": "flask",
    "jinja2": "jinja2",
    "pillow": "PIL",
    "pymupdf": "pymupdf",
    "requests": "requests",
}

BROWSER_CANDIDATES = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
)


def _version_tuple(raw: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", (raw or "").split("+", 1)[0])
    return tuple(int(n) for n in nums[:4]) if nums else (0,)


def _cmp_ver(a: tuple[int, ...], b: tuple[int, ...]) -> int:
    max_len = max(len(a), len(b))
    pa = a + (0,) * (max_len - len(a))
    pb = b + (0,) * (max_len - len(b))
    if pa < pb:
        return -1
    if pa > pb:
        return 1
    return 0


def parse_requirements(req_path: Path = REQUIREMENTS_FILE) -> list[dict[str, Any]]:
    if not req_path.exists():
        return [
            {"package": "Flask", "module": "flask", "min": "3.0", "max": "4", "spec": "Flask>=3.0,<4"},
            {"package": "Jinja2", "module": "jinja2", "min": "3.1", "max": "4", "spec": "Jinja2>=3.1,<4"},
            {"package": "Pillow", "module": "PIL", "min": "10.0", "max": "14", "spec": "Pillow>=10.0,<14"},
            {"package": "PyMuPDF", "module": "pymupdf", "min": "1.24.3", "max": "3", "spec": "PyMuPDF>=1.24.3,<3"},
            {"package": "requests", "module": "requests", "min": "2.31", "max": "3", "spec": "requests>=2.31,<3"},
        ]

    specs: list[dict[str, Any]] = []
    for raw_line in req_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        match = re.match(r"^([A-Za-z0-9_.\-]+)\s*(.*)$", line)
        if not match:
            continue
        pkg_name = match.group(1).strip()
        constraints = match.group(2).strip()
        min_ver = None
        max_ver = None
        for part in [c.strip() for c in constraints.split(",") if c.strip()]:
            if part.startswith(">="):
                min_ver = part[2:].strip()
            elif part.startswith("=="):
                min_ver = part[2:].strip()
            elif part.startswith("<") and not part.startswith("<="):
                max_ver = part[1:].strip()

        key = pkg_name.lower()
        mod_name = IMPORT_MAP.get(key, key.replace("-", "_"))
        specs.append({
            "package": pkg_name,
            "module": mod_name,
            "min": min_ver,
            "max": max_ver,
            "spec": line,
        })
    return specs


def inspect_dependencies(req_path: Path = REQUIREMENTS_FILE) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for item in parse_requirements(req_path):
        mod_ok = util.find_spec(item["module"]) is not None
        installed_ver: str | None = None
        try:
            installed_ver = metadata.version(item["package"])
        except metadata.PackageNotFoundError:
            installed_ver = None

        status = "ok"
        if not mod_ok or installed_ver is None:
            status = "missing"
        else:
            cur_t = _version_tuple(installed_ver)
            if item["min"] and _cmp_ver(cur_t, _version_tuple(item["min"])) < 0:
                status = "outdated"
            elif item["max"] and _cmp_ver(cur_t, _version_tuple(item["max"])) >= 0:
                status = "outdated"

        results.append({
            **item,
            "installed": installed_ver,
            "status": status,
        })
    return results


def detect_pdf_browser() -> str | None:
    for path in BROWSER_CANDIDATES:
        if os.path.exists(path):
            return path
    for cmd in ("msedge", "chrome", "google-chrome", "chromium"):
        found = shutil.which(cmd)
        if found:
            return found
    return None


def _run_pip(args: list[str]) -> bool:
    cmd = [sys.executable, "-m", "pip", *args]
    res = subprocess.run(cmd, cwd=str(ROOT_DIR), check=False)
    return res.returncode == 0


def _ensure_pip_available() -> None:
    probe = subprocess.run(
        [sys.executable, "-m", "pip", "--version"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if probe.returncode != 0:
        subprocess.run([sys.executable, "-m", "ensurepip", "--upgrade"], check=False)


def ensure_runtime_dependencies(req_path: Path = REQUIREMENTS_FILE, quiet: bool = False) -> bool:
    statuses = inspect_dependencies(req_path)
    missing = [s for s in statuses if s["status"] != "ok"]
    if not missing:
        return True

    if not quiet:
        names = ", ".join(f"{s['package']} ({s['status']})" for s in missing)
        print(f"  [i] Librerias faltantes o desactualizadas: {names}")

    _ensure_pip_available()

    installed_ok = False
    if WHEELS_DIR.is_dir() and any(WHEELS_DIR.glob("*.whl")):
        if not quiet:
            print("  [i] Intentando instalacion offline desde vendor\\wheels...")
        installed_ok = _run_pip(
            ["install", "--no-index", "--find-links", str(WHEELS_DIR), "-r", str(req_path)]
        )
        if not installed_ok and not quiet:
            print("  [i] Las wheels locales no coinciden con este Python; cambiando a instalacion online (PyPI)...")

    if not installed_ok:
        if not quiet:
            print("  [i] Instalando librerias desde PyPI (requirements.txt)...")
        _run_pip(["install", "--prefer-binary", "-r", str(req_path)])

    after = inspect_dependencies(req_path)
    still_bad = [s for s in after if s["status"] != "ok"]
    return len(still_bad) == 0


def print_status_report(req_path: Path = REQUIREMENTS_FILE) -> bool:
    statuses = inspect_dependencies(req_path)
    all_ok = True
    print(f"  Python activo: {sys.version.split()[0]} ({sys.executable})")
    for s in statuses:
        ver_str = s["installed"] or "no instalada"
        if s["status"] == "ok":
            tag = "[OK]"
        else:
            tag = "[FALTA]" if s["status"] == "missing" else "[VERSION]"
            all_ok = False
        print(f"    {tag:10s} {s['package']:12s} ({ver_str})")

    browser = detect_pdf_browser()
    if browser:
        print(f"    [OK]       Motor PDF    ({browser})")
    else:
        print("    [AVISO]    Motor PDF    (No se encontro Edge ni Chrome; necesario para exportar PDF)")
    return all_ok


def main() -> int:
    parser = argparse.ArgumentParser(description="Verificador e instalador portable de dependencias CV Studio")
    parser.add_argument("--check", action="store_true", help="Solo comprobar librerias y salir")
    parser.add_argument("--ensure", action="store_true", help="Instalar librerias faltantes automaticamente")
    args = parser.parse_args()

    if args.ensure:
        ok = ensure_runtime_dependencies(quiet=False)
        print_status_report()
        return 0 if ok else 1

    ok = print_status_report()
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
