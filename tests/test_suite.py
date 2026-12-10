"""Automated unit, integration, and stress tests for CV Studio."""

from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import threading

import cv2
import numpy as np
import pymupdf
import pytest
from werkzeug.serving import make_server

from services import local_ai

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import app as app_mod
from services import ats_analyzer, image_processor, qr_svg, storage


def _start_live_server():
    server = make_server("127.0.0.1", 0, app_mod.app, threaded=True)
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{port}"


# =============================================================================
# UNIT TESTS
# =============================================================================
def test_qr_svg_decodes_short_and_long_urls():
    detector = cv2.QRCodeDetector()
    urls = [
        "https://shorturl.at/lvJQ4",
        "https://github.com/jose-aravena/solidcraft-cad",
        "https://www.linkedin.com/in/jose-aravena-hernandez-diseño-industrial-dfm/",
    ]
    for url in urls:
        mat = qr_svg.generate_qr_matrix(url)
        n = len(mat)
        quiet = 4
        scale = 6
        img = np.full(((n + 2 * quiet) * scale, (n + 2 * quiet) * scale), 255, dtype=np.uint8)
        for r in range(n):
            for c in range(n):
                if mat[r][c]:
                    y0 = (r + quiet) * scale
                    x0 = (c + quiet) * scale
                    img[y0:y0 + scale, x0:x0 + scale] = 0
        decoded, _, _ = detector.detectAndDecode(img)
        assert decoded == url

        svg = qr_svg.generate_qr_svg(url, fg="#0F172A", bg="#FFFFFF", size=72)
        assert svg.startswith("<svg") and "<path" in svg


def test_storage_presets_translations_and_backup_restore(tmp_path, monkeypatch):
    orig = storage.load_master_data()
    data_dir = tmp_path / "data"
    backups_dir = data_dir / "backups"
    master_file = data_dir / "cv_master.json"
    monkeypatch.setattr(storage, "DATA_DIR", data_dir)
    monkeypatch.setattr(storage, "BACKUPS_DIR", backups_dir)
    monkeypatch.setattr(storage, "MASTER_JSON", master_file)

    storage.save_master_data(copy.deepcopy(orig), create_backup=False)
    modified = copy.deepcopy(orig)
    modified["personal"]["location"] = "Valparaíso, Chile"
    storage.save_master_data(modified, create_backup=True, backup_label="test_edit")

    backups = storage.list_backups()
    assert len(backups) == 1
    restored = storage.restore_backup(backups[0]["filename"])
    assert restored["personal"]["location"] == orig["personal"]["location"]

    # Preset & EN resolution
    res_mfg = storage.resolve_cv(orig, preset_id="preset-manufactura", lang="es")
    assert "Chapa Metálica" in res_mfg["personal"]["headline"]

    res_dev = storage.resolve_cv(orig, preset_id="preset-dev-cad", lang="es")
    assert res_dev["sections"][0]["id"] == "sec-proy"
    vis_names = {s["name"] for s in res_dev["skills"] if s["showInVisual"]}
    assert {"JavaScript", "Node.js", "PostgreSQL", "Git"}.issubset(vis_names)

    res_en = storage.resolve_cv(orig, preset_id="preset-integral", lang="en")
    assert "Industrial Designer" in res_en["personal"]["headline"]
    assert res_en["sections"][0]["items"][0]["title"] == "Manufacturing Design & Validation"


def test_image_processor_crops_and_disables():
    uri_default = image_processor.render_cropped_data_uri(
        {"enabled": True, "filename": "foto.jpg", "zoom": 1.0, "offsetX": 0, "offsetY": -14},
        storage.ASSETS_DIR,
    )
    assert uri_default and uri_default.startswith("data:image/jpeg;base64,")

    uri_zoomed = image_processor.render_cropped_data_uri(
        {"enabled": True, "filename": "foto.jpg", "zoom": 1.6, "offsetX": 20, "offsetY": 10},
        storage.ASSETS_DIR,
    )
    assert uri_zoomed and uri_zoomed != uri_default

    assert image_processor.render_cropped_data_uri({"enabled": False}, storage.ASSETS_DIR) is None


def test_ats_job_description_matcher():
    cv_txt = (
        "Diseñador Industrial USACH. Validación de manufactura DFM, chapa metálica, SolidWorks, "
        "AutoCAD, planos DXF/PDF, Excel avanzado, JavaScript, Node.js, PostgreSQL, Git."
    )
    jd = (
        "Buscamos Ingeniero o Diseñador Industrial con dominio de SolidWorks, AutoCAD, DFM, "
        "chapa metálica, lectura de planos DXF, Python y SAP."
    )
    res = ats_analyzer.match_job_description(cv_txt, jd)
    assert res["totalKeywords"] >= 6
    assert 50 <= res["coveragePct"] <= 90
    assert any("solidworks" in k.lower() for k in res["matchedKeywords"])
    assert any("python" in k.lower() for k in res["missingKeywords"])


# =============================================================================
# INTEGRATION & STRESS TESTS (LIVE THREADED FLASK + HEADLESS EDGE)
# =============================================================================
@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    orig = storage.load_master_data()
    data_dir = tmp_path / "data"
    backups_dir = data_dir / "backups"
    out_dir = tmp_path / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    master_file = data_dir / "cv_master.json"

    monkeypatch.setattr(storage, "DATA_DIR", data_dir)
    monkeypatch.setattr(storage, "BACKUPS_DIR", backups_dir)
    monkeypatch.setattr(storage, "MASTER_JSON", master_file)
    monkeypatch.setattr(app_mod, "BASE_DIR", out_dir)

    storage.save_master_data(copy.deepcopy(orig), create_backup=False)
    server, base_url = _start_live_server()
    try:
        yield base_url, out_dir, copy.deepcopy(orig)
    finally:
        server.shutdown()


def test_routes_smoke_and_baseline_dual_export(isolated_env):
    import requests

    base_url, out_dir, orig = isolated_env

    for route in ("/", "/api/cv", "/static/css/cv_print.css", "/static/css/app.css", "/static/js/cv_renderer.js", "/static/js/app.js"):
        r = requests.get(base_url + route, timeout=10)
        assert r.status_code == 200, f"Route failed: {route}"

    resp = requests.post(
        base_url + "/api/export",
        json={"master": orig, "presetId": "preset-integral", "lang": "es", "openFiles": False},
        timeout=60,
    )
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert payload["ok"] is True

    ats_pdf = out_dir / "CV_01_ATS_Jose_Aravena.pdf"
    vis_pdf = out_dir / "CV_02_Visual_Jose_Aravena.pdf"
    assert ats_pdf.exists() and vis_pdf.exists()

    for pdf_path in (ats_pdf, vis_pdf):
        doc = pymupdf.open(str(pdf_path))
        try:
            assert len(doc) == 1, f"{pdf_path.name} expected 1 page, got {len(doc)}"
            page = doc[0]
            assert abs(page.rect.width - 612) < 2 and abs(page.rect.height - 792) < 2
            uris = [lk.get("uri") for lk in page.get_links() if lk.get("uri")]
            assert len(uris) >= 3
            assert any(u.startswith("mailto:") for u in uris)
            assert any(u.startswith("tel:") for u in uris)
            assert any(u.startswith("http") for u in uris)

            txt = page.get_text("text")
            assert "APPSA - Bosca Industrial" in txt
            assert "SolidCraft" in txt
            # Verify reverse chronological order: APPSA -> Bosca Chile S.A. -> Fundación Teletón
            assert txt.index("APPSA - Bosca Industrial") < txt.index("Bosca Chile S.A.") < txt.index("Fundación Teletón")
            if pdf_path.name.startswith("CV_01_ATS"):
                from services.pdf_exporter import _fold_text

                # Verify true linear reading order (bullets immediately beneath each heading).
                # Se compara texto normalizado porque un salto de línea no debe romper la prueba.
                flat = _fold_text(txt)
                assert (
                    flat.index(_fold_text("APPSA - Bosca Industrial"))
                    < flat.index(_fold_text("Evaluación técnica de parámetros"))
                    < flat.index(_fold_text("Fundación Teletón"))
                )
                assert (
                    flat.index(_fold_text("SolidCraft Open-Source"))
                    < flat.index(_fold_text("Aplicación capaz de leer archivos"))
                    < flat.index(_fold_text("HABILIDADES TÉCNICAS"))
                )
        finally:
            doc.close()


def test_stress_heavy_content_auto_layout_no_clipping(isolated_env):
    import requests

    base_url, out_dir, orig = isolated_env
    heavy = copy.deepcopy(orig)

    # Add 3 extra experiences
    heavy["sections"][0]["items"].extend([
        {
            "id": "exp-extra-1",
            "enabled": True,
            "title": "Líder Técnico de Oficina CAD",
            "subtitle": "Metalúrgica Cordillera Ltda.",
            "dates": "03/2017 – 09/2018",
            "location": "Santiago",
            "url": "",
            "tags": ["SolidWorks"],
            "bullets": [
                "Estandarización de bibliotecas paramétricas para plegado y corte láser CNC.",
                "Reducción de mermas de chapa de acero en 14% mediante anidamiento optimizado.",
            ],
        },
        {
            "id": "exp-extra-2",
            "enabled": True,
            "title": "Consultor de Modelado Paramétrico",
            "subtitle": "Ingeniería Austral SpA",
            "dates": "06/2016 – 02/2017",
            "location": "",
            "url": "",
            "tags": ["AutoCAD"],
            "bullets": [
                "Digitalización de planos heredados a modelos 3D listos para manufactura.",
                "Documentación de tolerancias geométricas GD&T para proveedores externos.",
            ],
        },
        {
            "id": "exp-extra-3",
            "enabled": True,
            "title": "Asistente de Taller de Prototipos",
            "subtitle": "Laboratorio USACH",
            "dates": "03/2015 – 05/2016",
            "location": "",
            "url": "",
            "tags": [],
            "bullets": [
                "Soporte técnico en corte láser, impresión 3D FDM y armado de maquetas funcionales.",
            ],
        },
    ])

    # Add 2 extra projects
    heavy["sections"][1]["items"].extend([
        {
            "id": "proy-extra-1",
            "enabled": True,
            "title": "Generador Automático de Cotizaciones y Nesting DXF",
            "subtitle": "Desarrollo Interno en Node.js",
            "dates": "2024",
            "location": "",
            "url": "https://github.com/jose-aravena/nesting-calc",
            "tags": ["Node.js", "DXF", "PostgreSQL"],
            "bullets": [
                "Cálculo automático de perímetros de corte láser, cantidad de dobleces y peso por espesor.",
            ],
        },
        {
            "id": "proy-extra-2",
            "enabled": True,
            "title": "Portal Web de Trazabilidad de Planos Aprobados",
            "subtitle": "Full-Stack PostgreSQL + Express",
            "dates": "2024",
            "location": "",
            "url": "",
            "tags": ["PostgreSQL", "Git"],
            "bullets": [
                "Control de versiones de planos DFM entre ingeniería y planta con bitácora auditable.",
            ],
        },
    ])

    # Add Certifications section
    heavy["sections"].append({
        "id": "sec-cert",
        "type": "certifications",
        "title": "Certificaciones y Especializaciones",
        "atsTitle": "Certificaciones",
        "zoneAffinity": "flexible",
        "enabled": True,
        "items": [
            {"id": "c-1", "enabled": True, "title": "CSWP — Certified SolidWorks Professional", "subtitle": "Dassault Systèmes", "dates": "2023", "bullets": []},
            {"id": "c-2", "enabled": True, "title": "Sheet Metal Design & DFM Specialist", "subtitle": "Coursera Industrial", "dates": "2022", "bullets": []},
            {"id": "c-3", "enabled": True, "title": "PostgreSQL Performance Tuning", "subtitle": "Platzi / Adalid", "dates": "2024", "bullets": []},
        ],
    })

    # Add 10 extra skills (total 27 skills)
    for i in range(1, 11):
        heavy["skills"].append({
            "id": f"sk-extra-{i}",
            "name": f"Módulo Técnico {i:02d}",
            "atsName": f"Módulo Técnico {i:02d}",
            "category": "Automatización y Datos",
            "group": "technical",
            "level": 80,
            "levelLabel": "Avanzado",
            "showInVisual": True,
            "showInAts": True,
            "enabled": True,
        })

    resp = requests.post(
        base_url + "/api/export",
        json={"master": heavy, "presetId": "preset-integral", "lang": "es", "openFiles": False},
        timeout=60,
    )
    assert resp.status_code == 200, resp.text

    expected_titles = [
        "Líder Técnico de Oficina CAD",
        "Consultor de Modelado Paramétrico",
        "Asistente de Taller de Prototipos",
        "Generador Automático de Cotizaciones",
        "Portal Web de Trazabilidad",
        "CSWP — Certified SolidWorks Professional",
        "PostgreSQL Performance Tuning",
        "Módulo Técnico 10",
    ]

    for fname in ("CV_01_ATS_Jose_Aravena.pdf", "CV_02_Visual_Jose_Aravena.pdf"):
        doc = pymupdf.open(str(out_dir / fname))
        try:
            assert 2 <= len(doc) <= 4, f"{fname} expected multipage (2-4), got {len(doc)}"
            all_text = ""
            for idx, page in enumerate(doc):
                ptxt = page.get_text("text").strip()
                # Zero blank trailing pages!
                assert len(ptxt) > 80, f"{fname} page {idx+1} looks nearly blank/empty!"
                all_text += "\n" + ptxt
            from services.pdf_exporter import _fold_text

            flat_all = _fold_text(all_text)
            for title in expected_titles:
                assert _fold_text(title) in flat_all, f"Missing '{title}' in {fname} (possible clipping!)"
        finally:
            doc.close()


def test_bilingual_en_qr_banner_and_ats_audit(isolated_env):
    import requests

    base_url, out_dir, orig = isolated_env
    en_cfg = copy.deepcopy(orig)
    en_cfg["activeLanguage"] = "en"
    en_cfg["qr"] = {
        "enabled": True,
        "url": "https://github.com/jose-aravena/solidcraft-cad",
        "label": "GitHub / SolidCraft",
    }
    en_cfg["layout"]["mode"] = "banner"
    en_cfg["layout"]["skillStyle"] = "segments"

    resp = requests.post(
        base_url + "/api/export",
        json={"master": en_cfg, "presetId": "preset-dev-cad", "lang": "en", "openFiles": False},
        timeout=60,
    )
    assert resp.status_code == 200, resp.text

    ats_en = out_dir / "CV_01_ATS_Jose_Aravena_EN.pdf"
    vis_en = out_dir / "CV_02_Visual_Jose_Aravena_EN.pdf"
    assert ats_en.exists() and vis_en.exists()

    vis_doc = pymupdf.open(str(vis_en))
    try:
        from services.pdf_exporter import _fold_text

        vis_txt = "\n".join(p.get_text("text") for p in vis_doc)
        flat_vis = _fold_text(vis_txt)
        assert _fold_text("Manufacturing Design & Validation") in flat_vis
        assert _fold_text("CAD Automation Developer") in flat_vis
        vis_links = [lk.get("uri") for p in vis_doc for lk in p.get_links() if lk.get("uri")]
        assert any("github.com/jose-aravena/solidcraft-cad" in u for u in vis_links)
        # Verify vector QR drawings exist on page 1
        assert len(vis_doc[0].get_drawings()) > 10
    finally:
        vis_doc.close()

    # Test /api/ats-audit endpoint
    audit_resp = requests.post(
        base_url + "/api/ats-audit",
        json={
            "master": en_cfg,
            "presetId": "preset-dev-cad",
            "lang": "en",
            "jobDescription": "Looking for CAD Automation Developer with SolidWorks, AutoCAD, Node.js, PostgreSQL, DFM, Python.",
        },
        timeout=60,
    )
    assert audit_resp.status_code == 200, audit_resp.text
    ares = audit_resp.json()
    assert ares["ok"] is True
    assert len(ares["audit"]["checks"]) >= 4
    assert ares["jobMatch"]["coveragePct"] >= 60


# =============================================================================
# PLANTILLAS VISUALES, TIPOGRAFÍAS Y VALIDACIÓN DE DATOS
# =============================================================================
def test_palette_and_font_catalogs_are_complete():
    root = Path(__file__).resolve().parent.parent
    css = (root / "static" / "css" / "cv_print.css").read_text(encoding="utf-8")
    js = (root / "static" / "js" / "cv_renderer.js").read_text(encoding="utf-8")

    assert len(storage.PALETTE_IDS) == 20, f"Se esperaban 20 paletas, hay {len(storage.PALETTE_IDS)}"
    # Catálogo de fuentes: exactamente 18, ordenadas de más a menos recomendada.
    assert storage.FONT_IDS == (
        "calibri",
        "arial",
        "segoe",
        "georgia",
        "cambria",
        "garamond",
        "times",
        "verdana",
        "trebuchet",
        "tahoma",
        "palatino",
        "candara",
        "corbel",
        "book_antiqua",
        "century_gothic",
        "dubai",
        "constantia",
        "franklin_gothic",
    )
    assert len(storage.TEMPLATE_IDS) == 14
    assert len(storage.ATS_TEMPLATE_IDS) == 10

    for palette_id in storage.PALETTE_IDS:
        if palette_id != "steel_cyan":  # la plantilla base vive en .cv-sheet-root
            assert f".palette-{palette_id}" in css, f"Falta la clase CSS .palette-{palette_id}"
        assert f'id: "{palette_id}"' in js, f"Falta {palette_id} en el catálogo JS"
    for font_id in storage.FONT_IDS:
        assert f".cv-sheet-root.font-{font_id}" in css, f"Falta la clase CSS .font-{font_id}"
        assert f'id: "{font_id}"' in js, f"Falta {font_id} en el catálogo JS"
    for template_id in storage.TEMPLATE_IDS:
        assert f".template-{template_id}" in css, f"Falta la clase CSS .template-{template_id}"
        assert f'id: "{template_id}"' in js, f"Falta {template_id} en el catálogo JS"
    for ats_id in storage.ATS_TEMPLATE_IDS:
        assert f".ats-tpl-{ats_id}" in css, f"Falta la clase CSS .ats-tpl-{ats_id}"
        assert f'id: "{ats_id}"' in js, f"Falta {ats_id} en el catálogo ATS JS"


def test_master_validation_rejects_broken_structures():
    assert storage.validate_master_structure({"personal": {}, "sections": {}}) != []
    assert storage.validate_master_structure({"personal": {}, "sections": [{"items": "x"}]}) != []
    assert storage.validate_master_structure({"personal": {}, "sections": [{"id": "s", "items": [1]}]}) != []
    assert storage.validate_master_structure({"personal": {}, "sections": [], "skills": {}}) != []
    valid = storage.load_master_data()
    assert storage.validate_master_structure(valid) == []


def test_translation_plan_dedupes_and_detects_pending_changes():
    master = copy.deepcopy(storage.load_master_data())
    # Limpia el estado de traducción para simular un CV recién traducido.
    en = master.setdefault("translations", {}).setdefault("en", {})
    en["personal"] = {}
    en["sections"] = {}
    en["skills"] = {}
    en["presets"] = {}
    en["qrLabel"] = ""
    en.pop("_meta", None)

    plan = local_ai.build_translation_plan(master, mode="pending")
    assert plan["totalKeys"] > 20
    assert plan["pendingKeys"] == plan["totalKeys"]
    assert 0 < plan["uniqueEntries"] <= plan["totalKeys"], "La deduplicación debe reducir las entradas"
    assert len(plan["chunks"]) >= 1
    assert len(plan["hashes"]) == plan["totalKeys"]

    # Simula que todo fue traducido: guarda hashes + valores ficticios.
    meta = en.setdefault("_meta", {})
    meta["sources"] = dict(plan["hashes"])
    for chunk in plan["chunks"]:
        for entry in chunk["entries"]:
            value = entry["source"]
            for key in entry["keys"]:
                parts = key.split(":")
                if parts[0] == "personal":
                    en.setdefault("personal", {})[parts[1]] = "X" * 5
                elif parts[0] == "section":
                    sec = en.setdefault("sections", {}).setdefault(parts[1], {})
                    sec[parts[2]] = "X" * 5
                elif parts[0] == "item":
                    sec = en.setdefault("sections", {}).setdefault(parts[1], {})
                    items = sec.setdefault("items", {})
                    items.setdefault(parts[2], {})[parts[3]] = value if parts[3] == "bullets" else "X" * 5
                elif parts[0] == "skill":
                    en.setdefault("skills", {}).setdefault(parts[1], {})[parts[2]] = "X" * 5
                elif parts[0] == "preset":
                    en.setdefault("presets", {}).setdefault(parts[1], {})[parts[2]] = "X" * 5
                elif parts[0] == "qr":
                    en["qrLabel"] = "X" * 5
    alert = local_ai.build_translation_plan(master, mode="pending")
    assert alert["pendingKeys"] == 0, f"Debería estar todo traducido, quedan: {alert['pendingKeys']}"

    # Una modificación posterior debe quedar pendiente y solo esa.
    master["personal"]["headline"] = "Titular modificado para probar la detección de cambios"
    changed = local_ai.build_translation_plan(master, mode="pending")
    pending_keys = [k for chunk in changed["chunks"] for entry in chunk["entries"] for k in entry["keys"]]
    assert "personal:headline" in pending_keys
    assert changed["pendingKeys"] == 1

    full = local_ai.build_translation_plan(master, mode="all")
    assert full["pendingKeys"] == full["totalKeys"]


def test_parse_json_object_handles_model_noise():
    assert local_ai.parse_json_object('{"a": 1}') == {"a": 1}
    assert local_ai.parse_json_object('```json\n{"a": 2}\n```') == {"a": 2}
    assert local_ai.parse_json_object('Claro, aquí está:\n{"a": {"b": [1, 2]}}\nEspero que sirva.') == {"a": {"b": [1, 2]}}
    assert local_ai.parse_json_object("no hay json") is None


def test_ai_endpoint_allowlist_blocks_remote_hosts(monkeypatch):
    assert local_ai.validate_endpoint("http://127.0.0.1:11434")
    assert local_ai.validate_endpoint("http://192.168.1.50:1234/v1")
    assert local_ai.validate_endpoint("https://token.sensenova.ai/v1")
    with pytest.raises(local_ai.LocalAIError):
        local_ai.validate_endpoint("http://example.com:11434")
    with pytest.raises(local_ai.LocalAIError):
        local_ai.validate_endpoint("file:///etc/passwd")
    monkeypatch.setenv("CV_AI_ALLOW_REMOTE", "1")
    assert local_ai.validate_endpoint("https://mi-servidor.example/v1")


def test_backup_snapshots_are_throttled_not_per_keystroke(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    backups_dir = data_dir / "backups"
    master_file = data_dir / "cv_master.json"
    monkeypatch.setattr(storage, "DATA_DIR", data_dir)
    monkeypatch.setattr(storage, "BACKUPS_DIR", backups_dir)
    monkeypatch.setattr(storage, "MASTER_JSON", master_file)

    base = copy.deepcopy(storage.load_master_data())
    storage.save_master_data(base, create_backup=False)
    # Primer cambio: sin respaldos previos, debe crear uno.
    base["personal"]["location"] = "Santiago, Chile"
    storage.save_master_data(copy.deepcopy(base), create_backup=True)
    assert len(storage.list_backups()) == 1
    # Autosaves inmediatos: no deben consumir el historial.
    for index in range(4):
        base["personal"]["location"] = f"Ciudad {index}"
        storage.save_master_data(copy.deepcopy(base), create_backup=True)
    assert len(storage.list_backups()) == 1, "Los autosaves seguidos no deben crear 4 respaldos"
    # Una acción destructiva etiquetada siempre respalda.
    base["personal"]["location"] = "Valparaíso, Chile"
    storage.save_master_data(copy.deepcopy(base), create_backup=True, backup_label="delete_section")
    assert len(storage.list_backups()) == 2


# =============================================================================
# INTEGRACIÓN: NUEVAS PLANTILLAS, FUENTES Y RUTAS DE IA
# =============================================================================
def test_routes_include_new_ui_and_ai_endpoints(isolated_env):
    import requests

    base_url, out_dir, orig = isolated_env
    html = requests.get(base_url + "/", timeout=10).text
    for marker in ("palette-gallery", "font-picker", "sel-font-family", "sel-font-top",
                   "ats-font-picker", "sel-ats-font-family", "sel-ats-font-top", "template-gallery",
                   "ats-template-gallery", "btn-ai-translate-tab", "btn-suggestions", "theme-options",
                   "modal-translate", "modal-suggestions", "sel-ai-provider", "sel-ai-model-top",
                   "btn-ai-refresh-top", "preview-minimap", "btn-minimap-vp-toggle", "btn-minimap-size",
                   "minimap-margin-bars", "ui-palette-options", "modal-import-doc", "font-scale-options", "side-margin-options",
                   "btn-import-doc-banner", 'data-lang="pt"', "btn-lang-translate-cta",
                   "translate-uncertainties", "GENERAR ARCHIVOS", "btn-styles-menu",
                   "styles-menu-popover", "modal-ai-settings", "modal-new-enfoque", "Enfoque"):
        assert marker in html, f"Falta el control {marker} en la interfaz"
    assert "inp-ai-api-key" not in html and 'type="password"' not in html
    assert 'id="btn-translate"' not in html

    cv_payload = requests.get(base_url + "/api/cv", timeout=10).json()
    assert isinstance(cv_payload.get("installedFonts"), list)
    assert "apiKey" not in (cv_payload.get("master", {}).get("ai") or {})

    status = requests.post(
        base_url + "/api/ai/status",
        json={"refresh": True, "settings": {"providerId": "custom", "endpoints": {"custom": "http://127.0.0.1:59999/v1"}}},
        timeout=20,
    )
    assert status.status_code == 200
    payload = status.json()
    assert any(provider["id"] == "custom" for provider in payload["providers"])

    plan = requests.post(
        base_url + "/api/ai/translate/plan",
        json={"master": orig, "mode": "pending", "providerId": "sensenova"},
        timeout=20,
    )
    assert plan.status_code == 200
    assert plan.json()["totalKeys"] > 0

    chunk = requests.post(
        base_url + "/api/ai/translate/chunk",
        json={
            "chunk": {"entries": [{"id": "e1", "kind": "headline", "source": "Diseñador Industrial"}]},
            "providerId": "custom",
            "model": "modelo-inexistente",
            "endpoints": {"custom": "http://127.0.0.1:59999/v1"},
            "timeoutSec": 25,
        },
        timeout=40,
    )
    assert chunk.status_code == 502, chunk.text
    assert "error" in chunk.json()


def test_put_cv_rejects_invalid_structure(isolated_env):
    import requests

    base_url, out_dir, orig = isolated_env
    bad = {"personal": {}, "sections": {"sec-x": {}}}
    response = requests.put(base_url + "/api/cv", json=bad, timeout=10)
    assert response.status_code == 422, response.text
    still_ok = requests.get(base_url + "/api/cv", timeout=10)
    assert still_ok.status_code == 200
    assert still_ok.json()["master"]["personal"]["fullName"] == orig["personal"]["fullName"]


def test_import_json_with_broken_file_returns_400(isolated_env):
    import requests

    base_url, out_dir, orig = isolated_env
    files = {"file": ("roto.json", b"{no es json", "application/json")}
    response = requests.post(base_url + "/api/import/json", files=files, timeout=10)
    assert response.status_code == 400
    assert "error" in response.json()


def test_export_with_new_palettes_and_fonts_has_no_clipping(isolated_env):
    import requests

    base_url, out_dir, orig = isolated_env
    combinations = [
        ("sand_terracotta", "georgia"),
        ("forest_teal", "cambria"),
        ("midnight_violet", "times"),
        ("cobalt_gold", "calibri"),
        ("nordic_ice", "segoe"),
        ("charcoal_crimson", "arial"),
    ]
    for palette, font in combinations:
        master = copy.deepcopy(orig)
        master["layout"]["palette"] = palette
        master["layout"]["fontFamily"] = font
        response = requests.post(
            base_url + "/api/export",
            json={"master": master, "presetId": "preset-integral", "lang": "es", "openFiles": False},
            timeout=60,
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["warnings"] == [], f"{palette}/{font}: {payload['warnings']}"
        for key in ("ats", "visual"):
            verification = payload[key]["verification"]
            assert verification["ok"], f"{palette}/{font} {key}: faltan {verification['missing']}"
            assert verification["checked"] > 20
        vis_doc = pymupdf.open(str(out_dir / "CV_02_Visual_Jose_Aravena.pdf"))
        try:
            font_names = " ".join(font_info[3] or "" for page in vis_doc for font_info in page.get_fonts())
            assert font.lower() in font_names.lower(), (
                f"La fuente {font} no quedó embebida en el PDF: {font_names}"
            )
            assert len(vis_doc) == 1
        finally:
            vis_doc.close()


def test_load_master_recovers_from_valid_backup(tmp_path, monkeypatch):
    good = copy.deepcopy(storage.load_master_data())
    data_dir = tmp_path / "data"
    backups_dir = data_dir / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)
    master_file = data_dir / "cv_master.json"
    monkeypatch.setattr(storage, "DATA_DIR", data_dir)
    monkeypatch.setattr(storage, "BACKUPS_DIR", backups_dir)
    monkeypatch.setattr(storage, "MASTER_JSON", master_file)
    monkeypatch.setattr(storage, "LAST_LOAD_WARNING", "")

    (backups_dir / "cv_master_20990101_000000_000000.json").write_text(
        json.dumps(good, ensure_ascii=False), encoding="utf-8"
    )
    master_file.write_text('{"personal": {}, "sections": {"sec-x": {}}}', encoding="utf-8")

    recovered = storage.load_master_data()
    assert storage.validate_master_structure(recovered) == []
    assert recovered["personal"]["fullName"] == good["personal"]["fullName"]
    assert storage.LAST_LOAD_WARNING, "Debe informar que se usó un respaldo de recuperación"


def test_pdf_text_fold_normalizes_line_breaks():
    from services.pdf_exporter import _fold_text

    assert _fold_text("Full-\nStack JS") == "full-stack js"
    assert _fold_text("  Diseñador   Industrial  ") == "disenador industrial"
    assert _fold_text("04/2019 –\nActualidad") == "04/2019 – actualidad"


def test_translation_plan_uses_existing_en_as_baseline():
    master = copy.deepcopy(storage.load_master_data())
    en = master.get("translations", {}).get("en", {})
    en.pop("_meta", None)
    plan = local_ai.build_translation_plan(master, mode="pending")
    assert plan["chunks"] == []
    assert plan["pendingKeys"] == 0
    assert len(plan["baselineKeys"]) == plan["totalKeys"] > 0


def test_export_with_design_templates_has_no_clipping(isolated_env):
    import requests

    base_url, out_dir, orig = isolated_env
    templates = [t for t in storage.TEMPLATE_IDS if t != "auto"]
    assert len(templates) == 13
    for template_id in templates:
        master = copy.deepcopy(orig)
        master["layout"]["template"] = template_id
        master["layout"]["palette"] = "steel_cyan"
        master["layout"]["fontFamily"] = "calibri"
        response = requests.post(
            base_url + "/api/export",
            json={"master": master, "presetId": "preset-integral", "lang": "es", "openFiles": False},
            timeout=60,
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["warnings"] == [], f"{template_id}: {payload['warnings']}"
        for key in ("ats", "visual"):
            verification = payload[key]["verification"]
            assert verification["ok"], f"{template_id} {key}: faltan {verification['missing']}"
        vis_doc = pymupdf.open(str(out_dir / "CV_02_Visual_Jose_Aravena.pdf"))
        try:
            assert len(vis_doc) == 1, f"{template_id}: {len(vis_doc)} páginas"
            text = vis_doc[0].get_text("text")
            assert "JOSÉ IGNACIO ARAVENA" in text or "JOSE IGNACIO ARAVENA" in text
        finally:
            vis_doc.close()


def test_template_auto_keeps_education_in_main_white_area(isolated_env):
    import requests

    base_url, out_dir, orig = isolated_env
    for font_id in ("calibri", "georgia", "tahoma", "verdana"):
        master = copy.deepcopy(orig)
        master["layout"]["template"] = "auto"
        master["layout"]["palette"] = "steel_cyan"
        master["layout"]["fontFamily"] = font_id
        response = requests.post(
            base_url + "/api/export",
            json={"master": master, "presetId": "preset-integral", "lang": "es", "openFiles": False},
            timeout=60,
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["warnings"] == [], f"auto/{font_id}: {payload['warnings']}"
        vis_doc = pymupdf.open(str(out_dir / "CV_02_Visual_Jose_Aravena.pdf"))
        try:
            assert len(vis_doc) == 1
            page = vis_doc[0]
            rects = page.search_for("FORMACIÓN ACADÉMICA")
            assert rects, f"auto/{font_id}: no se encontró FORMACIÓN ACADÉMICA"
            assert rects[0].x0 > 200, (
                f"auto/{font_id}: Estudios quedó en la barra izquierda (x0={rects[0].x0:.1f})"
            )
        finally:
            vis_doc.close()


def test_export_with_new_ranked_fonts(isolated_env):
    import requests

    base_url, out_dir, orig = isolated_env
    font_checks = [
        ("segoe", "segoeui", None),
        ("palatino", "palatino", None),
        ("corbel", "corbel", None),
        ("book_antiqua", "bookantiqua", Path(r"C:\Windows\Fonts\BKANT.TTF")),
        ("century_gothic", "centurygothic", Path(r"C:\Windows\Fonts\GOTHIC.TTF")),
        ("dubai", "dubai", Path(r"C:\Windows\Fonts\DUBAI-REGULAR.TTF")),
        ("constantia", "constantia", Path(r"C:\Windows\Fonts\constan.ttf")),
    ]
    for font_id, expected_token, required_file in font_checks:
        if required_file is not None and not required_file.exists():
            continue
        master = copy.deepcopy(orig)
        master["layout"]["template"] = "auto"
        master["layout"]["fontFamily"] = font_id
        response = requests.post(
            base_url + "/api/export",
            json={"master": master, "presetId": "preset-integral", "lang": "es", "openFiles": False},
            timeout=60,
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["warnings"] == [], f"{font_id}: {payload['warnings']}"
        for key in ("ats", "visual"):
            assert payload[key]["verification"]["ok"], f"{font_id} {key} faltante"
        vis_doc = pymupdf.open(str(out_dir / "CV_02_Visual_Jose_Aravena.pdf"))
        try:
            font_names = " ".join(f[3] or "" for page in vis_doc for f in page.get_fonts())
            assert expected_token in font_names.lower().replace(" ", ""), (
                f"Fuente {font_id} no embebida: {font_names}"
            )
        finally:
            vis_doc.close()


def test_bootstrap_env_check_and_requirements_parsing():
    from services import bootstrap_env

    reqs = bootstrap_env.parse_requirements()
    pkg_names = {r["package"].lower() for r in reqs}
    assert {"flask", "jinja2", "pillow", "pymupdf", "requests"}.issubset(pkg_names)
    statuses = bootstrap_env.inspect_dependencies()
    assert all(s["status"] == "ok" for s in statuses), statuses
    assert bootstrap_env.ensure_runtime_dependencies(quiet=True) is True


def test_export_with_garamond_font_when_available(isolated_env):
    import requests

    garamond_file = Path(r"C:\Windows\Fonts\GARA.TTF")
    if not garamond_file.exists():
        pytest.skip("Garamond no está instalada en este equipo (viene con Office)")

    base_url, out_dir, orig = isolated_env
    master = copy.deepcopy(orig)
    master["layout"]["fontFamily"] = "garamond"
    response = requests.post(
        base_url + "/api/export",
        json={"master": master, "presetId": "preset-integral", "lang": "es", "openFiles": False},
        timeout=60,
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["visual"]["verification"]["ok"]
    vis_doc = pymupdf.open(str(out_dir / "CV_02_Visual_Jose_Aravena.pdf"))
    try:
        font_names = " ".join(font_info[3] or "" for page in vis_doc for font_info in page.get_fonts())
        assert "garamond" in font_names.lower(), f"Garamond no embebida: {font_names}"
    finally:
        vis_doc.close()


def test_compact_two_col_places_education_below_experience(isolated_env):
    import requests

    base_url, out_dir, orig = isolated_env
    master = copy.deepcopy(orig)
    master["layout"]["template"] = "compact_two_col"
    master["layout"]["fontFamily"] = "calibri"
    response = requests.post(
        base_url + "/api/export",
        json={"master": master, "presetId": "preset-integral", "lang": "es", "openFiles": False},
        timeout=60,
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["warnings"] == [], payload["warnings"]
    assert payload["visual"]["verification"]["ok"]

    vis_doc = pymupdf.open(str(out_dir / "CV_02_Visual_Jose_Aravena.pdf"))
    try:
        assert len(vis_doc) == 1, "Compacto 2 columnas debe caber en 1 página"
        page = vis_doc[0]
        exp_hits = page.search_for("EXPERIENCIA EN MANUFACTURA Y DISEÑO") or page.search_for("EXPERIENCIA PROFESIONAL")
        edu_hits = page.search_for("FORMACIÓN ACADÉMICA")
        assert exp_hits and edu_hits, f"Faltan encabezados en PDF: exp={exp_hits}, edu={edu_hits}"
        exp_rect = exp_hits[0]
        edu_rect = edu_hits[0]
        assert edu_rect.x0 < page.rect.width * 0.5, (
            f"Formación Académica debe ir en la columna izquierda (x0={edu_rect.x0:.1f})"
        )
        assert edu_rect.y0 > exp_rect.y0, (
            f"Formación Académica (y0={edu_rect.y0:.1f}) debe quedar debajo de Experiencia (y0={exp_rect.y0:.1f})"
        )
        assert abs(edu_rect.x0 - exp_rect.x0) < 20, (
            f"Formación Académica (x0={edu_rect.x0:.1f}) debe alinearse con Experiencia (x0={exp_rect.x0:.1f})"
        )
    finally:
        vis_doc.close()


def test_export_with_ats_templates_has_no_clipping_and_linear_order(isolated_env):
    import requests
    from services.pdf_exporter import _fold_text

    base_url, out_dir, orig = isolated_env
    assert len(storage.ATS_TEMPLATE_IDS) == 10
    for ats_tpl in storage.ATS_TEMPLATE_IDS:
        master = copy.deepcopy(orig)
        master["layout"]["atsTemplate"] = ats_tpl
        master["layout"]["fontFamily"] = "calibri"
        response = requests.post(
            base_url + "/api/export",
            json={"master": master, "presetId": "preset-integral", "lang": "es", "openFiles": False},
            timeout=60,
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["warnings"] == [], f"{ats_tpl}: {payload['warnings']}"
        assert payload["ats"]["verification"]["ok"], f"{ats_tpl}: faltan {payload['ats']['verification']['missing']}"

        ats_doc = pymupdf.open(str(out_dir / "CV_01_ATS_Jose_Aravena.pdf"))
        try:
            assert len(ats_doc) == 1, f"{ats_tpl}: se esperaba 1 página, obtuvo {len(ats_doc)}"
            page = ats_doc[0]
            uris = [lk.get("uri") for lk in page.get_links() if lk.get("uri")]
            assert any(u.startswith("mailto:") for u in uris), f"{ats_tpl}: falta mailto:"
            assert any(u.startswith("tel:") for u in uris), f"{ats_tpl}: falta tel:"
            assert any(u.startswith("http") for u in uris), f"{ats_tpl}: falta http"

            flat = _fold_text(page.get_text("text"))
            assert (
                flat.index(_fold_text("APPSA - Bosca Industrial"))
                < flat.index(_fold_text("Evaluación técnica de parámetros"))
                < flat.index(_fold_text("Fundación Teletón"))
            ), f"{ats_tpl}: orden lineal de experiencia incorrecto"
            if ats_tpl in ("ats_two_col_sidebar", "ats_two_col_balanced"):
                assert (
                    flat.index(_fold_text("SolidCraft Open-Source"))
                    < flat.index(_fold_text("Aplicación capaz de leer archivos"))
                ), f"{ats_tpl}: orden de proyectos incorrecto"
                assert _fold_text("HABILIDADES TÉCNICAS") in flat, f"{ats_tpl}: faltan habilidades"
            else:
                assert (
                    flat.index(_fold_text("SolidCraft Open-Source"))
                    < flat.index(_fold_text("Aplicación capaz de leer archivos"))
                    < flat.index(_fold_text("HABILIDADES TÉCNICAS"))
                ), f"{ats_tpl}: orden lineal de proyectos/skills incorrecto"
        finally:
            ats_doc.close()


def test_detect_installed_fonts_and_ui_defaults():
    fonts = storage.detect_installed_fonts()
    assert isinstance(fonts, list) and "calibri" in fonts

    legacy_master = copy.deepcopy(storage.load_master_data())
    legacy_master["ai"] = {"providerId": "ollama", "model": "qwen2.5:14b"}
    legacy_master["ui"] = {"theme": "dark", "palette": "invalid_pal"}
    legacy_master["layout"]["fontScale"] = "invalid_scale"
    legacy_master["layout"]["sideMargin"] = "invalid_margin"
    migrated = storage.apply_defaults(legacy_master)
    assert migrated["ai"]["providerId"] == "sensenova"
    assert migrated["ai"]["model"] == "sensenova-6.8-flash"
    assert "apiKey" not in migrated["ai"]
    assert migrated["ui"]["palette"] == "obsidian_cyan"
    assert storage.UI_PALETTES == (
        "obsidian_cyan",
        "espresso_bronze",
        "plum_rose",
        "pine_slate",
        "titanium_ice",
        "crimson_noir",
    )
    js_src = (ROOT_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")
    css_src = (ROOT_DIR / "static" / "css" / "app.css").read_text(encoding="utf-8")
    for pal_id in storage.UI_PALETTES:
        assert f'id: "{pal_id}"' in js_src
        if pal_id != "obsidian_cyan":
            assert f':root[data-ui-palette="{pal_id}"][data-theme="dark"]' in css_src
            assert f':root[data-ui-palette="{pal_id}"][data-theme="light"]' in css_src
    assert migrated["layout"]["fontScale"] == "recommended"
    assert migrated["layout"]["sideMargin"] == "recommended"
    assert "pt" in migrated["translations"]

    best = local_ai._pick_default_model([
        {"id": "sensenova-u1.6-lite"},
        {"id": "sensenova-6.8-flash-lite"},
        {"id": "sensenova-6.8-flash"},
    ])
    assert best == "sensenova-6.8-flash"


def test_extract_text_from_document_docx():
    import io
    import zipfile

    buf = io.BytesIO()
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:body>'
        '<w:p><w:r><w:t>Maria Ignacia Padilla</w:t></w:r></w:p>'
        '<w:p><w:r><w:t>Maria Ignacia Padilla</w:t></w:r></w:p>'
        '<w:p><w:r><w:t>Investigadora Postdoctoral</w:t></w:r></w:p>'
        '</w:body></w:document>'
    )
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", xml)
    extracted = local_ai.extract_text_from_document(buf.getvalue(), "cv_test.docx")
    assert extracted.count("Maria Ignacia Padilla") == 1
    assert "Investigadora Postdoctoral" in extracted


def test_app_js_editor_integrity_and_drag_guards():
    app_js = (ROOT_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")
    app_css = (ROOT_DIR / "static" / "css" / "app.css").read_text(encoding="utf-8")

    # 1) persistMasterToServer nunca debe reemplazar state.master ni desconectar cierres abiertos
    persist_block = app_js.split("async function persistMasterToServer()", 1)[1].split("function commitChange(", 1)[0]
    assert "state.master = data.master" not in persist_block, (
        "persistMasterToServer no debe sobreescribir state.master en autoguardado"
    )
    assert "saveInFlight" in persist_block and "editRevision" in persist_block

    # 2) Las tarjetas no deben tener draggable=true fijo (rompe selección de texto en inputs)
    assert "card.draggable = true" not in app_js
    assert "itemEl.draggable = true" not in app_js
    assert "attachHandleDrag(" in app_js
    assert "findItemById(" in app_js and "findSecById(" in app_js
    assert "it-up" in app_js and "it-dn" in app_js
    assert "user-select: text" in app_css


def test_job_search_endpoints_and_ui_markers(isolated_env):
    import requests

    base_url, _, orig = isolated_env
    html = requests.get(base_url + "/", timeout=10).text
    for marker in (
        "analysis-menu-popover",
        "btn-open-cv-analysis",
        "btn-open-job-search",
        "sel-gemini-model-top",
        "modal-job-search",
        "modal-job-adapt",
        "Recomendaciones CV",
        "btn-mode-transit",
        "btn-mode-car",
        "job-radius-time-hint",
        "job-keywords-chips",
        "job-address-suggestions",
        "btn-gemini-refresh-top",
        "gemini-usage-badge",
    ):
        assert marker in html, f"Falta marcador de mapeo laboral: {marker}"

    models_res = requests.get(base_url + "/api/jobs/models", timeout=15)
    assert models_res.status_code == 200
    models_data = models_res.json()
    assert models_data["defaultModel"] == "gemini-3.5-flash-lite"
    assert len(models_data["models"]) == 5
    assert any(m["id"] == "gemini-3.5-flash-lite" for m in models_data["models"])
    assert models_data["usage"]["models"]["gemini-3.5-flash-lite"]["remaining"] >= 0

    bad_pin = requests.post(base_url + "/api/jobs/unlock", json={"pin": "0000"}, timeout=10)
    assert bad_pin.status_code == 401

    good_pin = requests.post(base_url + "/api/jobs/unlock", json={"pin": "8554"}, timeout=10)
    assert good_pin.status_code == 200
    assert good_pin.json()["ok"] is True

    no_pin_search = requests.post(
        base_url + "/api/jobs/search",
        json={"master": orig, "pin": "1111"},
        timeout=10,
    )
    assert no_pin_search.status_code == 401

    no_pin_geo = requests.get(base_url + "/api/jobs/geocode?q=nunoa&pin=1111", timeout=10)
    assert no_pin_geo.status_code == 401

    kw_res = requests.post(
        base_url + "/api/jobs/keywords",
        json={"master": orig, "pin": "8554", "providerId": "custom", "endpoints": {"custom": "http://127.0.0.1:59999/v1"}},
        timeout=15,
    )
    assert kw_res.status_code == 200
    kw_data = kw_res.json()
    assert isinstance(kw_data.get("keywords"), list) and len(kw_data["keywords"]) >= 2


def test_storage_independent_ats_font_defaults_and_migration():
    from services import storage

    defaults = storage.default_layout()
    assert defaults["fontFamily"] == "calibri"
    assert defaults["atsFontFamily"] == "calibri"

    # Legacy payload without atsFontFamily inherits fontFamily
    legacy = {"layout": {"fontFamily": "georgia"}}
    storage.apply_defaults(legacy)
    assert legacy["layout"]["fontFamily"] == "georgia"
    assert legacy["layout"]["atsFontFamily"] == "georgia"

    # Independent fonts are preserved across apply_defaults and build_language_view
    custom = {"layout": {"fontFamily": "georgia", "atsFontFamily": "arial"}, "personal": {}, "sections": []}
    storage.apply_defaults(custom)
    assert custom["layout"]["fontFamily"] == "georgia"
    assert custom["layout"]["atsFontFamily"] == "arial"

    view = storage.resolve_cv(custom, lang="es")
    assert view["layout"]["fontFamily"] == "georgia"
    assert view["layout"]["atsFontFamily"] == "arial"

    # Invalid atsFontFamily falls back to fontFamily
    invalid = {"layout": {"fontFamily": "cambria", "atsFontFamily": "nonexistent_font"}}
    storage.apply_defaults(invalid)
    assert invalid["layout"]["atsFontFamily"] == "cambria"


def test_export_with_independent_visual_and_ats_fonts(isolated_env):
    import requests

    base_url, out_dir, orig = isolated_env
    master = copy.deepcopy(orig)
    master["layout"]["template"] = "auto"
    master["layout"]["atsTemplate"] = "ats_classic"
    master["layout"]["fontFamily"] = "georgia"
    master["layout"]["atsFontFamily"] = "arial"

    response = requests.post(
        base_url + "/api/export",
        json={"master": master, "presetId": "preset-integral", "lang": "es", "openFiles": False},
        timeout=60,
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["warnings"] == []
    assert payload["visual"]["verification"]["ok"]
    assert payload["ats"]["verification"]["ok"]

    vis_doc = pymupdf.open(str(out_dir / "CV_02_Visual_Jose_Aravena.pdf"))
    ats_doc = pymupdf.open(str(out_dir / "CV_01_ATS_Jose_Aravena.pdf"))
    try:
        vis_fonts = " ".join(f[3] or "" for page in vis_doc for f in page.get_fonts()).lower()
        ats_fonts = " ".join(f[3] or "" for page in ats_doc for f in page.get_fonts()).lower()
        assert "georgia" in vis_fonts, f"Visual debería usar Georgia: {vis_fonts}"
        assert "arial" in ats_fonts, f"ATS debería usar Arial: {ats_fonts}"
        assert "georgia" not in ats_fonts, f"ATS no debería usar Georgia: {ats_fonts}"
    finally:
        vis_doc.close()
        ats_doc.close()


def test_recommendation_offer_fetch_blocks_ssrf():
    from services import recommendation_letter as rec

    for bad_url in (
        "http://127.0.0.1:5000/secret",
        "http://localhost/admin",
        "http://192.168.1.1/internal",
        "file:///etc/passwd",
    ):
        res = rec.fetch_offer_context(bad_url)
        assert res["ok"] is False
        assert res["status"] == "unavailable"
        assert res["text"] == ""

    empty_res = rec.fetch_offer_context("")
    assert empty_res["ok"] is False
    assert empty_res["status"] == "empty"


def test_recommendation_questions_and_modes_api(monkeypatch):
    from services import recommendation_letter as rec

    monkeypatch.setattr(
        rec,
        "discover",
        lambda _cfg: {
            "providers": [
                {"id": "sensenova", "models": [{"id": "sensenova-mock"}]}
            ]
        },
    )

    def fake_chat_json(_cfg, system_prompt, user_prompt, **_kwargs):
        if "preguntas clave" in user_prompt:
            return {
                "intro": "Preguntas clave para tu carta.",
                "questions": [
                    {
                        "id": "q1",
                        "question": "¿En qué proyectos colaboraron directamente?",
                        "why": "Aporta contexto real.",
                        "placeholder": "Proyecto CAD",
                        "quick_options": ["Diseño DFM", "Chapa metálica"],
                    },
                    {
                        "id": "q2",
                        "question": "¿Qué logro técnico destacarías?",
                        "why": "Evidencia impacto.",
                        "placeholder": "Reducción de retrabajos",
                        "quick_options": ["Menos errores en corte láser"],
                    },
                    {
                        "id": "q3",
                        "question": "¿Qué fortaleza humana resaltaría?",
                        "why": "Muestra confiabilidad.",
                        "placeholder": "Autonomía",
                        "quick_options": ["Trabajo colaborativo"],
                    },
                ],
            }
        if "Eres un mentor" in system_prompt:
            return {
                "strategy_summary": "Enfoque global centrado en criterio técnico y confiabilidad.",
                "key_strengths": [
                    {
                        "title": "Validación DFM y chapa metálica",
                        "evidence": "Experiencia en oficina técnica.",
                        "how_to_frame": "Destacar rigurosidad en planos y tolerancias.",
                    }
                ],
                "sections_guide": [
                    {
                        "title": "1. Apertura y relación profesional",
                        "goal": "Establecer vínculo y tiempo de colaboración.",
                        "tips": ["Indicar cargo y período exacto"],
                        "starter_phrases": ["Por medio de la presente recomiendo ampliamente a..."],
                    }
                ],
                "avoid_list": ["Evitar adjetivos genéricos sin respaldo"],
                "recommender_checklist": ["Confirmar cargo actual y correo de contacto"],
            }
        return {
            "date_line": "Santiago, 4 de diciembre de 2026",
            "recipient_line": "A quien corresponda,",
            "subject_line": "Carta de Recomendación Profesional",
            "salutation": "Estimado/a,",
            "paragraphs": [
                "Tengo el agrado de recomendar profesionalmente a José Aravena por su desempeño integral.",
                "Durante nuestra colaboración demostró sólido criterio técnico en validación DFM y coordinación.",
                "Destaca además por su autonomía, comunicación clara y responsabilidad frente a plazos exigentes.",
            ],
            "closing": "Atentamente,",
            "signature_name": "Carlos Mendoza",
            "signature_title": "Jefe de Ingeniería",
            "signature_org": "Industrias Acero Sur",
            "signature_contact": "carlos@acerosur.cl",
            "highlights_used": ["Validación DFM", "Autonomía"],
            "review_tip": "Comparte este borrador con Carlos antes de firmarlo.",
        }

    monkeypatch.setattr(rec, "chat_json", fake_chat_json)

    client = app_mod.app.test_client()
    home = client.get("/")
    assert home.status_code == 200
    html_text = home.get_data(as_text=True)
    assert 'id="btn-open-rec-letter"' in html_text
    assert 'id="modal-rec-letter"' in html_text
    assert html_text.index('id="btn-open-rec-letter"') < html_text.index('id="btn-open-job-search"')

    q_resp = client.post(
        "/api/ai/recommendation/questions",
        json={
            "config": {
                "mode": "full",
                "relationship": "exjefatura",
                "tone": "formal",
                "lang": "es",
            }
        },
    )
    assert q_resp.status_code == 200, q_resp.get_data(as_text=True)
    q_data = q_resp.get_json()
    assert q_data["ok"] is True
    assert len(q_data["questions"]) >= 3

    full_resp = client.post(
        "/api/ai/recommendation/generate",
        json={
            "config": {
                "mode": "full",
                "relationship": "exjefatura",
                "tone": "formal",
                "lang": "es",
                "recommenderName": "Carlos Mendoza",
            },
            "answers": [{"question": "¿En qué proyectos colaboraron?", "answer": "Oficina técnica"}],
        },
    )
    assert full_resp.status_code == 200, full_resp.get_data(as_text=True)
    full_data = full_resp.get_json()
    assert full_data["mode"] == "full"
    assert len(full_data["letter"]["paragraphs"]) == 3
    assert "Carlos Mendoza" in full_data["letter"]["plain_text"]

    guide_resp = client.post(
        "/api/ai/recommendation/generate",
        json={
            "config": {
                "mode": "guide",
                "relationship": "colega",
                "tone": "cercano",
                "lang": "es",
            },
            "answers": [],
        },
    )
    assert guide_resp.status_code == 200, guide_resp.get_data(as_text=True)
    guide_data = guide_resp.get_json()
    assert guide_data["mode"] == "guide"
    g = guide_data["guide"]
    assert g["strategy_summary"]
    assert len(g["key_strengths"]) >= 1
    assert len(g["sections_guide"]) >= 1
    assert len(g["avoid_list"]) >= 1
    assert len(g["recommender_checklist"]) >= 1


def test_recommendation_pdf_export_end_to_end(isolated_env):
    import requests

    base_url, _out_dir, orig = isolated_env

    bad_resp = requests.post(
        base_url + "/api/ai/recommendation/pdf",
        json={"letter": {"paragraphs": []}},
        timeout=15,
    )
    assert bad_resp.status_code == 400

    resp = requests.post(
        base_url + "/api/ai/recommendation/pdf",
        json={
            "candidateName": (orig.get("personal") or {}).get("fullName", "Jose Aravena"),
            "lang": "es",
            "paperSize": "letter",
            "letter": {
                "date_line": "Santiago, 4 de diciembre de 2026",
                "recipient_line": "A quien corresponda,",
                "subject_line": "Carta de Recomendación Profesional",
                "salutation": "Estimado/a,",
                "paragraphs": [
                    "Por medio de la presente recomiendo ampliamente a José Aravena por su destacada trayectoria técnica.",
                    "Su capacidad de análisis y rigor en proyectos multidisciplinarios aporta valor inmediato a cualquier equipo.",
                ],
                "closing": "Atentamente,",
                "signature_name": "Carlos Mendoza",
                "signature_title": "Jefe de Ingeniería",
                "signature_org": "Industrias Acero Sur",
                "signature_contact": "carlos@acerosur.cl",
            },
        },
        timeout=45,
    )
    assert resp.status_code == 200, resp.text
    assert resp.headers.get("Content-Type", "").startswith("application/pdf")
    assert resp.content.startswith(b"%PDF")

    doc = pymupdf.open(stream=resp.content, filetype="pdf")
    try:
        text = "\n".join(page.get_text("text") for page in doc)
        assert "José Aravena" in text
        assert "Carlos Mendoza" in text
        assert "Carta de Recomendación Profesional" in text
    finally:
        doc.close()


def test_job_search_dead_url_and_hallucination_guards(monkeypatch):
    from services import job_search as js

    # 1. ChileTrabajos parser must ignore the fallback "Ofertas Destacadas" block
    ct_html = """
    <div class="job-item"><h2 class="title"><a href="https://www.chiletrabajos.cl/trabajo/geografo-sig-123">Geógrafo SIG</a></h2><h3 class="meta">Santiago</h3><p class="description">Desc real</p></div>
    <!-- ofertas destacadas -->
    <div class="featured mb-4 mt-2">
      <div class="job-item with-thumb destacado"><h2 class="title"><a href="https://www.chiletrabajos.cl/trabajo/peluquera-canina-999">Peluquera canina</a></h2></div>
    </div>
    """
    ct_items = js._parse_chiletrabajos_html(ct_html)
    assert len(ct_items) == 1
    assert ct_items[0]["title"] == "Geógrafo SIG"

    # When search has 0 matches and only "Ofertas Destacadas" appears, return []
    ct_empty_html = """
    <div>Ofertas Destacadas</div>
    <div class="featured mb-4 mt-2">
      <div class="job-item with-thumb destacado"><h2 class="title"><a href="https://www.chiletrabajos.cl/trabajo/copero-888">Copero</a></h2></div>
    </div>
    """
    assert js._parse_chiletrabajos_html(ct_empty_html) == []

    # 2. URL validator rejects generic search directories and invalid portal URLs
    assert js._is_valid_job_url("https://cl.linkedin.com/jobs/view/especialista-sig-4412002723") is True
    assert js._is_valid_job_url("https://cl.linkedin.com/jobs/gis-empleos") is False
    assert js._is_valid_job_url("https://cl.linkedin.com/in/alguien") is False
    assert js._is_valid_job_url("https://cl.indeed.com/q-geografia-empleos.html") is False
    assert js._is_valid_job_url("https://cl.computrabajo.com/trabajo-de-sig") is False
    assert js._is_valid_job_url("https://cl.computrabajo.com/ofertas-de-trabajo/oferta-de-trabajo-de-sig-ABC") is True
    assert js._is_valid_job_url("https://www.trabajando.cl/trabajo/6156920-inspector") is True
    assert js._is_valid_job_url("https://www.trabajando.cl/trabajo/sin-id") is False

    # 3. Trabajando.cl verification rejects DESACTIVADA and accepts PUBLICADA with canonical slug
    def fake_detail(oid):
        if str(oid) == "6134978":
            return {"idOferta": 6134978, "estadoOferta": "DESACTIVADA", "slug": "6134978-topografo-a"}
        if str(oid) == "6156920":
            return {"idOferta": 6156920, "estadoOferta": "PUBLICADA", "slug": "6156920-inspector-medio-ambiente"}
        return None

    monkeypatch.setattr(js, "_fetch_trabajando_offer_detail", fake_detail)
    assert js._verify_listing_url_alive({"url": "https://www.trabajando.cl/trabajo/6134978-topografo-a", "title": "Topografo"}) is None
    assert js._verify_listing_url_alive({"url": "https://www.trabajando.cl/trabajo/1144080-inventado", "title": "Inventado"}) is None
    live_trab = js._verify_listing_url_alive({"url": "https://www.trabajando.cl/trabajo/6156920-viejo-slug", "title": "Inspector"})
    assert live_trab is not None
    assert live_trab["url"] == "https://www.trabajando.cl/trabajo/6156920-inspector-medio-ambiente"

    # 3b. BNE SPA check: rejects 404 or closed, accepts Validada and enriches generic title
    class _FakeResp:
        def __init__(self, status, payload):
            self.status_code = status
            self._payload = payload
            self.url = ""
            self.text = ""

        def json(self):
            return self._payload

    def fake_get(url, **kwargs):
        if url.endswith("/publica/99999999"):
            return _FakeResp(404, {"code": 404})
        if url.endswith("/publica/1592266"):
            return _FakeResp(200, {"idOferta": 1592266, "estadoOferta": "Validada", "puesto": "Encargado Ambiental - Macul"})
        if "linkedin.com/jobs/view/" in url:
            resp_li = _FakeResp(429, {})
            resp_li.url = url
            return resp_li
        return _FakeResp(404, {})

    monkeypatch.setattr(js.requests, "get", fake_get)
    assert js._verify_listing_url_alive({"url": "https://www.bne.gob.cl/ofertas/99999999", "title": "Bolsa Nacional de Empleo"}) is None
    assert js._verify_listing_url_alive({"url": "https://cl.linkedin.com/jobs/view/sig-4293644906", "title": "SIG"}) is None
    live_bne = js._verify_listing_url_alive({"url": "https://www.bne.gob.cl/ofertas/1592266", "title": "Bolsa Nacional de Empleo"})
    assert live_bne is not None
    assert live_bne["title"] == "Encargado Ambiental - Macul"
    assert live_bne["url"] == "https://www.bne.cl/ofertas/1592266"

    # 4. Binding rejects hallucinated Gemini URLs and keeps only verified pool URLs
    pool = [{"title": "Inspector Medio Ambiente", "url": "https://www.trabajando.cl/trabajo/6156920-inspector-medio-ambiente", "portal": "Trabajando.cl"}]
    gemini_out = [
        {"title": "Oferta Inventada", "url": "https://www.trabajando.cl/trabajo/inventada-1144080", "matchScore": 95},
        {"title": "Inspector Medio Ambiente", "url": "https://www.trabajando.cl/trabajo/6156920-inspector-medio-ambiente", "matchScore": 88},
    ]
    bound = js._bind_jobs_to_verified_listings(gemini_out, pool)
    assert len(bound) == 1
    assert bound[0]["url"] == pool[0]["url"]

    # 6. _normalize_jobs_payload preserves explicit exceptionReason and infers fallback reason
    norm_exc = js._normalize_jobs_payload(
        {
            "jobs": [
                {
                    "title": "Analista SIG",
                    "url": "https://www.bne.cl/ofertas/1234",
                    "matchScore": 90,
                    "salaryText": "$1.800.000 CLP",
                    "isExceptionHighlight": True,
                },
                {
                    "title": "Geógrafo",
                    "url": "https://www.bne.cl/ofertas/5678",
                    "matchScore": 85,
                    "isExceptionHighlight": True,
                    "exceptionReason": "Cercanía",
                },
            ]
        }
    )
    assert norm_exc[0]["exceptionReason"] == "Sueldo atractivo"
    assert norm_exc[1]["exceptionReason"] == "Cercanía"

    # 5. Grounding fallback must raise JobSearchError if Gemini returns ungrounded (sources=[]) jobs
    monkeypatch.setattr(js, "_fetch_chile_web_listings", lambda terms, max_per_query=10: [])
    monkeypatch.setattr(
        js,
        "_call_gemini_generate",
        lambda *args, **kwargs: (
            '{"jobs":[{"title":"Fake","url":"https://www.trabajando.cl/trabajo/fake-1144080","matchScore":90}]}',
            [],
        ),
    )
    sample_cv = {"personal": {"headline": "Geógrafa", "summary": "SIG"}, "skills": [], "sections": []}
    try:
        js.search_jobs_chile(sample_cv, {})
        assert False, "Debió fallar cuando no hay listados reales ni fuentes de grounding"
    except js.JobSearchError:
        pass


def test_job_search_term_expansion_and_new_portals(monkeypatch):
    from services import job_search as js

    # 1. Term expansion includes accentless, gender variant, acronyms and core nouns
    expanded = js._expand_search_terms(["Geógrafa", "Especialista SIG", "Consultor Ambiental"], limit=8)
    low_exp = [t.lower() for t in expanded]
    assert "geografo" in low_exp
    assert "sig" in low_exp
    assert "ambiental" in low_exp

    # 2. Relevance scoring prioritizes domain matches and ignores substring noise for short acronyms
    terms = ["Geógrafa", "SIG", "Ambiental"]
    good = {"title": "Analista SIG y Medio Ambiente", "snippet": "Evaluación ambiental en Santiago"}
    noise = {"title": "Mecánico Automotriz", "snippet": "Asignar tareas en taller"}
    assert js._score_candidate_relevance(good, terms) > 0
    assert js._score_candidate_relevance(noise, terms) == 0

    # 3. BNE direct API fetcher filters irrelevant results and dedupes identical postings
    class _PostResp:
        status_code = 200

        def json(self):
            return {
                "content": [
                    {
                        "id": 1001,
                        "nombrePuesto": "Environmental Engineer",
                        "empresario": {"nombreComercial": "Ausenco"},
                        "comuna": {"nombre": "Las Condes"},
                        "region": {"nombre": "Metropolitana"},
                        "descripcion": "Evaluación ambiental",
                    },
                    {
                        "id": 1002,
                        "nombrePuesto": "Environmental Engineer",
                        "empresario": {"nombreComercial": "Ausenco"},
                        "comuna": {"nombre": "Las Condes"},
                        "region": {"nombre": "Metropolitana"},
                        "descripcion": "Evaluación ambiental",
                    },
                    {
                        "id": 1003,
                        "nombrePuesto": "Atendedor Bomberos",
                        "empresario": {"nombreComercial": "Copec"},
                        "comuna": {"nombre": "Valdivia"},
                        "region": {"nombre": "Los Ríos"},
                        "descripcion": "Asignar turnos",
                    },
                ]
            }

    monkeypatch.setattr(js.requests, "post", lambda *a, **kw: _PostResp())
    bne_items = js._fetch_bne_api(["Ambiental", "SIG"], max_items=10)
    assert len(bne_items) == 1
    assert bne_items[0]["url"] == "https://www.bne.cl/ofertas/1001"

    # 4. Empleos Públicos fetcher parses open calls and matches relevant ones
    class _EpResp:
        status_code = 200

        def json(self):
            return {
                "total": 2,
                "data": [
                    {
                        "Cargo": "Profesional Geógrafo",
                        "Institución / Entidad": "Ministerio de Medio Ambiente",
                        "Área de Trabajo": "Ordenamiento Territorial",
                        "Región": "Metropolitana",
                        "Ciudad": "Santiago",
                        "Fecha Cierre Convocatoria": "10/12/2026",
                        "Renta Bruta": "2.100.000",
                        "url": "https://www.empleospublicos.cl/pub/convocatorias/convpostularavisoTrabajo.aspx?i=999",
                    },
                    {
                        "Cargo": "Conductor Ambulancia",
                        "Institución / Entidad": "Hospital",
                        "Área de Trabajo": "Salud",
                        "Región": "Maule",
                        "Ciudad": "Talca",
                        "Fecha Cierre Convocatoria": "10/12/2026",
                        "Renta Bruta": "800.000",
                        "url": "https://www.empleospublicos.cl/pub/convocatorias/convpostularavisoTrabajo.aspx?i=998",
                    },
                ],
            }

    monkeypatch.setattr(js.requests, "get", lambda *a, **kw: _EpResp())
    ep_items = js._fetch_empleos_publicos(["Geógrafo", "Territorial"], max_items=10)
    assert len(ep_items) == 1
    assert ep_items[0]["portal"] == "Empleos Públicos"


def test_independent_preset_resolve_and_validation():
    base_master = copy.deepcopy(storage.load_master_data())
    custom_sections = [
        {
            "id": "sec-custom-ind",
            "type": "experience",
            "title": "Experiencia Minería",
            "atsTitle": "Experiencia Minería",
            "enabled": True,
            "zoneAffinity": "main",
            "items": [
                {
                    "id": "item-ind-1",
                    "enabled": True,
                    "title": "Jefe de Oficina Técnica",
                    "subtitle": "Empresa Minera Demo",
                    "dates": "2023 – 2026",
                    "location": "Santiago",
                    "url": "",
                    "tags": [],
                    "bullets": ["Optimización de planos y DFM."],
                }
            ],
        }
    ]
    custom_skills = [
        {
            "id": "sk-ind-1",
            "name": "SolidWorks PDM",
            "atsName": "SolidWorks PDM",
            "category": "CAD",
            "group": "technical",
            "level": 90,
            "levelLabel": "Avanzado",
            "enabled": True,
            "showInVisual": True,
            "showInAts": True,
        }
    ]
    base_master["presets"].append(
        {
            "id": "preset-ind",
            "name": "Enfoque Independiente Minería",
            "description": "Prueba independiente",
            "overrides": {
                "independent": True,
                "personal": {"headline": "Titular Minería Independiente"},
                "headline": "Titular Minería Independiente",
                "summary": "Resumen propio del enfoque independiente.",
                "sections": custom_sections,
                "skills": custom_skills,
                "layout": {"template": "banner", "palette": "cobalt_gold"},
            },
        }
    )

    assert storage.validate_master_structure(base_master) == []

    resolved_ind = storage.resolve_cv(base_master, preset_id="preset-ind", lang="es")
    assert resolved_ind["personal"]["headline"] == "Titular Minería Independiente"
    assert [s["id"] for s in resolved_ind["sections"]] == ["sec-custom-ind"]
    assert [sk["id"] for sk in resolved_ind["skills"]] == ["sk-ind-1"]
    assert resolved_ind["layout"]["template"] == "banner"
    assert resolved_ind["layout"]["palette"] == "cobalt_gold"

    # Base preset remains untouched
    resolved_base = storage.resolve_cv(base_master, preset_id="preset-integral", lang="es")
    assert resolved_base["personal"]["headline"] != "Titular Minería Independiente"
    assert all(s["id"] != "sec-custom-ind" for s in resolved_base["sections"])

    # 1 & 2. Contact fields are shared from master.personal; headline/summary stay independent; EN base translations do not overwrite independent sections
    base_master["personal"]["website"] = "https://base-cv.example.com"
    base_master["personal"]["location"] = "Concepción, Chile"
    base_master["presets"][-1]["overrides"]["personal"]["website"] = "https://stale-preset.example.com"
    base_master["presets"][-1]["overrides"]["personal"]["location"] = "Otra ciudad"
    base_master.setdefault("translations", {}).setdefault("en", {}).setdefault("sections", {})["sec-custom-ind"] = {
        "title": "Old Base English Title",
        "items": {},
    }
    resolved_ind_en = storage.resolve_cv(base_master, preset_id="preset-ind", lang="en")
    assert resolved_ind_en["personal"]["website"] == "https://base-cv.example.com"
    assert resolved_ind_en["personal"]["location"] == "Concepción, Chile"
    assert resolved_ind_en["personal"]["headline"] == "Titular Minería Independiente"
    assert resolved_ind_en["personal"]["summary"] == "Resumen propio del enfoque independiente."
    assert resolved_ind_en["sections"][0]["title"] == "Experiencia Minería"

    # 3. Marking a Base section with sharedAcrossPresets=True syncs it to independent enfoques; excludedSharedSections opts out
    base_sec = base_master["sections"][0]
    base_sec["sharedAcrossPresets"] = True
    base_sec["title"] = "Formación Compartida Base"
    resolved_with_shared = storage.resolve_cv(base_master, preset_id="preset-ind", lang="es")
    assert any(s["id"] == base_sec["id"] and s["title"] == "Formación Compartida Base" for s in resolved_with_shared["sections"])

    base_sec["title"] = "Formación Compartida Base Editada"
    resolved_updated = storage.resolve_cv(base_master, preset_id="preset-ind", lang="es")
    assert any(s["id"] == base_sec["id"] and s["title"] == "Formación Compartida Base Editada" for s in resolved_updated["sections"])

    base_master["presets"][-1]["overrides"]["excludedSharedSections"] = [base_sec["id"]]
    resolved_excluded = storage.resolve_cv(base_master, preset_id="preset-ind", lang="es")
    assert all(s["id"] != base_sec["id"] for s in resolved_excluded["sections"])

    # 4. apply_defaults normalizes legacy "Perfil Importado (Base)" to "Enfoque Base"
    legacy_master = copy.deepcopy(base_master)
    legacy_master["presets"][0]["id"] = "preset-integral"
    legacy_master["presets"][0]["name"] = "Perfil Importado (Base)"
    normalized = storage.apply_defaults(legacy_master)
    assert normalized["presets"][0]["name"] == "Enfoque Base"

    # Invalid independent overrides are caught by validator
    bad = copy.deepcopy(base_master)
    bad["presets"][-1]["overrides"]["sections"] = "no-es-lista"
    assert storage.validate_master_structure(bad)


def test_enfoque_ai_questions_and_restructure(monkeypatch):
    monkeypatch.setattr(local_ai, "discover", lambda cfg: {"providers": []})
    monkeypatch.setattr(local_ai, "resolve_model", lambda cfg, status: "sensenova-test")

    def _fake_chat_questions(cfg, sys_prompt, user_prompt, **kwargs):
        return {
            "questions": [
                {
                    "id": "q1",
                    "question": "¿Cuál es tu cargo objetivo principal?",
                    "why": "Ajusta titular",
                    "placeholder": "Jefe de Ingeniería",
                    "quickOptions": ["Jefe Técnico", "Especialista CAD"],
                },
                {
                    "id": "q2",
                    "question": "¿Qué logros destacar primero?",
                    "why": "Orden de viñetas",
                    "placeholder": "Reducción de mermas",
                    "quickOptions": ["Costos", "Automatización"],
                },
                {
                    "id": "q3",
                    "question": "¿Prefieres diseño sobrio o moderno?",
                    "why": "Plantilla",
                    "placeholder": "Sobrio",
                    "quickOptions": ["Sobrio", "Moderno"],
                },
            ]
        }

    monkeypatch.setattr(local_ai, "chat_json", _fake_chat_questions)
    base_cv = storage.resolve_cv(copy.deepcopy(storage.load_master_data()), preset_id="preset-integral", lang="es")
    q_res = local_ai.generate_enfoque_questions(base_cv, "Gerencia Ingeniería", "", {})
    assert q_res["ok"] is True
    assert len(q_res["questions"]) == 3
    assert q_res["questions"][0]["id"] == "q1"

    first_sec = base_cv["sections"][0]
    first_item = first_sec["items"][0]
    first_skill = base_cv["skills"][0]

    def _fake_chat_restructure(cfg, sys_prompt, user_prompt, **kwargs):
        return {
            "headline": "Jefe de Oficina Técnica & Automatización CAD",
            "summary": "Liderazgo técnico orientado a manufactura eficiente.",
            "layout": {
                "template": "split_executive",
                "atsTemplate": "ats_modern",
                "palette": "cobalt_gold",
                "fontScale": "compact",
            },
            "rationale": "Formato ejecutivo limpio.",
            "changesSummary": ["Titular reenfocado", "Diseño ejecutivo"],
            "sections": [
                {
                    "id": first_sec["id"],
                    "title": first_sec["title"],
                    "atsTitle": first_sec["atsTitle"],
                    "enabled": True,
                    "zoneAffinity": "main",
                    "items": [
                        {
                            "id": first_item["id"],
                            "enabled": True,
                            "title": first_item["title"],
                            "subtitle": first_item["subtitle"],
                            "bullets": ["Lideró estandarización CAD reduciendo reprocesos."],
                        }
                    ],
                }
            ],
            "skills": [
                {
                    "id": first_skill["id"],
                    "name": first_skill["name"],
                    "category": first_skill["category"],
                    "enabled": True,
                    "showInVisual": True,
                    "showInAts": True,
                }
            ],
        }

    monkeypatch.setattr(local_ai, "chat_json", _fake_chat_restructure)
    r_res = local_ai.restructure_cv_for_enfoque(
        base_cv,
        "Gerencia Ingeniería",
        "Liderar oficina técnica",
        [{"question": "¿Cargo?", "answer": "Jefe de Oficina Técnica"}],
        {},
    )
    assert r_res["ok"] is True
    rest = r_res["restructured"]
    assert rest["personal"]["headline"] == "Jefe de Oficina Técnica & Automatización CAD"
    assert rest["layout"]["template"] == "split_executive"
    assert rest["layout"]["palette"] == "cobalt_gold"
    # Preserved original dates on matched item
    assert rest["sections"][0]["items"][0]["dates"] == first_item["dates"]
    assert rest["sections"][0]["items"][0]["bullets"] == ["Lideró estandarización CAD reduciendo reprocesos."]

    # Flask route validation + execution
    client = app_mod.app.test_client()
    bad_resp = client.post("/api/enfoques/ai-questions", json={"enfoqueName": ""})
    assert bad_resp.status_code == 400
    ok_resp = client.post("/api/enfoques/ai-restructure", json={"enfoqueName": "Gerencia", "cv": base_cv})
    assert ok_resp.status_code == 200
    assert ok_resp.get_json()["restructured"]["layout"]["atsTemplate"] == "ats_modern"



