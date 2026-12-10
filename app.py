"""CV Studio — Acero & Corte Láser
Local Flask web application for editing, auto-layout preview, ATS auditing, and dual PDF export.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import urllib.request
from pathlib import Path
import shutil
import tempfile
import threading
import time
import uuid
import webbrowser

try:
    from flask import Flask, Response, jsonify, render_template, request
    from services.ats_analyzer import audit_pdf_ats, fetch_full_job_text, match_job_description
    from services.image_processor import (
        inspect_photo,
        render_cropped_data_uri,
        save_uploaded_photo,
    )
    from services.pdf_exporter import (
        build_export_filenames,
        export_both_pdfs,
        find_browser,
        _slugify_person_name,
        postprocess_pdf,
        render_url_to_pdf,
    )
except ModuleNotFoundError:
    from services.bootstrap_env import ensure_runtime_dependencies

    if not ensure_runtime_dependencies(quiet=False):
        raise
    from flask import Flask, Response, jsonify, render_template, request
    from services.ats_analyzer import audit_pdf_ats, fetch_full_job_text, match_job_description
    from services.image_processor import (
        inspect_photo,
        render_cropped_data_uri,
        save_uploaded_photo,
    )
    from services.pdf_exporter import (
        build_export_filenames,
        export_both_pdfs,
        find_browser,
        _slugify_person_name,
        postprocess_pdf,
        render_url_to_pdf,
    )
from services.local_ai import (
    LocalAIError,
    adapt_cv_for_offer,
    apply_adaptation_patch_to_master,
    build_translation_plan,
    clear_model_cache,
    discover as discover_local_ai,
    extract_text_from_document,
    generate_enfoque_questions,
    get_access_tier_status,
    get_byok_key_status,
    normalize_settings as normalize_ai_settings,
    parse_cv_from_text,
    restructure_cv_for_enfoque,
    save_byok_keys,
    semantic_ats_analysis,
    suggest as suggest_with_local_ai,
    test_connection as test_local_ai,
    translate_chunk,
)
from services.qr_svg import generate_qr_svg
from services.recommendation_letter import (
    generate_questions as generate_rec_questions,
    generate_recommendation as generate_rec_letter,
)
from services.job_search import (
    DEFAULT_GEMINI_MODEL,
    JobSearchError,
    adapt_cv_for_job_preview,
    generate_cv_keywords_with_ai,
    geocode_address_chile,
    get_gemini_usage_stats,
    is_job_search_configured,
    list_gemini_models,
    run_regional_radar,
    search_jobs_chile,
    verify_job_search_password,
)
from services.career_hub import (
    compare_offers,
    delete_application,
    generate_application_kit,
    generate_interview_prep,
    get_applications_summary,
    get_chile_timing_status,
    get_corporate_boards,
    set_daily_goal,
    update_application,
    upsert_application,
)
from services.device_id import get_device_code
from services.updater import (
    UpdateError,
    check_for_updates,
    download_and_stage_update,
    launch_external_updater,
    load_local_version_info,
)
from services.tray_icon import WindowsTrayIcon
from services import storage as storage_service
from services.storage import (
    ASSETS_DIR,
    BASE_DIR,
    import_from_xlsx,
    list_backups,
    load_master_data,
    restore_backup,
    resolve_cv,
    save_master_data,
    validate_master_structure,
)

app = Flask(__name__, template_folder="templates", static_folder="static")
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024  # 16 MB max upload
app.config["HOST_GUARD_ENABLED"] = False
app.config["ALLOWED_HOSTS"] = {"127.0.0.1", "localhost", "::1"}
_ACTIVE_PORT = 5050
_TRAY_ICON: WindowsTrayIcon | None = None
_SHUTDOWN_LOCK = threading.Lock()


def shutdown_server(close_app_windows: bool = False) -> None:
    """Quita el icono de bandeja, cierra la ventana --app si aplica y detiene el servidor."""
    global _TRAY_ICON
    with _SHUTDOWN_LOCK:
        tray = _TRAY_ICON
        _TRAY_ICON = None
    if tray is not None:
        try:
            tray.stop()
        except Exception:
            pass
    try:
        from services.browser_opener import capture_cv_studio_window_state, close_cv_studio_app_windows

        capture_cv_studio_window_state()
        if close_app_windows:
            close_cv_studio_app_windows()
    except Exception:
        pass
    os._exit(0)


@app.before_request
def _guard_local_surface():
    """Protege la app local contra DNS rebinding y CSRF entre pestañas.

    Solo se activa cuando el servidor se inicia atado a loopback (el caso
    normal). El navegador headless de exportación usa 127.0.0.1, así que no
    se ve afectado.
    """
    if not app.config.get("HOST_GUARD_ENABLED"):
        return None
    allowed = app.config.get("ALLOWED_HOSTS") or {"127.0.0.1", "localhost", "::1"}
    host = (request.host or "").split(":")[0].strip("[]").lower()
    if host and host not in allowed:
        return jsonify({"error": "Host no permitido para esta aplicación local."}), 403
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("Origin")
        if origin:
            from urllib.parse import urlparse

            origin_host = (urlparse(origin).hostname or "").lower()
            if origin_host and origin_host not in allowed:
                return jsonify({"error": "Origen de la petición no permitido."}), 403
    return None

# Short-lived cache for auditing/printing unsaved in-memory states
_TEMP_STATE_CACHE: dict[str, tuple[float, dict]] = {}
_CACHE_LOCK = threading.Lock()


def _put_temp_state(master_data: dict) -> str:
    token = uuid.uuid4().hex
    now = time.time()
    with _CACHE_LOCK:
        expired = [k for k, (ts, _) in _TEMP_STATE_CACHE.items() if now - ts > 120]
        for k in expired:
            del _TEMP_STATE_CACHE[k]
        _TEMP_STATE_CACHE[token] = (now, master_data)
    return token


def _get_temp_state(token: str | None) -> dict | None:
    if not token:
        return None
    with _CACHE_LOCK:
        entry = _TEMP_STATE_CACHE.get(token)
        return entry[1] if entry else None


def _safe_json_for_script(obj: object) -> str:
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


def _build_qr_for_cv(resolved_cv: dict) -> str:
    qr = resolved_cv.get("qr") or {}
    if not qr.get("enabled"):
        return ""
    url = (qr.get("url") or "").strip()
    if not url:
        return ""
    try:
        return generate_qr_svg(url, fg="#0F172A", bg="#FFFFFF", size=72, quiet=2)
    except Exception:
        return ""


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/print/<variant>")
def print_sheet(variant: str):
    if variant not in ("ats", "visual"):
        return ("Variant not found", 404)

    token = request.args.get("token")
    master = _get_temp_state(token) or load_master_data()
    preset_id = request.args.get("preset") or master.get("activePresetId")
    lang = request.args.get("lang") or master.get("activeLanguage") or "es"
    resolved = resolve_cv(master, preset_id=preset_id, lang=lang)

    photo_uri = render_cropped_data_uri(resolved.get("photo"), ASSETS_DIR) if variant == "visual" else None
    qr_svg = _build_qr_for_cv(resolved) if variant == "visual" else ""
    paper_size = (resolved.get("layout") or {}).get("paperSize", "letter")

    payload = {
        "cv": resolved,
        "photoDataUri": photo_uri,
        "qrSvg": qr_svg,
        "lang": resolved.get("lang", "es"),
    }
    return render_template(
        "print_sheet.html",
        variant=variant,
        paper_size=paper_size,
        payload_json=_safe_json_for_script(payload),
        doc_title=f"CV {variant.upper()} — {(resolved.get('personal') or {}).get('fullName', '')}",
    )


@app.get("/api/cv")
def api_get_cv():
    master = load_master_data()
    resolved = resolve_cv(master)
    photo_cfg = master.get("photo") or {}
    photo_filename = os.path.basename(photo_cfg.get("filename") or "foto.jpg")
    try:
        photo_info = inspect_photo(ASSETS_DIR / photo_filename)
    except Exception as exc:
        photo_info = {"exists": False, "filename": photo_filename, "width": 0, "height": 0, "sizeKb": 0.0,
                      "lowResWarning": False, "error": str(exc)}
    try:
        photo_uri = render_cropped_data_uri(photo_cfg, ASSETS_DIR)
    except Exception:
        photo_uri = None
    qr_url = ((master.get("qr") or {}).get("url") or "").strip()
    qr_svg = ""
    if qr_url:
        try:
            qr_svg = generate_qr_svg(qr_url, fg="#0F172A", bg="#FFFFFF", size=72, quiet=2)
        except Exception:
            qr_svg = ""

    ats_name, vis_name = build_export_filenames(resolved)
    return jsonify({
        "master": master,
        "photoInfo": photo_info,
        "photoDataUri": photo_uri,
        "qrSvg": qr_svg,
        "backups": list_backups(),
        "browserAvailable": bool(find_browser()),
        "outputDir": str(BASE_DIR),
        "expectedFilenames": {"ats": ats_name, "visual": vis_name},
        "installedFonts": storage_service.detect_installed_fonts(),
        "storageWarning": storage_service.LAST_LOAD_WARNING or "",
    })


@app.put("/api/cv")
def api_put_cv():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"error": "Estructura JSON inválida."}), 400
    master = body.get("master") if isinstance(body.get("master"), dict) else body
    if "personal" not in master or "sections" not in master:
        return jsonify({"error": "Estructura JSON inválida."}), 400
    structure_errors = validate_master_structure(master)
    if structure_errors:
        return jsonify({
            "error": "No se guardó: el CV tiene datos con una estructura inválida.",
            "details": structure_errors,
        }), 422
    backup_label = str(body.get("backupLabel") or "")[:40]
    saved = save_master_data(master, backup_label=backup_label)
    storage_service.LAST_LOAD_WARNING = ""
    return jsonify({
        "ok": True,
        "master": saved,
        "backups": list_backups(),
    })


@app.post("/api/export")
def api_export():
    body = request.get_json(silent=True) or {}
    master = body.get("master")
    if isinstance(master, dict) and "personal" in master and "sections" in master:
        structure_errors = validate_master_structure(master)
        if structure_errors:
            return jsonify({
                "error": "No se exportó: el CV tiene datos con una estructura inválida.",
                "details": structure_errors,
            }), 422
        master = save_master_data(master)
    else:
        master = load_master_data()

    preset_id = body.get("presetId") or master.get("activePresetId") or "preset-integral"
    lang = body.get("lang") or master.get("activeLanguage") or "es"
    layout_cfg = master.get("layout") or {}
    open_files = body.get("openFiles")
    if open_files is None:
        open_files = bool(layout_cfg.get("openAfterExport", True))

    resolved = resolve_cv(master, preset_id=preset_id, lang=lang)
    base_url = request.host_url.rstrip("/")

    try:
        result = export_both_pdfs(
            base_url=base_url,
            resolved_cv=resolved,
            output_dir=BASE_DIR,
            preset_id=preset_id,
            lang=lang,
            open_files=bool(open_files),
        )
        warnings: list[str] = []
        for key, label in (("ats", "CV ATS"), ("visual", "CV Visual")):
            verification = (result.get(key) or {}).get("verification") or {}
            if verification and not verification.get("ok"):
                missing = ", ".join(verification.get("missing") or [])
                warnings.append(
                    f"{label}: {verification.get('missingCount', 0)} texto(s) no encontrados en el PDF "
                    f"({missing}). Puede haber recorte por métricas; revisa el PDF antes de enviarlo."
                )
        return jsonify({
            "ok": True,
            "presetId": preset_id,
            "lang": lang,
            "ats": result["ats"],
            "visual": result["visual"],
            "warnings": warnings,
        })
    except PermissionError as exc:
        return jsonify({"error": str(exc)}), 409
    except Exception as exc:
        return jsonify({"error": f"Error al exportar PDFs: {exc}"}), 500


@app.post("/api/photo")
def api_upload_photo():
    if "photo" not in request.files:
        return jsonify({"error": "No se adjuntó ninguna imagen."}), 400
    file = request.files["photo"]
    raw = file.read()
    if not raw:
        return jsonify({"error": "El archivo de imagen está vacío."}), 400
    try:
        info = save_uploaded_photo(raw, file.filename or "foto.jpg", ASSETS_DIR)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 400

    master = load_master_data()
    photo_cfg = master.setdefault("photo", {})
    photo_cfg["filename"] = info["filename"]
    photo_cfg["enabled"] = True
    save_master_data(master)
    uri = render_cropped_data_uri(photo_cfg, ASSETS_DIR)
    return jsonify({"ok": True, "photoInfo": info, "photoDataUri": uri})


@app.post("/api/photo/preview")
def api_preview_photo():
    body = request.get_json(silent=True) or {}
    photo_cfg = body.get("photo") or {}
    try:
        uri = render_cropped_data_uri(photo_cfg, ASSETS_DIR)
    except Exception as exc:
        return jsonify({"photoDataUri": None, "warning": f"No se pudo procesar la fotografía: {exc}"})
    return jsonify({"photoDataUri": uri})


@app.post("/api/qr")
def api_qr():
    body = request.get_json(silent=True) or {}
    url = (body.get("url") or "").strip()
    if not url:
        return jsonify({"qrSvg": ""})
    try:
        svg = generate_qr_svg(url, fg="#0F172A", bg="#FFFFFF", size=72, quiet=2)
        return jsonify({"qrSvg": svg})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 400


# ---------------------------------------------------------------------------
# IA local: detección de proveedores, traducción ES→EN y sugerencias
# ---------------------------------------------------------------------------
def _ai_settings_from_body(body: dict) -> dict:
    raw = body.get("settings") if isinstance(body.get("settings"), dict) else body
    return normalize_ai_settings(raw)


def _master_from_body(body: dict) -> dict:
    master = body.get("master")
    if isinstance(master, dict) and "personal" in master and "sections" in master:
        return master
    return load_master_data()


@app.post("/api/ai/status")
def api_ai_status():
    body = request.get_json(silent=True) or {}
    settings = _ai_settings_from_body(body)
    if body.get("refresh"):
        clear_model_cache()
    try:
        return jsonify(discover_local_ai(settings))
    except Exception as exc:
        return jsonify({"error": f"No se pudo detectar la IA local: {exc}"}), 500


@app.post("/api/ai/test")
def api_ai_test():
    body = request.get_json(silent=True) or {}
    try:
        return jsonify(test_local_ai(_ai_settings_from_body(body)))
    except LocalAIError as exc:
        return jsonify({"error": str(exc)}), 502
    except Exception as exc:
        return jsonify({"error": f"Error inesperado al probar la IA local: {exc}"}), 500


@app.get("/api/ai/keys")
def api_ai_keys_get():
    return jsonify({
        "ok": True,
        "keys": get_byok_key_status(),
        "accessTier": get_access_tier_status(),
    })


@app.post("/api/ai/keys")
def api_ai_keys_save():
    body = request.get_json(silent=True) or {}
    raw_keys = body.get("keys") if isinstance(body.get("keys"), dict) else {}
    try:
        updated = save_byok_keys(raw_keys)
        return jsonify({
            "ok": True,
            "keys": updated,
            "accessTier": get_access_tier_status(),
        })
    except Exception as exc:
        return jsonify({"error": f"No se pudieron guardar las claves API: {exc}"}), 500


@app.post("/api/ai/translate/plan")
def api_ai_translate_plan():
    body = request.get_json(silent=True) or {}
    master = _master_from_body(body)
    settings = _ai_settings_from_body(body)
    mode = str(body.get("mode") or "pending")
    target_lang = str(body.get("targetLang") or "en").lower()
    try:
        plan = build_translation_plan(
            master,
            mode=mode,
            target_lang=target_lang,
            provider_id=settings["providerId"],
            model=settings["model"],
        )
        return jsonify(plan)
    except Exception as exc:
        return jsonify({"error": f"No se pudo preparar la traducción: {exc}"}), 500


@app.post("/api/ai/translate/chunk")
def api_ai_translate_chunk():
    body = request.get_json(silent=True) or {}
    chunk = body.get("chunk") if isinstance(body.get("chunk"), dict) else {}
    entries = chunk.get("entries") if isinstance(chunk.get("entries"), list) else []
    if not entries:
        return jsonify({"error": "Lote de traducción vacío."}), 400
    if len(entries) > 120:
        return jsonify({"error": "Lote demasiado grande (máximo 120 entradas)."}), 400

    clean_entries: list[dict] = []
    for entry in entries[:120]:
        if not isinstance(entry, dict):
            continue
        eid = str(entry.get("id") or "")[:40]
        source = entry.get("source")
        if not eid or not isinstance(source, (str, list)):
            continue
        if isinstance(source, list):
            source = [str(value)[:4000] for value in source[:40]]
        else:
            source = str(source)[:4000]
        clean_entries.append(
            {"id": eid, "kind": str(entry.get("kind") or "text")[:40], "source": source}
        )
    if not clean_entries:
        return jsonify({"error": "Ninguna entrada válida en el lote de traducción."}), 400

    settings = _ai_settings_from_body(body)
    target_lang = str(body.get("targetLang") or "en").lower()
    try:
        return jsonify(translate_chunk(clean_entries, settings, target_lang=target_lang))
    except LocalAIError as exc:
        return jsonify({"error": str(exc)}), 502
    except Exception as exc:
        return jsonify({"error": f"Error inesperado al traducir: {exc}"}), 500


@app.post("/api/ai/suggest")
def api_ai_suggest():
    body = request.get_json(silent=True) or {}
    master = _master_from_body(body)
    preset_id = body.get("presetId") or master.get("activePresetId") or "preset-integral"
    lang = body.get("lang") or master.get("activeLanguage") or "es"
    resolved = resolve_cv(master, preset_id=preset_id, lang=lang)
    settings = _ai_settings_from_body(body)
    try:
        return jsonify(
            suggest_with_local_ai(
                resolved,
                settings,
                job_description=str(body.get("jobDescription") or ""),
                lang=str(lang),
            )
        )
    except LocalAIError as exc:
        return jsonify({"error": str(exc)}), 502
    except Exception as exc:
        return jsonify({"error": f"Error inesperado al pedir sugerencias: {exc}"}), 500


@app.post("/api/ai/recommendation/questions")
def api_ai_recommendation_questions():
    body = request.get_json(silent=True) or {}
    master = _master_from_body(body)
    preset_id = body.get("presetId") or master.get("activePresetId") or "preset-integral"
    lang = body.get("lang") or master.get("activeLanguage") or "es"
    resolved = resolve_cv(master, preset_id=preset_id, lang=lang)
    settings = _ai_settings_from_body(body)
    config = body.get("config") if isinstance(body.get("config"), dict) else {}
    try:
        return jsonify(generate_rec_questions(resolved, settings, config))
    except LocalAIError as exc:
        return jsonify({"error": str(exc)}), 502
    except Exception as exc:
        return jsonify({"error": f"Error inesperado al generar preguntas: {exc}"}), 500


@app.post("/api/ai/recommendation/generate")
def api_ai_recommendation_generate():
    body = request.get_json(silent=True) or {}
    master = _master_from_body(body)
    preset_id = body.get("presetId") or master.get("activePresetId") or "preset-integral"
    lang = body.get("lang") or master.get("activeLanguage") or "es"
    resolved = resolve_cv(master, preset_id=preset_id, lang=lang)
    settings = _ai_settings_from_body(body)
    config = body.get("config") if isinstance(body.get("config"), dict) else {}
    answers = body.get("answers") if isinstance(body.get("answers"), list) else []
    refinement = str(body.get("refinement") or "")
    previous_draft = body.get("previousDraft") if isinstance(body.get("previousDraft"), dict) else None
    offer_context_text = str(body.get("offerContextText") or "")
    try:
        return jsonify(
            generate_rec_letter(
                resolved,
                settings,
                config,
                answers,
                refinement=refinement,
                previous_draft=previous_draft,
                offer_context_text=offer_context_text,
            )
        )
    except LocalAIError as exc:
        return jsonify({"error": str(exc)}), 502
    except Exception as exc:
        return jsonify({"error": f"Error inesperado al generar la carta: {exc}"}), 500


def _source_cv_for_enfoque(body: dict) -> dict:
    explicit_cv = body.get("cv")
    if isinstance(explicit_cv, dict) and isinstance(explicit_cv.get("personal"), dict) and isinstance(explicit_cv.get("sections"), list):
        return explicit_cv
    master = _master_from_body(body)
    preset_id = body.get("presetId") or master.get("activePresetId") or "preset-integral"
    lang = body.get("lang") or master.get("activeLanguage") or "es"
    return resolve_cv(master, preset_id=preset_id, lang=lang)


@app.post("/api/enfoques/ai-questions")
def api_enfoque_ai_questions():
    body = request.get_json(silent=True) or {}
    enfoque_name = str(body.get("enfoqueName") or "").strip()
    if not enfoque_name:
        return jsonify({"error": "Debes indicar el nombre del enfoque."}), 400
    cv_source = _source_cv_for_enfoque(body)
    settings = _ai_settings_from_body(body)
    target_goal = str(body.get("targetGoal") or "")
    try:
        return jsonify(generate_enfoque_questions(cv_source, enfoque_name, target_goal, settings))
    except LocalAIError as exc:
        return jsonify({"error": str(exc)}), 502
    except Exception as exc:
        return jsonify({"error": f"Error al generar preguntas del enfoque: {exc}"}), 500


@app.post("/api/enfoques/ai-restructure")
def api_enfoque_ai_restructure():
    body = request.get_json(silent=True) or {}
    enfoque_name = str(body.get("enfoqueName") or "").strip()
    if not enfoque_name:
        return jsonify({"error": "Debes indicar el nombre del enfoque."}), 400
    cv_source = _source_cv_for_enfoque(body)
    settings = _ai_settings_from_body(body)
    target_goal = str(body.get("targetGoal") or "")
    answers = body.get("answers") if isinstance(body.get("answers"), list) else []
    try:
        return jsonify(restructure_cv_for_enfoque(cv_source, enfoque_name, target_goal, answers, settings))
    except LocalAIError as exc:
        return jsonify({"error": str(exc)}), 502
    except Exception as exc:
        return jsonify({"error": f"Error al reestructurar el CV para el enfoque: {exc}"}), 500


@app.get("/print/recommendation")
def print_recommendation_letter():
    token = request.args.get("token")
    payload = _get_temp_state(token)
    if not isinstance(payload, dict) or not isinstance(payload.get("letter"), dict):
        return ("Recommendation letter preview expired or not found", 404)
    letter = payload["letter"]
    paper_size = str(payload.get("paperSize") or "letter").lower()
    if paper_size not in ("letter", "a4"):
        paper_size = "letter"
    lang = str(payload.get("lang") or "es").lower()
    return render_template(
        "print_letter.html",
        letter=letter,
        paper_size=paper_size,
        lang=lang,
        doc_title=letter.get("subject_line") or "Carta de Recomendación",
    )


def _normalize_letter_for_pdf(raw_letter: dict) -> dict:
    raw_paragraphs = raw_letter.get("paragraphs")
    paragraphs: list[str] = []
    if isinstance(raw_paragraphs, list):
        paragraphs = [str(p).strip() for p in raw_paragraphs if str(p).strip()]
    if not paragraphs:
        body_text = str(raw_letter.get("body") or "").strip()
        if body_text:
            paragraphs = [blk.strip() for blk in body_text.split("\n\n") if blk.strip()]
    return {
        "date_line": str(raw_letter.get("date_line") or "").strip(),
        "recipient_line": str(raw_letter.get("recipient_line") or "").strip(),
        "subject_line": str(raw_letter.get("subject_line") or "").strip(),
        "salutation": str(raw_letter.get("salutation") or "").strip(),
        "paragraphs": paragraphs,
        "closing": str(raw_letter.get("closing") or "").strip(),
        "signature_name": str(raw_letter.get("signature_name") or "").strip(),
        "signature_title": str(raw_letter.get("signature_title") or "").strip(),
        "signature_org": str(raw_letter.get("signature_org") or "").strip(),
        "signature_contact": str(raw_letter.get("signature_contact") or "").strip(),
    }


@app.post("/api/ai/recommendation/pdf")
def api_ai_recommendation_pdf():
    body = request.get_json(silent=True) or {}
    raw_letter = body.get("letter") if isinstance(body.get("letter"), dict) else {}
    letter = _normalize_letter_for_pdf(raw_letter)
    if not letter["paragraphs"]:
        return jsonify({"error": "La carta no tiene contenido para exportar a PDF."}), 400

    candidate_name = str(body.get("candidateName") or "").strip()
    if not candidate_name:
        master = load_master_data()
        candidate_name = str((master.get("personal") or {}).get("fullName") or "").strip()
    slug = _slugify_person_name(candidate_name)
    lang = str(body.get("lang") or "es").strip().lower()
    if lang not in ("es", "en", "pt"):
        lang = "es"
    paper_size = str(body.get("paperSize") or "letter").strip().lower()
    if paper_size not in ("letter", "a4"):
        paper_size = "letter"

    token = _put_temp_state({"letter": letter, "paperSize": paper_size, "lang": lang})
    base_url = request.host_url.rstrip("/")
    print_url = f"{base_url}/print/recommendation?token={token}"

    tmp_dir = Path(tempfile.mkdtemp(prefix="cv_letter_pdf_"))
    try:
        raw_pdf = tmp_dir / "letter_raw.pdf"
        final_pdf = tmp_dir / "letter_final.pdf"
        render_url_to_pdf(print_url, raw_pdf)
        postprocess_pdf(
            raw_pdf,
            final_pdf,
            metadata={
                "title": letter.get("subject_line") or f"Carta de Recomendación — {candidate_name}",
                "author": letter.get("signature_name") or candidate_name,
                "subject": "Carta de Recomendación Profesional",
                "keywords": "Carta de Recomendación, CV Studio",
            },
        )
        pdf_bytes = final_pdf.read_bytes()
        suffix = f"_{lang.upper()}" if lang != "es" else ""
        filename = f"Carta_Recomendacion_{slug}{suffix}.pdf"
        return Response(
            pdf_bytes,
            mimetype="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except Exception as exc:
        return jsonify({"error": f"No se pudo generar el PDF de la carta: {exc}"}), 500
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


@app.get("/api/jobs/models")
def api_jobs_models():
    refresh = request.args.get("refresh") == "1"
    return jsonify({
        "configured": is_job_search_configured(),
        "accessTier": get_access_tier_status(),
        "models": list_gemini_models(force_refresh=refresh),
        "defaultModel": DEFAULT_GEMINI_MODEL,
        "usage": get_gemini_usage_stats(),
    })


@app.post("/api/jobs/unlock")
def api_jobs_unlock():
    if not is_job_search_configured():
        return jsonify({
            "error": "El Mapeo Laboral requiere una clave gratuita de Google Gemini (ingrésala en ⋯ Más → Mis claves API o usa un activador Full)."
        }), 403
    return jsonify({"ok": True})


@app.get("/api/device-code")
def api_device_code():
    return jsonify({
        "ok": True,
        "code": get_device_code(),
        "accessTier": get_access_tier_status(),
    })


@app.get("/api/update/status")
def api_update_status():
    force = request.args.get("force") == "1"
    status = check_for_updates(force=force, base_dir=BASE_DIR)
    status["accessTier"] = get_access_tier_status()
    return jsonify(status)


@app.post("/api/update/apply")
def api_update_apply():
    status = check_for_updates(force=True, base_dir=BASE_DIR)
    if not status.get("configured"):
        return jsonify({"error": "El repositorio de actualizaciones aún no está configurado en version.json."}), 400
    if not status.get("ok"):
        return jsonify({"error": status.get("error") or "No se pudo conectar con GitHub."}), 502
    download_url = status.get("downloadUrl")
    if not download_url:
        return jsonify({"error": "No se encontró un enlace de descarga válido para la actualización."}), 400
    try:
        staged_dir = download_and_stage_update(download_url)
        launch_external_updater(staged_dir, base_dir=BASE_DIR, port=_ACTIVE_PORT)
    except UpdateError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"error": f"No se pudo preparar la actualización: {exc}"}), 500

    # Cierra este servidor brevemente para que el actualizador copie archivos sin bloqueos y relance la app.
    threading.Timer(0.7, lambda: shutdown_server(close_app_windows=False)).start()
    return jsonify({
        "ok": True,
        "restarting": True,
        "targetVersion": status.get("latestVersion") or status.get("currentVersion"),
        "message": "Actualización descargada. Reiniciando CV Studio conservando tus datos y claves...",
    })


@app.post("/api/jobs/search")
def api_jobs_search():
    if not is_job_search_configured():
        return jsonify({"error": "Configura tu clave gratuita de Google Gemini en ⋯ Más → Mis claves API para usar el Mapeo Laboral."}), 403
    body = request.get_json(silent=True) or {}
    master = _master_from_body(body)
    preset_id = body.get("presetId") or master.get("activePresetId") or "preset-integral"
    lang = body.get("lang") or master.get("activeLanguage") or "es"
    resolved = resolve_cv(master, preset_id=preset_id, lang=lang)
    filters = body.get("filters") if isinstance(body.get("filters"), dict) else {}
    gemini_model = str(body.get("geminiModel") or DEFAULT_GEMINI_MODEL)
    try:
        return jsonify(search_jobs_chile(resolved, filters, gemini_model=gemini_model))
    except JobSearchError as exc:
        return jsonify({"error": str(exc)}), 502
    except Exception as exc:
        return jsonify({"error": f"Error inesperado al buscar empleos: {exc}"}), 500


@app.post("/api/jobs/adapt-preview")
def api_jobs_adapt_preview():
    if not is_job_search_configured():
        return jsonify({"error": "Configura tu clave gratuita de Google Gemini en ⋯ Más → Mis claves API."}), 403
    body = request.get_json(silent=True) or {}
    master = _master_from_body(body)
    preset_id = body.get("presetId") or master.get("activePresetId") or "preset-integral"
    lang = body.get("lang") or master.get("activeLanguage") or "es"
    resolved = resolve_cv(master, preset_id=preset_id, lang=lang)
    job = body.get("job") if isinstance(body.get("job"), dict) else {}
    if not job.get("title"):
        return jsonify({"error": "Falta la información de la oferta."}), 400
    ai_cfg = _ai_settings_from_body(body)
    gemini_model = str(body.get("geminiModel") or DEFAULT_GEMINI_MODEL)
    try:
        return jsonify(adapt_cv_for_offer(resolved, job, settings=ai_cfg))
    except LocalAIError:
        try:
            return jsonify(adapt_cv_for_job_preview(resolved, job, gemini_model=gemini_model))
        except JobSearchError as exc:
            return jsonify({"error": str(exc)}), 502
    except Exception as exc:
        return jsonify({"error": f"Error inesperado al adaptar CV: {exc}"}), 500


@app.get("/api/jobs/geocode")
def api_jobs_geocode():
    if not is_job_search_configured():
        return jsonify({"error": "Configura tu clave gratuita de Google Gemini en ⋯ Más → Mis claves API."}), 403
    q = str(request.args.get("q") or "").strip()
    return jsonify({"results": geocode_address_chile(q, limit=5)})


@app.post("/api/jobs/keywords")
def api_jobs_keywords():
    if not is_job_search_configured():
        return jsonify({"error": "Configura tu clave gratuita de Google Gemini en ⋯ Más → Mis claves API."}), 403
    body = request.get_json(silent=True) or {}
    master = _master_from_body(body)
    preset_id = body.get("presetId") or master.get("activePresetId") or "preset-integral"
    lang = body.get("lang") or master.get("activeLanguage") or "es"
    resolved = resolve_cv(master, preset_id=preset_id, lang=lang)
    ai_cfg = _ai_settings_from_body(body)
    force_refresh = bool(body.get("refresh"))
    return jsonify(generate_cv_keywords_with_ai(resolved, ai_cfg, force_refresh=force_refresh))


@app.post("/api/ats-audit")
def api_ats_audit():
    body = request.get_json(silent=True) or {}
    master = body.get("master")
    if not (isinstance(master, dict) and "personal" in master and "sections" in master):
        master = load_master_data()

    preset_id = body.get("presetId") or master.get("activePresetId") or "preset-integral"
    lang = body.get("lang") or master.get("activeLanguage") or "es"
    job_desc = (body.get("jobDescription") or "").strip()[:20000]
    structure_errors = validate_master_structure(master)
    if structure_errors:
        return jsonify({"error": "El CV tiene datos con una estructura inválida.", "details": structure_errors}), 400
    resolved = resolve_cv(master, preset_id=preset_id, lang=lang)

    token = _put_temp_state(master)
    base_url = request.host_url.rstrip("/")
    ats_url = f"{base_url}/print/ats?preset={preset_id}&lang={lang}&token={token}"

    tmp_dir = Path(tempfile.mkdtemp(prefix="cv_audit_"))
    try:
        tmp_pdf = tmp_dir / "audit_ats.pdf"
        render_url_to_pdf(ats_url, tmp_pdf)
        audit = audit_pdf_ats(tmp_pdf, resolved)
        jd_match = match_job_description(audit["extracted"]["text"], job_desc) if job_desc else None
        return jsonify({
            "ok": True,
            "audit": audit,
            "jobMatch": jd_match,
        })
    except Exception as exc:
        return jsonify({"error": f"No se pudo auditar el PDF ATS: {exc}"}), 500
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


@app.post("/api/offer/fetch-url")
def api_offer_fetch_url():
    body = request.get_json(silent=True) or {}
    url = str(body.get("url") or "").strip()
    return jsonify(fetch_full_job_text(url))


@app.post("/api/ats-semantic")
def api_ats_semantic():
    body = request.get_json(silent=True) or {}
    master = _master_from_body(body)
    preset_id = body.get("presetId") or master.get("activePresetId") or "preset-integral"
    lang = body.get("lang") or master.get("activeLanguage") or "es"
    resolved = resolve_cv(master, preset_id=preset_id, lang=lang)
    ai_cfg = _ai_settings_from_body(body)

    job_desc = str(body.get("jobDescription") or "").strip()
    offer_url = str(body.get("url") or "").strip()
    fetched_meta = None
    if len(job_desc) < 40 and offer_url:
        fetched = fetch_full_job_text(offer_url)
        if fetched.get("ok") and fetched.get("text"):
            job_desc = str(fetched["text"])
            fetched_meta = {"title": fetched.get("title", ""), "company": fetched.get("company", "")}

    try:
        res = semantic_ats_analysis(resolved, job_desc, settings=ai_cfg)
        if fetched_meta:
            res["fetchedOffer"] = fetched_meta
            res["fetchedText"] = job_desc
        return jsonify(res)
    except LocalAIError as exc:
        return jsonify({"error": str(exc)}), 502
    except Exception as exc:
        return jsonify({"error": f"Error en análisis semántico ATS: {exc}"}), 500


@app.post("/api/offer/adapt")
def api_offer_adapt():
    body = request.get_json(silent=True) or {}
    master = _master_from_body(body)
    preset_id = body.get("presetId") or master.get("activePresetId") or "preset-integral"
    lang = body.get("lang") or master.get("activeLanguage") or "es"
    resolved = resolve_cv(master, preset_id=preset_id, lang=lang)
    ai_cfg = _ai_settings_from_body(body)
    offer = body.get("offer") if isinstance(body.get("offer"), dict) else {}
    try:
        return jsonify(adapt_cv_for_offer(resolved, offer, settings=ai_cfg))
    except LocalAIError as exc:
        return jsonify({"error": str(exc)}), 502
    except Exception as exc:
        return jsonify({"error": f"Error al adaptar el CV para la oferta: {exc}"}), 500


@app.post("/api/offer/adapt-pdf")
def api_offer_adapt_pdf():
    body = request.get_json(silent=True) or {}
    master = _master_from_body(body)
    structure_errors = validate_master_structure(master)
    if structure_errors:
        return jsonify({"error": "El CV tiene datos con una estructura inválida.", "details": structure_errors}), 422

    preset_id = body.get("presetId") or master.get("activePresetId") or "preset-integral"
    lang = body.get("lang") or master.get("activeLanguage") or "es"
    patch = body.get("patch") if isinstance(body.get("patch"), dict) else {}

    patched_master = apply_adaptation_patch_to_master(master, preset_id, lang, patch)
    resolved = resolve_cv(patched_master, preset_id=preset_id, lang=lang)
    person_slug = _slugify_person_name((resolved.get("personal") or {}).get("fullName", ""))
    target_tag = str(body.get("offerCompany") or body.get("offerTitle") or "Oferta").strip()
    target_slug = _slugify_person_name(target_tag) if target_tag else "Oferta"
    suffix = f"_{lang.upper()}" if str(lang).lower() != "es" else ""
    filename = f"CV_ATS_{person_slug}_{target_slug}{suffix}.pdf"

    token = _put_temp_state(patched_master)
    base_url = request.host_url.rstrip("/")
    ats_url = f"{base_url}/print/ats?preset={preset_id}&lang={lang}&token={token}"

    tmp_dir = Path(tempfile.mkdtemp(prefix="cv_adapt_pdf_"))
    try:
        raw_pdf = tmp_dir / "adapt_raw.pdf"
        final_pdf = tmp_dir / "adapt_final.pdf"
        render_url_to_pdf(ats_url, raw_pdf)
        postprocess_pdf(
            raw_pdf,
            final_pdf,
            metadata={
                "title": f"CV ATS — {(resolved.get('personal') or {}).get('fullName', '')}",
                "author": (resolved.get("personal") or {}).get("fullName", ""),
                "subject": f"CV adaptado para {target_tag}",
                "keywords": ", ".join((patch.get("keywordsToAdd") or [])[:10]),
            },
        )
        pdf_bytes = final_pdf.read_bytes()
        return Response(
            pdf_bytes,
            mimetype="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except Exception as exc:
        return jsonify({"error": f"No se pudo generar el PDF ATS adaptado: {exc}"}), 500
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# ---------------------------------------------------------------------------
# Central de Empleo (P4 CRM, P5 Timing, P6 Bolsas, P7 Radar, P9 Kit/Entrevista/Comparador)
# ---------------------------------------------------------------------------
@app.get("/api/career/timing")
def api_career_timing():
    return jsonify({"ok": True, **get_chile_timing_status()})


@app.get("/api/applications")
def api_applications_list():
    summary = get_applications_summary()
    return jsonify({"ok": True, **summary, "timing": get_chile_timing_status()})


@app.post("/api/applications")
def api_applications_upsert():
    body = request.get_json(silent=True) or {}
    item = upsert_application(body)
    return jsonify({"ok": True, "item": item, **get_applications_summary()})


@app.patch("/api/applications/<app_id>")
def api_applications_patch(app_id: str):
    body = request.get_json(silent=True) or {}
    updated = update_application(app_id, body)
    if updated is None:
        return jsonify({"error": "Postulación no encontrada."}), 404
    return jsonify({"ok": True, "item": updated, **get_applications_summary()})


@app.delete("/api/applications/<app_id>")
def api_applications_delete(app_id: str):
    if not delete_application(app_id):
        return jsonify({"error": "Postulación no encontrada."}), 404
    return jsonify({"ok": True, **get_applications_summary()})


@app.post("/api/applications/goal")
def api_applications_goal():
    body = request.get_json(silent=True) or {}
    return jsonify({"ok": True, **set_daily_goal(body.get("dailyGoal") or 10)})


@app.get("/api/career/boards")
def api_career_boards():
    kw = str(request.args.get("q") or "").strip()
    return jsonify({"ok": True, **get_corporate_boards(keyword=kw)})


@app.post("/api/career/radar")
def api_career_radar():
    body = request.get_json(silent=True) or {}
    master = _master_from_body(body)
    preset_id = body.get("presetId") or master.get("activePresetId") or "preset-integral"
    lang = body.get("lang") or master.get("activeLanguage") or "es"
    resolved = resolve_cv(master, preset_id=preset_id, lang=lang)
    kws = body.get("keywords") if isinstance(body.get("keywords"), list) else None
    home_loc = str(body.get("homeLocation") or "").strip()
    try:
        return jsonify(run_regional_radar(resolved, keywords=kws, home_location=home_loc))
    except Exception as exc:
        return jsonify({"error": f"Error al ejecutar radar regional: {exc}"}), 500


@app.post("/api/career/compare")
def api_career_compare():
    body = request.get_json(silent=True) or {}
    offers = body.get("offers") if isinstance(body.get("offers"), list) else []
    return jsonify({"ok": True, **compare_offers(offers)})


@app.post("/api/career/kit")
def api_career_kit():
    body = request.get_json(silent=True) or {}
    master = _master_from_body(body)
    preset_id = body.get("presetId") or master.get("activePresetId") or "preset-integral"
    lang = body.get("lang") or master.get("activeLanguage") or "es"
    resolved = resolve_cv(master, preset_id=preset_id, lang=lang)
    ai_cfg = _ai_settings_from_body(body)
    offer = body.get("offer") if isinstance(body.get("offer"), dict) else {}
    try:
        return jsonify(generate_application_kit(resolved, offer, settings=ai_cfg))
    except LocalAIError as exc:
        return jsonify({"error": str(exc)}), 502
    except Exception as exc:
        return jsonify({"error": f"Error al generar kit de postulación: {exc}"}), 500


@app.post("/api/career/interview-prep")
def api_career_interview_prep():
    body = request.get_json(silent=True) or {}
    master = _master_from_body(body)
    preset_id = body.get("presetId") or master.get("activePresetId") or "preset-integral"
    lang = body.get("lang") or master.get("activeLanguage") or "es"
    resolved = resolve_cv(master, preset_id=preset_id, lang=lang)
    ai_cfg = _ai_settings_from_body(body)
    offer = body.get("offer") if isinstance(body.get("offer"), dict) else {}
    try:
        return jsonify(generate_interview_prep(resolved, offer, settings=ai_cfg))
    except LocalAIError as exc:
        return jsonify({"error": str(exc)}), 502
    except Exception as exc:
        return jsonify({"error": f"Error al preparar entrevista: {exc}"}), 500


@app.post("/api/import/xlsx")
def api_import_xlsx():
    if "file" not in request.files:
        return jsonify({"error": "No se adjuntó ningún archivo .xlsx."}), 400
    file = request.files["file"]
    raw = file.read()
    if not raw:
        return jsonify({"error": "El archivo Excel está vacío."}), 400
    try:
        imported = import_from_xlsx(raw)
        # Preserve existing photo config if foto.jpg exists
        if (ASSETS_DIR / "foto.jpg").exists():
            imported["photo"]["filename"] = "foto.jpg"
        saved = save_master_data(imported, create_backup=True, backup_label="import_xlsx")
        uri = render_cropped_data_uri(saved.get("photo"), ASSETS_DIR)
        return jsonify({
            "ok": True,
            "master": saved,
            "photoDataUri": uri,
            "backups": list_backups(),
        })
    except Exception as exc:
        return jsonify({"error": f"Error importando Excel: {exc}"}), 400


@app.post("/api/import/document")
def api_import_document():
    if "file" not in request.files:
        return jsonify({"error": "No se adjuntó ningún archivo PDF o Word (.docx)."}), 400
    file = request.files["file"]
    raw = file.read()
    if not raw:
        return jsonify({"error": "El archivo está vacío."}), 400
    raw_settings = {}
    if request.form.get("settings"):
        try:
            raw_settings = json.loads(request.form.get("settings") or "{}")
        except ValueError:
            raw_settings = {}
    settings = normalize_ai_settings(raw_settings or (load_master_data().get("ai") or {}))
    try:
        extracted_text = extract_text_from_document(raw, file.filename or "documento.pdf")
        result = parse_cv_from_text(extracted_text, settings)
        parsed_master = result["master"]
        current_master = load_master_data()
        # Conserva preferencias visuales/IA actuales del usuario si existen
        parsed_master["ui"] = current_master.get("ui") or parsed_master.get("ui")
        parsed_master["ai"] = current_master.get("ai") or parsed_master.get("ai")
        personal = parsed_master.get("personal") or {}
        sections = parsed_master.get("sections") or []
        return jsonify({
            "ok": True,
            "master": parsed_master,
            "model": result.get("model"),
            "elapsedSec": result.get("elapsedSec"),
            "rawChars": len(extracted_text),
            "summary": {
                "fullName": personal.get("fullName") or "",
                "headline": personal.get("headline") or "",
                "email": personal.get("email") or "",
                "phone": personal.get("phone") or "",
                "sectionsCount": len(sections),
                "itemsCount": sum(len(s.get("items") or []) for s in sections),
                "skillsCount": len(parsed_master.get("skills") or []),
            },
        })
    except LocalAIError as exc:
        return jsonify({"error": str(exc)}), 502
    except Exception as exc:
        return jsonify({"error": f"No se pudo procesar el documento: {exc}"}), 500


@app.get("/api/export/json")
def api_export_json():
    master = load_master_data()
    payload = json.dumps(master, ensure_ascii=False, indent=2)
    return Response(
        payload,
        mimetype="application/json; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="cv_master_respaldo.json"'},
    )


@app.post("/api/import/json")
def api_import_json():
    raw_data = None
    if "file" in request.files:
        try:
            raw_bytes = request.files["file"].read()
            raw_data = json.loads(raw_bytes.decode("utf-8-sig"))
        except (UnicodeDecodeError, ValueError):
            return jsonify({"error": "El archivo no es un JSON válido o no está en UTF-8."}), 400
    else:
        raw_data = request.get_json(silent=True)

    if not isinstance(raw_data, dict) or "personal" not in raw_data or "sections" not in raw_data:
        return jsonify({"error": "JSON inválido: debe contener 'personal' y 'sections'."}), 400
    structure_errors = validate_master_structure(raw_data)
    if structure_errors:
        return jsonify({
            "error": "El JSON importado tiene una estructura inválida; no se modificó tu CV.",
            "details": structure_errors,
        }), 422

    saved = save_master_data(raw_data, create_backup=True, backup_label="import_json")
    uri = render_cropped_data_uri(saved.get("photo"), ASSETS_DIR)
    return jsonify({
        "ok": True,
        "master": saved,
        "photoDataUri": uri,
        "backups": list_backups(),
    })


@app.get("/api/backups")
def api_list_backups():
    return jsonify({"backups": list_backups()})


@app.post("/api/backups/<filename>/restore")
def api_restore_backup(filename: str):
    try:
        restored = restore_backup(filename)
        uri = render_cropped_data_uri(restored.get("photo"), ASSETS_DIR)
        return jsonify({
            "ok": True,
            "master": restored,
            "photoDataUri": uri,
            "backups": list_backups(),
        })
    except FileNotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"error": f"No se pudo restaurar el respaldo: {exc}"}), 500


def _open_url_in_default_browser(url: str) -> None:
    """Abre un enlace http(s) en el navegador predeterminado y lo maximiza al frente."""
    from services.browser_opener import open_url_in_default_browser

    open_url_in_default_browser(url)


@app.post("/api/window-state")
def api_capture_window_state():
    try:
        from services.browser_opener import capture_cv_studio_window_state

        captured = capture_cv_studio_window_state()
        return jsonify({"ok": True, "state": captured})
    except Exception:
        return jsonify({"ok": False})


@app.post("/api/open-url")
def api_open_url():
    """Abre un enlace externo (ej. oferta laboral) en el navegador por defecto de Windows."""
    from urllib.parse import urlparse

    body = request.get_json(silent=True) or {}
    raw_url = str(body.get("url") or "").strip()
    parsed = urlparse(raw_url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return jsonify({"ok": False, "error": "URL inválida. Solo se permiten enlaces http:// o https://."}), 400
    try:
        _open_url_in_default_browser(raw_url)
        return jsonify({"ok": True})
    except Exception as exc:
        return jsonify({"ok": False, "error": f"No se pudo abrir el enlace: {exc}"}), 500


def _display_url(host: str, port: int) -> str:
    display = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host
    return f"http://{display}:{port}"


def _port_is_free(host: str, port: int) -> bool:
    """True si podemos abrir el puerto (evita lanzar dos servidores a la vez)."""
    try:
        family = socket.AF_INET6 if ":" in host else socket.AF_INET
        with socket.socket(family, socket.SOCK_STREAM) as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
            probe.bind((host, port))
        return True
    except OSError:
        return False


def _is_cv_studio_running(url: str) -> bool:
    try:
        with urllib.request.urlopen(url + "/api/cv", timeout=2.5) as response:
            payload = response.read(4096).decode("utf-8", "ignore")
        return '"master"' in payload
    except Exception:
        return False


def _open_app_window(url: str, on_close_exit: bool = False) -> None:
    """Abre la app en una ventana propia (Edge/Chrome --app), sin barra de pestañas.

    Usa un perfil dedicado, así la ventana es un proceso independiente con su
    propio icono en la barra de tareas. Si no hay Edge/Chrome, cae al navegador.
    Con on_close_exit=True, al cerrar la ventana también se detiene el servidor.
    """
    import subprocess

    try:
        from services.pdf_exporter import find_browser
        browser = find_browser()
    except Exception:
        browser = None
    if not browser:
        webbrowser.open(url)
        return
    profile = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "CVStudio" / "window-profile"
    profile.mkdir(parents=True, exist_ok=True)
    saved_win = None
    try:
        from services.browser_opener import apply_saved_window_state, capture_cv_studio_window_state, load_window_state

        saved_win = load_window_state()
    except Exception:
        saved_win = None

    cmd = [
        browser,
        f"--app={url}",
        f"--user-data-dir={profile}",
    ]
    if saved_win:
        if saved_win.get("maximized"):
            cmd.append("--start-maximized")
        else:
            cmd.append(f"--window-size={saved_win['width']},{saved_win['height']}")
            cmd.append(f"--window-position={saved_win['x']},{saved_win['y']}")
    else:
        cmd.append("--window-size=1440,900")
    cmd.extend([
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-session-crashed-bubble",
        "--disable-background-mode",
    ])
    try:
        proc = subprocess.Popen(cmd)
    except OSError:
        webbrowser.open(url)
        return
    if saved_win:
        threading.Thread(target=lambda: apply_saved_window_state(timeout_sec=8.0), daemon=True).start()
    if on_close_exit:
        def _profile_in_use() -> bool:
            """True si queda algun proceso principal del navegador usando el perfil de la ventana."""
            try:
                out = subprocess.run(
                    ["powershell", "-NoProfile", "-Command",
                     "(Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*CVStudio*window-profile*' -and $_.CommandLine -notlike '*--type=*' } | Measure-Object).Count"],
                    capture_output=True, text=True, timeout=20, creationflags=0x08000000,
                )
                return int((out.stdout or "0").strip() or 0) > 0
            except Exception:
                return True  # ante la duda, no cerrar el servidor

        def _watch() -> None:
            time.sleep(2.0)
            # Mientras la ventana esté abierta, sincroniza periódicamente su tamaño/estado
            while proc.poll() is None:
                try:
                    capture_cv_studio_window_state()
                except Exception:
                    pass
                time.sleep(3)
            # El navegador puede delegar en otro proceso y terminar el primero:
            # solo cerrar el servidor cuando ya no quede ninguna ventana con nuestro perfil.
            time.sleep(3)
            while _profile_in_use():
                try:
                    capture_cv_studio_window_state()
                except Exception:
                    pass
                time.sleep(3)
            shutdown_server(close_app_windows=False)
        threading.Thread(target=_watch, daemon=True).start()


def _focus_or_open_app_window(url: str, opener, on_close_exit: bool = False, browser_tab: bool = False) -> None:
    """Enfoca la ventana abierta de CV Studio si existe, o abre una nueva."""
    if not browser_tab:
        try:
            from services.browser_opener import focus_cv_studio_window

            if focus_cv_studio_window():
                return
        except Exception:
            pass
    opener(url, on_close_exit)


def main() -> None:
    import sys as _sys
    global _ACTIVE_PORT, _TRAY_ICON
    if _sys.stdout is None:
        _sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if _sys.stderr is None:
        _sys.stderr = open(os.devnull, "w", encoding="utf-8")
    parser = argparse.ArgumentParser(description="CV Studio — Acero & Corte Láser")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5050)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--browser-tab", action="store_true", help="Abrir en una pestaña del navegador en vez de ventana propia")
    parser.add_argument("--no-tray", action="store_true", help="No mostrar icono en la bandeja del sistema de Windows")
    args = parser.parse_args()
    _ACTIVE_PORT = int(args.port)
    url = _display_url(args.host, args.port)
    opener = (lambda u, close=False: webbrowser.open(u)) if args.browser_tab else _open_app_window

    if not _port_is_free(args.host, args.port):
        if _is_cv_studio_running(url):
            print(f"\n  Ya hay una instancia de CV Studio abierta en {url}")
            print("  Se abrirá en el navegador para que la uses.")
            print("  (Cierra esa ventana/instancia si quieres iniciar una nueva.)\n")
            if not args.no_browser:
                threading.Timer(
                    0.4,
                    lambda: _focus_or_open_app_window(url, opener, on_close_exit=False, browser_tab=args.browser_tab),
                ).start()
            return
        print(f"\n  [ERROR] El puerto {args.port} está ocupado por otro programa.")
        print(f"  Cierra ese programa o inicia la app con otro puerto:")
        print(f"    sistema\\Iniciar_App_CV.bat --port 5051\n")
        raise SystemExit(1)

    if args.host in ("127.0.0.1", "localhost", "::1"):
        app.config["HOST_GUARD_ENABLED"] = True
        app.config["ALLOWED_HOSTS"] = {"127.0.0.1", "localhost", "::1"}
    else:
        print(f"  [AVISO] Servidor expuesto en {args.host}: sin autenticación. Úsalo solo en una red de confianza.")

    use_tray = (os.name == "nt") and (not args.no_tray) and (os.environ.get("CV_NO_TRAY") != "1")
    tray: WindowsTrayIcon | None = None
    if use_tray:
        try:
            ver_info = load_local_version_info(BASE_DIR)
            tray = WindowsTrayIcon(
                port=int(args.port),
                icon_path=BASE_DIR / "sistema" / "cv_studio.ico",
                version=str(ver_info.get("version") or ""),
                on_open_app=lambda: _focus_or_open_app_window(
                    url,
                    opener,
                    on_close_exit=not args.browser_tab,
                    browser_tab=args.browser_tab,
                ),
                on_open_folder=lambda: os.startfile(str(BASE_DIR)),
                on_stop_server=lambda: shutdown_server(close_app_windows=True),
            )
            if tray.start():
                _TRAY_ICON = tray
            else:
                tray = None
        except Exception:
            tray = None

    print(f"\n  CV Studio — Acero & Corte Laser")
    print(f"  Servidor local activo en: {url}")
    print(f"  Carpeta de salida PDF:    {BASE_DIR}")
    if tray is not None:
        print("  Icono activo en la bandeja del sistema (junto al reloj de Windows).")
    print("  Presiona Ctrl+C para cerrar.\n")

    if not args.no_browser:
        threading.Timer(0.9, lambda: opener(url, True)).start()

    try:
        app.run(host=args.host, port=args.port, debug=False, threaded=True, use_reloader=False)
    finally:
        with _SHUTDOWN_LOCK:
            active_tray = _TRAY_ICON
            _TRAY_ICON = None
        if active_tray is not None:
            try:
                active_tray.stop()
            except Exception:
                pass


if __name__ == "__main__":
    main()
