"""Interfaz visual (Tkinter) para publicar nuevas versiones de CV Studio en GitHub.

Uso:
    pythonw services/publish_release_gui.py
"""

from __future__ import annotations

import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, scrolledtext

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from services.publish_release import (
    _detect_origin_repo,
    _suggest_next_version,
    get_pending_git_changes,
    publish_release,
)
from services.updater import load_local_version_info, normalize_repo_slug


BG = "#0f172a"
CARD = "#1e293b"
BORDER = "#334155"
FG = "#f8fafc"
MUTED = "#94a3b8"
ACCENT = "#2563eb"
ACCENT_HOVER = "#1d4ed8"
SUCCESS = "#10b981"
INPUT_BG = "#0b1220"


class PublishReleaseApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("CV Studio — Cargar nueva versión a GitHub")
        self.geometry("600x620")
        self.minsize(540, 560)
        self.configure(bg=BG)

        ico = BASE_DIR / "sistema" / "cv_studio.ico"
        if ico.exists():
            try:
                self.iconbitmap(str(ico))
            except Exception:
                pass

        self.info = load_local_version_info(BASE_DIR)
        self.current_ver = str(self.info.get("version") or "2.0.0")
        self.branch = str(self.info.get("branch") or "main")
        self.repo = normalize_repo_slug(self.info.get("repo") or _detect_origin_repo()) or "(sin repositorio)"
        self._busy = False

        self.new_ver_var = tk.StringVar(value=_suggest_next_version(self.current_ver, "patch"))
        self.recommended_var = tk.BooleanVar(value=True)

        self._build_ui()
        self._refresh_changes()
        self._center_window()

    def _center_window(self) -> None:
        self.update_idletasks()
        w = self.winfo_width()
        h = self.winfo_height()
        x = (self.winfo_screenwidth() // 2) - (w // 2)
        y = (self.winfo_screenheight() // 2) - (h // 2)
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")

    def _build_ui(self) -> None:
        outer = tk.Frame(self, bg=BG, padx=20, pady=18)
        outer.pack(fill="both", expand=True)

        # Cabecera
        tk.Label(
            outer,
            text="Cargar actualización a GitHub",
            font=("Segoe UI", 16, "bold"),
            fg=FG,
            bg=BG,
            anchor="w",
        ).pack(fill="x")

        tk.Label(
            outer,
            text=f"Repositorio: {self.repo}  ·  Rama: {self.branch}",
            font=("Segoe UI", 9),
            fg=MUTED,
            bg=BG,
            anchor="w",
        ).pack(fill="x", pady=(2, 14))

        # Tarjeta de versión actual y nueva versión
        ver_card = tk.Frame(outer, bg=CARD, highlightbackground=BORDER, highlightthickness=1, padx=14, pady=12)
        ver_card.pack(fill="x", pady=(0, 12))

        top_row = tk.Frame(ver_card, bg=CARD)
        top_row.pack(fill="x", pady=(0, 10))

        tk.Label(top_row, text="Versión actual:", font=("Segoe UI", 10), fg=MUTED, bg=CARD).pack(side="left")
        self.lbl_current = tk.Label(
            top_row,
            text=f"v{self.current_ver}",
            font=("Segoe UI", 11, "bold"),
            fg=SUCCESS,
            bg=CARD,
            padx=8,
        )
        self.lbl_current.pack(side="left")

        new_row = tk.Frame(ver_card, bg=CARD)
        new_row.pack(fill="x")

        tk.Label(
            new_row,
            text="Nueva versión:",
            font=("Segoe UI", 10, "bold"),
            fg=FG,
            bg=CARD,
        ).pack(side="left")

        self.entry_ver = tk.Entry(
            new_row,
            textvariable=self.new_ver_var,
            font=("Segoe UI", 11, "bold"),
            bg=INPUT_BG,
            fg=FG,
            insertbackground=FG,
            relief="flat",
            width=14,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        self.entry_ver.pack(side="left", padx=(10, 10), ipady=4)

        self.btn_patch = self._make_chip(new_row, "", lambda: self._set_bump("patch"))
        self.btn_minor = self._make_chip(new_row, "", lambda: self._set_bump("minor"))
        self.btn_major = self._make_chip(new_row, "", lambda: self._set_bump("major"))
        self._update_bump_labels()

        # Notas de la versión
        notes_card = tk.Frame(outer, bg=CARD, highlightbackground=BORDER, highlightthickness=1, padx=14, pady=12)
        notes_card.pack(fill="x", pady=(0, 12))

        tk.Label(
            notes_card,
            text="Resumen de cambios (se muestra en el aviso de actualización):",
            font=("Segoe UI", 9, "bold"),
            fg=FG,
            bg=CARD,
            anchor="w",
        ).pack(fill="x", pady=(0, 6))

        self.txt_notes = tk.Text(
            notes_card,
            height=3,
            font=("Segoe UI", 10),
            bg=INPUT_BG,
            fg=FG,
            insertbackground=FG,
            relief="flat",
            wrap="word",
            highlightbackground=BORDER,
            highlightthickness=1,
            padx=8,
            pady=6,
        )
        self.txt_notes.pack(fill="x")

        tk.Checkbutton(
            notes_card,
            text="Marcar como 'Se recomienda actualizar'",
            variable=self.recommended_var,
            font=("Segoe UI", 9),
            fg=FG,
            bg=CARD,
            activebackground=CARD,
            activeforeground=FG,
            selectcolor=INPUT_BG,
            anchor="w",
        ).pack(fill="x", pady=(8, 0))

        # Archivos pendientes + registro
        log_header = tk.Frame(outer, bg=BG)
        log_header.pack(fill="x", pady=(0, 4))

        self.lbl_changes = tk.Label(
            log_header,
            text="Estado del repositorio / Registro:",
            font=("Segoe UI", 9, "bold"),
            fg=MUTED,
            bg=BG,
            anchor="w",
        )
        self.lbl_changes.pack(side="left")

        tk.Button(
            log_header,
            text="Actualizar lista",
            command=self._refresh_changes,
            font=("Segoe UI", 8),
            bg=CARD,
            fg=MUTED,
            activebackground=BORDER,
            activeforeground=FG,
            relief="flat",
            padx=8,
            pady=2,
            cursor="hand2",
        ).pack(side="right")

        self.txt_log = scrolledtext.ScrolledText(
            outer,
            height=9,
            font=("Consolas", 9),
            bg=INPUT_BG,
            fg="#cbd5e1",
            relief="flat",
            highlightbackground=BORDER,
            highlightthickness=1,
            state="disabled",
            padx=8,
            pady=6,
        )
        self.txt_log.pack(fill="both", expand=True, pady=(0, 14))

        # Botonera inferior
        footer = tk.Frame(outer, bg=BG)
        footer.pack(fill="x")

        tk.Label(
            footer,
            text="Protección activa: nunca sube .env, data/, claves_privadas/ ni PDFs.",
            font=("Segoe UI", 8),
            fg=MUTED,
            bg=BG,
        ).pack(side="left")

        self.btn_publish = tk.Button(
            footer,
            text="Cargar a GitHub",
            command=self._on_publish,
            font=("Segoe UI", 10, "bold"),
            bg=ACCENT,
            fg="#ffffff",
            activebackground=ACCENT_HOVER,
            activeforeground="#ffffff",
            relief="flat",
            padx=18,
            pady=8,
            cursor="hand2",
        )
        self.btn_publish.pack(side="right")

    def _make_chip(self, parent: tk.Frame, text: str, cmd) -> tk.Button:
        btn = tk.Button(
            parent,
            text=text,
            command=cmd,
            font=("Segoe UI", 8),
            bg=INPUT_BG,
            fg=MUTED,
            activebackground=BORDER,
            activeforeground=FG,
            relief="flat",
            padx=8,
            pady=4,
            cursor="hand2",
        )
        btn.pack(side="left", padx=(0, 6))
        return btn

    def _update_bump_labels(self) -> None:
        self.btn_patch.config(text=f"Parche ({_suggest_next_version(self.current_ver, 'patch')})")
        self.btn_minor.config(text=f"Mejora ({_suggest_next_version(self.current_ver, 'minor')})")
        self.btn_major.config(text=f"Mayor ({_suggest_next_version(self.current_ver, 'major')})")

    def _set_bump(self, kind: str) -> None:
        self.new_ver_var.set(_suggest_next_version(self.current_ver, kind))

    def _append_log(self, text: str) -> None:
        self.txt_log.configure(state="normal")
        self.txt_log.insert("end", text + "\n")
        self.txt_log.see("end")
        self.txt_log.configure(state="disabled")

    def _clear_log(self) -> None:
        self.txt_log.configure(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.configure(state="disabled")

    def _refresh_changes(self) -> None:
        if self._busy:
            return
        changes = get_pending_git_changes()
        self._clear_log()
        if changes:
            self.lbl_changes.config(text=f"Cambios detectados para subir ({len(changes)}):")
            for line in changes:
                self._append_log(f"  {line}")
        else:
            self.lbl_changes.config(text="Estado del repositorio (sin cambios pendientes):")
            self._append_log("  No hay archivos modificados aún (si publicas, solo se actualizará version.json).")

    def _on_publish(self) -> None:
        if self._busy:
            return
        new_ver = self.new_ver_var.get().strip().lstrip("vV")
        notes = self.txt_notes.get("1.0", "end").strip()
        if not new_ver:
            messagebox.showwarning("Versión requerida", "Ingresa el número de la nueva versión (ej. 2.2.2).")
            return
        if not notes:
            notes = f"Mejoras y correcciones en versión {new_ver}."

        confirm = messagebox.askyesno(
            "Confirmar carga a GitHub",
            f"¿Deseas publicar la versión v{new_ver} en {self.repo}?\n\n"
            f"Versión actual: v{self.current_ver}\n"
            f"Nueva versión: v{new_ver}\n"
            f"Notas: {notes}",
        )
        if not confirm:
            return

        self._busy = True
        self.btn_publish.config(state="disabled", text="Subiendo a GitHub...")
        self._clear_log()
        self._append_log(f"Iniciando publicación v{new_ver}...")

        def _worker() -> None:
            ok, summary = publish_release(
                new_ver=new_ver,
                notes=notes,
                recommended=self.recommended_var.get(),
                repo=self.repo if self.repo != "(sin repositorio)" else None,
                branch=self.branch,
                log_cb=lambda msg: self.after(0, self._append_log, msg),
            )
            self.after(0, self._on_publish_done, ok, summary, new_ver)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_publish_done(self, ok: bool, summary: str, new_ver: str) -> None:
        self._busy = False
        self.btn_publish.config(state="normal", text="Cargar a GitHub")
        if ok:
            self.current_ver = new_ver
            self.lbl_current.config(text=f"v{self.current_ver}")
            self._update_bump_labels()
            self.new_ver_var.set(_suggest_next_version(self.current_ver, "patch"))
            self.txt_notes.delete("1.0", "end")
            messagebox.showinfo(
                "¡Versión publicada!",
                f"{summary}\n\nLa próxima vez que abran CV Studio aparecerá el aviso de actualización.",
            )
        else:
            messagebox.showerror("Error al publicar", summary)


def main() -> int:
    app = PublishReleaseApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
