"""CV Studio - lanzador sin consola (se ejecuta con pythonw.exe).

Comprueba/instala librerias, arranca el servidor y abre la ventana de la app.
Cualquier error se muestra en un cuadro de mensaje y queda en el log.
"""
import ctypes
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG_DIR = Path(os.environ.get("LOCALAPPDATA") or ROOT) / "CVStudio"
LOG_DIR.mkdir(parents=True, exist_ok=True)
LOG = LOG_DIR / "launcher.log"
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

_log = open(LOG, "w", encoding="utf-8", errors="replace", buffering=1)
sys.stdout = sys.stderr = _log




def console_python() -> str:
    exe = Path(sys.executable)
    cand = exe.with_name("python.exe")
    return str(cand if cand.exists() else exe)


def deps_ok() -> bool:
    r = subprocess.run([console_python(), "services/bootstrap_env.py", "--check"],
                       capture_output=True, creationflags=0x08000000)
    return r.returncode == 0


def fallback_to_console(reason: str) -> None:
    """Delega en Iniciar_App_CV.bat: detecta Python, crea .venv, instala librerias y muestra errores."""
    print(f"[launcher] {reason}; usando Iniciar_App_CV.bat")
    os.startfile(str(ROOT / "sistema" / "Iniciar_App_CV.bat"))


def main() -> None:
    if sys.version_info < (3, 10) or not deps_ok():
        fallback_to_console("faltan librerias o Python < 3.10")
        return
    sys.argv = [str(ROOT / "app.py"), *sys.argv[1:]]
    import app
    app.main()


try:
    main()
except SystemExit as exc:
    if exc.code not in (None, 0):
        fallback_to_console(f"app termino con codigo {exc.code}")
except Exception:
    import traceback
    traceback.print_exc()
    fallback_to_console("excepcion al iniciar")