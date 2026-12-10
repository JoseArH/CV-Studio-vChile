"""Central de Empleo (P4 CRM, P5 Timing Chile, P6 Bolsas Corporativas y P9 Kit/Entrevista/Comparador)."""

from __future__ import annotations

import datetime as dt
import json
import os
import tempfile
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus, urlparse

from services import local_ai
from services import storage as storage_mod

try:
    from zoneinfo import ZoneInfo
except ImportError:
    ZoneInfo = None  # type: ignore[misc, assignment]

VALID_STATUSES: tuple[str, ...] = (
    "queued",
    "applied",
    "screening",
    "interview",
    "offer",
    "discarded",
)

STATUS_LABELS: dict[str, str] = {
    "queued": "Cola (Por postular)",
    "applied": "Postulado",
    "screening": "Contacto / Test",
    "interview": "Entrevista",
    "offer": "Oferta",
    "discarded": "Descartado",
}

_WEEKDAYS_ES = (
    "Lunes",
    "Martes",
    "Miércoles",
    "Jueves",
    "Viernes",
    "Sábado",
    "Domingo",
)


def _santiago_now(now: dt.datetime | None = None) -> dt.datetime:
    if ZoneInfo is not None:
        try:
            tz = ZoneInfo("America/Santiago")
        except Exception:
            tz = dt.timezone(dt.timedelta(hours=-3))
    else:
        tz = dt.timezone(dt.timedelta(hours=-3))

    if now is None:
        return dt.datetime.now(tz)
    if now.tzinfo is None:
        return now.replace(tzinfo=tz)
    return now.astimezone(tz)


def _normalize_url(url: str) -> str:
    raw = str(url or "").strip()
    if not raw:
        return ""
    try:
        parsed = urlparse(raw)
        if not parsed.scheme or not parsed.netloc:
            return raw.rstrip("/").lower()
        return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}{parsed.path.rstrip('/')}".rstrip("/")
    except Exception:
        return raw.rstrip("/").lower()


def _applications_path() -> Path:
    return Path(storage_mod.DATA_DIR) / "applications.json"


def load_applications() -> dict[str, Any]:
    path = _applications_path()
    default_payload: dict[str, Any] = {"dailyGoal": 10, "items": []}
    if not path.is_file():
        return default_payload
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return default_payload
        items = raw.get("items") if isinstance(raw.get("items"), list) else []
        goal = int(raw.get("dailyGoal") or 10)
        return {
            "dailyGoal": max(1, min(100, goal)),
            "items": [it for it in items if isinstance(it, dict)],
        }
    except Exception:
        return default_payload


def save_applications(data: dict[str, Any]) -> dict[str, Any]:
    path = _applications_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    clean_items = [it for it in (data.get("items") or []) if isinstance(it, dict)]
    try:
        goal = max(1, min(100, int(data.get("dailyGoal") or 10)))
    except (TypeError, ValueError):
        goal = 10
    payload = {"dailyGoal": goal, "items": clean_items}

    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".applications_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.remove(tmp_name)
        raise
    return payload


def _clean_status(raw: Any, default: str = "applied") -> str:
    val = str(raw or "").strip().lower()
    return val if val in VALID_STATUSES else default


def upsert_application(payload: dict[str, Any]) -> dict[str, Any]:
    """Crea o actualiza una postulación evitando duplicados por URL normalizada."""
    data = load_applications()
    items: list[dict[str, Any]] = list(data["items"])
    now_dt = _santiago_now()
    now_iso = now_dt.isoformat(timespec="seconds")
    today_iso = now_dt.date().isoformat()

    raw_id = str(payload.get("id") or "").strip()
    url = str(payload.get("url") or "").strip()[:500]
    norm_url = _normalize_url(url)
    title = str(payload.get("title") or "").strip()[:180] or "Cargo sin título"
    company = str(payload.get("company") or "").strip()[:140] or "Empresa no indicada"
    status = _clean_status(payload.get("status"), default="applied")

    existing_idx = None
    if raw_id:
        existing_idx = next((i for i, it in enumerate(items) if it.get("id") == raw_id), None)
    if existing_idx is None and norm_url:
        existing_idx = next((i for i, it in enumerate(items) if it.get("normUrl") == norm_url), None)

    if existing_idx is not None:
        item = dict(items[existing_idx])
        item["title"] = title or item.get("title", "")
        item["company"] = company or item.get("company", "")
        if url:
            item["url"] = url
            item["normUrl"] = norm_url
        for field, max_len in (
            ("portal", 60),
            ("location", 120),
            ("modality", 40),
            ("salaryText", 80),
            ("travelTimeText", 60),
            ("presetId", 80),
            ("presetName", 100),
            ("notes", 800),
            ("queueTag", 40),
        ):
            if field in payload and payload[field] is not None:
                item[field] = str(payload[field]).strip()[:max_len]
        if "matchScore" in payload and payload["matchScore"] is not None:
            try:
                item["matchScore"] = max(0, min(100, int(round(float(payload["matchScore"])))))
            except (TypeError, ValueError):
                pass
        prev_status = item.get("status")
        item["status"] = status
        if status == "applied" and not item.get("appliedDate"):
            item["appliedDate"] = today_iso
        elif status != "queued" and prev_status == "queued" and not item.get("appliedDate"):
            item["appliedDate"] = today_iso
        item["updatedAt"] = now_iso
        items[existing_idx] = item
    else:
        try:
            score_val = max(0, min(100, int(round(float(payload.get("matchScore") or 0)))))
        except (TypeError, ValueError):
            score_val = 0
        item = {
            "id": raw_id or f"app-{uuid.uuid4().hex[:10]}",
            "title": title,
            "company": company,
            "portal": str(payload.get("portal") or "Manual").strip()[:60],
            "location": str(payload.get("location") or "").strip()[:120],
            "modality": str(payload.get("modality") or "").strip()[:40],
            "salaryText": str(payload.get("salaryText") or "").strip()[:80],
            "travelTimeText": str(payload.get("travelTimeText") or "").strip()[:60],
            "matchScore": score_val,
            "url": url,
            "normUrl": norm_url,
            "status": status,
            "queueTag": str(payload.get("queueTag") or ("domingo" if status == "queued" else "")).strip()[:40],
            "presetId": str(payload.get("presetId") or "").strip()[:80],
            "presetName": str(payload.get("presetName") or "").strip()[:100],
            "notes": str(payload.get("notes") or "").strip()[:800],
            "appliedDate": today_iso if status != "queued" and status != "discarded" else "",
            "createdAt": now_iso,
            "updatedAt": now_iso,
        }
        items.insert(0, item)

    data["items"] = items
    save_applications(data)
    return item


def update_application(app_id: str, patch: dict[str, Any]) -> dict[str, Any] | None:
    data = load_applications()
    items = list(data["items"])
    idx = next((i for i, it in enumerate(items) if it.get("id") == app_id), None)
    if idx is None:
        return None

    item = dict(items[idx])
    now_dt = _santiago_now()
    now_iso = now_dt.isoformat(timespec="seconds")
    today_iso = now_dt.date().isoformat()

    if "status" in patch:
        new_st = _clean_status(patch.get("status"), default=item.get("status") or "applied")
        prev_st = item.get("status")
        item["status"] = new_st
        if new_st in ("applied", "screening", "interview", "offer") and not item.get("appliedDate"):
            item["appliedDate"] = today_iso
        if new_st == "queued" and prev_st != "queued":
            item["queueTag"] = item.get("queueTag") or "domingo"
    for field, max_len in (
        ("title", 180),
        ("company", 140),
        ("portal", 60),
        ("location", 120),
        ("modality", 40),
        ("salaryText", 80),
        ("travelTimeText", 60),
        ("notes", 800),
        ("queueTag", 40),
    ):
        if field in patch and patch[field] is not None:
            item[field] = str(patch[field]).strip()[:max_len]
    item["updatedAt"] = now_iso
    items[idx] = item
    data["items"] = items
    save_applications(data)
    return item


def delete_application(app_id: str) -> bool:
    data = load_applications()
    items = [it for it in data["items"] if it.get("id") != app_id]
    if len(items) == len(data["items"]):
        return False
    data["items"] = items
    save_applications(data)
    return True


def set_daily_goal(goal: int) -> dict[str, Any]:
    data = load_applications()
    try:
        g = max(1, min(100, int(goal)))
    except (TypeError, ValueError):
        g = 10
    data["dailyGoal"] = g
    save_applications(data)
    return get_applications_summary()


def get_applications_summary() -> dict[str, Any]:
    data = load_applications()
    items = list(data["items"])
    now_dt = _santiago_now()
    today_iso = now_dt.date().isoformat()

    counts = {st: 0 for st in VALID_STATUSES}
    today_applied = 0
    sunday_queue_count = 0
    follow_up_due_ids: list[str] = []
    known_urls: list[str] = []

    for it in items:
        st = _clean_status(it.get("status"), default="applied")
        counts[st] += 1
        nu = str(it.get("normUrl") or _normalize_url(it.get("url") or ""))
        if nu:
            known_urls.append(nu)
        applied_date = str(it.get("appliedDate") or "").strip()
        if st in ("applied", "screening", "interview", "offer") and applied_date == today_iso:
            today_applied += 1
        if st == "queued":
            sunday_queue_count += 1
        if st == "applied" and applied_date:
            try:
                d_obj = dt.date.fromisoformat(applied_date[:10])
                if (now_dt.date() - d_obj).days >= 7:
                    follow_up_due_ids.append(str(it.get("id") or ""))
            except ValueError:
                pass

    total_applied = counts["applied"] + counts["screening"] + counts["interview"] + counts["offer"]
    responses = counts["screening"] + counts["interview"] + counts["offer"]
    interviews = counts["interview"] + counts["offer"]

    response_rate = round((responses / total_applied) * 100, 1) if total_applied > 0 else 0.0
    interview_rate = round((interviews / total_applied) * 100, 1) if total_applied > 0 else 0.0

    return {
        "dailyGoal": data["dailyGoal"],
        "todayApplied": today_applied,
        "countsByStatus": counts,
        "totalApplied": total_applied,
        "responseRatePct": response_rate,
        "interviewRatePct": interview_rate,
        "sundayQueueCount": sunday_queue_count,
        "followUpDueIds": follow_up_due_ids,
        "knownUrls": list(dict.fromkeys(known_urls)),
        "items": items,
    }


def get_chile_timing_status(now: dt.datetime | None = None) -> dict[str, Any]:
    """Semáforo estratégico de postulación según día y hora en Chile (America/Santiago)."""
    local_dt = _santiago_now(now)
    wd = local_dt.weekday()  # 0=Mon .. 6=Sun
    hm = local_dt.hour * 60 + local_dt.minute
    wd_name = _WEEKDAYS_ES[wd]
    time_text = f"{wd_name} {local_dt.strftime('%H:%M')} (Chile)"

    if wd == 6 and 15 * 60 <= hm <= 22 * 60 + 59:
        return {
            "status": "optimal",
            "badge": "🟢 Ventana Oro · Domingo Tarde",
            "recommendedAction": "apply_now",
            "localTimeText": time_text,
            "weekdayName": wd_name,
            "detail": (
                "Momento ideal para postular a ofertas de los últimos 3 días: quedarás arriba de la lista "
                "cuando el reclutador abra su escritorio el lunes en la mañana."
            ),
        }

    if wd in (0, 1, 2, 3) and 7 * 60 + 30 <= hm <= 16 * 60 + 30:
        return {
            "status": "optimal",
            "badge": "🟢 Ventana Óptima · Lun–Jue",
            "recommendedAction": "apply_now",
            "localTimeText": time_text,
            "weekdayName": wd_name,
            "detail": (
                "Horario laboral activo en Chile: buen momento para enviar postulaciones nuevas "
                "y aparecer entre los primeros revisados del día."
            ),
        }

    if (wd == 4 and hm >= 14 * 60) or wd == 5 or (wd == 6 and hm < 15 * 60):
        return {
            "status": "queue",
            "badge": "🟠 Guardar para Domingo Tarde",
            "recommendedAction": "queue_sunday",
            "localTimeText": time_text,
            "weekdayName": wd_name,
            "detail": (
                "Fin de semana / viernes tarde: si postulas ahora quedarás enterrado bajo decenas de CVs "
                "antes del lunes. Guárdalas en tu Cola de Domingo Tarde y envíalas desde las 15:00 del domingo."
            ),
        }

    return {
        "status": "good",
        "badge": "🟡 Buena Ventana",
        "recommendedAction": "apply_now",
        "localTimeText": time_text,
        "weekdayName": wd_name,
        "detail": (
            "Ventana válida para postular (prioriza ofertas publicadas hace menos de 3 días o prepáralas "
            "para disparar temprano)."
        ),
    }


_CORPORATE_BOARDS: list[dict[str, str]] = [
    {"id": "ccu", "name": "CCU", "sector": "Consumo Masivo", "atsType": "Portal Corporativo", "baseUrl": "https://www.ccu.cl/trabaja-con-nosotros/", "searchUrl": "https://www.ccu.cl/trabaja-con-nosotros/?s={q}"},
    {"id": "carozzi", "name": "Carozzi", "sector": "Consumo Masivo", "atsType": "Trabajando / Corporativo", "baseUrl": "https://carozzi.trabajando.cl/", "searchUrl": "https://carozzi.trabajando.cl/?palabraClave={q}"},
    {"id": "agrosuper", "name": "Agrosuper", "sector": "Consumo Masivo", "atsType": "Trabajando / Corporativo", "baseUrl": "https://agrosuper.trabajando.cl/", "searchUrl": "https://agrosuper.trabajando.cl/?palabraClave={q}"},
    {"id": "nestle", "name": "Nestlé Chile", "sector": "Consumo Masivo", "atsType": "SuccessFactors", "baseUrl": "https://jobdetails.nestle.com/search/?locationsearch=Chile", "searchUrl": "https://jobdetails.nestle.com/search/?q={q}&locationsearch=Chile"},
    {"id": "embonor", "name": "Coca-Cola Embonor", "sector": "Consumo Masivo", "atsType": "Trabajando / Corporativo", "baseUrl": "https://embonor.trabajando.cl/", "searchUrl": "https://embonor.trabajando.cl/?palabraClave={q}"},
    {"id": "bchile", "name": "Banco de Chile", "sector": "Banca y Finanzas", "atsType": "SuccessFactors", "baseUrl": "https://trabajaenelchile.cl/", "searchUrl": "https://trabajaenelchile.cl/search/?q={q}"},
    {"id": "bci", "name": "Banco BCI", "sector": "Banca y Finanzas", "atsType": "AIRA / Corporativo", "baseUrl": "https://www.trabajando.cl/empleos/bci", "searchUrl": "https://www.trabajando.cl/empleos/bci?palabraClave={q}"},
    {"id": "santander", "name": "Banco Santander Chile", "sector": "Banca y Finanzas", "atsType": "Workday", "baseUrl": "https://santander.wd3.myworkdayjobs.com/SantanderCareers?Location_Country=77c1f99324b84a4cb03bc99a8d3c84a8", "searchUrl": "https://santander.wd3.myworkdayjobs.com/SantanderCareers?q={q}"},
    {"id": "bancoestado", "name": "BancoEstado", "sector": "Banca y Finanzas", "atsType": "Trabajando / Corporativo", "baseUrl": "https://bancoestado.trabajando.cl/", "searchUrl": "https://bancoestado.trabajando.cl/?palabraClave={q}"},
    {"id": "itau", "name": "Banco Itaú Chile", "sector": "Banca y Finanzas", "atsType": "Gupy / Corporativo", "baseUrl": "https://trabajaconnosotros.itau.cl/", "searchUrl": "https://trabajaconnosotros.itau.cl/?q={q}"},
    {"id": "codelco", "name": "Codelco", "sector": "Minería e Industria", "atsType": "SuccessFactors", "baseUrl": "https://empleos.codelco.cl/", "searchUrl": "https://empleos.codelco.cl/search/?q={q}"},
    {"id": "bhp", "name": "BHP (Escondida / Spence)", "sector": "Minería e Industria", "atsType": "SuccessFactors", "baseUrl": "https://careers.bhp.com/search/?locationsearch=Chile", "searchUrl": "https://careers.bhp.com/search/?q={q}&locationsearch=Chile"},
    {"id": "amsa", "name": "Antofagasta Minerals", "sector": "Minería e Industria", "atsType": "SuccessFactors", "baseUrl": "https://empleos.aminerals.cl/", "searchUrl": "https://empleos.aminerals.cl/search/?q={q}"},
    {"id": "sqm", "name": "SQM", "sector": "Minería e Industria", "atsType": "Trabajando / Corporativo", "baseUrl": "https://sqm.trabajando.cl/", "searchUrl": "https://sqm.trabajando.cl/?palabraClave={q}"},
    {"id": "collahuasi", "name": "Collahuasi", "sector": "Minería e Industria", "atsType": "Trabajando / Corporativo", "baseUrl": "https://collahuasi.trabajando.cl/", "searchUrl": "https://collahuasi.trabajando.cl/?palabraClave={q}"},
    {"id": "cmpc", "name": "CMPC", "sector": "Minería e Industria", "atsType": "SuccessFactors", "baseUrl": "https://trabajaconnosotros.cmpc.com/", "searchUrl": "https://trabajaconnosotros.cmpc.com/search/?q={q}"},
    {"id": "copec", "name": "Empresas Copec", "sector": "Minería e Industria", "atsType": "Trabajando / Corporativo", "baseUrl": "https://copec.trabajando.cl/", "searchUrl": "https://copec.trabajando.cl/?palabraClave={q}"},
    {"id": "cencosud", "name": "Cencosud", "sector": "Retail y E-commerce", "atsType": "SuccessFactors", "baseUrl": "https://empleos.cencosud.com/search/?locationsearch=Chile", "searchUrl": "https://empleos.cencosud.com/search/?q={q}&locationsearch=Chile"},
    {"id": "falabella", "name": "Falabella", "sector": "Retail y E-commerce", "atsType": "SuccessFactors", "baseUrl": "https://careers.falabella.com/search/?locationsearch=Chile", "searchUrl": "https://careers.falabella.com/search/?q={q}&locationsearch=Chile"},
    {"id": "walmart", "name": "Walmart Chile (Lider)", "sector": "Retail y E-commerce", "atsType": "Workday / Corporativo", "baseUrl": "https://walmartchile.trabajando.cl/", "searchUrl": "https://walmartchile.trabajando.cl/?palabraClave={q}"},
    {"id": "ripley", "name": "Ripley", "sector": "Retail y E-commerce", "atsType": "Trabajando / Corporativo", "baseUrl": "https://ripley.trabajando.cl/", "searchUrl": "https://ripley.trabajando.cl/?palabraClave={q}"},
    {"id": "meli", "name": "Mercado Libre Chile", "sector": "Retail y E-commerce", "atsType": "Eightfold / Corporativo", "baseUrl": "https://careers-meli.mercadolibre.com/?country=Chile", "searchUrl": "https://careers-meli.mercadolibre.com/?q={q}&country=Chile"},
    {"id": "entel", "name": "Entel", "sector": "Telecom, Energía y Transporte", "atsType": "Trabajando / Corporativo", "baseUrl": "https://entel.trabajando.cl/", "searchUrl": "https://entel.trabajando.cl/?palabraClave={q}"},
    {"id": "latam", "name": "LATAM Airlines", "sector": "Telecom, Energía y Transporte", "atsType": "Workday / Corporativo", "baseUrl": "https://careers.latamairlines.com/", "searchUrl": "https://careers.latamairlines.com/search/?q={q}"},
    {"id": "enel", "name": "Enel Chile", "sector": "Telecom, Energía y Transporte", "atsType": "Workday / Corporativo", "baseUrl": "https://jobs.enel.com/en_US/careers/SearchJobs/?492=13468", "searchUrl": "https://jobs.enel.com/en_US/careers/SearchJobs/{q}"},
    {"id": "metro", "name": "Metro de Santiago", "sector": "Telecom, Energía y Transporte", "atsType": "Trabajando / Corporativo", "baseUrl": "https://metro.trabajando.cl/", "searchUrl": "https://metro.trabajando.cl/?palabraClave={q}"},
]


def get_corporate_boards(keyword: str = "") -> dict[str, Any]:
    """Devuelve bolsas directas de grandes empresas chilenas con búsqueda prefiltrada por palabra clave."""
    kw = str(keyword or "").strip()[:80]
    encoded = quote_plus(kw) if kw else ""
    boards: list[dict[str, str]] = []
    sectors: list[str] = []
    for row in _CORPORATE_BOARDS:
        if row["sector"] not in sectors:
            sectors.append(row["sector"])
        url = row["searchUrl"].format(q=encoded) if encoded else row["baseUrl"]
        boards.append({
            "id": row["id"],
            "name": row["name"],
            "sector": row["sector"],
            "atsType": row["atsType"],
            "url": url,
        })
    return {
        "keyword": kw,
        "sectors": sectors,
        "boards": boards,
    }


def compare_offers(offers: list[dict[str, Any]]) -> dict[str, Any]:
    """Compara ofertas laborales finales ponderando sueldo líquido, horas mensuales de traslado y beneficios."""
    if not isinstance(offers, list) or not offers:
        return {"offers": [], "recommendedIndex": None}

    parsed_rows: list[dict[str, Any]] = []
    for idx, row in enumerate(offers[:6]):
        if not isinstance(row, dict):
            continue
        title = str(row.get("title") or f"Opción {idx + 1}").strip()[:140]
        company = str(row.get("company") or "Empresa").strip()[:120]
        modality = str(row.get("modality") or "presencial").strip().lower()
        try:
            net_salary = max(0.0, float(row.get("netSalaryClp") or 0))
        except (TypeError, ValueError):
            net_salary = 0.0
        try:
            travel_one_way = max(0.0, float(row.get("travelMinOneWay") or 0))
        except (TypeError, ValueError):
            travel_one_way = 0.0
        try:
            benefits = max(1.0, min(5.0, float(row.get("benefitsScore") or 3)))
        except (TypeError, ValueError):
            benefits = 3.0

        if "remoto" in modality:
            days_on_site = 0
        elif "hibrid" in modality or "híbrid" in modality:
            days_on_site = 10
        else:
            days_on_site = 22

        monthly_commute_hours = round((travel_one_way * 2.0 * days_on_site) / 60.0, 1)
        total_monthly_hours = 180.0 + monthly_commute_hours
        effective_hourly_clp = round(net_salary / total_monthly_hours) if net_salary > 0 else 0

        parsed_rows.append({
            "index": len(parsed_rows),
            "title": title,
            "company": company,
            "modality": modality,
            "netSalaryClp": round(net_salary),
            "travelMinOneWay": round(travel_one_way),
            "benefitsScore": round(benefits, 1),
            "monthlyCommuteHours": monthly_commute_hours,
            "effectiveHourlyClp": effective_hourly_clp,
        })

    if not parsed_rows:
        return {"offers": [], "recommendedIndex": None}

    max_eff = max((r["effectiveHourlyClp"] for r in parsed_rows), default=1) or 1
    best_idx = 0
    best_score = -1.0
    for r in parsed_rows:
        sal_norm = (r["effectiveHourlyClp"] / max_eff) * 100.0 if r["effectiveHourlyClp"] > 0 else 0.0
        # Penalización fuerte a traslados largos (>45h/mes = ~1h ida + 1h vuelta)
        commute_comfort = max(0.0, 100.0 - (r["monthlyCommuteHours"] * 1.8))
        mod_bonus = 100.0 if "remoto" in r["modality"] else (72.0 if "hibrid" in r["modality"] or "híbrid" in r["modality"] else 40.0)
        ben_norm = (r["benefitsScore"] / 5.0) * 100.0
        comfort = round(0.42 * sal_norm + 0.33 * commute_comfort + 0.15 * mod_norm_val(mod_bonus) + 0.10 * ben_norm)
        r["comfortScore"] = max(0, min(100, comfort))
        if comfort > best_score:
            best_score = comfort
            best_idx = r["index"]

    for r in parsed_rows:
        r["isRecommended"] = r["index"] == best_idx

    return {
        "offers": parsed_rows,
        "recommendedIndex": best_idx,
    }


def mod_norm_val(val: float) -> float:
    return val


_KIT_SYSTEM = (
    "Eres un coach laboral en Chile. Redactas mensajes breves, directos y profesionales para "
    "acompañar postulaciones en portales chilenos (Trabajando, AIRA, LinkedIn, correo). "
    "Sin inventar experiencia. Devuelve EXCLUSIVAMENTE JSON válido."
)

_INTERVIEW_SYSTEM = (
    "Eres un entrevistador técnico y de RR.HH. senior en Chile. Preparas al candidato para una "
    "entrevista real cruzando su CV con la oferta. Devuelve EXCLUSIVAMENTE JSON válido."
)


def generate_application_kit(
    resolved_cv: dict[str, Any],
    offer: dict[str, Any],
    settings: Any = None,
) -> dict[str, Any]:
    """Genera mensajes copy-paste (LinkedIn/correo, respuesta '¿Por qué postulas?' y guía de renta)."""
    cfg = local_ai.normalize_settings(settings or {})
    cv_text = local_ai._cv_context_for_ai(resolved_cv, max_chars=2600)
    title = str(offer.get("title") or "").strip()[:160]
    company = str(offer.get("company") or "").strip()[:120]
    desc = str(offer.get("description") or offer.get("matchReason") or "").strip()[:2400]
    if not title and not desc:
        raise local_ai.LocalAIError("Indica al menos el cargo o descripción de la oferta para generar el Kit.")

    user_prompt = (
        f"CARGO: {title}\nEMPRESA: {company}\nDETALLE OFERTA:\n{desc}\n\n"
        f"CV DEL CANDIDATO:\n{cv_text}\n\n"
        "Devuelve JSON exacto:\n"
        "{\n"
        '  "recruiterMessage": "Mensaje breve (3-4 líneas) listo para enviar por correo o LinkedIn al reclutador",\n'
        '  "whyCompanyAnswer": "Respuesta convincente (4-5 líneas) para formularios tipo AIRA/Workday: ¿Por qué quieres trabajar con nosotros y qué aportas?",\n'
        '  "salaryRangeTip": "Consejo práctico en CLP líquidos y cómo responder pretensión de renta según el mercado chileno"\n'
        "}"
    )
    parsed = local_ai.chat_json(cfg, _KIT_SYSTEM, user_prompt, max_tokens=1100, retries=1)
    rec_msg = str(parsed.get("recruiterMessage") or "").strip()[:900]
    why_ans = str(parsed.get("whyCompanyAnswer") or "").strip()[:1100]
    sal_tip = str(parsed.get("salaryRangeTip") or "").strip()[:500]
    plain = "\n\n".join(
        p for p in (
            f"MENSAJE RECLUTADOR:\n{rec_msg}" if rec_msg else "",
            f"¿POR QUÉ POSTULAS?:\n{why_ans}" if why_ans else "",
            f"PRETENSIÓN DE RENTA:\n{sal_tip}" if sal_tip else "",
        ) if p
    )
    return {
        "ok": True,
        "model": local_ai.get_usage_stats().get("lastModel") or cfg.get("model") or "",
        "recruiterMessage": rec_msg,
        "whyCompanyAnswer": why_ans,
        "salaryRangeTip": sal_tip,
        "plainTextSummary": plain,
    }


def generate_interview_prep(
    resolved_cv: dict[str, Any],
    offer: dict[str, Any],
    settings: Any = None,
) -> dict[str, Any]:
    """Genera preguntas técnicas, conductuales STAR, puntos débiles probables y preguntas al entrevistador."""
    cfg = local_ai.normalize_settings(settings or {})
    cv_text = local_ai._cv_context_for_ai(resolved_cv, max_chars=2800)
    title = str(offer.get("title") or "").strip()[:160]
    company = str(offer.get("company") or "").strip()[:120]
    desc = str(offer.get("description") or offer.get("notes") or "").strip()[:2400]
    if not title and not desc:
        raise local_ai.LocalAIError("Indica el cargo o descripción para preparar la entrevista.")

    user_prompt = (
        f"CARGO: {title}\nEMPRESA: {company}\nDETALLE:\n{desc}\n\n"
        f"CV DEL CANDIDATO:\n{cv_text}\n\n"
        "Devuelve JSON exacto:\n"
        "{\n"
        '  "technicalQuestions": [{"question": "...", "howToAnswer": "clave basada en su CV real"}],\n'
        '  "behavioralStarQuestions": [{"question": "...", "starHint": "cómo estructurar Situación-Tarea-Acción-Resultado"}],\n'
        '  "potentialWeaknesses": ["brecha o pregunta difícil probable 1", "brecha 2"],\n'
        '  "questionsToAsk": ["pregunta inteligente para hacerle al entrevistador 1", "pregunta 2"]\n'
        "}"
    )
    parsed = local_ai.chat_json(cfg, _INTERVIEW_SYSTEM, user_prompt, max_tokens=1600, retries=1)

    tech: list[dict[str, str]] = []
    for row in (parsed.get("technicalQuestions") or [])[:5]:
        if isinstance(row, dict) and row.get("question"):
            tech.append({
                "question": str(row["question"]).strip()[:240],
                "howToAnswer": str(row.get("howToAnswer") or "").strip()[:320],
            })

    star: list[dict[str, str]] = []
    for row in (parsed.get("behavioralStarQuestions") or [])[:4]:
        if isinstance(row, dict) and row.get("question"):
            star.append({
                "question": str(row["question"]).strip()[:240],
                "starHint": str(row.get("starHint") or "").strip()[:320],
            })

    return {
        "ok": True,
        "model": local_ai.get_usage_stats().get("lastModel") or cfg.get("model") or "",
        "technicalQuestions": tech,
        "behavioralStarQuestions": star,
        "potentialWeaknesses": local_ai._clean_str_list(parsed.get("potentialWeaknesses"), limit=4, max_len=240),
        "questionsToAsk": local_ai._clean_str_list(parsed.get("questionsToAsk"), limit=4, max_len=240),
    }
