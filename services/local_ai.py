"""Puente de IA (SenseNova + OpenAI-compatible): descubrimiento, chat JSON,
traducción ES→EN, sugerencias y construcción de CV desde PDF/Word.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import io
import ipaddress
import json
import os
import re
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


def get_access_tier_status() -> dict[str, Any]:
    """Describe el nivel de acceso activo sin exponer nunca los valores de las claves."""
    has_sensenova = bool(_load_dotenv_key("SENSENOVA_API_KEY"))
    has_gemini = bool(_load_dotenv_key("GEMINI_API_KEY"))
    has_tavily = bool(_load_dotenv_key("TAVILY_API_KEY"))
    has_pin = bool(_load_dotenv_key("JOB_SEARCH_PASSWORD"))
    has_job_search = has_gemini and has_tavily and has_pin
    if has_sensenova and has_job_search:
        tier = "tier1"
    elif has_sensenova:
        tier = "tier2"
    else:
        tier = "tier3"
    return {
        "tier": tier,
        "hasSenseNova": has_sensenova,
        "hasJobSearch": has_job_search,
    }


DEFAULT_SENSENOVA_KEY = ""

DEFAULT_ENDPOINTS: dict[str, str] = {
    "sensenova": "https://token.sensenova.ai/v1",
    "custom": "http://127.0.0.1:8000/v1",
}

PROVIDER_DEFS: list[dict[str, str]] = [
    {"id": "sensenova", "label": "SenseNova API", "kind": "openai"},
    {"id": "custom", "label": "Servidor OpenAI-compatible", "kind": "openai"},
]

ALLOWED_CLOUD_HOSTS = {"token.sensenova.ai", "token.sensenova.cn"}

HINT = (
    "SenseNova usa https://token.sensenova.ai/v1 con tu API Key. "
    "Pulsa ↻ junto al selector de modelo para consultar la lista viva de modelos disponibles."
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
    default_store: dict[str, Any] = {"date": today, "sensenova": {}, "gemini": {}}
    if not path.is_file():
        return default_store
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("date") != today:
            return default_store
        data.setdefault("sensenova", {})
        data.setdefault("gemini", {})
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
        })
    store = _load_usage_store()
    sn = store.get("sensenova") or {}
    if sn:
        _DAILY_USAGE["requests"] = max(int(_DAILY_USAGE["requests"]), int(sn.get("requests") or 0))
        _DAILY_USAGE["tokens"] = max(int(_DAILY_USAGE["tokens"]), int(sn.get("tokens") or 0))
        _DAILY_USAGE["quotaExhausted"] = bool(sn.get("quotaExhausted"))
        if sn.get("lastModel"):
            _DAILY_USAGE["lastModel"] = str(sn["lastModel"])


def _record_usage(tokens: int = 0, *, model: str = "", exhausted: bool = False) -> None:
    _sync_daily_usage_day()
    _DAILY_USAGE["requests"] = int(_DAILY_USAGE["requests"]) + 1
    _DAILY_USAGE["tokens"] = int(_DAILY_USAGE["tokens"]) + max(0, int(tokens or 0))
    if model:
        _DAILY_USAGE["lastModel"] = model
    if exhausted:
        _DAILY_USAGE["quotaExhausted"] = True
    store = _load_usage_store()
    store["sensenova"] = {
        "requests": _DAILY_USAGE["requests"],
        "tokens": _DAILY_USAGE["tokens"],
        "quotaExhausted": _DAILY_USAGE["quotaExhausted"],
        "lastModel": _DAILY_USAGE["lastModel"],
    }
    _save_usage_store(store)


def get_usage_stats() -> dict[str, Any]:
    _sync_daily_usage_day()
    used = int(_DAILY_USAGE["requests"])
    exhausted = bool(_DAILY_USAGE["quotaExhausted"])
    remaining = 0 if exhausted else max(0, SENSENOVA_DAILY_LIMIT - used)
    out = dict(_DAILY_USAGE)
    out["dailyLimit"] = SENSENOVA_DAILY_LIMIT
    out["remaining"] = remaining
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
    """Valida que el endpoint de IA sea local o un host SenseNova permitido."""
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
            "Por seguridad solo se permiten SenseNova (token.sensenova.ai) o servidores locales "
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
    if provider_id == "sensenova" and not api_key:
        api_key = get_sensenova_key() or DEFAULT_SENSENOVA_KEY
    try:
        timeout = float(data.get("timeoutSec") or 120)
    except (TypeError, ValueError):
        timeout = 120.0
    try:
        temperature = float(data.get("temperature") if data.get("temperature") is not None else 0.2)
    except (TypeError, ValueError):
        temperature = 0.2
    return {
        "providerId": provider_id,
        "model": str(data.get("model") or "").strip() or ("sensenova-6.8-flash" if provider_id == "sensenova" else ""),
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


def _auth_headers(api_key: str) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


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
            headers=_auth_headers(api_key),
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
    models: list[dict[str, Any]] = []
    for item in payload.get("data") or []:
        if not isinstance(item, dict):
            continue
        name = item.get("id")
        if name:
            models.append({"id": str(name), "label": str(name), "sizeLabel": "", "params": "", "capabilities": []})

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
                cfg["apiKey"] if pid == cfg["providerId"] else ((get_sensenova_key() or DEFAULT_SENSENOVA_KEY) if pid == "sensenova" else ""),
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


def chat(
    settings: Any,
    messages: list[dict[str, str]],
    *,
    json_mode: bool = False,
    max_tokens: int = 1600,
) -> str:
    """Envía una conversación al modelo configurado y devuelve el texto de respuesta."""
    cfg = normalize_settings(settings)
    status = None
    if not cfg["model"]:
        status = discover(cfg)
    model = resolve_model(cfg, status)
    if not model:
        raise LocalAIError(
            "No hay ningún modelo de IA seleccionado. Abre Diseño → IA / SenseNova, elige un modelo y reinténtalo."
        )
    endpoint = validate_endpoint(endpoint_for(cfg))
    timeout = _request_timeout(cfg)
    headers = _auth_headers(cfg.get("apiKey", ""))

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
                _record_usage(0, model=model, exhausted=True)
                raise LocalAIError(
                    "SenseNova devolvió HTTP 429: cuota temporal o diaria alcanzada. "
                    "Prueba otro modelo con ↻ o espera al reinicio de la ventana."
                )
            if resp.status_code >= 400:
                raise LocalAIError(_http_detail(resp, _provider_def(cfg["providerId"])["label"]))
            payload = resp.json()
            usage = payload.get("usage") or {}
            _record_usage(int(usage.get("total_tokens") or 0), model=model)
            choices = payload.get("choices") or []
            if not choices:
                raise LocalAIError("La respuesta del modelo no trae 'choices'. Comprueba el endpoint configurado.")
            choice0 = choices[0] or {}
            msg = choice0.get("message") or {}
            content = msg.get("content")
            if content:
                return str(content)
            if choice0.get("finish_reason") == "length" and cur_max_tokens < 12000:
                cur_max_tokens = 12000
                continue
            if choice0.get("finish_reason") == "length":
                raise LocalAIError(
                    "El modelo consumió todo el presupuesto de tokens en razonamiento interno antes de emitir la respuesta."
                )
            raise LocalAIError("El modelo respondió vacío. Revisa el modelo elegido.")
        raise LocalAIError("El modelo respondió vacío. Revisa el modelo elegido.")
    except requests.RequestException as exc:
        raise LocalAIError(_friendly_conn_error(exc, endpoint)) from exc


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
    "Eres un traductor profesional español→inglés especializado en currículums de ingeniería "
    "y diseño industrial. Responde ÚNICAMENTE con la traducción pedida, sin comillas, sin "
    "etiquetas y sin comentarios. Mantén nombres propios, empresas, siglas y URLs."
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
    "Eres un reclutador senior y consultor de CV especializado en perfiles de ingeniería, "
    "diseño industrial, manufactura (DFM, chapa metálica) y automatización CAD / desarrollo "
    "full-stack. Analizas el currículum y entregas sugerencias concretas, honestas y accionables. "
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
        f"máximo 6 keyword_gaps. Prioriza postulaciones de manufactura/ingeniería y usa el "
        f"contenido real del CV.\n"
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
                "name": "Perfil Importado (Base)",
                "description": "Currículum construido automáticamente desde PDF / Word con SenseNova.",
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
