"""Puente de IA (SenseNova + OpenAI-compatible): descubrimiento, chat JSON,
traducción ES→EN, sugerencias y construcción de CV desde PDF/Word.
"""

from __future__ import annotations

import copy
import datetime as dt
import hashlib
import io
import ipaddress
import json
import os
import re
import threading
import time
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlparse

import pymupdf
import requests

def _candidate_dotenv_paths() -> list[Path]:
    """Busca .env primero en %LOCALAPPDATA%/CVStudio/.env (protegido fuera del código)
    y luego en la carpeta raíz de la aplicación.
    """
    paths: list[Path] = []
    local_app = str(os.environ.get("LOCALAPPDATA") or "").strip()
    if local_app:
        paths.append(Path(local_app) / "CVStudio" / ".env")
    paths.append(Path(__file__).resolve().parent.parent / ".env")
    return paths


def _primary_byok_env_path() -> Path:
    """Ruta preferida y persistente fuera del código para guardar claves BYOK."""
    paths = _candidate_dotenv_paths()
    return paths[0] if paths else (Path(__file__).resolve().parent.parent / ".env")


def _load_dotenv_key(var_name: str) -> str:
    env_val = str(os.environ.get(var_name) or "").strip()
    if env_val:
        return env_val
    for env_file in _candidate_dotenv_paths():
        if not env_file.is_file():
            continue
        try:
            for raw_line in env_file.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k.strip() == var_name:
                    val = v.strip().strip('"').strip("'")
                    if val:
                        return val
        except OSError:
            pass
    return ""


def get_sensenova_key() -> str:
    return _load_dotenv_key("SENSENOVA_API_KEY")


def get_mistral_key() -> str:
    return _load_dotenv_key("MISTRAL_API_KEY")


def get_openrouter_key() -> str:
    return _load_dotenv_key("OPENROUTER_API_KEY")


def get_groq_key() -> str:
    return _load_dotenv_key("GROQ_API_KEY")


def get_provider_key(provider_id: str) -> str:
    pid = str(provider_id or "").strip().lower()
    if pid == "sensenova":
        return get_sensenova_key() or DEFAULT_SENSENOVA_KEY
    if pid == "mistral":
        return get_mistral_key()
    if pid == "openrouter":
        return get_openrouter_key()
    if pid == "groq":
        return get_groq_key()
    return ""


BYOK_ALLOWED_KEYS: tuple[str, ...] = (
    "SENSENOVA_API_KEY",
    "MISTRAL_API_KEY",
    "OPENROUTER_API_KEY",
    "GROQ_API_KEY",
    "GEMINI_API_KEY",
)


def _mask_secret(value: str) -> str:
    val = str(value or "").strip()
    if not val:
        return ""
    if len(val) <= 8:
        return "•" * len(val)
    return f"{val[:4]}••••{val[-4:]}"


def get_byok_key_status(env_path: Path | None = None) -> dict[str, dict[str, Any]]:
    """Devuelve el estado configurado/enmascarado de las claves BYOK (nunca el valor real)."""
    file_vals: dict[str, str] = {}
    if env_path is not None:
        if env_path.is_file():
            try:
                for raw_line in env_path.read_text(encoding="utf-8").splitlines():
                    line = raw_line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    file_vals[k.strip()] = v.strip().strip('"').strip("'")
            except OSError:
                pass
    status: dict[str, dict[str, Any]] = {}
    for key_name in BYOK_ALLOWED_KEYS:
        val = file_vals.get(key_name, "") if env_path is not None else _load_dotenv_key(key_name)
        status[key_name] = {
            "configured": bool(val),
            "masked": _mask_secret(val),
        }
    return status


def save_byok_keys(updates: dict[str, Any], env_path: Path | None = None) -> dict[str, dict[str, Any]]:
    """Guarda o limpia claves BYOK en el .env local preservando otras variables y comentarios."""
    target = env_path or _primary_byok_env_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    clean_updates: dict[str, str] = {}
    for k, v in (updates or {}).items():
        if k not in BYOK_ALLOWED_KEYS:
            continue
        val = str(v or "").strip()
        if not val:
            continue  # cadena vacía = no tocar la clave existente
        clean_updates[k] = "" if val == "__CLEAR__" else val

    lines = target.read_text(encoding="utf-8").splitlines() if target.is_file() else []
    seen: set[str] = set()
    new_lines: list[str] = []
    for raw_line in lines:
        stripped = raw_line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k, _ = stripped.split("=", 1)
            k = k.strip()
            if k in clean_updates:
                seen.add(k)
                new_val = clean_updates[k]
                if new_val:
                    new_lines.append(f"{k}={new_val}")
                    os.environ[k] = new_val
                else:
                    os.environ.pop(k, None)
                continue
        new_lines.append(raw_line)

    for k, new_val in clean_updates.items():
        if k not in seen and new_val:
            new_lines.append(f"{k}={new_val}")
            os.environ[k] = new_val

    content = ("\n".join(new_lines).rstrip() + "\n") if new_lines else ""
    target.write_text(content, encoding="utf-8")
    clear_model_cache()
    _PROVIDER_COOLDOWN.clear()
    return get_byok_key_status(env_path=env_path)


def get_access_tier_status() -> dict[str, Any]:
    """Describe el nivel de acceso activo sin exponer nunca los valores de las claves."""
    has_sensenova = bool(_load_dotenv_key("SENSENOVA_API_KEY"))
    has_mistral = bool(_load_dotenv_key("MISTRAL_API_KEY"))
    has_openrouter = bool(_load_dotenv_key("OPENROUTER_API_KEY"))
    has_groq = bool(_load_dotenv_key("GROQ_API_KEY"))
    has_gemini = bool(_load_dotenv_key("GEMINI_API_KEY"))
    has_tavily = bool(_load_dotenv_key("TAVILY_API_KEY"))
    has_job_search = has_gemini
    if has_job_search:
        tier = "tier1"
    elif has_sensenova or has_mistral or has_openrouter or has_groq:
        tier = "tier2"
    else:
        tier = "tier3"
    return {
        "tier": tier,
        "hasSenseNova": has_sensenova,
        "hasMistral": has_mistral,
        "hasOpenRouter": has_openrouter,
        "hasGroq": has_groq,
        "hasGemini": has_gemini,
        "hasTavily": has_tavily,
        "hasJobSearch": has_job_search,
    }


DEFAULT_SENSENOVA_KEY = ""

DEFAULT_ENDPOINTS: dict[str, str] = {
    "auto": "https://token.sensenova.ai/v1",
    "sensenova": "https://token.sensenova.ai/v1",
    "mistral": "https://api.mistral.ai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "groq": "https://api.groq.com/openai/v1",
    "custom": "http://127.0.0.1:8000/v1",
}

PROVIDER_DEFS: list[dict[str, str]] = [
    {"id": "auto", "label": "Rotación Inteligente (Multi-IA)", "kind": "auto"},
    {"id": "sensenova", "label": "SenseNova API", "kind": "openai"},
    {"id": "mistral", "label": "Mistral AI", "kind": "openai"},
    {"id": "openrouter", "label": "OpenRouter (Gratis)", "kind": "openai"},
    {"id": "groq", "label": "Groq Cloud", "kind": "openai"},
    {"id": "custom", "label": "Servidor OpenAI-compatible", "kind": "openai"},
]

ALLOWED_CLOUD_HOSTS = {
    "token.sensenova.ai",
    "token.sensenova.cn",
    "api.mistral.ai",
    "openrouter.ai",
    "api.groq.com",
}

OPENROUTER_CURATED_FREE_MODELS: list[dict[str, Any]] = [
    {
        "id": "nvidia/nemotron-3-ultra-550b-a55b:free",
        "label": "NVIDIA · Nemotron 3 Ultra 550B (Gratis)",
        "company": "NVIDIA",
        "sizeLabel": "550B",
        "params": "550B",
        "capabilities": ["tools"],
    },
    {
        "id": "meta/muse-ember-1.1:free",
        "label": "Meta · Muse Ember 1.1 (Gratis)",
        "company": "Meta",
        "sizeLabel": "1M ctx",
        "params": "",
        "capabilities": [],
    },
    {
        "id": "google/gemma-4-31b-it:free",
        "label": "Google · Gemma 4 31B (Gratis)",
        "company": "Google",
        "sizeLabel": "31B",
        "params": "31B",
        "capabilities": [],
    },
]

MISTRAL_CURATED_MODELS: list[dict[str, Any]] = [
    {
        "id": "mistral-small-latest",
        "label": "Mistral Small (Rápido)",
        "company": "Mistral",
        "sizeLabel": "",
        "params": "",
        "capabilities": ["tools"],
    },
    {
        "id": "mistral-medium-latest",
        "label": "Mistral Medium (Inteligente)",
        "company": "Mistral",
        "sizeLabel": "",
        "params": "",
        "capabilities": ["tools"],
    },
    {
        "id": "ministral-14b-latest",
        "label": "Ministral 14B",
        "company": "Mistral",
        "sizeLabel": "14B",
        "params": "14B",
        "capabilities": [],
    },
]

GROQ_CURATED_MODELS: list[dict[str, Any]] = [
    {
        "id": "llama-3.3-70b-versatile",
        "label": "Meta · Llama 3.3 70B (Groq)",
        "company": "Meta",
        "sizeLabel": "70B",
        "params": "70B",
        "capabilities": ["tools"],
    },
    {
        "id": "qwen/qwen3-32b",
        "label": "Alibaba · Qwen3 32B (Groq)",
        "company": "Alibaba",
        "sizeLabel": "32B",
        "params": "32B",
        "capabilities": [],
    },
    {
        "id": "llama-3.1-8b-instant",
        "label": "Meta · Llama 3.1 8B Instant (Groq)",
        "company": "Meta",
        "sizeLabel": "8B",
        "params": "8B",
        "capabilities": [],
    },
]

_DEFAULT_MODEL_BY_PROVIDER: dict[str, str] = {
    "auto": "auto-rotate",
    "sensenova": "sensenova-6.8-flash",
    "mistral": "mistral-small-latest",
    "openrouter": "nvidia/nemotron-3-ultra-550b-a55b:free",
    "groq": "llama-3.3-70b-versatile",
    "custom": "",
}

_PROVIDER_COOLDOWN: dict[str, float] = {}
_COOLDOWN_SEC = 60.0
_ROTATION_LOCK = threading.Lock()
_ROTATION_INDEX = 0

HINT = (
    "Usa Rotación Inteligente (Multi-IA) o elige SenseNova, Mistral, OpenRouter (Gratis) o Groq. "
    "Pulsa ↻ junto al selector de modelo para consultar la lista disponible."
)

MODEL_CACHE_TTL = 20.0
_MODEL_CACHE: dict[str, tuple[float, bool, list[dict[str, Any]], str | None]] = {}

SENSENOVA_DAILY_LIMIT = 1000

_DAILY_USAGE: dict[str, Any] = {
    "date": dt.date.today().isoformat(),
    "requests": 0,
    "tokens": 0,
    "quotaExhausted": False,
    "lastModel": "",
    "lastProvider": "",
    "lastCheckedAt": "",
}


def _usage_store_path() -> Path:
    try:
        from services import storage as storage_service
        return Path(storage_service.DATA_DIR) / "ai_daily_usage.json"
    except Exception:
        return Path(__file__).resolve().parent.parent / "data" / "ai_daily_usage.json"


def _load_usage_store() -> dict[str, Any]:
    path = _usage_store_path()
    today = dt.date.today().isoformat()
    default_store: dict[str, Any] = {"date": today, "sensenova": {}, "gemini": {}, "providers": {}}
    if not path.is_file():
        return default_store
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("date") != today:
            return default_store
        data.setdefault("sensenova", {})
        data.setdefault("gemini", {})
        data.setdefault("providers", {})
        return data
    except Exception:
        return default_store


def _save_usage_store(store: dict[str, Any]) -> None:
    path = _usage_store_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def _sync_daily_usage_day() -> None:
    today = dt.date.today().isoformat()
    if _DAILY_USAGE["date"] != today:
        _DAILY_USAGE.update({
            "date": today,
            "requests": 0,
            "tokens": 0,
            "quotaExhausted": False,
            "lastProvider": "",
            "lastModel": "",
        })
    store = _load_usage_store()
    sn = store.get("sensenova") or {}
    if sn:
        _DAILY_USAGE["requests"] = max(int(_DAILY_USAGE["requests"]), int(sn.get("requests") or 0))
        _DAILY_USAGE["tokens"] = max(int(_DAILY_USAGE["tokens"]), int(sn.get("tokens") or 0))
        _DAILY_USAGE["quotaExhausted"] = bool(sn.get("quotaExhausted"))
        if sn.get("lastModel"):
            _DAILY_USAGE["lastModel"] = str(sn["lastModel"])
        if sn.get("lastProvider"):
            _DAILY_USAGE["lastProvider"] = str(sn["lastProvider"])


def _record_usage(
    tokens: int = 0,
    *,
    model: str = "",
    provider_id: str = "sensenova",
    exhausted: bool = False,
) -> None:
    _sync_daily_usage_day()
    _DAILY_USAGE["requests"] = int(_DAILY_USAGE["requests"]) + 1
    _DAILY_USAGE["tokens"] = int(_DAILY_USAGE["tokens"]) + max(0, int(tokens or 0))
    if model:
        _DAILY_USAGE["lastModel"] = model
    if provider_id:
        _DAILY_USAGE["lastProvider"] = provider_id
    if exhausted and provider_id == "sensenova":
        _DAILY_USAGE["quotaExhausted"] = True
    store = _load_usage_store()
    store["sensenova"] = {
        "requests": _DAILY_USAGE["requests"],
        "tokens": _DAILY_USAGE["tokens"],
        "quotaExhausted": _DAILY_USAGE["quotaExhausted"],
        "lastModel": _DAILY_USAGE["lastModel"],
        "lastProvider": _DAILY_USAGE["lastProvider"],
    }
    provs = store.setdefault("providers", {})
    p_cur = provs.get(provider_id) if isinstance(provs.get(provider_id), dict) else {}
    provs[provider_id] = {
        "requests": int(p_cur.get("requests") or 0) + 1,
        "tokens": int(p_cur.get("tokens") or 0) + max(0, int(tokens or 0)),
        "quotaExhausted": bool(p_cur.get("quotaExhausted")) or exhausted,
        "lastModel": model or p_cur.get("lastModel", ""),
    }
    _save_usage_store(store)


def get_usage_stats() -> dict[str, Any]:
    _sync_daily_usage_day()
    used = int(_DAILY_USAGE["requests"])
    exhausted = bool(_DAILY_USAGE["quotaExhausted"])
    remaining = 0 if exhausted else max(0, SENSENOVA_DAILY_LIMIT - used)
    store = _load_usage_store()
    out = dict(_DAILY_USAGE)
    out["dailyLimit"] = SENSENOVA_DAILY_LIMIT
    out["remaining"] = remaining
    out["providers"] = store.get("providers") or {}
    return out

GLOSSARY_ES_PT = {
    "chapa metálica": "chapa metálica",
    "oficina técnica": "escritório técnico / engenharia",
    "validación de manufactura": "validação de manufatura",
    "factibilidad de manufactura": "viabilidade de manufatura (DFM)",
    "DFM": "Design for Manufacturing (DFM)",
    "dibujo técnico": "desenho técnico",
    "cubicación": "levantamento de materiais",
    "corte láser": "corte a laser",
    "práctica profesional": "estágio profissional",
    "estudios previos": "estudos anteriores",
    "actualidad": "Atual",
}

GLOSSARY_ES_EN = {
    "chapa metálica": "sheet metal",
    "oficina técnica": "engineering office",
    "validación de manufactura": "manufacturing validation",
    "factibilidad de manufactura": "manufacturing feasibility (DFM)",
    "DFM": "Design for Manufacturing (DFM)",
    "dibujo técnico": "technical drawing",
    "cubicación": "material take-off",
    "corte láser": "laser cutting",
    "práctica profesional": "professional internship",
    "estudios previos": "previous studies",
    "actualidad": "Present",
}


class LocalAIError(RuntimeError):
    """Error de conexión o de formato al hablar con la IA local."""


def _host_is_local(host: str) -> bool:
    """True para loopback y rangos privados (RFC1918 / ULA)."""
    host = (host or "").strip().lower()
    if not host:
        return False
    if host in ("localhost", "127.0.0.1", "::1", "0.0.0.0"):
        return True
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return False
    return bool(ip.is_loopback or ip.is_private)


def validate_endpoint(url: str) -> str:
    """Valida que el endpoint de IA sea local o un host cloud en allowlist segura."""
    text = str(url or "").strip()
    parsed = urlparse(text)
    if parsed.scheme not in ("http", "https"):
        raise LocalAIError("El endpoint de IA debe empezar por http:// o https://.")
    if parsed.username or parsed.password:
        raise LocalAIError("El endpoint de IA no puede incluir credenciales en la URL.")
    host = (parsed.hostname or "").lower()
    if not host:
        raise LocalAIError("El endpoint de IA no tiene un host válido.")
    allow_remote = str(os.environ.get("CV_AI_ALLOW_REMOTE") or "").strip() == "1"
    if not _host_is_local(host) and host not in ALLOWED_CLOUD_HOSTS and not allow_remote:
        raise LocalAIError(
            "Por seguridad solo se permiten proveedores autorizados (SenseNova, Mistral, OpenRouter, Groq) o servidores locales "
            "(127.0.0.1, localhost, red privada). Define CV_AI_ALLOW_REMOTE=1 para otros hosts."
        )
    return text


# ---------------------------------------------------------------------------
# Configuración / descubrimiento
# ---------------------------------------------------------------------------
def normalize_settings(raw: Any) -> dict[str, Any]:
    """Normaliza la configuración de IA recibida del cliente."""
    data = raw if isinstance(raw, dict) else {}
    endpoints_raw = data.get("endpoints") if isinstance(data.get("endpoints"), dict) else {}
    endpoints: dict[str, str] = {}
    for pid, default in DEFAULT_ENDPOINTS.items():
        value = endpoints_raw.get(pid) if isinstance(endpoints_raw, dict) else None
        endpoints[pid] = _clean_endpoint(value) if value else default
    provider_id = str(data.get("providerId") or "sensenova")
    if provider_id not in DEFAULT_ENDPOINTS:
        provider_id = "sensenova"
    api_key = str(data.get("apiKey") or "").strip()
    if not api_key and provider_id in ("sensenova", "mistral", "openrouter", "groq"):
        api_key = get_provider_key(provider_id)
    try:
        timeout = float(data.get("timeoutSec") or 120)
    except (TypeError, ValueError):
        timeout = 120.0
    try:
        temperature = float(data.get("temperature") if data.get("temperature") is not None else 0.2)
    except (TypeError, ValueError):
        temperature = 0.2
    model_str = str(data.get("model") or "").strip()
    if not model_str:
        model_str = _DEFAULT_MODEL_BY_PROVIDER.get(provider_id, "")
    return {
        "providerId": provider_id,
        "model": model_str,
        "apiKey": api_key,
        "endpoints": endpoints,
        "timeoutSec": max(20.0, min(600.0, timeout)),
        "temperature": max(0.0, min(1.0, temperature)),
    }


def _clean_endpoint(url: Any) -> str:
    text = str(url or "").strip()
    if not text:
        return ""
    if not re.match(r"^https?://", text, re.IGNORECASE):
        text = "http://" + text
    return text.rstrip("/")


def _provider_def(provider_id: str) -> dict[str, str]:
    for item in PROVIDER_DEFS:
        if item["id"] == provider_id:
            return item
    return PROVIDER_DEFS[0]


def _models_url(provider_id: str, endpoint: str) -> str:
    if _provider_def(provider_id)["kind"] == "ollama":
        return f"{endpoint}/api/tags"
    return _openai_url(endpoint, "/models")


def _openai_url(endpoint: str, path: str) -> str:
    base = endpoint.rstrip("/")
    if base.endswith("/v1"):
        return base + path
    if re.search(r"/v\d+$", base):
        return base + path
    return base + "/v1" + path


def _size_label(num_bytes: Any) -> str:
    try:
        size = float(num_bytes)
    except (TypeError, ValueError):
        return ""
    if size <= 0:
        return ""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.1f} {unit}".replace(".0 ", " ")
        size /= 1024.0
    return ""


def _auth_headers(api_key: str, provider_id: str = "") -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    if provider_id == "openrouter":
        headers["HTTP-Referer"] = "http://127.0.0.1:5050"
        headers["X-Title"] = "CV Studio"
    return headers


def _build_rotation_pool(settings: dict[str, Any] | None = None) -> list[tuple[str, str]]:
    """Cola de candidatos gratuitos intercalados por empresa (solo proveedores con API key)."""
    ordered_candidates: list[tuple[str, str]] = [
        ("sensenova", "sensenova-6.8-flash"),
        ("openrouter", "nvidia/nemotron-3-ultra-550b-a55b:free"),
        ("mistral", "mistral-small-latest"),
        ("openrouter", "meta/muse-ember-1.1:free"),
        ("openrouter", "google/gemma-4-31b-it:free"),
        ("groq", "llama-3.3-70b-versatile"),
        ("mistral", "mistral-medium-latest"),
        ("groq", "qwen/qwen3-32b"),
    ]
    pool: list[tuple[str, str]] = []
    for pid, model in ordered_candidates:
        key = get_provider_key(pid)
        if not key and settings and settings.get("providerId") == pid:
            key = str(settings.get("apiKey") or "").strip()
        if key:
            pool.append((pid, model))
    return pool


def _probe_provider(
    provider_id: str,
    endpoint: str,
    api_key: str = "",
    timeout: float = 5.0,
) -> dict[str, Any]:
    """Consulta el endpoint y devuelve el estado del proveedor con sus modelos."""
    label = _provider_def(provider_id)["label"]
    result: dict[str, Any] = {
        "id": provider_id,
        "label": label,
        "baseUrl": endpoint,
        "available": False,
        "models": [],
        "error": None,
    }
    if provider_id == "auto":
        pool = _build_rotation_pool()
        if pool:
            active_providers = ", ".join(dict.fromkeys(_provider_def(pid)["label"] for pid, _ in pool))
            result.update({
                "available": True,
                "models": [
                    {
                        "id": "auto-rotate",
                        "label": f"Rotación automática ({len(pool)} rutas: {active_providers})",
                        "sizeLabel": "",
                        "params": "",
                        "capabilities": [],
                    }
                ],
                "error": None,
            })
        else:
            result["error"] = "Configura al menos una clave API en ⋯ Más → Mis claves API."
        return result

    if provider_id in ("mistral", "openrouter", "groq") and not api_key:
        key_var = f"{provider_id.upper()}_API_KEY"
        result["error"] = f"Sin {key_var} configurada (opcional en ⋯ Más → Mis claves API)."
        return result

    key_hash = hashlib.sha1((api_key or "").encode("utf-8")).hexdigest()[:8]
    cache_key = f"{provider_id}|{endpoint}|{key_hash}"
    now = time.time()
    cached = _MODEL_CACHE.get(cache_key)
    if cached and now - cached[0] < MODEL_CACHE_TTL:
        _, available, models, error = cached
        result.update({"available": available, "models": models, "error": error})
        return result

    try:
        endpoint = validate_endpoint(endpoint)
        resp = requests.get(
            _models_url(provider_id, endpoint),
            headers=_auth_headers(api_key, provider_id),
            timeout=(min(3.5, timeout), timeout),
            allow_redirects=False,
        )
        if resp.status_code >= 400:
            raise LocalAIError(f"HTTP {resp.status_code} en {endpoint}")
        payload = resp.json()
    except LocalAIError as exc:
        result["error"] = str(exc)
        _MODEL_CACHE[cache_key] = (now, False, [], result["error"])
        return result
    except requests.RequestException as exc:
        result["error"] = _friendly_conn_error(exc, endpoint)
        _MODEL_CACHE[cache_key] = (now, False, [], result["error"])
        return result
    except ValueError:
        result["error"] = f"Respuesta no JSON desde {endpoint}"
        _MODEL_CACHE[cache_key] = (now, False, [], result["error"])
        return result

    raw_ids = {
        str(item.get("id"))
        for item in (payload.get("data") or [])
        if isinstance(item, dict) and item.get("id")
    }
    models: list[dict[str, Any]] = []
    if provider_id == "openrouter":
        curated = [copy.deepcopy(m) for m in OPENROUTER_CURATED_FREE_MODELS if m["id"] in raw_ids]
        models = curated if curated else [copy.deepcopy(m) for m in OPENROUTER_CURATED_FREE_MODELS]
    elif provider_id == "mistral":
        curated = [copy.deepcopy(m) for m in MISTRAL_CURATED_MODELS if m["id"] in raw_ids]
        models = curated if curated else [copy.deepcopy(m) for m in MISTRAL_CURATED_MODELS]
    elif provider_id == "groq":
        curated = [copy.deepcopy(m) for m in GROQ_CURATED_MODELS if m["id"] in raw_ids]
        if curated:
            models = curated
        else:
            for item in payload.get("data") or []:
                if isinstance(item, dict) and item.get("id"):
                    name = str(item["id"])
                    models.append({"id": name, "label": name, "sizeLabel": "", "params": "", "capabilities": []})
    else:
        for item in payload.get("data") or []:
            if not isinstance(item, dict):
                continue
            name = item.get("id")
            if name:
                models.append({"id": str(name), "label": str(name), "sizeLabel": "", "params": "", "capabilities": []})

    if provider_id not in ("openrouter", "mistral"):
        models.sort(key=_model_intelligence_score, reverse=True)
    result.update({"available": True, "models": models, "error": None})
    _MODEL_CACHE[cache_key] = (now, True, models, None)
    return result


def _friendly_conn_error(exc: Exception, endpoint: str) -> str:
    text = str(exc)
    if "Connection refused" in text or "ConnectionError" in text or "NewConnectionError" in text:
        return f"No hay servidor escuchando en {endpoint}"
    if "timed out" in text.lower() or "Timeout" in text:
        return f"Tiempo de espera agotado al conectar con {endpoint}"
    return f"No se pudo conectar con {endpoint}: {text[:160]}"


def _params_billions(label: Any) -> float:
    match = re.match(r"([\d.]+)\s*([BM])", str(label or ""), re.IGNORECASE)
    if not match:
        return 0.0
    number = float(match.group(1))
    unit = match.group(2).upper()
    return number if unit == "B" else number / 1000.0


def _model_intelligence_score(model: dict[str, Any]) -> float:
    """Ordena modelos de mayor a menor capacidad/inteligencia estimada."""
    name = str(model.get("id") or "").lower()
    caps = [str(cap).lower() for cap in (model.get("capabilities") or [])]
    value = 0.0
    ver_match = re.search(r"(\d+(?:\.\d+)?)", name)
    if ver_match:
        try:
            value += float(ver_match.group(1)) * 4.0
        except ValueError:
            pass
    if any(t in name for t in ("ultra", "max", "opus")):
        value += 30.0
    elif "pro" in name:
        value += 25.0
    elif "plus" in name:
        value += 16.0
    elif "flash" in name and not any(t in name for t in ("lite", "mini", "nano")):
        value += 12.0
    if any(t in name for t in ("lite", "mini", "nano")):
        value -= 12.0
    if "instruct" in name or "-it" in name:
        value += 6.0
    if "thinking" not in caps:
        value += 1.0
    if "tools" in caps:
        value += 0.5
    value += min(_params_billions(model.get("params")), 32.0) / 8.0
    if any(token in name for token in ("embed", "embedding", "rerank")):
        value -= 100.0
    return value


def _pick_default_model(models: list[dict[str, Any]]) -> str:
    """Elige automáticamente el modelo más inteligente disponible."""
    if not models:
        return ""
    return str(max(models, key=_model_intelligence_score).get("id") or "")


def clear_model_cache() -> None:
    _MODEL_CACHE.clear()


def discover(settings: Any) -> dict[str, Any]:
    """Descubre los proveedores configurados y describe cuál está seleccionado."""
    cfg = normalize_settings(settings)
    provider_ids = [p["id"] for p in PROVIDER_DEFS]
    with ThreadPoolExecutor(max_workers=len(provider_ids)) as pool:
        future_map = {
            pid: pool.submit(
                _probe_provider,
                pid,
                cfg["endpoints"][pid],
                cfg["apiKey"] if pid == cfg["providerId"] else get_provider_key(pid),
            )
            for pid in provider_ids
        }
        providers = [future_map[pid].result() for pid in provider_ids]

    selected = next((p for p in providers if p["id"] == cfg["providerId"]), providers[0])
    chosen_model = cfg["model"] or _pick_default_model(selected["models"])
    _DAILY_USAGE["lastCheckedAt"] = dt.datetime.now().strftime("%H:%M:%S")
    return {
        "ok": True,
        "selected": {
            "providerId": selected["id"],
            "label": selected["label"],
            "baseUrl": selected["baseUrl"],
            "model": chosen_model,
        },
        "providers": providers,
        "usageStats": get_usage_stats(),
        "hint": HINT,
        "anyAvailable": any(p["available"] and p["models"] for p in providers),
    }


def resolve_model(settings: dict[str, Any], status: dict[str, Any] | None = None) -> str:
    """Devuelve el modelo pedido o, en su defecto, el primero disponible."""
    if settings.get("model"):
        return str(settings["model"])
    if status:
        for prov in status.get("providers") or []:
            if prov.get("id") == settings.get("providerId") and prov.get("models"):
                return str(prov["models"][0]["id"])
    return ""


def endpoint_for(settings: dict[str, Any], provider_id: str | None = None) -> str:
    pid = provider_id or settings.get("providerId") or "sensenova"
    return (settings.get("endpoints") or {}).get(pid) or DEFAULT_ENDPOINTS.get(pid, DEFAULT_ENDPOINTS["sensenova"])


# ---------------------------------------------------------------------------
# Llamadas al modelo
# ---------------------------------------------------------------------------
def _request_timeout(settings: dict[str, Any]) -> tuple[float, float]:
    read_timeout = max(20.0, min(600.0, float(settings.get("timeoutSec") or 120)))
    return (min(10.0, read_timeout), read_timeout)


class _RetryableAIError(LocalAIError):
    """Error recuperable (HTTP 429/503/5xx, timeout o respuesta vacía) elegible para failover."""

    def __init__(self, message: str, *, cooldown: bool = False) -> None:
        super().__init__(message)
        self.cooldown = cooldown


def _chat_single_provider(
    cfg: dict[str, Any],
    provider_id: str,
    model: str,
    api_key: str,
    messages: list[dict[str, str]],
    *,
    json_mode: bool = False,
    max_tokens: int = 1600,
) -> str:
    endpoint = validate_endpoint(endpoint_for(cfg, provider_id))
    timeout = _request_timeout(cfg)
    headers = _auth_headers(api_key, provider_id)
    prov_label = _provider_def(provider_id)["label"]

    try:
        cur_max_tokens = max(256, int(max_tokens))
        for _budget_try in range(2):
            body: dict[str, Any] = {
                "model": model,
                "messages": messages,
                "temperature": cfg["temperature"],
                "stream": False,
                "max_tokens": cur_max_tokens,
            }
            if json_mode:
                body["response_format"] = {"type": "json_object"}
            url = _openai_url(endpoint, "/chat/completions")
            resp = requests.post(url, headers=headers, json=body, timeout=timeout, allow_redirects=False)
            if resp.status_code == 400 and json_mode:
                body.pop("response_format", None)
                resp = requests.post(url, headers=headers, json=body, timeout=timeout, allow_redirects=False)
            if resp.status_code == 429:
                _record_usage(0, model=model, provider_id=provider_id, exhausted=True)
                raise _RetryableAIError(
                    f"{prov_label} devolvió HTTP 429: cuota temporal o diaria alcanzada. "
                    "Prueba otro modelo con ↻ o espera al reinicio de la ventana.",
                    cooldown=True,
                )
            if resp.status_code in (502, 503, 504):
                raise _RetryableAIError(_http_detail(resp, prov_label), cooldown=True)
            if resp.status_code >= 500:
                raise _RetryableAIError(_http_detail(resp, prov_label), cooldown=False)
            if resp.status_code >= 400:
                raise LocalAIError(_http_detail(resp, prov_label))
            payload = resp.json()
            usage = payload.get("usage") or {}
            _record_usage(int(usage.get("total_tokens") or 0), model=model, provider_id=provider_id)
            choices = payload.get("choices") or []
            if not choices:
                raise _RetryableAIError("La respuesta del modelo no trae 'choices'. Comprueba el endpoint configurado.")
            choice0 = choices[0] or {}
            msg = choice0.get("message") or {}
            content = msg.get("content")
            if isinstance(content, str) and content.strip():
                return content
            if choice0.get("finish_reason") == "length" and cur_max_tokens < 12000:
                cur_max_tokens = 12000
                continue
            if choice0.get("finish_reason") == "length":
                raise _RetryableAIError(
                    "El modelo consumió todo el presupuesto de tokens en razonamiento interno antes de emitir la respuesta."
                )
            raise _RetryableAIError("El modelo respondió vacío. Revisa el modelo elegido.")
        raise _RetryableAIError("El modelo respondió vacío. Revisa el modelo elegido.")
    except requests.RequestException as exc:
        raise _RetryableAIError(_friendly_conn_error(exc, endpoint)) from exc


def chat(
    settings: Any,
    messages: list[dict[str, str]],
    *,
    json_mode: bool = False,
    max_tokens: int = 1600,
) -> str:
    """Envía una conversación al modelo configurado, con rotación inteligente por empresa y failover."""
    global _ROTATION_INDEX
    cfg = normalize_settings(settings)
    pid = cfg["providerId"]

    if pid == "custom":
        status = None
        if not cfg["model"]:
            status = discover(cfg)
        model = resolve_model(cfg, status)
        if not model:
            raise LocalAIError(
                "No hay ningún modelo de IA seleccionado. Abre Configurar IA, elige un modelo y reinténtalo."
            )
        return _chat_single_provider(
            cfg,
            "custom",
            model,
            cfg.get("apiKey", ""),
            messages,
            json_mode=json_mode,
            max_tokens=max_tokens,
        )

    now = time.time()
    pool = _build_rotation_pool(cfg)

    if pid == "auto":
        if not pool:
            raise LocalAIError(
                "No hay claves API configuradas para la rotación automática. "
                "Agrega al menos una en ⋯ Más → Mis claves API."
            )
        active = [(p, m) for p, m in pool if _PROVIDER_COOLDOWN.get(f"{p}:{m}", 0) <= now]
        candidates = active if active else list(pool)
        with _ROTATION_LOCK:
            start = _ROTATION_INDEX % len(candidates)
            _ROTATION_INDEX += 1
        ordered = candidates[start:] + candidates[:start]
        last_err: LocalAIError | None = None
        for cand_pid, cand_model in ordered:
            cand_key = get_provider_key(cand_pid)
            try:
                return _chat_single_provider(
                    cfg,
                    cand_pid,
                    cand_model,
                    cand_key,
                    messages,
                    json_mode=json_mode,
                    max_tokens=max_tokens,
                )
            except _RetryableAIError as exc:
                last_err = exc
                if exc.cooldown:
                    _PROVIDER_COOLDOWN[f"{cand_pid}:{cand_model}"] = time.time() + _COOLDOWN_SEC
                continue
        raise last_err or LocalAIError("Ningún proveedor de IA respondió correctamente.")

    # Proveedor cloud específico (sensenova / mistral / openrouter / groq) + failover automático ante 429/503
    status = None
    if not cfg["model"]:
        status = discover(cfg)
    model = resolve_model(cfg, status)
    if not model:
        raise LocalAIError(
            "No hay ningún modelo de IA seleccionado. Abre Configurar IA, elige un modelo y reinténtalo."
        )
    primary_key = cfg.get("apiKey") or get_provider_key(pid)
    try:
        return _chat_single_provider(
            cfg,
            pid,
            model,
            primary_key,
            messages,
            json_mode=json_mode,
            max_tokens=max_tokens,
        )
    except _RetryableAIError as primary_err:
        if primary_err.cooldown:
            _PROVIDER_COOLDOWN[f"{pid}:{model}"] = time.time() + _COOLDOWN_SEC
        fallbacks = [
            (p, m)
            for p, m in pool
            if not (p == pid and m == model) and _PROVIDER_COOLDOWN.get(f"{p}:{m}", 0) <= now
        ]
        if not fallbacks:
            raise primary_err
        last_err: LocalAIError = primary_err
        for fb_pid, fb_model in fallbacks:
            fb_key = get_provider_key(fb_pid)
            try:
                return _chat_single_provider(
                    cfg,
                    fb_pid,
                    fb_model,
                    fb_key,
                    messages,
                    json_mode=json_mode,
                    max_tokens=max_tokens,
                )
            except _RetryableAIError as fb_err:
                last_err = fb_err
                if fb_err.cooldown:
                    _PROVIDER_COOLDOWN[f"{fb_pid}:{fb_model}"] = time.time() + _COOLDOWN_SEC
                continue
        raise last_err


def _http_detail(resp: requests.Response, provider_label: str) -> str:
    detail = ""
    try:
        payload = resp.json()
        detail = str(payload.get("error") or payload.get("detail") or payload)[:220]
    except ValueError:
        detail = (resp.text or "")[:220]
    return f"{provider_label} devolvió HTTP {resp.status_code}. {detail}".strip()


def _strip_code_fences(text: str) -> str:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json|JSON)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def parse_json_object(text: str) -> dict[str, Any] | None:
    """Extrae el primer objeto JSON razonable de la respuesta de un modelo."""
    if not text:
        return None
    cleaned = _strip_code_fences(text)
    cleaned = cleaned.replace("“", '"').replace("”", '"').replace("’", "'")
    try:
        candidate = json.loads(cleaned)
        if isinstance(candidate, dict):
            return candidate
    except (ValueError, TypeError):
        pass

    start = cleaned.find("{")
    while start != -1:
        depth = 0
        in_string = False
        escape = False
        for idx in range(start, len(cleaned)):
            ch = cleaned[idx]
            if in_string:
                if escape:
                    escape = False
                elif ch == "\\":
                    escape = True
                elif ch == '"':
                    in_string = False
                continue
            if ch == '"':
                in_string = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    snippet = cleaned[start : idx + 1]
                    try:
                        candidate = json.loads(snippet)
                        if isinstance(candidate, dict):
                            return candidate
                    except (ValueError, TypeError):
                        pass
                    break
        start = cleaned.find("{", start + 1)
    return None


def chat_json(
    settings: Any,
    system_prompt: str,
    user_prompt: str,
    *,
    max_tokens: int = 1600,
    retries: int = 1,
) -> dict[str, Any]:
    """Pide al modelo una respuesta JSON y la devuelve ya deserializada."""
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    last_text = ""
    for attempt in range(retries + 1):
        text = chat(settings, messages, json_mode=True, max_tokens=max_tokens)
        last_text = text
        parsed = parse_json_object(text)
        if parsed is not None:
            return parsed
        messages = [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": user_prompt
                + "\n\nIMPORTANTE: responde ÚNICAMENTE con un objeto JSON válido, sin explicaciones ni markdown.",
            },
        ]
    raise LocalAIError(
        "El modelo no devolvió un JSON válido tras reintentar. "
        f"Respuesta recibida: {_strip_code_fences(last_text)[:300]}"
    )


def test_connection(settings: Any) -> dict[str, Any]:
    """Prueba breve de extremo a extremo con el modelo seleccionado."""
    cfg = normalize_settings(settings)
    started = time.time()
    status = discover(cfg)
    model = resolve_model(cfg, status)
    if not model:
        raise LocalAIError("No hay modelos disponibles en el proveedor seleccionado.")
    text = chat(
        cfg,
        [
            {"role": "system", "content": "Responde de forma muy breve, en español."},
            {"role": "user", "content": "Confirmación de conexión: responde solo con 'OK' y el idioma detectado."},
        ],
        json_mode=False,
        max_tokens=32,
    )
    return {
        "ok": True,
        "detail": f"{model} respondió en {round(time.time() - started, 1)} s: {text.strip()[:120]}",
        "providerId": cfg["providerId"],
        "model": model,
    }


# ---------------------------------------------------------------------------
# Plan de traducción ES → EN
# ---------------------------------------------------------------------------
_KIND_LABELS = {
    "headline": "Titular profesional",
    "summary": "Resumen profesional",
    "location": "Ubicación",
    "qr": "Etiqueta del QR",
    "section_title": "Títulos de sección",
    "ats_title": "Títulos ATS",
    "item_title": "Cargos y títulos de ítems",
    "item_subtitle": "Empresas e instituciones",
    "item_dates": "Fechas",
    "item_location": "Ubicaciones de ítems",
    "bullets": "Viñetas de logros",
    "skill_name": "Nombres de habilidades",
    "skill_ats": "Nombres ATS de habilidades",
    "skill_category": "Categorías de habilidades",
    "skill_level": "Niveles de habilidad",
    "preset_headline": "Titular por preset",
    "preset_summary": "Resumen por preset",
}

# Grupos de trabajo por sección: permiten lotes con contexto coherente.
_GROUP_ORDER = [
    "personal",
    "qr",
    "sections",
    "experience_items",
    "project_items",
    "education_items",
    "other_items",
    "skills",
    "presets",
]


def _canonical_source(value: Any) -> str:
    if isinstance(value, list):
        return json.dumps([str(v) for v in value], ensure_ascii=False)
    return json.dumps(str(value), ensure_ascii=False)


def _hash_source(value: Any) -> str:
    return hashlib.sha1(_canonical_source(value).encode("utf-8")).hexdigest()[:16]


def _is_empty(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, list):
        return not any(str(v).strip() for v in value)
    return False


def _en_get(en: dict[str, Any], key: str) -> Any:
    parts = key.split(":")
    scope = parts[0]
    try:
        if scope == "personal":
            return (en.get("personal") or {}).get(parts[1])
        if scope == "qr":
            return en.get("qrLabel")
        if scope == "section":
            return ((en.get("sections") or {}).get(parts[1]) or {}).get(parts[2])
        if scope == "item":
            sec = (en.get("sections") or {}).get(parts[1]) or {}
            item = (sec.get("items") or {}).get(parts[2]) or {}
            return item.get(parts[3])
        if scope == "skill":
            return ((en.get("skills") or {}).get(parts[1]) or {}).get(parts[2])
        if scope == "preset":
            return ((en.get("presets") or {}).get(parts[1]) or {}).get(parts[2])
    except (IndexError, AttributeError, TypeError):
        return None
    return None


def _collect_translation_items(master: dict[str, Any]) -> list[dict[str, Any]]:
    """Recorre el CV base (ES) y enumera cada cadena traducible con su clave."""
    items: list[dict[str, Any]] = []

    def add(key: str, kind: str, value: Any, group: str) -> None:
        if _is_empty(value):
            return
        if isinstance(value, list):
            cleaned = [str(v).strip() for v in value if str(v).strip()]
            if not cleaned:
                return
            value = cleaned
        else:
            value = str(value).strip()
        items.append({"key": key, "kind": kind, "source": value, "group": group})

    personal = master.get("personal") or {}
    for field, kind, group in (
        ("headline", "headline", "personal"),
        ("summary", "summary", "personal"),
        ("location", "location", "personal"),
    ):
        add(f"personal:{field}", kind, personal.get(field), group)

    qr = master.get("qr") or {}
    add("qr:label", "qr", qr.get("label"), "qr")

    type_group = {
        "experience": "experience_items",
        "projects": "project_items",
        "education": "education_items",
        "certifications": "education_items",
    }
    for sec in master.get("sections") or []:
        if not isinstance(sec, dict):
            continue
        sec_id = str(sec.get("id") or "")
        if not sec_id:
            continue
        title = sec.get("title")
        ats_title = sec.get("atsTitle")
        add(f"section:{sec_id}:title", "section_title", title, "sections")
        if ats_title and str(ats_title).strip() and str(ats_title) != str(title or ""):
            add(f"section:{sec_id}:atsTitle", "ats_title", ats_title, "sections")
        group = type_group.get(str(sec.get("type") or ""), "other_items")
        for item in sec.get("items") or []:
            if not isinstance(item, dict):
                continue
            item_id = str(item.get("id") or "")
            if not item_id:
                continue
            prefix = f"item:{sec_id}:{item_id}"
            add(f"{prefix}:title", "item_title", item.get("title"), group)
            add(f"{prefix}:subtitle", "item_subtitle", item.get("subtitle"), group)
            add(f"{prefix}:dates", "item_dates", item.get("dates"), group)
            add(f"{prefix}:location", "item_location", item.get("location"), group)
            add(f"{prefix}:bullets", "bullets", item.get("bullets"), group)

    for sk in master.get("skills") or []:
        if not isinstance(sk, dict):
            continue
        sk_id = str(sk.get("id") or "")
        if not sk_id:
            continue
        prefix = f"skill:{sk_id}"
        add(f"{prefix}:name", "skill_name", sk.get("name"), "skills")
        ats_name = sk.get("atsName")
        if ats_name and str(ats_name) != str(sk.get("name") or ""):
            add(f"{prefix}:atsName", "skill_ats", ats_name, "skills")
        add(f"{prefix}:category", "skill_category", sk.get("category"), "skills")
        add(f"{prefix}:levelLabel", "skill_level", sk.get("levelLabel"), "skills")

    for preset in master.get("presets") or []:
        if not isinstance(preset, dict):
            continue
        pid = str(preset.get("id") or "")
        overrides = preset.get("overrides") or {}
        if not pid or not isinstance(overrides, dict):
            continue
        add(f"preset:{pid}:headline", "preset_headline", overrides.get("headline"), "presets")
        add(f"preset:{pid}:summary", "preset_summary", overrides.get("summary"), "presets")
    return items


def build_translation_plan(
    master: dict[str, Any],
    mode: str = "pending",
    *,
    target_lang: str = "en",
    max_chunk_chars: int = 3400,
    provider_id: str = "sensenova",
    model: str = "",
) -> dict[str, Any]:
    """Construye el plan de traducción completo, deduplicado y troceado en lotes.

    ``target_lang`` soporta ``"en"`` (inglés) o ``"pt"`` (portugués).
    ``mode="pending"`` incluye solo aquello que falta en la capa destino o cuyo texto
    base cambió desde la última traducción (hash guardado en ``_meta.sources``).
    ``mode="all"`` retraduce todo el CV.
    """
    tlang = "pt" if str(target_lang or "").lower() == "pt" else "en"
    mode = "all" if str(mode).lower() == "all" else "pending"
    en = ((master.get("translations") or {}).get(tlang)) or {}
    if not isinstance(en, dict):
        en = {}
    meta = en.get("_meta") if isinstance(en.get("_meta"), dict) else {}
    stored_hashes = meta.get("sources") if isinstance(meta.get("sources"), dict) else {}

    all_items = _collect_translation_items(master)
    hashes: dict[str, str] = {}
    pending_keys: list[str] = []
    baseline_keys: list[str] = []
    included: list[dict[str, Any]] = []
    for item in all_items:
        key = item["key"]
        source_hash = _hash_source(item["source"])
        hashes[key] = source_hash
        existing = _en_get(en, key)
        stored_hash = stored_hashes.get(key)
        if mode == "all":
            pending_keys.append(key)
            included.append(item)
            continue
        if _is_empty(existing):
            pending_keys.append(key)
            included.append(item)
        elif stored_hash is None:
            # Ya existe traducción (p. ej. de una versión anterior sin _meta):
            # no se re-traduce, solo se registra la huella del texto base.
            baseline_keys.append(key)
        elif stored_hash != source_hash:
            # El texto base en español cambió desde la última traducción.
            pending_keys.append(key)
            included.append(item)

    # Deduplicar por (tipo, contenido): el modelo traduce cada texto una sola vez.
    entries_by_id: dict[str, dict[str, Any]] = {}
    ordered_ids: list[str] = []
    entry_group: dict[str, str] = {}
    for item in included:
        eid = hashlib.sha1(
            f"{item['kind']}|{_canonical_source(item['source'])}".encode("utf-8")
        ).hexdigest()[:12]
        if eid not in entries_by_id:
            entries_by_id[eid] = {
                "id": eid,
                "kind": item["kind"],
                "source": item["source"],
                "keys": [],
            }
            ordered_ids.append(eid)
            entry_group[eid] = item["group"]
        entries_by_id[eid]["keys"].append(item["key"])

    # Ordenar por grupos temáticos para lotes coherentes.
    group_rank = {name: idx for idx, name in enumerate(_GROUP_ORDER)}
    original_order = {eid: idx for idx, eid in enumerate(ordered_ids)}
    ordered_ids.sort(key=lambda eid: (group_rank.get(entry_group[eid], 99), original_order[eid]))

    chunks: list[dict[str, Any]] = []
    current: list[dict[str, Any]] = []
    current_chars = 0
    current_group = None
    for eid in ordered_ids:
        entry = entries_by_id[eid]
        group = entry_group[eid]
        size = len(_canonical_source(entry["source"])) + 40
        if current and (current_chars + size > max_chunk_chars or group != current_group):
            chunks.append(
                {
                    "id": f"lote-{len(chunks) + 1}",
                    "label": _KIND_LABELS.get(current[0]["kind"], "Contenido"),
                    "group": current_group,
                    "entries": current,
                }
            )
            current = []
            current_chars = 0
        current_group = group
        current.append(entry)
        current_chars += size
    if current:
        chunks.append(
            {
                "id": f"lote-{len(chunks) + 1}",
                "label": _KIND_LABELS.get(current[0]["kind"], "Contenido"),
                "group": current_group,
                "entries": current,
            }
        )

    # Etiquetas más descriptivas cuando el lote mezcla tipos del mismo grupo.
    for chunk in chunks:
        kinds = {e["kind"] for e in chunk["entries"]}
        if len(kinds) > 1:
            chunk["label"] = {
                "personal": "Perfil y contacto",
                "sections": "Títulos de sección",
                "experience_items": "Experiencia profesional",
                "project_items": "Proyectos",
                "education_items": "Formación y certificaciones",
                "other_items": "Secciones adicionales",
                "skills": "Habilidades y categorías",
                "presets": "Presets (titular y resumen)",
            }.get(chunk.get("group") or "", chunk["label"])

    return {
        "ok": True,
        "mode": mode,
        "providerId": provider_id,
        "model": model,
        "totalKeys": len(all_items),
        "pendingKeys": len(pending_keys),
        "baselineKeys": baseline_keys,
        "uniqueEntries": len(ordered_ids),
        "chunks": chunks,
        "hashes": hashes,
    }


def _translation_system(target_lang: str = "en") -> str:
    lang_label = "portugués profesional (PT)" if target_lang == "pt" else "inglés profesional (EN)"
    date_example = "'04/2019 – Atual'" if target_lang == "pt" else "'04/2019 – Present'"
    prev_example = "'Estudos anteriores'" if target_lang == "pt" else "'Previous studies'"
    return (
        f"Eres un traductor profesional español→{lang_label} especializado en currículums técnicos, "
        "corporativos y académicos. Traduce de forma natural, profesional y concisa, aplicando contexto "
        "real de CV (sin traducciones literales robóticas; en primera persona implícita). "
        "NUNCA traduzcas nombres propios de personas, empresas, instituciones o herramientas/software "
        "(ej. SolidWorks, AutoCAD, Node.js, DXF, PDF, USACH, APPSA, Bosca, Teletón, Figma, Excel). "
        f"Traduce fechas como '04/2019 – Actualidad' a {date_example} y 'Estudios previos' a {prev_example}. "
        "Si tienes dudas sobre si alguna palabra, sigla o término es nombre propio de persona, empresa, "
        "marca o tiene doble sentido según el contexto, NO adivines: inclúyela en una clave opcional "
        "'_uncertainties' como lista de objetos {\"term\": \"...\", \"question\": \"...\"} en español para "
        "consultarle al usuario. Devuelve únicamente JSON válido."
    )


_TRANSLATION_SYSTEM = _translation_system("en")


def _translation_user_prompt(entries: list[dict[str, Any]], target_lang: str = "en") -> str:
    tlang = "pt" if str(target_lang or "").lower() == "pt" else "en"
    payload = []
    for entry in entries:
        payload.append({"id": entry["id"], "kind": entry["kind"], "source": entry["source"]})
    g_map = GLOSSARY_ES_PT if tlang == "pt" else GLOSSARY_ES_EN
    lang_name = "portugués" if tlang == "pt" else "inglés"
    glossary = "\n".join(f"- {es} → {tgt}" for es, tgt in g_map.items())
    return (
        f"Traduce al {lang_name} los textos del siguiente JSON de currículum.\n"
        "Reglas:\n"
        "1. Devuelve un objeto JSON con exactamente las mismas claves 'id' que la entrada (y opcionalmente '_uncertainties' si hay términos dudosos).\n"
        "2. Cada valor debe ser la traducción del campo 'source' (si 'source' es una lista, devuelve una lista de igual largo).\n"
        "3. No devuelvas el campo 'kind' ni comentarios fuera del JSON.\n"
        "4. Conserva cifras, porcentajes, siglas, correos y URLs tal cual.\n"
        "5. Si detectas nombres propios ambiguos, siglas de empresas desconocidas o palabras con doble sentido, agrégalas en '_uncertainties': [{\"term\": \"...\", \"question\": \"pregunta breve en español\"}].\n"
        f"Glosario de referencia:\n{glossary}\n\n"
        "JSON de entrada:\n"
        + json.dumps(payload, ensure_ascii=False)
    )


def _validate_translations(entries: list[dict[str, Any]], parsed: dict[str, Any]) -> dict[str, Any]:
    valid: dict[str, Any] = {}
    for entry in entries:
        value = parsed.get(entry["id"])
        if value is None:
            continue
        if isinstance(entry["source"], list):
            if isinstance(value, list):
                items = [str(v).strip() for v in value if str(v).strip()]
            elif isinstance(value, str):
                items = [segment.strip() for segment in value.split("\n") if segment.strip()]
            else:
                continue
            if len(items) != len(entry["source"]):
                # Acepta si el modelo devolvió al menos un elemento por viñeta.
                if len(items) < len(entry["source"]):
                    continue
                items = items[: len(entry["source"])]
            valid[entry["id"]] = items
        else:
            if isinstance(value, (str, int, float)):
                text = str(value).strip()
                if text:
                    valid[entry["id"]] = text
    return valid


_SINGLE_TRANSLATION_SYSTEM = (
    "Eres un traductor profesional de currículums técnicos, corporativos y académicos. "
    "Responde ÚNICAMENTE con la traducción pedida, sin comillas, sin etiquetas y sin comentarios. "
    "Mantén nombres propios, empresas, siglas y URLs."
)


def _glossary_hint(text: str, target_lang: str = "en") -> str:
    low = text.lower()
    g_map = GLOSSARY_ES_PT if target_lang == "pt" else GLOSSARY_ES_EN
    pairs = [(es, tgt) for es, tgt in g_map.items() if es.lower() in low]
    if not pairs:
        return ""
    return "Glosario obligatorio: " + "; ".join(f"{es} → {tgt}" for es, tgt in pairs[:8]) + "\n"


def _translate_single_text(text: str, settings: Any, target_lang: str = "en") -> str:
    cfg = normalize_settings(settings)
    tlang = "pt" if str(target_lang or "").lower() == "pt" else "en"
    lang_name = "portugués" if tlang == "pt" else "inglés"
    prompt = (
        _glossary_hint(text, tlang)
        + f"Traduce al {lang_name} este texto de currículum y devuelve solo la traducción:\n\n"
        + text
    )
    raw = chat(
        cfg,
        [
            {"role": "system", "content": _SINGLE_TRANSLATION_SYSTEM},
            {"role": "user", "content": prompt},
        ],
        json_mode=False,
        max_tokens=max(400, min(1400, len(text) // 2 + 300)),
    )
    cleaned = _strip_code_fences(raw).strip().strip('"').strip()
    cleaned = re.sub(r"^(translation|traducci[oó]n|tradu[cç][aã]o)\s*:\s*", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip()


def _translate_single_entry(entry: dict[str, Any], settings: Any, target_lang: str = "en") -> Any:
    source = entry.get("source")
    if isinstance(source, list):
        return [_translate_single_text(str(item), settings, target_lang) for item in source]
    return _translate_single_text(str(source), settings, target_lang)


def _extract_uncertainties(parsed: Any) -> list[dict[str, str]]:
    if not isinstance(parsed, dict):
        return []
    raw_list = parsed.get("_uncertainties")
    if not isinstance(raw_list, list):
        return []
    out: list[dict[str, str]] = []
    for item in raw_list[:12]:
        if isinstance(item, dict):
            term = str(item.get("term") or "").strip()
            question = str(item.get("question") or "").strip()
            if term or question:
                out.append({"term": term, "question": question or f"Confirmar contexto de '{term}'"})
        elif isinstance(item, str) and item.strip():
            out.append({"term": "", "question": item.strip()})
    return out


def translate_chunk(
    entries: list[dict[str, Any]],
    settings: Any,
    *,
    target_lang: str = "en",
    depth: int = 0,
) -> dict[str, Any]:
    """Traduce un lote de entradas al idioma destino (en/pt); si el modelo falla, divide el lote en dos."""
    if not entries:
        return {"ok": True, "translations": {}, "uncertainties": []}
    tlang = "pt" if str(target_lang or "").lower() == "pt" else "en"
    cfg = normalize_settings(settings)
    uncertainties: list[dict[str, str]] = []
    try:
        parsed = chat_json(
            cfg,
            _translation_system(tlang),
            _translation_user_prompt(entries, tlang),
            max_tokens=max(2400, min(6000, sum(len(_canonical_source(e["source"])) for e in entries) + 1800)),
            retries=0,
        )
        translations = _validate_translations(entries, parsed)
        uncertainties.extend(_extract_uncertainties(parsed))
    except LocalAIError:
        translations = {}

    missing = [e for e in entries if e["id"] not in translations]
    if missing and depth < 3 and len(entries) > 1:
        half = max(1, len(entries) // 2)
        for subset in (entries[:half], entries[half:]):
            try:
                partial = translate_chunk(subset, settings, target_lang=tlang, depth=depth + 1)
                translations.update(partial.get("translations") or {})
                uncertainties.extend(partial.get("uncertainties") or [])
            except LocalAIError:
                continue
        missing = [e for e in entries if e["id"] not in translations]

    if missing:
        for entry in missing[:8]:
            try:
                translations[entry["id"]] = _translate_single_entry(entry, settings, tlang)
            except LocalAIError:
                continue
        missing = [e for e in entries if e["id"] not in translations]

    if not translations:
        raise LocalAIError("El modelo no devolvió traducciones válidas para este lote.")
    return {
        "ok": True,
        "translations": translations,
        "uncertainties": uncertainties,
        "missing": [e["id"] for e in missing],
    }


# ---------------------------------------------------------------------------
# Sugerencias y mejoras
# ---------------------------------------------------------------------------
_SUGGESTION_SYSTEM = (
    "Eres un reclutador senior y consultor de CV experto en el mercado laboral chileno y sistemas ATS, "
    "adaptable a cualquier rubro o profesión (administración, finanzas, tecnología, ingeniería, salud, ventas, "
    "operaciones, educación, entre otros) según el contenido real del currículum recibido. "
    "Analizas el currículum y entregas sugerencias concretas, honestas y accionables, detectando además "
    "problemas de higiene laboral chilena (como incluir RUT, dirección domiciliaria exacta con calle/número, "
    "edad/estado civil o experiencias obsoletas de más de 15 años sin sintetizar). "
    "Escribes SIEMPRE en español de Chile/neutro, aunque el CV esté en otro idioma. "
    "No inventes experiencia que no exista: mejora la redacción y propone qué reforzar. "
    "Devuelve únicamente un objeto JSON válido, sin markdown ni explicaciones."
)


def _suggestion_schema_text() -> str:
    return (
        'Esquema exacto del JSON de salida:\n{\n'
        '  "overall_score": 0,\n'
        '  "verdict": "frase corta de 1 línea",\n'
        '  "summary_line": "1-2 frases con el diagnóstico principal",\n'
        '  "strengths": ["fortaleza 1", "fortaleza 2"],\n'
        '  "issues": [\n'
        '    {"title": "título corto", "detail": "explicación accionable", "severity": "alta|media|baja", "example": "ejemplo opcional"}\n'
        "  ],\n"
        '  "quick_wins": ["acción rápida 1", "acción rápida 2"],\n'
        '  "keyword_gaps": ["término clave ausente 1", "término clave ausente 2"],\n'
        '  "suggested_headline": "titular mejorado en español (máx. 160 caracteres)",\n'
        '  "suggested_summary": "resumen mejorado en español (120-450 caracteres)",\n'
        '  "ats_tip": "consejo ATS específico de 1-2 frases"\n}'
    )


def _cv_context_for_ai(cv: dict[str, Any], max_chars: int = 4500) -> str:
    lines: list[str] = []
    personal = cv.get("personal") or {}
    lines.append(f"NOMBRE: {personal.get('fullName', '')}")
    lines.append(f"TITULAR: {personal.get('headline', '')}")
    lines.append(f"UBICACIÓN: {personal.get('location', '')}")
    lines.append(f"RESUMEN: {personal.get('summary', '')}")
    for sec in cv.get("sections") or []:
        lines.append(f"\n## {sec.get('title', '')} (ATS: {sec.get('atsTitle', '')})")
        for item in sec.get("items") or []:
            lines.append(
                f"- {item.get('title', '')} | {item.get('subtitle', '')} | {item.get('dates', '')}"
            )
            for bullet in item.get("bullets") or []:
                lines.append(f"  • {bullet}")
    skills = cv.get("skills") or []
    if skills:
        lines.append("\n## HABILIDADES")
        for sk in skills:
            if sk.get("enabled") is False:
                continue
            lines.append(f"- {sk.get('name', '')} ({sk.get('category', '')}, {sk.get('levelLabel', '')})")
    text = "\n".join(lines)
    if len(text) > max_chars:
        text = text[: max_chars - 20] + "\n[...recortado...]"
    return text


def _normalize_suggestions(parsed: dict[str, Any]) -> dict[str, Any]:
    def as_text(value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, (str, int, float)):
            return str(value).strip()
        return ""

    def as_list(value: Any, limit: int = 8) -> list[Any]:
        if not isinstance(value, list):
            return []
        out: list[Any] = []
        for item in value[:limit]:
            if isinstance(item, (str, int, float)):
                text = str(item).strip()
                if text:
                    out.append(text)
            elif isinstance(item, dict):
                out.append(item)
        return out

    issues = []
    for item in as_list(parsed.get("issues"), limit=6):
        if isinstance(item, dict):
            issues.append(
                {
                    "title": as_text(item.get("title"))[:160] or "Mejora detectada",
                    "detail": as_text(item.get("detail"))[:800],
                    "severity": as_text(item.get("severity")).lower()[:12] or "media",
                    "example": as_text(item.get("example"))[:400],
                }
            )
        elif isinstance(item, str):
            issues.append({"title": item[:160], "detail": "", "severity": "media", "example": ""})

    score = parsed.get("overall_score")
    try:
        score = int(round(float(score)))
    except (TypeError, ValueError):
        score = 0
    score = max(0, min(100, score))

    return {
        "overall_score": score,
        "verdict": as_text(parsed.get("verdict"))[:240],
        "summary_line": as_text(parsed.get("summary_line"))[:600],
        "strengths": [as_text(x) if not isinstance(x, dict) else as_text(x.get("text")) for x in as_list(parsed.get("strengths"))],
        "issues": issues,
        "quick_wins": [as_text(x) if not isinstance(x, dict) else as_text(x.get("text")) for x in as_list(parsed.get("quick_wins"))],
        "keyword_gaps": [as_text(x) for x in as_list(parsed.get("keyword_gaps"), limit=12)],
        "suggested_headline": as_text(parsed.get("suggested_headline"))[:240],
        "suggested_summary": as_text(parsed.get("suggested_summary"))[:1200],
        "ats_tip": as_text(parsed.get("ats_tip"))[:600],
    }


def suggest(
    cv: dict[str, Any],
    settings: Any,
    *,
    job_description: str = "",
    lang: str = "es",
) -> dict[str, Any]:
    """Pide al modelo local un análisis y propuestas de mejora del CV."""
    cfg = normalize_settings(settings)
    context = _cv_context_for_ai(cv)
    jd = (job_description or "").strip()
    user_prompt = (
        f"Analiza este currículum (idioma actual: {lang}) y devuelve el JSON del esquema.\n"
        f"Sé breve: entre 3 y 4 hallazgos en 'issues' (los de mayor impacto), máximo 4 quick_wins, "
        f"máximo 6 keyword_gaps. Adapta tu evaluación al rubro, cargo e industria reales del candidato "
        f"usando únicamente el contenido del CV (y señala si detectas RUT, dirección exacta o datos obsoletos).\n"
        f"\n{_suggestion_schema_text()}\n"
    )
    if jd:
        user_prompt += (
            "\nLa persona postula a esta oferta laboral; enfoca las sugerencias y "
            "'keyword_gaps' en sus requisitos:\n" + jd[:3500] + "\n"
        )
    user_prompt += "\nCURRÍCULUM ACTUAL:\n" + context

    started = time.time()
    parsed = chat_json(cfg, _SUGGESTION_SYSTEM, user_prompt, max_tokens=1100, retries=1)
    suggestions = _normalize_suggestions(parsed)
    status = discover(cfg)
    return {
        "ok": True,
        "providerId": cfg["providerId"],
        "model": resolve_model(cfg, status),
        "elapsedSec": round(time.time() - started, 1),
        "suggestions": suggestions,
        "raw": json.dumps(parsed, ensure_ascii=False)[:4000],
    }


# ---------------------------------------------------------------------------
# Ingesta de CV desde PDF / Word (.docx) con SenseNova
# ---------------------------------------------------------------------------
_DOC_IMPORT_SYSTEM = """Eres un extractor estricto de currículums para CV Studio.
Recibirás texto crudo extraído de un PDF o archivo Word (.docx) (puede incluir encabezados pegados sin espacios y bloques duplicados por columnas o cuadros de texto).

Sigue EXACTAMENTE estos pasos antes de responder:
Paso 1: Elimina bloques duplicados (aptitudes, experiencia, educación o referencias repetidas).
Paso 2: Identifica al titular del CV (correo y teléfono personal del postulante; NO confundas los teléfonos/correos de Referencias con los del titular).
Paso 3: Separa encabezados pegados (ej. EXPERIENCIA, EDUCACIÓN, REFERENCIAS, COMPETENCIAS, IDIOMAS, HITOS IMPORTANTES).
Paso 4: Devuelve EXCLUSIVAMENTE un objeto JSON válido (sin markdown ni comentarios) con este esquema exacto:
{
  "personal": {
    "fullName": "Nombre completo",
    "headline": "Titular o cargo principal",
    "email": "correo del titular",
    "phone": "teléfono del titular",
    "location": "ciudad/país si aparece, o vacío",
    "linkedin": "",
    "website": "",
    "summary": "resumen profesional limpio y deduplicado"
  },
  "sections": [
    {
      "id": "sec-exp",
      "type": "experience",
      "title": "Experiencia Profesional",
      "atsTitle": "Experiencia Profesional",
      "enabled": true,
      "zoneAffinity": "main",
      "items": [
        {
          "id": "exp-1",
          "enabled": true,
          "title": "Cargo",
          "subtitle": "Empresa / Institución",
          "dates": "Mes Año – Mes Año",
          "location": "",
          "url": "",
          "tags": [],
          "bullets": ["logro o responsabilidad 1"]
        }
      ]
    },
    {
      "id": "sec-edu",
      "type": "education",
      "title": "Formación Académica",
      "atsTitle": "Formación Académica",
      "enabled": true,
      "zoneAffinity": "main",
      "items": [
        {
          "id": "edu-1",
          "enabled": true,
          "title": "Título o Grado",
          "subtitle": "Institución",
          "dates": "Año – Año",
          "location": "",
          "url": "",
          "tags": [],
          "bullets": []
        }
      ]
    }
  ],
  "skills": [
    {
      "id": "sk-1",
      "name": "Nombre habilidad",
      "atsName": "Nombre habilidad",
      "category": "Competencias Técnicas | Idiomas | Competencias",
      "group": "technical | soft | language",
      "level": 85,
      "levelLabel": "Avanzado",
      "enabled": true,
      "showInVisual": true,
      "showInAts": true
    }
  ]
}
Si el documento incluye proyectos/hitos o referencias o certificaciones, agrégalos también como secciones con type "projects", "certifications" o "custom"."""


def _dedupe_text_lines(lines: list[str]) -> str:
    cleaned: list[str] = []
    seen_blocks: set[str] = set()
    for raw in lines:
        line = re.sub(r"\s+", " ", str(raw or "")).strip()
        if not line:
            continue
        if len(line) > 12 and line in seen_blocks:
            continue
        if cleaned and cleaned[-1] == line:
            continue
        if len(line) > 12:
            seen_blocks.add(line)
        cleaned.append(line)
    return "\n".join(cleaned).strip()


def extract_text_from_document(file_bytes: bytes, filename: str) -> str:
    """Extrae texto limpio de archivos .pdf o .docx (sin dependencias externas para Word)."""
    if not file_bytes:
        raise LocalAIError("El archivo adjunto está vacío.")
    ext = Path(str(filename or "")).suffix.lower()

    if ext == ".pdf":
        try:
            doc = pymupdf.open(stream=file_bytes, filetype="pdf")
        except Exception as exc:
            raise LocalAIError(f"No se pudo leer el PDF: {exc}") from exc
        try:
            pages: list[str] = []
            for page in doc:
                txt = page.get_text("text") or ""
                if txt.strip():
                    pages.append(txt)
            raw_text = "\n".join(pages).strip()
        finally:
            doc.close()
        text = _dedupe_text_lines(raw_text.splitlines())
        if len(text) < 40:
            raise LocalAIError("El PDF no contiene suficiente texto seleccionable (puede ser un escaneo en imagen).")
        return text

    if ext == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(file_bytes), "r") as zf:
                xml_parts = [n for n in ("word/document.xml", "word/header1.xml") if n in zf.namelist()]
                if "word/document.xml" not in xml_parts:
                    raise LocalAIError("El archivo .docx no contiene word/document.xml.")
                lines: list[str] = []
                w_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
                mc_fallback = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"

                def _walk_docx(node: ET.Element) -> None:
                    if node.tag == mc_fallback:
                        return
                    if node.tag == f"{{{w_ns}}}p":
                        txt = "".join(t.text or "" for t in node.findall(f".//{{{w_ns}}}t"))
                        if txt.strip():
                            lines.append(txt.strip())
                        return
                    for child in node:
                        _walk_docx(child)

                for part in xml_parts:
                    root = ET.fromstring(zf.read(part))
                    _walk_docx(root)
                text = _dedupe_text_lines(lines)
        except LocalAIError:
            raise
        except Exception as exc:
            raise LocalAIError(f"No se pudo leer el archivo Word (.docx): {exc}") from exc
        if len(text) < 40:
            raise LocalAIError("El documento Word no contiene suficiente texto legible.")
        return text

    raise LocalAIError("Formato no soportado. Sube un archivo .pdf o .docx (Word moderno).")


def _normalize_imported_cv(parsed: dict[str, Any]) -> dict[str, Any]:
    from services import storage as storage_mod

    p_raw = parsed.get("personal") if isinstance(parsed.get("personal"), dict) else {}
    personal = {
        "fullName": str(p_raw.get("fullName") or "").strip(),
        "headline": str(p_raw.get("headline") or "").strip(),
        "phone": str(p_raw.get("phone") or "").strip(),
        "email": str(p_raw.get("email") or "").strip(),
        "location": str(p_raw.get("location") or "").strip(),
        "linkedin": str(p_raw.get("linkedin") or "").strip(),
        "website": str(p_raw.get("website") or "").strip(),
        "summary": str(p_raw.get("summary") or "").strip(),
    }

    sections: list[dict[str, Any]] = []
    valid_types = {"experience", "projects", "education", "certifications", "achievements", "custom"}
    for idx, sec in enumerate(parsed.get("sections") or []):
        if not isinstance(sec, dict):
            continue
        sec_type = str(sec.get("type") or "custom").strip().lower()
        if sec_type not in valid_types:
            sec_type = "custom"
        items: list[dict[str, Any]] = []
        for jdx, it in enumerate(sec.get("items") or []):
            if not isinstance(it, dict):
                continue
            bullets = [str(b).strip() for b in (it.get("bullets") or []) if str(b or "").strip()]
            tags = [str(t).strip() for t in (it.get("tags") or []) if str(t or "").strip()]
            items.append({
                "id": str(it.get("id") or f"{sec_type[:3]}-{idx+1}-{jdx+1}"),
                "enabled": it.get("enabled") is not False,
                "title": str(it.get("title") or "").strip(),
                "subtitle": str(it.get("subtitle") or "").strip(),
                "dates": str(it.get("dates") or "").strip(),
                "location": str(it.get("location") or "").strip(),
                "url": str(it.get("url") or "").strip(),
                "tags": tags[:6],
                "bullets": bullets,
            })
        if not items:
            continue
        title = str(sec.get("title") or "Sección").strip()
        sections.append({
            "id": str(sec.get("id") or f"sec-{idx+1}"),
            "type": sec_type,
            "title": title,
            "atsTitle": str(sec.get("atsTitle") or title).strip(),
            "enabled": sec.get("enabled") is not False,
            "zoneAffinity": "main",
            "items": items,
        })

    skills: list[dict[str, Any]] = []
    for idx, sk in enumerate(parsed.get("skills") or []):
        if not isinstance(sk, dict):
            continue
        name = str(sk.get("name") or "").strip()
        if not name:
            continue
        grp = str(sk.get("group") or "technical").strip().lower()
        if grp not in ("technical", "soft", "language"):
            grp = "technical"
        try:
            lvl = max(10, min(100, int(float(sk.get("level") or 85))))
        except (TypeError, ValueError):
            lvl = 85
        skills.append({
            "id": str(sk.get("id") or f"sk-imp-{idx+1}"),
            "name": name,
            "atsName": str(sk.get("atsName") or name).strip(),
            "category": str(sk.get("category") or ("Idiomas" if grp == "language" else "Competencias")).strip(),
            "group": grp,
            "level": lvl,
            "levelLabel": str(sk.get("levelLabel") or "Avanzado").strip(),
            "enabled": sk.get("enabled") is not False,
            "showInVisual": sk.get("showInVisual") is not False,
            "showInAts": sk.get("showInAts") is not False,
        })

    master = {
        "version": 2,
        "activeLanguage": "es",
        "activePresetId": "preset-integral",
        "personal": personal,
        "photo": {"enabled": False, "filename": "foto.jpg", "shape": "square", "zoom": 1.0, "offsetX": 0, "offsetY": 0},
        "qr": {"enabled": False, "url": "", "label": "LinkedIn / Portafolio"},
        "sections": sections,
        "skills": skills,
        "presets": [
            {
                "id": "preset-integral",
                "name": "Enfoque Base",
                "description": "Enfoque principal: sirve como CV base y define los datos de contacto y secciones compartidas con el resto de enfoques.",
                "overrides": {
                    "headline": None,
                    "summary": None,
                    "layout": {},
                    "sectionOrder": None,
                    "disabledSections": [],
                    "disabledItems": [],
                    "visualSkills": None,
                    "atsSkills": None,
                },
            }
        ],
        "translations": {"en": {}},
    }
    return storage_mod.apply_defaults(master)


def parse_cv_from_text(raw_text: str, settings: Any) -> dict[str, Any]:
    """Construye un JSON maestro válido de CV Studio desde texto de PDF/Word usando SenseNova."""
    from services import storage as storage_mod

    cfg = normalize_settings(settings)
    snippet = (raw_text or "").strip()[:14000]
    if len(snippet) < 40:
        raise LocalAIError("El texto extraído del documento es demasiado corto.")
    started = time.time()
    parsed = chat_json(cfg, _DOC_IMPORT_SYSTEM, snippet, max_tokens=12000, retries=1)
    master = _normalize_imported_cv(parsed)
    errors = storage_mod.validate_master_structure(master)
    if errors:
        raise LocalAIError(f"La estructura devuelta por el modelo no es válida: {'; '.join(errors)}")
    return {
        "master": master,
        "model": resolve_model(cfg, discover(cfg)),
        "elapsedSec": round(time.time() - started, 1),
    }


# ---------------------------------------------------------------------------
# Reestructuración guiada de CV por Enfoque con SenseNova
# ---------------------------------------------------------------------------
_ENFOQUE_QUESTIONS_SYSTEM = """Eres un asesor experto en currículums y posicionamiento profesional.
El usuario quiere crear un nuevo Enfoque de CV y necesita responder entre 3 y 5 preguntas concretas para que puedas reestructurar su currículum actual hacia ese enfoque.
Reglas:
- Devuelve EXCLUSIVAMENTE JSON válido (sin markdown ni texto fuera del JSON).
- Formula entre 3 y 5 preguntas breves, específicas al perfil del candidato y al enfoque solicitado.
- Incluye 2-3 'quickOptions' (respuestas rápidas clickeables) por pregunta cuando ayuden a responder rápido.
- NO hagas preguntas redundantes cuya respuesta ya esté obvia o sea innecesaria."""

_ENFOQUE_RESTRUCTURE_SYSTEM = """Eres un arquitecto senior de currículums ATS y diseño editorial en español.
Tu tarea es reestructurar el currículum entregado para crear un enfoque independiente altamente efectivo, usando las respuestas del usuario.
Reglas estrictas:
1. PROHIBIDO inventar empleos, empresas, fechas, títulos académicos, certificaciones o herramientas que no existan en el CV base o en las respuestas explícitas del usuario.
2. NO copies ni pegues literalmente el titular, el resumen ni las viñetas previas si pertenecen a otro perfil: DEBES reescribir el `headline`, el `summary` y las viñetas (`bullets`) relevantes usando la terminología, foco e impacto propios del enfoque solicitado y las respuestas del usuario.
3. Reordena las secciones por pertinencia, desactiva (`enabled: false`) ítems o habilidades que distraigan del enfoque objetivo, y prioriza en visual/ATS las habilidades clave.
4. Mantén los `id` originales de secciones, ítems y habilidades siempre que correspondan al mismo elemento.
5. Devuelve EXCLUSIVAMENTE JSON válido (sin markdown ni comentarios)."""


def _fallback_enfoque_questions(enfoque_name: str, target_goal: str) -> list[dict[str, Any]]:
    label = enfoque_name or "este nuevo enfoque"
    return [
        {
            "id": "q-role",
            "question": f"¿Qué cargo o tipo de vacante específica buscas con el enfoque «{label}»?",
            "why": "Permite redactar un titular y resumen alineados al puesto objetivo.",
            "placeholder": target_goal or "Ej. Jefe de Oficina Técnica, Ingeniero de Procesos, Proyectista CAD...",
            "quickOptions": ["Cargo técnico especialista", "Jefatura / Coordinación", "Consultoría / Freelance"],
        },
        {
            "id": "q-priority",
            "question": "¿Qué experiencias, proyectos o logros reales tuyos deben ir arriba del todo?",
            "why": "Define el orden de secciones y qué viñetas destacar al inicio.",
            "placeholder": "Ej. Estandarización DFM, automatización con SolidCraft, liderazgo de planta...",
            "quickOptions": ["Proyectos e innovación", "Experiencia industrial directa", "Logros cuantificables y costos"],
        },
        {
            "id": "q-skills",
            "question": "¿Qué herramientas o competencias clave quieres priorizar y cuáles prefieres ocultar?",
            "why": "Ajusta las habilidades visibles tanto en el CV Visual como en el ATS.",
            "placeholder": "Ej. Priorizar SolidWorks, AutoCAD, DFM; minimizar desarrollo web...",
            "quickOptions": ["Solo software CAD e industrial", "Automatización, código y datos", "Equilibrio gestión + técnica"],
        },
        {
            "id": "q-style",
            "question": "¿Qué tono y estilo visual calza mejor con las empresas a las que postularás?",
            "why": "Guía la selección automática de plantilla visual, paleta y plantilla ATS.",
            "placeholder": "Ej. Sobrio ejecutivo, moderno técnico, compacto orientado a ATS...",
            "quickOptions": ["Ejecutivo y sobrio", "Moderno técnico / ingeniería", "Minimalista 1 página ATS"],
        },
    ]


def _normalize_enfoque_questions(parsed: Any, enfoque_name: str, target_goal: str) -> list[dict[str, Any]]:
    raw = parsed.get("questions") if isinstance(parsed, dict) else None
    out: list[dict[str, Any]] = []
    if isinstance(raw, list):
        for idx, q in enumerate(raw[:5]):
            if not isinstance(q, dict):
                continue
            text = str(q.get("question") or "").strip()[:260]
            if not text:
                continue
            opts_raw = q.get("quickOptions") if isinstance(q.get("quickOptions"), list) else []
            opts = [str(o).strip()[:65] for o in opts_raw[:4] if str(o).strip()]
            out.append({
                "id": str(q.get("id") or f"q-{idx+1}").strip()[:40],
                "question": text,
                "why": str(q.get("why") or "").strip()[:200],
                "placeholder": str(q.get("placeholder") or "Escribe tu respuesta aquí...").strip()[:180],
                "quickOptions": opts,
            })
    if len(out) < 3:
        return _fallback_enfoque_questions(enfoque_name, target_goal)
    return out


def generate_enfoque_questions(
    cv: dict[str, Any],
    enfoque_name: str,
    target_goal: str,
    settings: Any,
) -> dict[str, Any]:
    """Genera 3-5 preguntas con SenseNova para guiar la reestructuración de un nuevo enfoque."""
    cfg = normalize_settings(settings)
    clean_name = str(enfoque_name or "").strip()[:120] or "Nuevo Enfoque"
    clean_goal = str(target_goal or "").strip()[:800]
    context = _cv_context_for_ai(cv, max_chars=3800)

    user_prompt = (
        f"NOMBRE DEL NUEVO ENFOQUE: {clean_name}\n"
        + (f"OBJETIVO / DESCRIPCIÓN DADA POR EL USUARIO: {clean_goal}\n" if clean_goal else "")
        + "\nDevuelve JSON con este esquema exacto:\n"
        "{\n"
        '  "questions": [\n'
        "    {\n"
        '      "id": "q1",\n'
        '      "question": "Pregunta clara y directa en español",\n'
        '      "why": "Breve motivo (1 línea)",\n'
        '      "placeholder": "Ejemplo breve de respuesta",\n'
        '      "quickOptions": ["Opción 1", "Opción 2", "Opción 3"]\n'
        "    }\n"
        "  ]\n"
        "}\n\n"
        f"CURRÍCULUM ACTUAL:\n{context}"
    )
    started = time.time()
    parsed = chat_json(cfg, _ENFOQUE_QUESTIONS_SYSTEM, user_prompt, max_tokens=1100, retries=1)
    questions = _normalize_enfoque_questions(parsed, clean_name, clean_goal)
    status = discover(cfg)
    return {
        "ok": True,
        "model": resolve_model(cfg, status),
        "elapsedSec": round(time.time() - started, 1),
        "questions": questions,
    }


def _compact_cv_for_restructure(cv: dict[str, Any]) -> str:
    payload = {
        "personal": {
            "fullName": (cv.get("personal") or {}).get("fullName", ""),
            "headline": (cv.get("personal") or {}).get("headline", ""),
            "summary": (cv.get("personal") or {}).get("summary", ""),
        },
        "layout": {
            "template": (cv.get("layout") or {}).get("template", "auto"),
            "atsTemplate": (cv.get("layout") or {}).get("atsTemplate", "ats_classic"),
            "palette": (cv.get("layout") or {}).get("palette", "steel_cyan"),
        },
        "sections": [
            {
                "id": s.get("id"),
                "type": s.get("type"),
                "title": s.get("title"),
                "atsTitle": s.get("atsTitle"),
                "enabled": s.get("enabled", True),
                "zoneAffinity": s.get("zoneAffinity", "main"),
                "items": [
                    {
                        "id": it.get("id"),
                        "enabled": it.get("enabled", True),
                        "title": it.get("title", ""),
                        "subtitle": it.get("subtitle", ""),
                        "dates": it.get("dates", ""),
                        "location": it.get("location", ""),
                        "bullets": (it.get("bullets") or [])[:8],
                    }
                    for it in (s.get("items") or [])[:14]
                ],
            }
            for s in (cv.get("sections") or [])[:10]
        ],
        "skills": [
            {
                "id": sk.get("id"),
                "name": sk.get("name", ""),
                "category": sk.get("category", ""),
                "group": sk.get("group", "technical"),
                "enabled": sk.get("enabled", True),
                "showInVisual": sk.get("showInVisual", True),
                "showInAts": sk.get("showInAts", True),
            }
            for sk in (cv.get("skills") or [])[:45]
        ],
    }
    return json.dumps(payload, ensure_ascii=False)[:11000]


def _normalize_restructured_cv(
    parsed: Any,
    base_cv: dict[str, Any],
    enfoque_name: str,
) -> dict[str, Any]:
    from services import storage as storage_mod

    if not isinstance(parsed, dict):
        raise LocalAIError("SenseNova no devolvió un JSON estructurado válido.")

    base_personal = copy.deepcopy(base_cv.get("personal") or {})
    new_headline = str(parsed.get("headline") or "").strip()[:220]
    new_summary = str(parsed.get("summary") or "").strip()[:1600]
    if new_headline:
        base_personal["headline"] = new_headline
    if new_summary:
        base_personal["summary"] = new_summary

    # Map original sections and items by ID to preserve non-edited metadata (url, tags, etc.)
    orig_sections = copy.deepcopy(base_cv.get("sections") or [])
    orig_sec_by_id = {str(s.get("id")): s for s in orig_sections if s.get("id")}
    orig_item_by_id: dict[str, dict[str, Any]] = {}
    for s in orig_sections:
        for it in s.get("items") or []:
            if it.get("id"):
                orig_item_by_id[str(it["id"])] = it

    norm_sections: list[dict[str, Any]] = []
    seen_sec_ids: set[str] = set()
    raw_sections = parsed.get("sections") if isinstance(parsed.get("sections"), list) else []
    for s_idx, sec in enumerate(raw_sections):
        if not isinstance(sec, dict):
            continue
        sid = str(sec.get("id") or f"sec-ai-{s_idx+1}").strip()
        orig_sec = orig_sec_by_id.get(sid) or {}
        seen_sec_ids.add(sid)
        title = str(sec.get("title") or orig_sec.get("title") or "Sección").strip()[:120]
        ats_title = str(sec.get("atsTitle") or title).strip()[:120]
        zone = str(sec.get("zoneAffinity") or orig_sec.get("zoneAffinity") or "main").strip()
        if zone not in ("main", "flexible", "sidebar"):
            zone = "main"

        norm_items: list[dict[str, Any]] = []
        seen_item_ids: set[str] = set()
        for i_idx, it in enumerate(sec.get("items") or []):
            if not isinstance(it, dict):
                continue
            iid = str(it.get("id") or f"{sid}-item-{i_idx+1}").strip()
            orig_it = orig_item_by_id.get(iid) or {}
            seen_item_ids.add(iid)
            bullets_raw = it.get("bullets")
            if isinstance(bullets_raw, list):
                bullets = [str(b).strip()[:360] for b in bullets_raw if str(b).strip()][:10]
            else:
                bullets = list(orig_it.get("bullets") or [])
            item_title = str(it.get("title") or orig_it.get("title") or "").strip()[:180]
            if not item_title:
                continue
            norm_items.append({
                "id": iid,
                "enabled": it.get("enabled") is not False,
                "title": item_title,
                "subtitle": str(it.get("subtitle") if it.get("subtitle") is not None else orig_it.get("subtitle") or "").strip()[:180],
                "dates": str(orig_it.get("dates") or it.get("dates") or "").strip()[:90],
                "location": str(orig_it.get("location") or it.get("location") or "").strip()[:90],
                "url": str(orig_it.get("url") or it.get("url") or "").strip()[:240],
                "tags": list(orig_it.get("tags") or []),
                "bullets": bullets,
            })

        # Keep any original items omitted by AI as disabled so user never loses history in the editor
        for orig_it in orig_sec.get("items") or []:
            oid = str(orig_it.get("id") or "")
            if oid and oid not in seen_item_ids:
                kept = copy.deepcopy(orig_it)
                kept["enabled"] = False
                norm_items.append(kept)

        if not norm_items:
            continue
        norm_sections.append({
            "id": sid,
            "type": str(orig_sec.get("type") or sec.get("type") or "custom").strip(),
            "title": title,
            "atsTitle": ats_title,
            "enabled": sec.get("enabled") is not False,
            "zoneAffinity": zone,
            "items": norm_items,
        })

    # Keep omitted original sections as disabled so the enfoque remains editable
    for orig_sec in orig_sections:
        osid = str(orig_sec.get("id") or "")
        if osid and osid not in seen_sec_ids:
            kept_sec = copy.deepcopy(orig_sec)
            kept_sec["enabled"] = False
            norm_sections.append(kept_sec)

    if not norm_sections:
        norm_sections = orig_sections

    # Map skills preserving base metadata
    orig_skills = copy.deepcopy(base_cv.get("skills") or [])
    orig_sk_by_id = {str(sk.get("id")): sk for sk in orig_skills if sk.get("id")}
    orig_sk_by_name = {str(sk.get("name") or "").strip().lower(): sk for sk in orig_skills if sk.get("name")}
    norm_skills: list[dict[str, Any]] = []
    seen_sk_ids: set[str] = set()
    raw_skills = parsed.get("skills") if isinstance(parsed.get("skills"), list) else []
    for idx, sk in enumerate(raw_skills):
        if not isinstance(sk, dict):
            continue
        sk_id = str(sk.get("id") or "").strip()
        sk_name = str(sk.get("name") or "").strip()
        orig_sk = orig_sk_by_id.get(sk_id) or orig_sk_by_name.get(sk_name.lower())
        if orig_sk:
            merged = copy.deepcopy(orig_sk)
            sid_final = str(merged.get("id"))
            if sid_final in seen_sk_ids:
                continue
            seen_sk_ids.add(sid_final)
            if sk_name:
                merged["name"] = sk_name[:80]
            if sk.get("category"):
                merged["category"] = str(sk["category"]).strip()[:60]
            merged["enabled"] = sk.get("enabled") is not False
            merged["showInVisual"] = sk.get("showInVisual") is not False
            merged["showInAts"] = sk.get("showInAts") is not False
            norm_skills.append(merged)
        elif sk_name:
            sid_final = sk_id or f"sk-ai-{idx+1}"
            if sid_final in seen_sk_ids:
                continue
            seen_sk_ids.add(sid_final)
            grp = str(sk.get("group") or "technical").strip().lower()
            if grp not in ("technical", "soft", "language"):
                grp = "technical"
            norm_skills.append({
                "id": sid_final,
                "name": sk_name[:80],
                "atsName": sk_name[:80],
                "category": str(sk.get("category") or "Competencias").strip()[:60],
                "group": grp,
                "level": 80,
                "levelLabel": "Avanzado",
                "enabled": sk.get("enabled") is not False,
                "showInVisual": sk.get("showInVisual") is not False,
                "showInAts": sk.get("showInAts") is not False,
            })

    for orig_sk in orig_skills:
        oskid = str(orig_sk.get("id") or "")
        if oskid and oskid not in seen_sk_ids:
            kept_sk = copy.deepcopy(orig_sk)
            kept_sk["showInVisual"] = False
            kept_sk["showInAts"] = False
            norm_skills.append(kept_sk)

    if not norm_skills:
        norm_skills = orig_skills

    # Layout suggestions
    base_layout = copy.deepcopy(base_cv.get("layout") or {})
    raw_layout = parsed.get("layout") if isinstance(parsed.get("layout"), dict) else {}
    rec_tpl = str(raw_layout.get("template") or "").strip()
    rec_ats = str(raw_layout.get("atsTemplate") or "").strip()
    rec_pal = str(raw_layout.get("palette") or "").strip()
    rec_scale = str(raw_layout.get("fontScale") or "").strip()
    if rec_tpl in storage_mod.TEMPLATE_IDS:
        base_layout["template"] = rec_tpl
    if rec_ats in storage_mod.ATS_TEMPLATE_IDS:
        base_layout["atsTemplate"] = rec_ats
    if rec_pal in storage_mod.PALETTE_IDS:
        base_layout["palette"] = rec_pal
    if rec_scale in storage_mod.FONT_SCALE_IDS:
        base_layout["fontScale"] = rec_scale

    changes_raw = parsed.get("changesSummary") if isinstance(parsed.get("changesSummary"), list) else []
    changes = [str(c).strip()[:220] for c in changes_raw[:6] if str(c).strip()]
    rationale = str(parsed.get("rationale") or "").strip()[:500]
    if not changes:
        changes = [f"Titular, resumen, prioridades y diseño adaptados para «{enfoque_name}»."]

    return {
        "personal": base_personal,
        "sections": norm_sections,
        "skills": norm_skills,
        "layout": base_layout,
        "rationale": rationale,
        "changesSummary": changes,
    }


def restructure_cv_for_enfoque(
    cv: dict[str, Any],
    enfoque_name: str,
    target_goal: str,
    answers: list[dict[str, Any]],
    settings: Any,
) -> dict[str, Any]:
    """Reestructura el CV (titular, resumen, secciones, viñetas, habilidades y diseño) para un enfoque."""
    from services import storage as storage_mod

    cfg = normalize_settings(settings)
    clean_name = str(enfoque_name or "").strip()[:120] or "Nuevo Enfoque"
    clean_goal = str(target_goal or "").strip()[:800]

    answer_lines: list[str] = []
    for row in answers or []:
        if not isinstance(row, dict):
            continue
        q = str(row.get("question") or "").strip()[:260]
        a = str(row.get("answer") or "").strip()[:700]
        if q and a:
            answer_lines.append(f"- {q}\n  Respuesta: {a}")
    answers_block = "\n".join(answer_lines) if answer_lines else "Sin respuestas adicionales; optimiza según el nombre del enfoque."

    valid_templates = ", ".join(storage_mod.TEMPLATE_IDS)
    valid_ats = ", ".join(storage_mod.ATS_TEMPLATE_IDS)
    valid_palettes = ", ".join(storage_mod.PALETTE_IDS)

    user_prompt = (
        f"ENFOQUE OBJETIVO: {clean_name}\n"
        + (f"CONTEXTO / META: {clean_goal}\n" if clean_goal else "")
        + f"\nRESPUESTAS DEL USUARIO:\n{answers_block}\n\n"
        "Opciones válidas de diseño:\n"
        f"- template: {valid_templates}\n"
        f"- atsTemplate: {valid_ats}\n"
        f"- palette: {valid_palettes}\n"
        "- fontScale: compact, recommended, large\n\n"
        "Devuelve JSON con este esquema exacto:\n"
        "{\n"
        '  "headline": "Nuevo titular enfocado",\n'
        '  "summary": "Nuevo resumen profesional enfocado (3-5 líneas)",\n'
        '  "layout": {\n'
        '    "template": "id_valido",\n'
        '    "atsTemplate": "id_valido",\n'
        '    "palette": "id_valido",\n'
        '    "fontScale": "recommended"\n'
        "  },\n"
        '  "rationale": "Explicación breve de por qué elegiste esta estructura y diseño",\n'
        '  "changesSummary": ["Cambio clave 1", "Cambio clave 2", "Cambio clave 3"],\n'
        '  "sections": [\n'
        "    {\n"
        '      "id": "mismo_id_original",\n'
        '      "title": "Título sección",\n'
        '      "atsTitle": "Título ATS",\n'
        '      "enabled": true,\n'
        '      "zoneAffinity": "main",\n'
        '      "items": [\n'
        "        {\n"
        '          "id": "mismo_id_original",\n'
        '          "enabled": true,\n'
        '          "title": "Cargo o título",\n'
        '          "subtitle": "Empresa / Institución",\n'
        '          "bullets": ["viñeta real adaptada al enfoque"]\n'
        "        }\n"
        "      ]\n"
        "    }\n"
        "  ],\n"
        '  "skills": [\n'
        "    {\n"
        '      "id": "mismo_id_original",\n'
        '      "name": "Habilidad",\n'
        '      "category": "Categoría",\n'
        '      "enabled": true,\n'
        '      "showInVisual": true,\n'
        '      "showInAts": true\n'
        "    }\n"
        "  ]\n"
        "}\n\n"
        f"CV BASE ACTUAL (JSON):\n{_compact_cv_for_restructure(cv)}"
    )
    started = time.time()
    parsed = chat_json(cfg, _ENFOQUE_RESTRUCTURE_SYSTEM, user_prompt, max_tokens=5500, retries=1)
    restructured = _normalize_restructured_cv(parsed, cv, clean_name)
    status = discover(cfg)
    return {
        "ok": True,
        "model": resolve_model(cfg, status),
        "elapsedSec": round(time.time() - started, 1),
        "restructured": restructured,
    }


# ---------------------------------------------------------------------------
# Análisis Semántico ATS (Excluyentes vs Deseables) + Adaptación 1-Clic
# ---------------------------------------------------------------------------
_SEMANTIC_ATS_SYSTEM = (
    "Eres un motor experto de filtros ATS corporativos (Workday, Buk, Rankmi, Taleo) en Chile. "
    "Evalúas un currículum frente a una oferta laboral reconociendo sinónimos, equivalencias técnicas "
    "y nivel de ajuste real. Diferencias entre requisitos EXCLUYENTES y DESEABLES. "
    "Responde SIEMPRE en español de Chile/neutro y devuelve EXCLUSIVAMENTE JSON válido."
)

_ADAPT_OFFER_SYSTEM = (
    "Eres un consultor senior de empleabilidad y ATS en Chile. "
    "Tu trabajo es adaptar el currículum del postulante para una oferta laboral específica "
    "sin inventar experiencia, empresas, cargos ni títulos falsos. "
    "Puedes reescribir titular, resumen y hasta 4 viñetas existentes para incorporar naturalmente "
    "las palabras clave reales de la oferta que reflejen lo que el candidato sí ha hecho. "
    "Devuelve EXCLUSIVAMENTE JSON válido, sin markdown ni explicaciones."
)


def _clean_str_list(val: Any, limit: int = 12, max_len: int = 180) -> list[str]:
    if not isinstance(val, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in val:
        txt = str(item or "").strip()[:max_len]
        if txt and txt.lower() not in seen:
            seen.add(txt.lower())
            out.append(txt)
        if len(out) >= limit:
            break
    return out


def semantic_ats_analysis(
    resolved_cv: dict[str, Any],
    job_description: str,
    settings: Any = None,
) -> dict[str, Any]:
    """Evalúa semánticamente un CV contra una oferta (excluyentes, deseables y sinónimos)."""
    jd = (job_description or "").strip()[:6000]
    if len(jd) < 30:
        raise LocalAIError("Pega la descripción de la oferta laboral (o léela desde su URL) para el análisis semántico.")

    cfg = normalize_settings(settings or {})
    cv_text = _cv_context_for_ai(resolved_cv, max_chars=3800)

    user_prompt = (
        "Compara el CURRÍCULUM con la OFERTA LABORAL y clasifica el ajuste real.\n"
        "Devuelve JSON con este esquema exacto:\n"
        "{\n"
        '  "passProbability": 78,\n'
        '  "verdict": "Resumen corto de 1 línea sobre la probabilidad de pasar el filtro ATS",\n'
        '  "mustHaveMatched": ["requisito excluyente cubierto 1"],\n'
        '  "mustHaveMissing": ["requisito excluyente ausente 1"],\n'
        '  "niceToHaveMatched": ["requisito deseable cubierto 1"],\n'
        '  "niceToHaveMissing": ["requisito deseable ausente 1"],\n'
        '  "synonymsDetected": [{"cvTerm": "término en el CV", "jobTerm": "equivalente en la oferta"}],\n'
        '  "actionableTips": ["consejo concreto 1", "consejo concreto 2"]\n'
        "}\n\n"
        f"OFERTA LABORAL:\n{jd}\n\n"
        f"CURRÍCULUM ACTUAL:\n{cv_text}"
    )

    started = time.time()
    parsed = chat_json(cfg, _SEMANTIC_ATS_SYSTEM, user_prompt, max_tokens=1600, retries=1)
    try:
        prob = int(round(float(parsed.get("passProbability") or 0)))
    except (TypeError, ValueError):
        prob = 0
    prob = max(0, min(100, prob))

    syns: list[dict[str, str]] = []
    for row in (parsed.get("synonymsDetected") or [])[:8]:
        if isinstance(row, dict):
            c_t = str(row.get("cvTerm") or "").strip()[:90]
            j_t = str(row.get("jobTerm") or "").strip()[:90]
            if c_t and j_t:
                syns.append({"cvTerm": c_t, "jobTerm": j_t})

    return {
        "ok": True,
        "providerId": cfg["providerId"],
        "model": _DAILY_USAGE.get("lastModel") or cfg.get("model") or "",
        "elapsedSec": round(time.time() - started, 1),
        "analysis": {
            "passProbability": prob,
            "verdict": str(parsed.get("verdict") or "").strip()[:260],
            "mustHaveMatched": _clean_str_list(parsed.get("mustHaveMatched"), limit=10),
            "mustHaveMissing": _clean_str_list(parsed.get("mustHaveMissing"), limit=10),
            "niceToHaveMatched": _clean_str_list(parsed.get("niceToHaveMatched"), limit=10),
            "niceToHaveMissing": _clean_str_list(parsed.get("niceToHaveMissing"), limit=10),
            "synonymsDetected": syns,
            "actionableTips": _clean_str_list(parsed.get("actionableTips"), limit=4, max_len=240),
        },
    }


def _cv_with_ids_for_adapt(resolved_cv: dict[str, Any], max_chars: int = 4200) -> str:
    personal = resolved_cv.get("personal") or {}
    compact = {
        "headline": personal.get("headline", ""),
        "location": personal.get("location", ""),
        "summary": personal.get("summary", ""),
        "skills": [
            str(sk.get("name") or "")
            for sk in (resolved_cv.get("skills") or [])
            if isinstance(sk, dict) and sk.get("enabled") is not False and sk.get("name")
        ][:35],
        "sections": [
            {
                "id": sec.get("id", ""),
                "type": sec.get("type", ""),
                "title": sec.get("title", ""),
                "items": [
                    {
                        "id": it.get("id", ""),
                        "title": it.get("title", ""),
                        "subtitle": it.get("subtitle", ""),
                        "dates": it.get("dates", ""),
                        "bullets": [
                            {"index": idx, "text": str(b)}
                            for idx, b in enumerate(it.get("bullets") or [])
                        ][:6],
                    }
                    for it in (sec.get("items") or [])
                    if isinstance(it, dict) and it.get("enabled") is not False
                ][:8],
            }
            for sec in (resolved_cv.get("sections") or [])
            if isinstance(sec, dict) and sec.get("enabled") is not False
            and sec.get("type") in ("experience", "projects", "achievements", "custom")
        ][:5],
    }
    return json.dumps(compact, ensure_ascii=False)[:max_chars]


def adapt_cv_for_offer(
    resolved_cv: dict[str, Any],
    offer: dict[str, Any],
    settings: Any = None,
) -> dict[str, Any]:
    """Genera un parche no destructivo de adaptación del CV para una oferta específica."""
    from services.ats_analyzer import fetch_full_job_text

    cfg = normalize_settings(settings or {})
    offer_title = str(offer.get("title") or "").strip()[:180]
    offer_company = str(offer.get("company") or "").strip()[:140]
    offer_location = str(offer.get("location") or "").strip()[:120]
    offer_url = str(offer.get("url") or "").strip()[:500]
    offer_desc = str(offer.get("description") or offer.get("matchReason") or "").strip()

    fetched_full = False
    if len(offer_desc) < 200 and offer_url:
        fetched = fetch_full_job_text(offer_url)
        if fetched.get("ok") and fetched.get("text"):
            offer_desc = str(fetched["text"])
            fetched_full = True
            if not offer_title and fetched.get("title"):
                offer_title = str(fetched["title"])[:180]
            if not offer_company and fetched.get("company"):
                offer_company = str(fetched["company"])[:140]

    if not offer_title and not offer_desc:
        raise LocalAIError("Indica al menos el título, URL o descripción de la oferta para adaptar el CV.")

    cv_compact = _cv_with_ids_for_adapt(resolved_cv)
    offer_payload = {
        "title": offer_title,
        "company": offer_company,
        "location": offer_location,
        "url": offer_url,
        "description": offer_desc[:5000],
    }

    user_prompt = (
        "Adapta el CV actual para la oferta indicada sin inventar experiencia ni títulos.\n"
        "Devuelve JSON con este esquema exacto:\n"
        "{\n"
        '  "tailoredHeadline": "Titular profesional adaptado al cargo (máx. 150 caracteres)",\n'
        '  "tailoredSummary": "Resumen profesional adaptado de 2 a 4 líneas",\n'
        '  "keywordsToAdd": ["palabra clave real de la oferta 1", "palabra clave 2"],\n'
        '  "bulletRewrites": [\n'
        '    {\n'
        '      "sectionId": "id exacto de sección",\n'
        '      "itemId": "id exacto del ítem",\n'
        '      "bulletIndex": 0,\n'
        '      "original": "texto original de la viñeta",\n'
        '      "rewritten": "viñeta mejorada integrando palabras clave reales sin mentir"\n'
        '    }\n'
        '  ],\n'
        '  "bulletTips": ["sugerencia concreta 1", "sugerencia concreta 2"],\n'
        '  "estimatedAtsMatch": 85\n'
        "}\n\n"
        f"OFERTA OBJETIVO:\n{json.dumps(offer_payload, ensure_ascii=False, indent=2)}\n\n"
        f"CV ACTUAL CON IDs:\n{cv_compact}"
    )

    started = time.time()
    parsed = chat_json(cfg, _ADAPT_OFFER_SYSTEM, user_prompt, max_tokens=2200, retries=1)

    rewrites: list[dict[str, Any]] = []
    for rw in (parsed.get("bulletRewrites") or [])[:4]:
        if not isinstance(rw, dict):
            continue
        sec_id = str(rw.get("sectionId") or "").strip()
        item_id = str(rw.get("itemId") or "").strip()
        rewritten = str(rw.get("rewritten") or "").strip()[:360]
        if not (sec_id and item_id and rewritten):
            continue
        try:
            b_idx = int(rw.get("bulletIndex"))
        except (TypeError, ValueError):
            b_idx = 0
        rewrites.append({
            "sectionId": sec_id,
            "itemId": item_id,
            "bulletIndex": max(0, b_idx),
            "original": str(rw.get("original") or "").strip()[:360],
            "rewritten": rewritten,
        })

    try:
        est_match = int(round(float(parsed.get("estimatedAtsMatch") or 0)))
    except (TypeError, ValueError):
        est_match = 0
    est_match = max(0, min(100, est_match))

    return {
        "ok": True,
        "providerId": cfg["providerId"],
        "model": _DAILY_USAGE.get("lastModel") or cfg.get("model") or "",
        "elapsedSec": round(time.time() - started, 1),
        "fetchedFullOffer": fetched_full,
        "offerTitle": offer_title,
        "offerCompany": offer_company,
        "tailoredHeadline": str(parsed.get("tailoredHeadline") or "").strip()[:180],
        "tailoredSummary": str(parsed.get("tailoredSummary") or "").strip()[:900],
        "keywordsToAdd": _clean_str_list(parsed.get("keywordsToAdd"), limit=10, max_len=60),
        "bulletRewrites": rewrites,
        "bulletTips": _clean_str_list(parsed.get("bulletTips"), limit=5, max_len=240),
        "estimatedAtsMatch": est_match,
    }


def apply_adaptation_patch_to_master(
    master: dict[str, Any],
    preset_id: str | None,
    lang: str | None,
    patch: dict[str, Any],
) -> dict[str, Any]:
    """Clona `master` en memoria y aplica el parche adaptado sin modificar nunca el original ni el disco."""
    from services import storage as storage_mod

    cloned = copy.deepcopy(master)
    active_lang = (lang or cloned.get("activeLanguage") or "es").lower()
    target_preset_id = preset_id or cloned.get("activePresetId") or "preset-integral"

    resolved = storage_mod.resolve_cv(cloned, preset_id=target_preset_id, lang=active_lang)
    patched_sections = copy.deepcopy(resolved.get("sections") or [])
    patched_skills = copy.deepcopy(resolved.get("skills") or [])

    tailored_headline = str(patch.get("tailoredHeadline") or "").strip()[:180]
    tailored_summary = str(patch.get("tailoredSummary") or "").strip()[:1200]

    # 1. Aplicar reescrituras de viñetas sobre las secciones resueltas
    rewrites = patch.get("bulletRewrites") if isinstance(patch.get("bulletRewrites"), list) else []
    for rw in rewrites:
        if not isinstance(rw, dict):
            continue
        sec_id = str(rw.get("sectionId") or "").strip()
        item_id = str(rw.get("itemId") or "").strip()
        rewritten = str(rw.get("rewritten") or "").strip()[:360]
        orig_txt = str(rw.get("original") or "").strip()
        if not rewritten:
            continue
        try:
            b_idx = int(rw.get("bulletIndex"))
        except (TypeError, ValueError):
            b_idx = 0

        for sec in patched_sections:
            if sec.get("id") != sec_id:
                continue
            for item in sec.get("items") or []:
                if item.get("id") != item_id:
                    continue
                bullets = list(item.get("bullets") or [])
                if 0 <= b_idx < len(bullets):
                    bullets[b_idx] = rewritten
                elif orig_txt and orig_txt in bullets:
                    bullets[bullets.index(orig_txt)] = rewritten
                item["bullets"] = bullets

    # 2. Priorizar habilidades coincidentes con keywordsToAdd arriba (sin inventar habilidades falsas)
    kw_list = [str(k).strip().lower() for k in (patch.get("keywordsToAdd") or []) if str(k).strip()]
    if kw_list and patched_skills:
        def _skill_rank(sk: dict[str, Any]) -> tuple[int, int]:
            name_low = f"{sk.get('name', '')} {sk.get('atsName', '')} {sk.get('category', '')}".lower()
            hits = sum(1 for kw in kw_list if kw in name_low)
            return (0 if hits > 0 else 1, -hits)
        patched_skills.sort(key=_skill_rank)

    # 3. Escribir en el preset clonado como independiente para garantizar que resolve_cv tome el parche intacto
    cloned.setdefault("personal", {})
    if tailored_headline:
        cloned["personal"]["headline"] = tailored_headline
    if tailored_summary:
        cloned["personal"]["summary"] = tailored_summary

    presets = cloned.get("presets") or []
    preset = next((p for p in presets if p.get("id") == target_preset_id), None)
    if preset is None and presets:
        preset = presets[0]
    if isinstance(preset, dict):
        ov = preset.setdefault("overrides", {})
        ov["independent"] = True
        p_ov = copy.deepcopy(resolved.get("personal") or {})
        if tailored_headline:
            p_ov["headline"] = tailored_headline
            ov["headline"] = tailored_headline
        if tailored_summary:
            p_ov["summary"] = tailored_summary
            ov["summary"] = tailored_summary
        ov["personal"] = p_ov
        ov["sections"] = patched_sections
        ov["skills"] = patched_skills

    # Sincronizar también secciones compartidas en cloned["sections"] si fueron reescritas
    patched_by_id = {s.get("id"): s for s in patched_sections if s.get("id")}
    for bsec in cloned.get("sections") or []:
        if bsec.get("sharedAcrossPresets") is True and bsec.get("id") in patched_by_id:
            bsec["items"] = copy.deepcopy(patched_by_id[bsec["id"]].get("items") or [])

    return cloned
