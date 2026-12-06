"""Identificador corto y determinista del equipo (XXXX-XXXX) para activadores locales.

Lee el `MachineGuid` oficial de Windows (HKLM\\SOFTWARE\\Microsoft\\Cryptography)
y deriva un código corto de 8 caracteres sin símbolos ambiguos (sin 0/O ni 1/I/L).
"""

from __future__ import annotations

import hashlib
import platform
import uuid

ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"  # 31 símbolos sin ambigüedad (0,1,I,L,O excluidos)
CODE_SALT = "CVSTUDIO-HW-V1:"


def get_raw_machine_guid() -> str:
    """Lee el MachineGuid oficial de Windows; en otros SO usa uuid.getnode()."""
    if platform.system().lower() == "windows":
        try:
            import winreg

            access = winreg.KEY_READ | getattr(winreg, "KEY_WOW64_64KEY", 0)
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\Microsoft\Cryptography",
                0,
                access,
            ) as key:
                val, _ = winreg.QueryValueEx(key, "MachineGuid")
                guid = str(val or "").strip()
                if guid:
                    return guid
        except OSError:
            pass
    return f"fallback-{uuid.getnode():x}"


def derive_device_code(raw_guid: str) -> str:
    """Convierte un MachineGuid en un código corto legible XXXX-XXXX."""
    normalized = str(raw_guid or "").strip().lower()
    digest = hashlib.sha256((CODE_SALT + normalized).encode("utf-8")).digest()
    chars = [ALPHABET[digest[i] % len(ALPHABET)] for i in range(8)]
    return "".join(chars[:4]) + "-" + "".join(chars[4:8])


def normalize_device_code(raw_code: str) -> str:
    """Normaliza un código ingresado por el usuario (ignora espacios/guiones/minúsculas)."""
    cleaned = "".join(ch for ch in str(raw_code or "").upper() if ch.isalnum())
    # Corrige confusiones comunes al dictar o escribir a mano
    cleaned = cleaned.replace("O", "0").replace("I", "1").replace("L", "1")
    if len(cleaned) != 8 or any(ch not in ALPHABET for ch in cleaned):
        return ""
    return cleaned[:4] + "-" + cleaned[4:8]


def get_device_code() -> str:
    return derive_device_code(get_raw_machine_guid())
