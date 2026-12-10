"""Motor de Mapeo Laboral (Chile) con Gemini y búsqueda web en portales chilenos."""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import html
import json
import math
import re
import time
import unicodedata
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import requests

from services.local_ai import (
    _cv_context_for_ai,
    _load_dotenv_key,
    _load_usage_store,
    _save_usage_store,
    chat as ai_chat,
    normalize_settings as normalize_ai_settings,
    parse_json_object,
)

DEFAULT_GEMINI_KEY = ""
DEFAULT_TAVILY_KEY = ""
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
JOB_SEARCH_PASSWORD = ""


def _get_gemini_key() -> str:
    return (_load_dotenv_key("GEMINI_API_KEY") or DEFAULT_GEMINI_KEY).strip()


def _get_tavily_key() -> str:
    return (_load_dotenv_key("TAVILY_API_KEY") or DEFAULT_TAVILY_KEY).strip()


def is_job_search_configured() -> bool:
    """True si este equipo tiene configurada una clave Gemini (activador Full o BYOK)."""
    return bool(_get_gemini_key())

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
_MODEL_CACHE_TTL = 300.0
_GEMINI_MODEL_CACHE: tuple[float, list[dict[str, str]]] | None = None

_GEMINI_FREE_DAILY_LIMITS: dict[str, int] = {
    "gemini-3.5-flash-lite": 500,
    "gemini-3.1-flash-lite": 500,
    "gemini-3.5-flash": 20,
    "gemini-3.8-flash": 20,
    "gemini-4-hydrogen": 20,
}

_FALLBACK_GEMINI_MODELS: list[dict[str, str]] = [
    {"id": "gemini-3.5-flash-lite", "label": "Gemini 3.5 Flash Lite (Recomendado · ahorro cuota)"},
    {"id": "gemini-3.1-flash-lite", "label": "Gemini 3.1 Flash Lite"},
    {"id": "gemini-3.5-flash", "label": "Gemini 3.5 Flash"},
    {"id": "gemini-3.8-flash", "label": "Gemini 3.8 Flash"},
    {"id": "gemini-4-hydrogen", "label": "Gemini 4 Hydrogen"},
]

_FREE_GEMINI_IDS = [m["id"] for m in _FALLBACK_GEMINI_MODELS]
_MODEL_PRIORITY = list(_FREE_GEMINI_IDS)

CHILE_PORTAL_DOMAINS: list[tuple[str, str]] = [
    ("chiletrabajos.cl", "ChileTrabajos"),
    ("trabajando.cl", "Trabajando.cl"),
    ("laborum.cl", "Laborum"),
    ("computrabajo.com", "Computrabajo"),
    ("bne.gob.cl", "BNE"),
    ("bne.cl", "BNE"),
    ("getonbrd.com", "Get on Board"),
    ("linkedin.com/jobs", "LinkedIn"),
    ("indeed.com", "Indeed"),
    ("airavirtual.com", "AIRA"),
    ("myworkdayjobs.com", "Workday"),
    ("buk.cl", "Buk"),
    ("rankmi.com", "Rankmi"),
]

_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/128.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-CL,es;q=0.9,en;q=0.8",
}

_NOMINATIM_HEADERS = {
    "User-Agent": "CVStudioChileJobMapper/1.0 (local-desktop-app)",
    "Accept-Language": "es-CL,es;q=0.9",
}

_GEOCODE_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_GEOCODE_CACHE_TTL = 900.0
_KEYWORD_CACHE: dict[str, tuple[float, list[str]]] = {}
_KEYWORD_CACHE_TTL = 1800.0

# Coordenadas de referencia (centro aproximado) de comunas y ciudades frecuentes en Chile
_CHILE_COMUNA_COORDS: dict[str, tuple[float, float]] = {
    "santiago": (-33.4489, -70.6693),
    "santiago centro": (-33.4489, -70.6693),
    "providencia": (-33.4314, -70.6093),
    "las condes": (-33.4103, -70.5673),
    "vitacura": (-33.3833, -70.5767),
    "lo barnechea": (-33.3522, -70.5172),
    "nunoa": (-33.4569, -70.5978),
    "la reina": (-33.4461, -70.5389),
    "macul": (-33.4892, -70.5994),
    "penalolen": (-33.4864, -70.5333),
    "la florida": (-33.5228, -70.5983),
    "puente alto": (-33.6117, -70.5758),
    "maipu": (-33.5100, -70.7575),
    "pudahuel": (-33.4419, -70.7689),
    "enea": (-33.4335, -70.7795),
    "quilicura": (-33.3647, -70.7289),
    "renca": (-33.4044, -70.7297),
    "huechuraba": (-33.3742, -70.6383),
    "conchali": (-33.3853, -70.6744),
    "independencia": (-33.4167, -70.6667),
    "recoleta": (-33.4050, -70.6417),
    "estacion central": (-33.4606, -70.6992),
    "quinta normal": (-33.4317, -70.6989),
    "lo prado": (-33.4439, -70.7253),
    "cerro navia": (-33.4219, -70.7397),
    "cerrillos": (-33.4958, -70.7136),
    "pedro aguirre cerda": (-33.4914, -70.6761),
    "lo espejo": (-33.5214, -70.6869),
    "san miguel": (-33.4983, -70.6514),
    "san joaquin": (-33.4931, -70.6292),
    "la cisterna": (-33.5336, -70.6633),
    "el bosque": (-33.5625, -70.6750),
    "la granja": (-33.5364, -70.6203),
    "san ramon": (-33.5419, -70.6425),
    "la pintana": (-33.5833, -70.6333),
    "san bernardo": (-33.5922, -70.6997),
    "lampa": (-33.2856, -70.8758),
    "colina": (-33.2000, -70.6750),
    "padre hurtado": (-33.5750, -70.8000),
    "valparaiso": (-33.0472, -71.6127),
    "vina del mar": (-33.0153, -71.5500),
    "quilpue": (-33.0475, -71.4425),
    "concon": (-32.9250, -71.5194),
    "concepcion": (-36.8201, -73.0444),
    "talcahuano": (-36.7249, -73.1168),
    "antofagasta": (-23.6509, -70.3975),
    "calama": (-22.4567, -68.9237),
    "temuco": (-38.7359, -72.5904),
    "rancagua": (-34.1708, -70.7444),
    "talca": (-35.4264, -71.6554),
    "la serena": (-29.9027, -71.2519),
    "coquimbo": (-29.9533, -71.3395),
    "puerto montt": (-41.4693, -72.9424),
    "valdivia": (-39.8142, -73.2459),
    "chillan": (-36.6066, -72.1034),
    "osorno": (-40.5739, -73.1335),
    "iquique": (-20.2307, -70.1357),
    "arica": (-18.4783, -70.3126),
    "copiapo": (-27.3668, -70.3322),
    "villarrica": (-39.2857, -72.2279),
    "pucon": (-39.2822, -71.9543),
    "puerto varas": (-41.3195, -72.9854),
    "los angeles": (-37.4689, -72.3527),
    "curico": (-34.9828, -71.2394),
    "linares": (-35.8454, -71.5979),
    "castro": (-42.4824, -73.7643),
    "ancud": (-41.8697, -73.8203),
    "punta arenas": (-53.1638, -70.9171),
    "coyhaique": (-45.5752, -72.0662),
    "ovalle": (-30.6011, -71.1995),
    "quillota": (-32.8833, -71.2489),
    "san antonio": (-33.5933, -71.6075),
    "san felipe": (-32.7498, -70.7258),
    "los andes": (-32.8337, -70.5983),
    "coronel": (-37.0167, -73.1333),
    "san pedro de la paz": (-36.8408, -73.1031),
    "chiguayante": (-36.9256, -73.0283),
    "talagante": (-33.6639, -70.9272),
    "penaflor": (-33.6061, -70.8764),
    "buin": (-33.7333, -70.7500),
    "melipilla": (-33.6891, -71.2153),
    "angol": (-37.7989, -72.7086),
    "victoria": (-38.2333, -72.3333),
    "lautaro": (-38.5333, -72.4333),
    "constitucion": (-35.3333, -72.4167),
    "cauquenes": (-35.9667, -72.3167),
    "san javier": (-35.5950, -71.7350),
    "molina": (-35.1167, -71.2833),
    "vallenar": (-28.5762, -70.7594),
}


def estimate_travel_minutes_bounds(km: float, transport_mode: str = "transit") -> tuple[int, int]:
    dist = max(0.5, float(km))
    mode = "car" if str(transport_mode or "").strip().lower() in ("car", "auto") else "transit"
    if mode == "car":
        min_m = max(5, round(dist * 1.8))
        max_m = max(min_m + 5, round(dist * 3.0))
    else:
        min_m = max(8, round(dist * 3.0))
        max_m = max(min_m + 8, round(dist * 4.8))
    return (int(min_m), int(max_m))


def _norm_place_text(value: str) -> str:
    txt = unicodedata.normalize("NFKD", str(value or ""))
    txt = "".join(ch for ch in txt if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", txt).strip().lower()


def _format_duration_token(minutes: int) -> str:
    mins = max(1, int(round(minutes)))
    if mins < 60:
        return f"{mins}m"
    hours, rem = divmod(mins, 60)
    return f"{hours}h" if rem == 0 else f"{hours}h {rem:02d}m"


def estimate_travel_time_range(km: float, transport_mode: str = "transit") -> str:
    """Devuelve rango compacto de tiempo de viaje estimado (ej. '1h–1h 36m' o '25–40 min')."""
    min_m, max_m = estimate_travel_minutes_bounds(km, transport_mode)

    if max_m < 60:
        return f"{min_m}–{max_m} min"
    return f"{_format_duration_token(min_m)}–{_format_duration_token(max_m)}"


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _format_nominatim_label(item: dict[str, Any]) -> str:
    addr = item.get("address") or {}
    road = addr.get("road") or addr.get("pedestrian") or ""
    num = addr.get("house_number") or ""
    street = f"{road} {num}".strip() if road else ""
    comuna = (
        addr.get("suburb")
        or addr.get("city_district")
        or addr.get("town")
        or addr.get("city")
        or addr.get("municipality")
        or ""
    )
    region = addr.get("state") or ""
    parts = [p for p in (street, comuna, region) if p]
    if parts:
        return ", ".join(dict.fromkeys(parts))
    return str(item.get("display_name") or "").strip()[:140]


def geocode_address_chile(query: str, limit: int = 5) -> list[dict[str, Any]]:
    """Autocomplete / geocodificación tolerante a errores tipográficos vía OSM Nominatim (Chile)."""
    clean = re.sub(r"\s+", " ", str(query or "")).strip()
    if len(clean) < 3:
        return []
    cache_key = f"{clean.lower()}|{limit}"
    now = time.time()
    cached = _GEOCODE_CACHE.get(cache_key)
    if cached and now - cached[0] < _GEOCODE_CACHE_TTL:
        return list(cached[1])

    try:
        resp = requests.get(
            "https://nominatim.openstreetmap.org/search",
            params={
                "q": clean,
                "countrycodes": "cl",
                "format": "jsonv2",
                "addressdetails": 1,
                "limit": max(1, min(8, int(limit))),
            },
            headers=_NOMINATIM_HEADERS,
            timeout=6,
        )
        if resp.status_code >= 400:
            return []
        rows = resp.json() if isinstance(resp.json(), list) else []
    except (requests.RequestException, ValueError):
        return []

    results: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            lat = float(row.get("lat"))
            lon = float(row.get("lon"))
        except (TypeError, ValueError):
            continue
        label = _format_nominatim_label(row)
        if not label or label.lower() in seen:
            continue
        seen.add(label.lower())
        results.append(
            {
                "label": label,
                "displayName": str(row.get("display_name") or label)[:180],
                "lat": round(lat, 6),
                "lon": round(lon, 6),
            }
        )
    _GEOCODE_CACHE[cache_key] = (now, results)
    return results


def _resolve_location_coords(text: str) -> tuple[float, float] | None:
    norm = _norm_place_text(text)
    if not norm:
        return None
    # Buscar primero coincidencia directa en comunas/ciudades conocidas (más específico primero)
    for key in sorted(_CHILE_COMUNA_COORDS.keys(), key=len, reverse=True):
        if re.search(rf"(?:^|[\s,/-]){re.escape(key)}(?:$|[\s,/-])", norm):
            return _CHILE_COMUNA_COORDS[key]
    hits = geocode_address_chile(text, limit=1)
    if hits:
        return (float(hits[0]["lat"]), float(hits[0]["lon"]))
    return None


class JobSearchError(RuntimeError):
    """Error controlado al consultar modelos o ejecutar el buscador de empleo."""


def verify_job_search_password(pin: Any) -> bool:
    """Valida el PIN de acceso al buscador laboral en tiempo constante."""
    provided = str(pin or "").strip()
    expected = str(_load_dotenv_key("JOB_SEARCH_PASSWORD") or JOB_SEARCH_PASSWORD or "").strip()
    if not provided or not expected:
        return False
    return hmac.compare_digest(provided, expected)


def _model_sort_key(model_id: str) -> tuple[int, str]:
    try:
        return (_MODEL_PRIORITY.index(model_id), model_id)
    except ValueError:
        return (len(_MODEL_PRIORITY), model_id)


def list_gemini_models(force_refresh: bool = False) -> list[dict[str, str]]:
    """Lista los 5 modelos Gemini gratuitos compatibles con generateContent."""
    global _GEMINI_MODEL_CACHE
    now = time.time()
    if not force_refresh and _GEMINI_MODEL_CACHE and now - _GEMINI_MODEL_CACHE[0] < _MODEL_CACHE_TTL:
        return list(_GEMINI_MODEL_CACHE[1])

    key = _load_dotenv_key("GEMINI_API_KEY") or DEFAULT_GEMINI_KEY
    try:
        resp = requests.get(
            f"{GEMINI_API_BASE}/models",
            params={"key": key},
            timeout=12,
        )
        if resp.status_code >= 400:
            return list(_FALLBACK_GEMINI_MODELS)
        raw_models = resp.json().get("models") or []
    except Exception:
        return list(_FALLBACK_GEMINI_MODELS)

    available_ids: set[str] = set()
    display_map: dict[str, str] = {}
    for item in raw_models:
        if not isinstance(item, dict):
            continue
        methods = item.get("supportedGenerationMethods") or []
        if "generateContent" not in methods:
            continue
        model_id = str(item.get("name") or "").removeprefix("models/").strip()
        if model_id in _FREE_GEMINI_IDS:
            available_ids.add(model_id)
            display_map[model_id] = str(item.get("displayName") or model_id).strip()

    filtered: list[dict[str, str]] = []
    for fallback in _FALLBACK_GEMINI_MODELS:
        mid = fallback["id"]
        if available_ids and mid not in available_ids:
            continue
        label = display_map.get(mid) or fallback["label"]
        if mid == DEFAULT_GEMINI_MODEL and "ahorro" not in label.lower():
            label = f"{label} (Recomendado · ahorro cuota)"
        filtered.append({"id": mid, "label": label})

    if not filtered:
        return list(_FALLBACK_GEMINI_MODELS)

    _GEMINI_MODEL_CACHE = (now, filtered)
    return list(filtered)


def _record_gemini_usage(model_id: str, *, exhausted: bool = False) -> None:
    model = _clean_gemini_model(model_id)
    store = _load_usage_store()
    gem = store.setdefault("gemini", {})
    cur = gem.get(model) if isinstance(gem.get(model), dict) else {}
    used = int(cur.get("requests") or 0) + 1
    gem[model] = {
        "requests": used,
        "quotaExhausted": bool(cur.get("quotaExhausted")) or exhausted,
    }
    _save_usage_store(store)


def get_gemini_usage_stats() -> dict[str, Any]:
    """Devuelve usos diarios usados y restantes por cada modelo Gemini gratuito."""
    store = _load_usage_store()
    gem = store.get("gemini") or {}
    models_usage: dict[str, dict[str, Any]] = {}
    for mid in _FREE_GEMINI_IDS:
        limit = _GEMINI_FREE_DAILY_LIMITS.get(mid, 250)
        entry = gem.get(mid) if isinstance(gem.get(mid), dict) else {}
        used = int(entry.get("requests") or 0)
        exhausted = bool(entry.get("quotaExhausted"))
        remaining = 0 if exhausted else max(0, limit - used)
        models_usage[mid] = {
            "used": used,
            "dailyLimit": limit,
            "remaining": remaining,
            "exhausted": exhausted,
            "date": store.get("date"),
        }
    return {"date": store.get("date"), "models": models_usage}


def _clean_gemini_model(model_id: Any) -> str:
    candidate = str(model_id or "").strip().removeprefix("models/")
    if candidate not in _FREE_GEMINI_IDS:
        return DEFAULT_GEMINI_MODEL
    return candidate


_GENERIC_ROLE_WORDS = {
    "area", "nivel", "senior", "junior", "jefe", "jefa", "para", "chile",
    "proyecto", "proyectos", "gestion", "encargado", "encargada", "analista",
    "especialista", "consultor", "consultora", "coordinador", "coordinadora",
    "asistente", "auxiliar", "tecnico", "tecnica", "profesional", "colaborador",
    "colaboradora", "ingeniero", "ingeniera", "operador", "operadora", "general",
}


def _expand_search_terms(seed_terms: list[str], limit: int = 8) -> list[str]:
    """Expande etiquetas con variantes masculinas/sin tilde y palabras raíz para maximizar cobertura."""
    expanded: list[str] = []
    seen_low: set[str] = set()

    def _add(term: str) -> None:
        cleaned = re.sub(r"\s+", " ", str(term or "")).strip()
        if not cleaned or len(cleaned) < 2:
            return
        low = cleaned.lower()
        if low not in seen_low:
            seen_low.add(low)
            expanded.append(cleaned)

    for raw in seed_terms:
        _add(raw)

    for raw in list(expanded):
        norm = _norm_place_text(raw)
        if norm != raw.lower():
            _add(norm)
        words = raw.split()
        if len(words) == 1 and len(norm) >= 6 and norm.endswith("a"):
            _add(norm[:-1] + "o")
        for tok in words:
            tok_norm = _norm_place_text(tok)
            if tok.isupper() and len(tok) >= 2 and tok.isalpha():
                _add(tok)
            elif len(tok_norm) >= 6 and tok_norm not in _GENERIC_ROLE_WORDS:
                _add(tok_norm)
                if tok_norm.endswith("a") and not tok_norm.endswith("ista"):
                    _add(tok_norm[:-1] + "o")

    return expanded[:limit]


def extract_cv_search_profile(
    resolved_cv: dict[str, Any],
    filters: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Extrae parámetros y consultas de búsqueda desde el enfoque de CV activo."""
    flt = filters or {}
    personal = resolved_cv.get("personal") or {}
    headline = str(personal.get("headline") or "").strip()
    summary = str(personal.get("summary") or "").strip()
    location = str(personal.get("location") or "").strip()

    skills: list[str] = []
    for sk in resolved_cv.get("skills") or []:
        if not isinstance(sk, dict) or sk.get("enabled") is False:
            continue
        name = str(sk.get("name") or sk.get("atsName") or "").strip()
        if name and name not in skills:
            skills.append(name)

    recent_roles: list[str] = []
    for sec in resolved_cv.get("sections") or []:
        if not isinstance(sec, dict):
            continue
        sec_title = str(sec.get("title") or sec.get("atsTitle") or "").lower()
        if any(k in sec_title for k in ("experien", "proyec", "laboral", "work")):
            for item in sec.get("items") or []:
                if not isinstance(item, dict):
                    continue
                role = str(item.get("title") or "").strip()
                if role and role not in recent_roles:
                    recent_roles.append(role)

    # Tomar palabras clave principales del titular y habilidades
    headline_clean = re.sub(r"[|•·/]+", " ", headline).strip()
    headline_parts = [p.strip() for p in re.split(r"[|•·/,-]+", headline) if p.strip()]
    primary_role = headline_parts[0] if headline_parts else (recent_roles[0] if recent_roles else "Especialista Técnico")
    if len(primary_role) > 55:
        primary_role = " ".join(primary_role.split()[:6])

    top_skills = skills[:4]
    raw_kw_list = flt.get("keywords")
    kw_list = [str(k).strip() for k in raw_kw_list if str(k).strip()] if isinstance(raw_kw_list, list) else []
    extra_kw = str(flt.get("extraKeywords") or "").strip()
    modality = str(flt.get("modality") or "cualquiera").strip().lower()
    address = str(flt.get("homeAddress") or "").strip()

    city_hint = "Santiago Chile"
    if address:
        city_hint = f"{address} Chile"
    elif location and "chile" in location.lower():
        city_hint = location

    mod_hint = ""
    if modality == "remoto":
        mod_hint = "remoto"
    elif modality == "hibrido":
        mod_hint = "híbrido"
    elif modality == "presencial":
        mod_hint = "presencial"

    skill_pair = " ".join(top_skills[:2])
    kw_hint = extra_kw or (" ".join(kw_list[:3]) if kw_list else "")
    queries: list[str] = []

    q1 = f'empleo "{primary_role}" {skill_pair} {city_hint} {mod_hint}'.strip()
    queries.append(" ".join(q1.split()))

    q2_sites = "site:chiletrabajos.cl OR site:trabajando.cl OR site:laborum.cl OR site:bne.cl"
    q2 = f'({q2_sites}) {primary_role} {kw_hint or (top_skills[0] if top_skills else "")}'.strip()
    queries.append(" ".join(q2.split()))

    q3_sites = "site:cl.computrabajo.com OR site:getonbrd.com OR site:cl.linkedin.com/jobs OR site:cl.indeed.com"
    role_alt = recent_roles[0] if recent_roles else primary_role
    q3 = f'({q3_sites}) {role_alt} {skill_pair} {mod_hint}'.strip()
    queries.append(" ".join(q3.split()))

    if kw_hint:
        q4 = f'trabajo {kw_hint} Chile {mod_hint}'.strip()
        queries.append(" ".join(q4.split()))

    # Incluir también términos núcleo (p. ej. siglas o sustantivos clave) si las etiquetas son muy específicas
    core_acronyms: list[str] = []
    for raw_kw in kw_list[:5]:
        for tok in raw_kw.split():
            if len(tok) >= 2 and tok.isupper() and tok.isalpha():
                core_acronyms.append(tok)

    seed_terms = kw_list[:5] + [
        extra_kw,
        primary_role,
        " ".join(primary_role.split()[:2]),
        *core_acronyms[:2],
        top_skills[0] if top_skills else "",
        recent_roles[0] if recent_roles else "",
    ]
    short_terms = _expand_search_terms(seed_terms, limit=8)

    return {
        "primaryRole": primary_role,
        "headline": headline_clean,
        "topSkills": top_skills,
        "recentRoles": recent_roles[:3],
        "cityHint": city_hint,
        "summaryExcerpt": summary[:240],
        "queries": queries[:4],
        "portalTerms": short_terms,
        "keywords": kw_list or short_terms[:5],
    }


def generate_cv_keywords_with_ai(
    resolved_cv: dict[str, Any],
    ai_settings: Any = None,
    *,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Genera 4-7 etiquetas de búsqueda laboral en Chile desde el Enfoque activo usando SenseNova."""
    profile = extract_cv_search_profile(resolved_cv)
    fallback_kw: list[str] = []
    for item in [profile["primaryRole"], *profile["topSkills"][:3], *profile["recentRoles"][:2]]:
        val = re.sub(r"\s+", " ", str(item or "")).strip()
        if val and val.lower() not in {k.lower() for k in fallback_kw}:
            fallback_kw.append(val)
    fallback_kw = fallback_kw[:6]

    cv_text = _cv_context_for_ai(resolved_cv, max_chars=2200)
    preset_id = str(resolved_cv.get("activePresetId") or "base")
    cache_key = hashlib.sha1(f"{preset_id}|{cv_text}".encode("utf-8")).hexdigest()[:16]
    now = time.time()
    cached = _KEYWORD_CACHE.get(cache_key)
    if not force_refresh and cached and now - cached[0] < _KEYWORD_CACHE_TTL:
        return {"keywords": list(cached[1]), "source": "sensenova_cache"}

    try:
        cfg = normalize_ai_settings(ai_settings or {})
        messages = [
            {
                "role": "system",
                "content": (
                    "Eres un reclutador técnico en Chile. Lee el enfoque de CV y devuelve SOLO JSON válido "
                    'con la clave "keywords": una lista de 5 a 7 términos cortos de búsqueda laboral en portales chilenos '
                    "(cargos equivalentes y herramientas clave, máx. 3 palabras cada término, sin frases largas)."
                ),
            },
            {
                "role": "user",
                "content": f"Extrae 5 a 7 etiquetas de búsqueda laboral para este enfoque de CV:\n\n{cv_text}",
            },
        ]
        raw = ai_chat(cfg, messages, json_mode=True, max_tokens=900)
        parsed = parse_json_object(raw)
        raw_list = parsed.get("keywords") if isinstance(parsed, dict) else None
        cleaned: list[str] = []
        if isinstance(raw_list, list):
            for kw in raw_list:
                text = re.sub(r"\s+", " ", str(kw or "")).strip()
                if 2 <= len(text) <= 45 and text.lower() not in {c.lower() for c in cleaned}:
                    cleaned.append(text)
        if cleaned:
            cleaned = cleaned[:7]
            _KEYWORD_CACHE[cache_key] = (now, cleaned)
            return {"keywords": cleaned, "source": "sensenova"}
    except Exception:
        pass

    return {"keywords": fallback_kw, "source": "cv_fallback"}


def _detect_portal(url: str) -> str:
    low = url.lower()
    for domain, label in CHILE_PORTAL_DOMAINS:
        if domain in low:
            return label
    host = urlparse(url).netloc.lower().removeprefix("www.")
    return host or "Web"


def _strip_tags(fragment: str) -> str:
    text = re.sub(r"<[^>]+>", " ", fragment or "")
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _parse_chiletrabajos_html(page_html: str) -> list[dict[str, str]]:
    """Extrae ofertas reales desde el listado HTML de ChileTrabajos (excluyendo 'Ofertas Destacadas' de relleno)."""
    # Cuando una búsqueda no tiene resultados, ChileTrabajos inserta <!-- ofertas destacadas --> con avisos aleatorios.
    main_html = re.split(
        r'<!--\s*ofertas destacadas\s*-->|<div[^>]+class="[^"]*\bfeatured\b',
        page_html or "",
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    blocks = re.split(r'<div[^>]+class="[^"]*\bjob-item\b[^"]*"', main_html)
    items: list[dict[str, str]] = []
    for block in blocks[1:]:
        title_m = re.search(
            r'<h2[^>]+class="[^"]*\btitle\b[^"]*"[^>]*>.*?<a[^>]+href="(https://www\.chiletrabajos\.cl/trabajo/[^"]+)"[^>]*>(.*?)</a>',
            block,
            re.IGNORECASE | re.DOTALL,
        )
        if not title_m:
            continue
        url = html.unescape(title_m.group(1).strip())
        title = _strip_tags(title_m.group(2))
        if not title or not url:
            continue
        metas = re.findall(r'<h3[^>]+class="[^"]*\bmeta\b[^"]*"[^>]*>(.*?)</h3>', block, re.IGNORECASE | re.DOTALL)
        meta_text = " · ".join(_strip_tags(m) for m in metas if _strip_tags(m))
        desc_m = re.search(r'<p[^>]+class="[^"]*\bdescription\b[^"]*"[^>]*>(.*?)</p>', block, re.IGNORECASE | re.DOTALL)
        desc_text = _strip_tags(desc_m.group(1)) if desc_m else _strip_tags(block[:700])
        snippet = f"{meta_text} — {desc_text}".strip(" —")
        items.append(
            {
                "title": title[:180],
                "url": url,
                "snippet": snippet[:420],
                "portal": "ChileTrabajos",
                "_verified_live": True,
            }
        )
    return items


def _fetch_chiletrabajos(terms: list[str], max_per_term: int = 12) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    for term in terms[:5]:
        try:
            resp = requests.get(
                "https://www.chiletrabajos.cl/encuentra-un-empleo",
                params={"action": "search", "order_by": "", "2": term},
                headers=_BROWSER_HEADERS,
                timeout=12,
            )
            if resp.status_code >= 400:
                continue
            items.extend(_parse_chiletrabajos_html(resp.text)[:max_per_term])
        except requests.RequestException:
            continue
    return items


def _fetch_getonboard(terms: list[str], max_per_term: int = 8) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    for term in terms[:3]:
        try:
            resp = requests.get(
                "https://www.getonbrd.com/api/v0/search/jobs",
                params={"query": term, "per_page": max_per_term},
                headers=_BROWSER_HEADERS,
                timeout=12,
            )
            if resp.status_code >= 400:
                continue
            rows = (resp.json() or {}).get("data") or []
            for row in rows:
                if not isinstance(row, dict):
                    continue
                attrs = row.get("attributes") or {}
                links = row.get("links") or {}
                url = str(links.get("public_url") or "").strip()
                title = str(attrs.get("title") or "").strip()
                if not title or not url:
                    continue
                countries = [str(c).lower() for c in (attrs.get("countries") or [])]
                remote = bool(attrs.get("remote"))
                if countries and not remote and not any("chile" in c or c == "cl" for c in countries):
                    continue
                min_sal = attrs.get("min_salary")
                max_sal = attrs.get("max_salary")
                sal_note = ""
                if min_sal or max_sal:
                    sal_note = f"Sueldo ref: {min_sal or '?'} - {max_sal or '?'} USD/mes. "
                desc = _strip_tags(str(attrs.get("description") or ""))
                loc = "Remoto (Chile)" if remote else ", ".join(attrs.get("countries") or ["Chile"])
                items.append(
                    {
                        "title": title[:180],
                        "url": url,
                        "snippet": f"{loc}. {sal_note}{desc}"[:420],
                        "portal": "Get on Board",
                        "_verified_live": True,
                    }
                )
        except (requests.RequestException, ValueError):
            continue
    return items


def _parse_computrabajo_html(page_html: str) -> list[dict[str, str]]:
    """Extrae ofertas reales desde Computrabajo Chile."""
    blocks = re.split(r'<article[^>]+class="[^"]*\bbox_offer\b[^"]*"', page_html)
    items: list[dict[str, str]] = []
    for block in blocks[1:]:
        link_m = re.search(
            r'<a[^>]+class="[^"]*\bjs-o-link\b[^"]*"[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
            block,
            re.IGNORECASE | re.DOTALL,
        )
        if not link_m:
            continue
        href = html.unescape(link_m.group(1).strip()).split("#")[0]
        url = href if href.startswith("http") else f"https://cl.computrabajo.com{href}"
        title = _strip_tags(link_m.group(2))
        if not title or not url or "/ofertas-de-trabajo/oferta-de-trabajo-de-" not in url.lower():
            continue
        snippet = _strip_tags(block[:1200])
        items.append(
            {
                "title": title[:180],
                "url": url,
                "snippet": snippet[:420],
                "portal": "Computrabajo",
                "_verified_live": True,
            }
        )
    return items


def _fetch_computrabajo(terms: list[str], max_per_term: int = 10) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    # En Computrabajo las URLs cortas (1-2 palabras) rinden mucho mejor que frases largas
    ordered = sorted(terms, key=lambda t: (len(t.split()) > 2, len(t.split())))
    for term in ordered[:4]:
        slug = re.sub(r"[^a-z0-9]+", "-", _norm_place_text(term)).strip("-")
        if not slug:
            continue
        try:
            resp = requests.get(
                f"https://cl.computrabajo.com/trabajo-de-{slug}",
                headers=_BROWSER_HEADERS,
                timeout=12,
            )
            if resp.status_code >= 400:
                continue
            items.extend(_parse_computrabajo_html(resp.text)[:max_per_term])
        except requests.RequestException:
            continue
    return items


_DEAD_OFFER_PATTERNS = (
    "anuncio no encontrado",
    "aviso no encontrado",
    "oferta no encontrada",
    "página no encontrada",
    "pagina no encontrada",
    "page not found",
    "aviso ha finalizado",
    "oferta ha finalizado",
    "oferta expirada",
    "esta oferta ya no está disponible",
    "ya no está disponible",
    "ya no se aceptan solicitudes",
    "no longer accepting applications",
    "this job is no longer available",
)


def _is_valid_job_url(url: str) -> bool:
    low = (url or "").lower().strip()
    if not low.startswith(("http://", "https://")):
        return False
    # Rechazar páginas de búsqueda/listados genéricos o perfiles que no corresponden a una oferta puntual
    if "linkedin.com" in low:
        return "/jobs/view/" in low
    if "indeed.com" in low:
        return any(seg in low for seg in ("/viewjob", "/rc/clk", "/pagead/", "/m/basecamp/viewjob"))
    if "computrabajo.com" in low:
        return "/ofertas-de-trabajo/oferta-de-trabajo-de-" in low
    if "trabajando.cl" in low:
        return bool(re.search(r"/trabajo/(?:.*?-)?\d+", low))
    if "chiletrabajos.cl" in low:
        return "/trabajo/" in low and not low.rstrip("/").endswith("/404")
    if "bne.gob.cl" in low or "bne.cl" in low:
        return bool(re.search(r"/ofertas?/[a-z0-9-]+", low))
    if "laborum.cl" in low:
        return "/empleos/" in low and "empleos-busqueda" not in low
    return True


def _fetch_trabajando_offer_detail(offer_id: int | str) -> dict[str, Any] | None:
    try:
        resp = requests.get(
            f"https://www.trabajando.cl/api/ofertas/{offer_id}",
            headers=_BROWSER_HEADERS,
            timeout=7,
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        return data if isinstance(data, dict) else None
    except (requests.RequestException, ValueError):
        return None


def _fetch_trabajando_api(terms: list[str], max_items: int = 20) -> list[dict[str, str]]:
    """Consulta la API pública viva de Trabajando.cl y verifica que cada oferta esté PUBLICADA."""
    from concurrent.futures import ThreadPoolExecutor

    candidates: list[dict[str, Any]] = []
    seen_ids: set[int] = set()
    for term in terms[:6]:
        clean_term = re.sub(r"\s+", " ", str(term or "")).strip()
        if not clean_term:
            continue
        try:
            resp = requests.get(
                "https://www.trabajando.cl/api/searchjob",
                params={"palabraClave": clean_term, "pagina": 1},
                headers=_BROWSER_HEADERS,
                timeout=10,
            )
            if resp.status_code >= 400:
                continue
            ofertas = (resp.json() or {}).get("ofertas") or []
            for row in ofertas[:6]:
                if not isinstance(row, dict):
                    continue
                oid = row.get("idOferta")
                try:
                    oid_int = int(oid)
                except (TypeError, ValueError):
                    continue
                if oid_int in seen_ids:
                    continue
                seen_ids.add(oid_int)
                candidates.append(row)
                if len(candidates) >= max_items:
                    break
        except (requests.RequestException, ValueError):
            continue
        if len(candidates) >= max_items:
            break

    if not candidates:
        return []

    items: list[dict[str, str]] = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        details = list(pool.map(lambda c: _fetch_trabajando_offer_detail(c["idOferta"]), candidates))

    for row, detail in zip(candidates, details):
        if not detail:
            continue
        if str(detail.get("estadoOferta") or "").upper() != "PUBLICADA":
            continue
        slug = str(detail.get("slug") or "").strip()
        if not slug:
            continue
        title = str(detail.get("nombreCargo") or row.get("nombreCargo") or "").strip()
        if not title:
            continue
        company = str(row.get("nombreEmpresa") or detail.get("nombreEmpresaFantasia") or "Empresa confidencial").strip()
        loc = str(row.get("ubicacion") or "Chile").strip()
        pub_ago = str(row.get("publicadoHace") or "").strip()
        desc = _strip_tags(str(detail.get("descripcionOferta") or row.get("descripcionOferta") or ""))
        snippet_head = " · ".join(p for p in (company, loc, pub_ago) if p)
        items.append(
            {
                "title": title[:180],
                "url": f"https://www.trabajando.cl/trabajo/{slug}",
                "snippet": f"{snippet_head} — {desc}".strip(" —")[:420],
                "portal": "Trabajando.cl",
                "_verified_live": True,
            }
        )
    return items


def _term_matches_text(term: str, norm_text: str) -> bool:
    t_norm = _norm_place_text(term)
    if not t_norm:
        return False
    if len(t_norm) <= 4:
        return bool(re.search(rf"\b{re.escape(t_norm)}\b", norm_text))
    return t_norm in norm_text


def _score_candidate_relevance(item: dict[str, Any], terms: list[str]) -> int:
    title_norm = _norm_place_text(str(item.get("title") or ""))
    snip_norm = _norm_place_text(str(item.get("snippet") or ""))
    score = 0
    seen_tok: set[str] = set()
    for idx, term in enumerate(terms[:8]):
        weight = 6 if idx < 3 else 4
        if _term_matches_text(term, title_norm):
            score += weight
        elif _term_matches_text(term, snip_norm):
            score += max(2, weight // 2)
        for tok in _norm_place_text(term).split():
            if len(tok) < 3 or tok in _GENERIC_ROLE_WORDS or tok in seen_tok:
                continue
            seen_tok.add(tok)
            if _term_matches_text(tok, title_norm):
                score += 3
            elif _term_matches_text(tok, snip_norm):
                score += 1
    return score


def _dedupe_scored_candidates(
    scored: list[tuple[int, dict[str, str]]],
    max_items: int,
) -> list[dict[str, str]]:
    """Ordena candidatos por relevancia y elimina duplicados idénticos en el mismo portal."""
    scored.sort(key=lambda pair: pair[0], reverse=True)
    deduped: list[dict[str, str]] = []
    seen_title_loc: set[str] = set()
    for _, cand in scored:
        key = _norm_place_text(f"{cand['title']}|{cand['snippet'].split('—')[0]}")
        if key in seen_title_loc:
            continue
        seen_title_loc.add(key)
        deduped.append(cand)
        if len(deduped) >= max_items:
            break
    return deduped


def _fetch_bne_api(terms: list[str], max_items: int = 16) -> list[dict[str, str]]:
    """Consulta la API de búsqueda en vivo de la Bolsa Nacional de Empleo (BNE)."""
    raw_rows: dict[int, dict[str, Any]] = {}
    search_terms = [t for t in terms if len(t) >= 3][:4]
    for term in search_terms:
        try:
            resp = requests.post(
                "https://www.bne.gob.cl/api/ofertas/busqueda",
                json={"texto": term, "pagina": 1, "tamanoPagina": 20},
                headers=_BROWSER_HEADERS,
                timeout=10,
            )
            if resp.status_code >= 400:
                continue
            for row in (resp.json() or {}).get("content") or []:
                if not isinstance(row, dict):
                    continue
                oid = row.get("id")
                try:
                    oid_int = int(oid)
                except (TypeError, ValueError):
                    continue
                if oid_int not in raw_rows:
                    raw_rows[oid_int] = row
        except (requests.RequestException, ValueError):
            continue

    if not raw_rows:
        return []

    scored: list[tuple[int, dict[str, str]]] = []
    for oid_int, row in raw_rows.items():
        title = str(row.get("nombrePuesto") or "").strip()
        if not title:
            continue
        emp = row.get("empresario") or {}
        company = str(emp.get("nombreComercial") or "Empresa confidencial").strip()
        comuna = str((row.get("comuna") or {}).get("nombre") or "").strip()
        region = str((row.get("region") or {}).get("nombre") or "").strip()
        loc = ", ".join(p for p in (comuna, region) if p) or "Chile"
        desc = _strip_tags(str(row.get("descripcion") or ""))
        candidate = {
            "title": title[:180],
            "url": f"https://www.bne.cl/ofertas/{oid_int}",
            "snippet": f"{company} · {loc} — {desc}".strip(" —")[:420],
            "portal": "BNE",
            "_verified_live": True,
        }
        rel = _score_candidate_relevance(candidate, terms)
        if rel > 0:
            scored.append((rel, candidate))

    return _dedupe_scored_candidates(scored, max_items)


def _fetch_empleos_publicos(terms: list[str], max_items: int = 12) -> list[dict[str, str]]:
    """Consulta las convocatorias abiertas del Estado en Empleos Públicos (empleospublicos.cl)."""
    try:
        resp = requests.get(
            "https://www.empleospublicos.cl/apiConvocatorias.ashx",
            params={"page": 1, "pageSize": 300, "status": "Abierta"},
            headers=_BROWSER_HEADERS,
            timeout=12,
        )
        if resp.status_code >= 400:
            return []
        rows = (resp.json() or {}).get("data") or []
    except (requests.RequestException, ValueError):
        return []

    scored: list[tuple[int, dict[str, str]]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        cargo = str(row.get("Cargo") or "").strip()
        url = str(row.get("url") or "").strip()
        if not cargo or not url.startswith(("http://", "https://")):
            continue
        inst = str(row.get("Institución / Entidad") or "").strip(" /")
        area = str(row.get("Área de Trabajo") or "").strip()
        region = str(row.get("Región") or "").strip()
        ciudad = str(row.get("Ciudad") or "").strip()
        cierre = str(row.get("Fecha Cierre Convocatoria") or "").strip()
        renta = str(row.get("Renta Bruta") or "").strip()
        loc = ", ".join(p for p in (ciudad, region) if p) or "Chile"
        extra = f"Renta bruta ref: ${renta}. " if renta and renta != "0,00" else ""
        item = {
            "title": cargo[:180],
            "url": url,
            "snippet": f"{inst} · {loc} · Cierre: {cierre}. {extra}{area}".strip()[:420],
            "portal": "Empleos Públicos",
        }
        rel = _score_candidate_relevance(item, terms)
        if rel > 0:
            scored.append((rel, item))

    return _dedupe_scored_candidates(scored, max_items)


def _fetch_tavily_chile_portals(terms: list[str], include_bne: bool = True) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Consulta Laborum (dedicado), Indeed/LinkedIn/agregadores y opcionalmente BNE vía Tavily."""
    key = (_load_dotenv_key("TAVILY_API_KEY") or DEFAULT_TAVILY_KEY).strip()
    if not key:
        return [], []

    clean_terms = [t for t in terms if len(t) >= 3][:4] or ["ingenieria"]
    or_core = " OR ".join(f'"{t}"' if " " in t else t for t in clean_terms[:3])
    q_laborum = f"({or_core}) empleo chile".strip()
    q_others = f"{clean_terms[0]} {clean_terms[1] if len(clean_terms) > 1 else ''} empleo chile".strip()
    q_bne = f"({or_core}) oferta empleo chile".strip()

    bne_items: list[dict[str, str]] = []
    other_items: list[dict[str, str]] = []

    calls: list[tuple[list[str], str, int, list[dict[str, str]]]] = [
        (["laborum.cl"], q_laborum, 8, other_items),
        (["cl.indeed.com", "cl.linkedin.com", "trabajosdiarios.cl"], q_others, 8, other_items),
        (["airavirtual.com", "myworkdayjobs.com", "buk.cl", "rankmi.com"], q_others, 6, other_items),
    ]
    if include_bne:
        calls.append((["bne.gob.cl", "bne.cl"], q_bne, 6, bne_items))

    for domains, query, max_res, bucket in calls:
        try:
            resp = requests.post(
                "https://api.tavily.com/search",
                json={
                    "api_key": key,
                    "query": query,
                    "search_depth": "basic",
                    "max_results": max_res,
                    "include_domains": domains,
                },
                timeout=14,
            )
            if resp.status_code >= 400:
                continue
            for row in (resp.json() or {}).get("results") or []:
                if not isinstance(row, dict):
                    continue
                url = str(row.get("url") or "").strip()
                title = str(row.get("title") or "").strip()
                if not title or not _is_valid_job_url(url):
                    continue
                content = re.sub(r"\s+", " ", str(row.get("content") or "")).strip()
                bucket.append(
                    {
                        "title": title[:180],
                        "url": url,
                        "snippet": content[:420],
                        "portal": _detect_portal(url),
                    }
                )
        except (requests.RequestException, ValueError):
            continue
    return bne_items, other_items


def _fetch_yahoo_trabajando(terms: list[str], max_items: int = 6) -> list[dict[str, str]]:
    """Complemento gratuito vía Yahoo Chile para ofertas individuales de Trabajando.cl."""
    main_term = terms[0] if terms else "dibujante"
    items: list[dict[str, str]] = []
    try:
        resp = requests.get(
            "https://cl.search.yahoo.com/search",
            params={"p": f"site:trabajando.cl/trabajo {main_term}"},
            headers=_BROWSER_HEADERS,
            timeout=10,
        )
        if resp.status_code >= 400:
            return []
        for m in re.finditer(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', resp.text, re.IGNORECASE | re.DOTALL):
            raw_href = html.unescape(m.group(1))
            url = raw_href
            ru_m = re.search(r"/RU=([^/]+)/", raw_href)
            if ru_m:
                url = unquote(ru_m.group(1))
            if not _is_valid_job_url(url) or "trabajando.cl/trabajo/" not in url.lower():
                continue
            title = _strip_tags(m.group(2))
            if not title or len(title) < 4:
                continue
            items.append(
                {
                    "title": title[:180],
                    "url": url,
                    "snippet": f"Oferta indexada en Trabajando.cl ({main_term})",
                    "portal": "Trabajando.cl",
                }
            )
            if len(items) >= max_items:
                break
    except requests.RequestException:
        pass
    return items


def _verify_listing_url_alive(item: dict[str, Any]) -> dict[str, Any] | None:
    """Verifica por HTTP/API que una oferta exista, siga vigente y no devuelva 'anuncio no encontrado'."""
    if item.get("_verified_live"):
        return item

    url = str(item.get("url") or "").strip()
    if not url:
        return None

    # Resolver redirects de Gemini Grounding si corresponde
    if "vertexaisearch.cloud.google.com/grounding-api-redirect/" in url.lower():
        try:
            r_red = requests.get(url, headers=_BROWSER_HEADERS, timeout=7, allow_redirects=True)
            if r_red.status_code >= 400:
                return None
            url = r_red.url
            item = {**item, "url": url, "portal": item.get("portal") or _detect_portal(url)}
        except requests.RequestException:
            return None

    if not _is_valid_job_url(url):
        return None

    low_url = url.lower()

    # Trabajando.cl: verificar directamente estadoOferta == PUBLICADA en API
    if "trabajando.cl" in low_url:
        m_id = re.search(r"/trabajo/(?:.*?-)?(\d+)", low_url)
        if not m_id:
            return None
        detail = _fetch_trabajando_offer_detail(m_id.group(1))
        if not detail or str(detail.get("estadoOferta") or "").upper() != "PUBLICADA":
            return None
        slug = str(detail.get("slug") or "").strip()
        if not slug:
            return None
        return {
            **item,
            "url": f"https://www.trabajando.cl/trabajo/{slug}",
            "portal": "Trabajando.cl",
            "_verified_live": True,
        }

    # BNE (Next.js SPA): el HTML responde 200 incluso si el ID no existe; validar contra API pública
    if "bne.gob.cl" in low_url or "bne.cl" in low_url:
        m_bne = re.search(r"/ofertas?/(\d+)", low_url)
        if not m_bne:
            return None
        try:
            b_resp = requests.get(
                f"https://www.bne.gob.cl/api/ofertas/publica/{m_bne.group(1)}",
                headers=_BROWSER_HEADERS,
                timeout=7,
            )
            if b_resp.status_code != 200:
                return None
            b_data = b_resp.json()
            if not isinstance(b_data, dict) or not b_data.get("puesto"):
                return None
            estado_bne = str(b_data.get("estadoOferta") or "").strip().lower()
            if estado_bne in ("cerrada", "anulada", "desactivada", "borrador"):
                return None
            cur_title = str(item.get("title") or "").strip()
            if not cur_title or "bolsa nacional de empleo" in cur_title.lower():
                cur_title = str(b_data.get("puesto") or cur_title).strip()
            return {
                **item,
                "title": cur_title[:180],
                "url": f"https://www.bne.cl/ofertas/{m_bne.group(1)}",
                "portal": "BNE",
                "_verified_live": True,
            }
        except (requests.RequestException, ValueError):
            return None

    try:
        resp = requests.get(url, headers=_BROWSER_HEADERS, timeout=7, allow_redirects=True)
    except requests.RequestException:
        return None

    final_url = str(resp.url or url)
    final_low = final_url.lower()

    if resp.status_code >= 400:
        return None

    if not _is_valid_job_url(final_url):
        return None

    body_low = (resp.text or "")[:45000].lower()
    if any(pat in body_low for pat in _DEAD_OFFER_PATTERNS):
        return None

    return {
        **item,
        "url": final_url,
        "_verified_live": True,
    }


def _filter_live_listings(items: list[dict[str, Any]], max_items: int = 55) -> list[dict[str, Any]]:
    """Filtra en paralelo dejando solo ofertas activas y verificadas."""
    from concurrent.futures import ThreadPoolExecutor

    pool_input = items[:80]
    if not pool_input:
        return []
    with ThreadPoolExecutor(max_workers=10) as pool:
        checked = list(pool.map(_verify_listing_url_alive, pool_input))

    alive: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in checked:
        if not row:
            continue
        norm = str(row.get("url") or "").split("#")[0].rstrip("/").lower()
        if not norm or norm in seen:
            continue
        seen.add(norm)
        alive.append(row)
        if len(alive) >= max_items:
            break
    return alive


def _fetch_chile_web_listings(terms: list[str], max_per_query: int = 12) -> list[dict[str, str]]:
    """Consulta en paralelo Trabajando.cl, BNE, ChileTrabajos, Empleos Públicos, Computrabajo, Laborum y Get on Board."""
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=6) as pool:
        f_ct = pool.submit(_fetch_chiletrabajos, terms, max_per_query)
        f_trab = pool.submit(_fetch_trabajando_api, terms, 20)
        f_bne = pool.submit(_fetch_bne_api, terms, 16)
        f_ep = pool.submit(_fetch_empleos_publicos, terms, 12)
        f_comp = pool.submit(_fetch_computrabajo, terms, 10)
        f_gob = pool.submit(_fetch_getonboard, terms, 8)
        f_tav = pool.submit(_fetch_tavily_chile_portals, terms, False)

        ct_items = f_ct.result()
        trab_items = f_trab.result()
        bne_api_items = f_bne.result()
        ep_items = f_ep.result()
        comp_items = f_comp.result()
        gob_items = f_gob.result()
        bne_tav_items, tav_other = f_tav.result()

    if not trab_items:
        trab_items = _fetch_yahoo_trabajando(terms, 6)

    bne_items = bne_api_items if bne_api_items else bne_tav_items
    if len(bne_items) < 4:
        # Complementar con Tavily BNE si la búsqueda directa trajo pocas ofertas
        extra_bne, _ = _fetch_tavily_chile_portals(terms, include_bne=True)
        bne_items = bne_items + extra_bne

    # Ordenar cada portal por relevancia antes de intercalar para que las ofertas más afines entren primero al pool
    raw_buckets = [trab_items, bne_items, ct_items, ep_items, tav_other, comp_items, gob_items]
    buckets = [
        sorted(b, key=lambda it: _score_candidate_relevance(it, terms), reverse=True)
        for b in raw_buckets
        if b
    ]
    raw_items: list[dict[str, str]] = []
    max_len = max((len(b) for b in buckets), default=0)
    for i in range(max_len):
        for b in buckets:
            if i < len(b):
                raw_items.append(b[i])

    collected: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    for row in raw_items:
        norm_url = row["url"].split("#")[0].rstrip("/")
        if not norm_url or norm_url in seen_urls:
            continue
        seen_urls.add(norm_url)
        collected.append(row)
    return _filter_live_listings(collected, max_items=55)


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    text = (raw_text or "").strip()
    if not text:
        raise JobSearchError("Gemini devolvió una respuesta vacía.")
    cleaned = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            data = json.loads(cleaned[start : end + 1])
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            pass
    raise JobSearchError("No se pudo interpretar el JSON devuelto por Gemini.")


def _call_gemini_generate(
    model_id: str,
    prompt_text: str,
    *,
    use_google_search: bool = False,
    temperature: float = 0.2,
    max_output_tokens: int = 3200,
    timeout: float = 35.0,
) -> tuple[str, list[dict[str, str]]]:
    """Llama a Gemini generateContent y devuelve (texto, fuentes_grounding)."""
    key = _load_dotenv_key("GEMINI_API_KEY") or DEFAULT_GEMINI_KEY
    model = _clean_gemini_model(model_id)
    payload: dict[str, Any] = {
        "contents": [{"role": "user", "parts": [{"text": prompt_text}]}],
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": max_output_tokens,
        },
    }
    if use_google_search:
        payload["tools"] = [{"google_search": {}}]
    else:
        payload["generationConfig"]["responseMimeType"] = "application/json"

    resp = None
    used_model = model
    for attempt in range(2):
        target_model = model if attempt == 0 else ("gemini-3.1-flash-lite" if model == "gemini-3.5-flash-lite" else model)
        try:
            resp = requests.post(
                f"{GEMINI_API_BASE}/models/{target_model}:generateContent",
                params={"key": key},
                json=payload,
                timeout=timeout,
            )
            used_model = target_model
        except requests.RequestException as exc:
            if attempt == 0:
                time.sleep(1.0)
                continue
            raise JobSearchError(f"Error de conexión con Gemini: {exc}") from exc
        if resp.status_code == 503 and attempt == 0:
            time.sleep(1.5)
            continue
        break

    assert resp is not None
    if resp.status_code >= 400:
        if resp.status_code == 429 and not use_google_search:
            _record_gemini_usage(used_model, exhausted=True)
        try:
            err_msg = resp.json().get("error", {}).get("message") or resp.text[:240]
        except Exception:
            err_msg = resp.text[:240]
        raise JobSearchError(f"Gemini HTTP {resp.status_code}: {err_msg}")

    _record_gemini_usage(used_model, exhausted=False)

    body = resp.json()
    candidates = body.get("candidates") or []
    if not candidates:
        raise JobSearchError("Gemini no devolvió candidatos de respuesta.")

    first = candidates[0]
    parts = (first.get("content") or {}).get("parts") or []
    text = "".join(str(p.get("text") or "") for p in parts if isinstance(p, dict)).strip()

    sources: list[dict[str, str]] = []
    gm = first.get("groundingMetadata") or {}
    for ch in gm.get("groundingChunks") or []:
        web = ch.get("web") if isinstance(ch, dict) else None
        if isinstance(web, dict) and web.get("uri"):
            sources.append({"title": str(web.get("title") or ""), "url": str(web["uri"])})

    return text, sources


def _normalize_jobs_payload(parsed: dict[str, Any]) -> list[dict[str, Any]]:
    raw_jobs = parsed.get("jobs")
    if not isinstance(raw_jobs, list):
        return []
    out: list[dict[str, Any]] = []
    for row in raw_jobs[:20]:
        if not isinstance(row, dict):
            continue
        title = str(row.get("title") or "").strip()
        url = str(row.get("url") or "").strip()
        if not title:
            continue
        try:
            score = int(round(float(row.get("matchScore") or 0)))
        except (TypeError, ValueError):
            score = 0
        score = max(0, min(100, score))
        salary = str(row.get("salaryText") or "").strip() or "Sueldo no especificado"
        dist = row.get("distanceKmApprox")
        dist_text = str(dist).strip() if dist not in (None, "", "null") else None
        match_reason = str(row.get("matchReason") or "").strip()[:320]
        is_exc = bool(row.get("isExceptionHighlight"))
        raw_exc_reason = row.get("exceptionReason")
        exc_reason = str(raw_exc_reason).strip()[:80] if raw_exc_reason not in (None, "", "null") else ""
        if is_exc and not exc_reason:
            has_sal = "no especificado" not in salary.lower() and any(ch.isdigit() for ch in salary)
            has_near = bool(dist_text) or any(tok in match_reason.lower() for tok in ("cercan", "santiago centro", "cerca"))
            if has_sal and has_near:
                exc_reason = "Sueldo atractivo y cercanía"
            elif has_sal:
                exc_reason = "Sueldo atractivo"
            elif has_near:
                exc_reason = "Cercanía"
        out.append(
            {
                "title": title[:160],
                "company": str(row.get("company") or "Empresa no indicada").strip()[:120],
                "portal": str(row.get("portal") or _detect_portal(url)).strip()[:60],
                "location": str(row.get("location") or "Chile").strip()[:100],
                "modality": str(row.get("modality") or "No especificada").strip()[:40],
                "distanceKmApprox": dist_text[:60] if dist_text else None,
                "salaryText": salary[:80],
                "publishedText": str(row.get("publishedText") or "Reciente").strip()[:60],
                "url": url,
                "matchScore": score,
                "matchReason": match_reason,
                "isExceptionHighlight": is_exc,
                "exceptionReason": exc_reason if (is_exc and exc_reason) else None,
            }
        )
    out.sort(key=lambda j: j["matchScore"], reverse=True)
    return out


def _build_ranking_prompt(
    cv_text: str,
    profile: dict[str, Any],
    filters: dict[str, Any],
    web_listings: list[dict[str, str]] | None = None,
) -> str:
    sal_min = filters.get("salaryMin") or ""
    sal_max = filters.get("salaryMax") or ""
    max_days = int(filters.get("maxAgeDays") or 14)
    exc_max_days = max_days + 7
    allow_exc = bool(filters.get("allowExceptions", True))
    home_addr = str(filters.get("homeAddress") or "").strip()
    max_km = filters.get("maxDistanceKm") or ""
    modality = str(filters.get("modality") or "cualquiera").strip()
    extra_kw = str(filters.get("extraKeywords") or "").strip()

    rules = [
        "1. País obligatorio: SOLO empleos ubicados en CHILE (o 100% remoto abierto a residentes en Chile).",
        "2. Sueldo: Si el aviso NO indica renta/sueldo, NO lo descartes; coloca exactamente \"Sueldo no especificado\" en salaryText.",
        f"3. Antigüedad: Tope preferido {max_days} días. "
        + (
            f"Si un aviso supera {max_days} días pero NO excede el límite máximo absoluto de {exc_max_days} días (+7 días) y destaca por sueldo atractivo o cercanía, inclúyelo con isExceptionHighlight=true e indica en exceptionReason el motivo breve ('Sueldo atractivo', 'Cercanía' o 'Sueldo atractivo y cercanía'; si no es excepción, deja null). Descarta cualquier aviso con más de {exc_max_days} días."
            if allow_exc
            else f"Descarta avisos con más de {max_days} días."
        ),
        (
            f"4. Distancia aproximada: El postulante vive cerca de \"{home_addr}\""
            + (f" (radio deseado máx. {max_km} km)" if max_km else "")
            + ". Estima \"distanceKmApprox\" (ej. \"~7 km (aprox. por comuna)\") según la comuna/sector del aviso, o null si es remoto o no hay comuna."
            if home_addr
            else "4. Si no hay dirección de referencia, deja \"distanceKmApprox\": null."
        ),
        "5. Devuelve ÚNICAMENTE JSON válido con la clave \"jobs\" (hasta 18 resultados reales y compatibles con el perfil, buscando variedad de portales cuando existan buenas opciones, ordenados de mayor a menor matchScore 0-100). Descarta ofertas de rubros totalmente ajenos, pero NO recortes buenas opciones por debajo de 18 si cumplen. NO inventes URLs. Si el campo 'title' de un resultado es genérico (ej. 'Bolsa Nacional de Empleo'), extrae el nombre real del cargo desde su 'snippet'.",
    ]

    schema = (
        '{\n'
        '  "jobs": [\n'
        '    {\n'
        '      "title": "Nombre del cargo",\n'
        '      "company": "Empresa o Confidencial",\n'
        '      "portal": "ChileTrabajos / Trabajando.cl / Laborum / LinkedIn / etc.",\n'
        '      "location": "Comuna, Región",\n'
        '      "modality": "Presencial | Híbrido | Remoto | No especificada",\n'
        '      "distanceKmApprox": "~6 km (aprox. por comuna) o null",\n'
        '      "salaryText": "$1.200.000 CLP o Sueldo no especificado",\n'
        '      "publishedText": "Hace 3 días / Reciente / etc.",\n'
        '      "url": "https://...",\n'
        '      "matchScore": 88,\n'
        '      "matchReason": "Explicación breve y honesta de compatibilidad con este enfoque de CV",\n'
        '      "isExceptionHighlight": false,\n'
        '      "exceptionReason": "Sueldo atractivo | Cercanía | Sueldo atractivo y cercanía | null"\n'
        '    }\n'
        '  ]\n'
        '}'
    )

    listings_block = ""
    if web_listings:
        clean_listings = [
            {k: v for k, v in item.items() if not str(k).startswith("_")}
            for item in web_listings[:55]
        ]
        serialized = json.dumps(clean_listings, ensure_ascii=False, indent=2)
        listings_block = (
            "\nRESULTADOS WEB REALES Y VERIFICADOS EN PORTALES DE CHILE "
            "(COPIA EXACTAMENTE el campo 'url' de la oferta elegida, sin modificarlo ni inventar URLs):\n"
            f"{serialized}\n"
        )
    else:
        listings_block = (
            "\nUsa Google Search para buscar ofertas REALES y vigentes en portales chilenos "
            "(chiletrabajos.cl, trabajando.cl, laborum.cl, cl.computrabajo.com, bne.cl, getonbrd.com, linkedin.com/jobs).\n"
        )

    return (
        "Eres un especialista en reclutamiento técnico en Chile. Evalúa ofertas laborales reales para el enfoque de CV activo.\n\n"
        f"PARÁMETROS DE BÚSQUEDA:\n"
        f"- Cargo principal detectado: {profile.get('primaryRole')}\n"
        f"- Rango sueldo esperado (CLP): {sal_min or 'sin mínimo'} a {sal_max or 'sin máximo'}\n"
        f"- Modalidad preferida: {modality}\n"
        f"- Palabras clave extra: {extra_kw or 'ninguna'}\n\n"
        f"REGLAS:\n" + "\n".join(rules) + "\n\n"
        f"ESQUEMA JSON EXACTO:\n{schema}\n"
        f"{listings_block}\n"
        f"ENFOQUE DE CV DEL POSTULANTE:\n{cv_text[:2800]}"
    )


def _resolve_home_coords(filters: dict[str, Any]) -> tuple[float, float] | None:
    try:
        lat = filters.get("homeLat")
        lon = filters.get("homeLon")
        if lat not in (None, "") and lon not in (None, ""):
            return (float(lat), float(lon))
    except (TypeError, ValueError):
        pass
    home_addr = str(filters.get("homeAddress") or "").strip()
    if home_addr:
        return _resolve_location_coords(home_addr)
    return None


def _enrich_jobs_with_distance_and_time(
    jobs: list[dict[str, Any]],
    filters: dict[str, Any],
) -> list[dict[str, Any]]:
    """Calcula km reales (Haversine), tiempo estimado y semáforo de comodidad de traslado."""
    home_coords = _resolve_home_coords(filters)
    transport_mode = str(filters.get("transportMode") or "transit").strip().lower()
    if transport_mode not in ("transit", "car"):
        transport_mode = "transit"

    for job in jobs:
        mod_low = str(job.get("modality") or "").lower()
        if "remoto" in mod_low:
            job["distanceKm"] = None
            job["travelTimeText"] = None
            job["distanceKmApprox"] = None
            job["travelMinMinutes"] = 0
            job["travelMaxMinutes"] = 0
            job["commuteTier"] = "remote"
            continue

        km: float | None = None
        if home_coords:
            loc_coords = _resolve_location_coords(str(job.get("location") or ""))
            if loc_coords:
                km = round(_haversine_km(home_coords[0], home_coords[1], loc_coords[0], loc_coords[1]), 1)

        if km is None:
            raw_dist = str(job.get("distanceKmApprox") or "")
            m = re.search(r"(\d+(?:[.,]\d+)?)", raw_dist)
            if m:
                try:
                    km = round(float(m.group(1).replace(",", ".")), 1)
                except ValueError:
                    km = None

        if km is not None:
            min_m, max_m = estimate_travel_minutes_bounds(km, transport_mode)
            t_range = estimate_travel_time_range(km, transport_mode)
            job["distanceKm"] = km
            job["travelTimeText"] = t_range
            job["distanceKmApprox"] = f"~{km:.1f} km ({t_range})"
            job["travelMinMinutes"] = min_m
            job["travelMaxMinutes"] = max_m
            job["commuteTier"] = "green" if max_m <= 35 else ("yellow" if max_m <= 55 else "red")
        else:
            job["distanceKm"] = None
            job["travelTimeText"] = None
            job["travelMinMinutes"] = None
            job["travelMaxMinutes"] = None
            job["commuteTier"] = "unknown"
    return jobs


_MONTHS_ES: dict[str, int] = {
    "ene": 1, "enero": 1,
    "feb": 2, "febrero": 2,
    "mar": 3, "marzo": 3,
    "abr": 4, "abril": 4,
    "may": 5, "mayo": 5,
    "jun": 6, "junio": 6,
    "jul": 7, "julio": 7,
    "ago": 8, "agosto": 8,
    "sep": 9, "sept": 9, "septiembre": 9, "setiembre": 9,
    "oct": 10, "octubre": 10,
    "nov": 11, "noviembre": 11,
    "dic": 12, "diciembre": 12,
}
_MONTH_NAMES_ES = (
    "", "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
)


def _parse_offer_date(published_text: str, ref_date: dt.date | None = None) -> dt.date | None:
    low = _norm_place_text(published_text)
    if not low:
        return None
    today = ref_date or dt.date.today()

    # ISO YYYY-MM-DD
    m_iso = re.search(r"\b(20\d{2})[-/](\d{1,2})[-/](\d{1,2})\b", low)
    if m_iso:
        try:
            return dt.date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
        except ValueError:
            pass

    # DD/MM/YYYY or DD-MM-YYYY
    m_dmy = re.search(r"\b(\d{1,2})[-/](\d{1,2})[-/](20\d{2})\b", low)
    if m_dmy:
        try:
            return dt.date(int(m_dmy.group(3)), int(m_dmy.group(2)), int(m_dmy.group(1)))
        except ValueError:
            pass

    # "24 de noviembre de 2026" or "24 nov 2026" or "24 de noviembre"
    m_es = re.search(
        r"\b(\d{1,2})\s*(?:de\s+)?([a-z]{3,12})(?:\s*(?:de|del)?\s*(20\d{2}))?\b",
        low,
    )
    if m_es:
        mon_num = _MONTHS_ES.get(m_es.group(2))
        if mon_num:
            day_num = int(m_es.group(1))
            year_num = int(m_es.group(3)) if m_es.group(3) else today.year
            try:
                cand = dt.date(year_num, mon_num, day_num)
                if not m_es.group(3) and cand > today:
                    cand = dt.date(year_num - 1, mon_num, day_num)
                return cand
            except ValueError:
                pass
    return None


def _estimate_offer_age_days(published_text: str, ref_date: dt.date | None = None) -> int | None:
    low = _norm_place_text(published_text)
    if not low:
        return None
    if any(tok in low for tok in ("hoy", "hora", "horas", "minuto", "minutos", "ayer", "recien")):
        return 0 if "ayer" not in low else 1
    m_d = re.search(r"(\d+)\s*d[ií]a", low)
    if m_d:
        return int(m_d.group(1))
    m_s = re.search(r"(\d+)\s*semana", low)
    if m_s:
        return int(m_s.group(1)) * 7
    m_m = re.search(r"(\d+)\s*mes", low)
    if m_m:
        return int(m_m.group(1)) * 30
    parsed_date = _parse_offer_date(published_text, ref_date=ref_date)
    if parsed_date is not None:
        today = ref_date or dt.date.today()
        return max(0, (today - parsed_date).days)
    return None


def _format_age_and_date(published_text: str, age_days: int | None, ref_date: dt.date | None = None) -> tuple[str, str]:
    raw = str(published_text or "").strip()
    today = ref_date or dt.date.today()
    parsed_date = _parse_offer_date(raw, ref_date=today)
    if age_days is None:
        return (raw or "Reciente", f"Publicado: {raw}" if raw else "Fecha de publicación no especificada")
    if age_days == 0:
        badge = "Hoy"
    elif age_days == 1:
        badge = "Hace 1 día"
    else:
        badge = f"Hace {age_days} días"

    if parsed_date is not None:
        date_str = f"{parsed_date.day} de {_MONTH_NAMES_ES[parsed_date.month]} de {parsed_date.year}"
    else:
        approx_d = today - dt.timedelta(days=age_days)
        date_str = f"{approx_d.day} de {_MONTH_NAMES_ES[approx_d.month]} de {approx_d.year}"
    return (badge, f"Publicado: {date_str}")


def _compute_strategic_score(job: dict[str, Any]) -> int:
    match_score = float(job.get("matchScore") or 0)
    age_days = _estimate_offer_age_days(str(job.get("publishedText") or ""))
    if age_days is None:
        freshness = 65.0
    elif age_days <= 1:
        freshness = 100.0
    elif age_days <= 3:
        freshness = 90.0
    elif age_days <= 7:
        freshness = 72.0
    elif age_days <= 14:
        freshness = 48.0
    else:
        freshness = 25.0

    tier = job.get("commuteTier") or "unknown"
    if tier in ("remote", "green"):
        commute = 100.0
    elif tier == "yellow":
        commute = 70.0
    elif tier == "red":
        commute = 30.0
    else:
        commute = 60.0

    return int(round(0.65 * match_score + 0.25 * freshness + 0.10 * commute))


def _apply_filters_and_sort(jobs: list[dict[str, Any]], filters: dict[str, Any]) -> list[dict[str, Any]]:
    try:
        max_travel = int(filters.get("maxTravelMinutes") or 0)
    except (TypeError, ValueError):
        max_travel = 0
    try:
        max_days = int(filters.get("maxAgeDays") or 14)
    except (TypeError, ValueError):
        max_days = 14
    allow_exc = bool(filters.get("allowExceptions", True))
    exc_ceiling = max_days + 7 if allow_exc else max_days

    filtered: list[dict[str, Any]] = []
    for job in jobs:
        pub_raw = str(job.get("publishedText") or "")
        age_days = _estimate_offer_age_days(pub_raw)
        job["ageDaysApprox"] = age_days
        age_badge, pub_date_tip = _format_age_and_date(pub_raw, age_days)
        job["ageBadgeText"] = age_badge
        job["publishedDateText"] = pub_date_tip
        if age_days is not None:
            if age_days > exc_ceiling:
                continue
            if age_days > max_days and not job.get("isExceptionHighlight"):
                continue
        job["strategicScore"] = _compute_strategic_score(job)
        if max_travel > 0:
            tmax = job.get("travelMaxMinutes")
            if tmax is not None and tmax > max_travel and job.get("commuteTier") != "remote":
                continue
        filtered.append(job)

    sort_by = str(filters.get("sortBy") or "match").strip().lower()
    if sort_by == "strategic":
        filtered.sort(key=lambda j: (j.get("strategicScore") or 0, j.get("matchScore") or 0), reverse=True)
    elif sort_by == "freshness":
        filtered.sort(key=lambda j: (j.get("ageDaysApprox") if j.get("ageDaysApprox") is not None else 99, -(j.get("matchScore") or 0)))
    else:
        filtered.sort(key=lambda j: (j.get("matchScore") or 0, j.get("strategicScore") or 0), reverse=True)
    return filtered


def _bind_jobs_to_verified_listings(
    jobs: list[dict[str, Any]],
    verified_listings: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Garantiza que toda oferta devuelta por Gemini corresponda a una URL real verificada."""
    by_norm_url: dict[str, str] = {}
    by_title_norm: dict[str, str] = {}
    for item in verified_listings:
        u = str(item.get("url") or "").strip()
        if not u:
            continue
        norm_u = u.split("#")[0].rstrip("/").lower()
        by_norm_url[norm_u] = u
        t_key = _norm_place_text(str(item.get("title") or ""))
        if t_key and t_key not in by_title_norm:
            by_title_norm[t_key] = u

    bound: list[dict[str, Any]] = []
    seen: set[str] = set()
    for job in jobs:
        raw_u = str(job.get("url") or "").strip()
        norm_u = raw_u.split("#")[0].rstrip("/").lower()
        matched_url = by_norm_url.get(norm_u)
        if not matched_url:
            t_key = _norm_place_text(str(job.get("title") or ""))
            matched_url = by_title_norm.get(t_key)
        if not matched_url:
            continue
        dedup_key = matched_url.split("#")[0].rstrip("/").lower()
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        bound.append({**job, "url": matched_url, "portal": job.get("portal") or _detect_portal(matched_url)})
    return bound


def search_jobs_chile(
    resolved_cv: dict[str, Any],
    filters: dict[str, Any] | None = None,
    gemini_model: str = DEFAULT_GEMINI_MODEL,
) -> dict[str, Any]:
    """Busca ofertas activas en portales chilenos verificando URLs antes de evaluarlas con Gemini (con fallback a Grounding verificado)."""
    flt = filters or {}
    model = _clean_gemini_model(gemini_model)
    profile = extract_cv_search_profile(resolved_cv, flt)
    cv_text = _cv_context_for_ai(resolved_cv, max_chars=2800)

    # Nivel 1 (Principal): Portales chilenos en vivo + verificación HTTP/API de vigencia + ranking con Gemini
    portal_terms = profile.get("portalTerms") or [profile.get("primaryRole") or "ingenieria"]
    web_listings = _fetch_chile_web_listings(portal_terms, max_per_query=12)
    if web_listings:
        prompt_web = _build_ranking_prompt(cv_text, profile, flt, web_listings=web_listings)
        raw_text, _ = _call_gemini_generate(
            model,
            prompt_web,
            use_google_search=False,
            temperature=0.2,
            max_output_tokens=4800,
        )
        parsed = _extract_json_object(raw_text)
        normalized = _normalize_jobs_payload(parsed)
        bound_jobs = _bind_jobs_to_verified_listings(normalized, web_listings)
        jobs = _apply_filters_and_sort(_enrich_jobs_with_distance_and_time(bound_jobs, flt), flt)
        return {
            "jobs": jobs,
            "model": model,
            "searchMode": "web_search_plus_gemini",
            "searchProfile": profile,
            "queriesUsed": profile["queries"],
            "candidateCount": len(web_listings),
            "note": f"Búsqueda directa en portales chilenos ({len(web_listings)} ofertas vigentes verificadas) + ranking con Gemini.",
        }

    # Nivel 2 (Respaldo): Google Search Grounding en Gemini, exigiendo fuentes reales y URLs vivas
    prompt_g = _build_ranking_prompt(cv_text, profile, flt, web_listings=None)
    raw_text, sources = _call_gemini_generate(
        model,
        prompt_g,
        use_google_search=True,
        temperature=0.2,
        max_output_tokens=3200,
    )
    if not sources:
        raise JobSearchError(
            "No se obtuvieron ofertas activas desde los portales chilenos ni fuentes verificadas desde Google Search."
        )
    parsed = _extract_json_object(raw_text)
    raw_jobs = _normalize_jobs_payload(parsed)
    live_jobs = _filter_live_listings(raw_jobs, max_items=15)
    for job in live_jobs:
        job.pop("_verified_live", None)
    jobs = _apply_filters_and_sort(_enrich_jobs_with_distance_and_time(live_jobs, flt), flt)
    if not jobs:
        raise JobSearchError(
            "Las ofertas devueltas no pasaron la verificación de vigencia (enlaces expirados o no encontrados). Intenta ampliar las palabras clave."
        )
    return {
        "jobs": jobs,
        "model": model,
        "searchMode": "gemini_google_search",
        "searchProfile": profile,
        "queriesUsed": profile["queries"],
        "candidateCount": len(jobs),
        "groundingSources": sources[:10],
        "note": "Búsqueda con Google Search Grounding en Gemini (enlaces verificados).",
    }


def adapt_cv_for_job_preview(
    resolved_cv: dict[str, Any],
    job: dict[str, Any],
    gemini_model: str = DEFAULT_GEMINI_MODEL,
) -> dict[str, Any]:
    """Genera una adaptación descartable del CV activo para una oferta específica."""
    model = _clean_gemini_model(gemini_model)
    cv_text = _cv_context_for_ai(resolved_cv, max_chars=3000)
    job_info = {
        "title": str(job.get("title") or "")[:160],
        "company": str(job.get("company") or "")[:120],
        "location": str(job.get("location") or "")[:100],
        "matchReason": str(job.get("matchReason") or "")[:320],
        "url": str(job.get("url") or "")[:300],
    }

    prompt = (
        "Eres un consultor de CV experto en el mercado chileno. "
        "Adapta el ENFOQUE actual del CV para postular a la oferta indicada, SIN inventar experiencia ni títulos falsos. "
        "Esta adaptación es solo una vista previa descartable para copiar o usar como referencia.\n\n"
        f"OFERTA OBJETIVO:\n{json.dumps(job_info, ensure_ascii=False, indent=2)}\n\n"
        f"CV ACTUAL:\n{cv_text}\n\n"
        "Devuelve ÚNICAMENTE un objeto JSON válido con este esquema exacto:\n"
        "{\n"
        '  "tailoredHeadline": "Titular profesional adaptado al cargo (máx. 150 caracteres)",\n'
        '  "tailoredSummary": "Resumen profesional adaptado de 2 a 4 líneas en español",\n'
        '  "keywordsToAdd": ["palabra clave 1", "palabra clave 2", "palabra clave 3"],\n'
        '  "bulletTips": ["sugerencia concreta 1", "sugerencia concreta 2", "sugerencia concreta 3"]\n'
        "}"
    )

    raw_text, _ = _call_gemini_generate(
        model,
        prompt,
        use_google_search=False,
        temperature=0.25,
        max_output_tokens=1600,
    )
    parsed = _extract_json_object(raw_text)
    keywords = [str(k).strip() for k in (parsed.get("keywordsToAdd") or []) if str(k).strip()][:10]
    tips = [str(t).strip() for t in (parsed.get("bulletTips") or []) if str(t).strip()][:6]
    return {
        "model": model,
        "tailoredHeadline": str(parsed.get("tailoredHeadline") or "").strip()[:180],
        "tailoredSummary": str(parsed.get("tailoredSummary") or "").strip()[:900],
        "keywordsToAdd": keywords,
        "bulletTips": tips,
    }


_RM_TOKENS = (
    "santiago", "metropolitana", "providencia", "las condes", "vitacura", "nunoa", "maipu",
    "quilicura", "pudahuel", "huechuraba", "renca", "san bernardo", "puente alto", "la florida",
    "macul", "san miguel", "estacion central", "colina", "lampa", "penalolen", "cerrillos",
    "talagante", "buin", "melipilla", "lo barnechea", "independencia", "recoleta",
)

_VALPO_BIOBIO_TOKENS = (
    "valparaiso", "vina del mar", "quilpue", "concon", "quillota", "san antonio",
    "concepcion", "talcahuano", "coronel", "san pedro de la paz", "chiguayante", "biobio", "bio bio",
)


def _classify_macro_zone(item: dict[str, Any], home_tokens: list[str]) -> str:
    blob = _norm_place_text(f"{item.get('title', '')} {item.get('snippet', '')}")
    if "remoto" in blob or "teletrabajo" in blob or "remote" in blob:
        return "remote"
    if home_tokens and any(tok in blob for tok in home_tokens):
        return "home"
    if any(tok in blob for tok in _RM_TOKENS):
        return "rm"
    if any(tok in blob for tok in _VALPO_BIOBIO_TOKENS):
        return "valpo_biobio"
    return "regions"


def run_regional_radar(
    resolved_cv: dict[str, Any],
    keywords: list[str] | None = None,
    home_location: str = "",
) -> dict[str, Any]:
    """Escanea demanda real en portales chilenos gratuitos sin gastar cuota de Gemini ni Tavily."""
    from concurrent.futures import ThreadPoolExecutor

    profile = extract_cv_search_profile(resolved_cv)
    clean_kws = [str(k).strip() for k in (keywords or []) if str(k).strip()]
    terms = _expand_search_terms(clean_kws or profile.get("portalTerms") or [profile.get("primaryRole") or "administracion"], limit=6)

    with ThreadPoolExecutor(max_workers=6) as pool:
        f_ct = pool.submit(_fetch_chiletrabajos, terms, 10)
        f_trab = pool.submit(_fetch_trabajando_api, terms, 18)
        f_bne = pool.submit(_fetch_bne_api, terms, 16)
        f_ep = pool.submit(_fetch_empleos_publicos, terms, 12)
        f_comp = pool.submit(_fetch_computrabajo, terms, 10)
        f_gob = pool.submit(_fetch_getonboard, terms, 8)
        buckets = [
            f_trab.result(),
            f_bne.result(),
            f_ct.result(),
            f_ep.result(),
            f_comp.result(),
            f_gob.result(),
        ]

    seen_urls: set[str] = set()
    all_items: list[dict[str, Any]] = []
    for b in buckets:
        for row in b or []:
            u = str(row.get("url") or "").split("#")[0].rstrip("/")
            if not u or u in seen_urls:
                continue
            seen_urls.add(u)
            all_items.append(row)

    home_raw = _norm_place_text(home_location or str((resolved_cv.get("personal") or {}).get("location") or ""))
    home_tokens = [
        tok.strip(",. ")
        for tok in re.split(r"[,/\-]+", home_raw)
        if len(tok.strip(",. ")) >= 4 and tok.strip(",. ") not in ("chile", "region", "comuna")
    ]

    zone_defs = [
        ("home", f"Tu zona ({home_location.strip() or (resolved_cv.get('personal') or {}).get('location') or 'Local'})"),
        ("rm", "Santiago / Región Metropolitana"),
        ("valpo_biobio", "Valparaíso y Biobío"),
        ("regions", "Otras Regiones (Norte / Sur)"),
        ("remote", "100% Remoto / Teletrabajo"),
    ]
    grouped: dict[str, list[dict[str, Any]]] = {z[0]: [] for z in zone_defs}
    for it in all_items:
        z = _classify_macro_zone(it, home_tokens)
        grouped[z].append(it)

    total = len(all_items)
    zones_out: list[dict[str, Any]] = []
    for zid, label in zone_defs:
        rows = grouped[zid]
        pct = round((len(rows) / total) * 100, 1) if total > 0 else 0.0
        zones_out.append({
            "id": zid,
            "label": label,
            "count": len(rows),
            "pct": pct,
            "samples": [
                {
                    "title": r.get("title", ""),
                    "url": r.get("url", ""),
                    "portal": r.get("portal", ""),
                    "snippet": r.get("snippet", ""),
                }
                for r in rows[:4]
            ],
        })

    return {
        "ok": True,
        "termsUsed": terms,
        "totalFound": total,
        "zones": zones_out,
    }
