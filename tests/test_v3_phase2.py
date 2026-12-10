"""Pruebas de Fase 2 (v3.0.0): Vista Robot ATS, Lector de Oferta, Análisis Semántico y Adaptación PDF 1-Clic."""

from __future__ import annotations

import copy
import json
import threading
from pathlib import Path

import pymupdf
import pytest
from werkzeug.serving import make_server

import app as app_mod
from services import ats_analyzer, local_ai, storage


def _sample_master() -> dict:
    raw = {
        "version": 2,
        "activeLanguage": "es",
        "activePresetId": "preset-integral",
        "personal": {
            "fullName": "Camila Rojas Soto",
            "headline": "Ingeniera Comercial · Control de Gestión",
            "phone": "+56 9 8111 2222",
            "email": "camila.rojas@ejemplo.cl",
            "location": "Providencia, Santiago",
            "linkedin": "https://www.linkedin.com/in/camilarojas",
            "website": "",
            "summary": "Profesional con experiencia en control de gestión y presupuestos.",
        },
        "photo": {"enabled": False, "filename": "foto.jpg", "shape": "square", "zoom": 1.0, "offsetX": 0, "offsetY": 0},
        "qr": {"enabled": False, "url": "", "label": "LinkedIn"},
        "sections": [
            {
                "id": "sec-exp",
                "type": "experience",
                "title": "Experiencia Profesional",
                "atsTitle": "Experiencia Profesional",
                "enabled": True,
                "zoneAffinity": "main",
                "items": [
                    {
                        "id": "exp-1",
                        "enabled": True,
                        "title": "Analista de Control de Gestión",
                        "subtitle": "Empresa Retail Chile",
                        "dates": "03/2021 – Actualidad",
                        "location": "Santiago",
                        "url": "",
                        "tags": [],
                        "bullets": [
                            "Elaboración de reportes mensuales de KPI comerciales y presupuestarios.",
                            "Consolidación de cierres contables y seguimiento de desviaciones.",
                        ],
                    }
                ],
            }
        ],
        "skills": [
            {
                "id": "sk-1",
                "name": "Excel Avanzado",
                "atsName": "Excel Avanzado",
                "category": "Análisis",
                "group": "technical",
                "level": 90,
                "levelLabel": "Avanzado",
                "enabled": True,
                "showInVisual": True,
                "showInAts": True,
            },
            {
                "id": "sk-2",
                "name": "Power BI",
                "atsName": "Power BI",
                "category": "Datos",
                "group": "technical",
                "level": 85,
                "levelLabel": "Avanzado",
                "enabled": True,
                "showInVisual": True,
                "showInAts": True,
            },
        ],
        "presets": [
            {
                "id": "preset-integral",
                "name": "Enfoque Base",
                "description": "",
                "overrides": {},
            }
        ],
        "translations": {"en": {}, "pt": {}},
    }
    return storage.apply_defaults(raw)


def test_robot_view_in_audit_pdf_ats(tmp_path: Path):
    pdf_path = tmp_path / "robot.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text(
        (72, 72),
        "Camila Rojas Soto\n"
        "Ingeniera Comercial | Control de Gestión\n"
        "camila.rojas@ejemplo.cl | +56 9 8111 2222 | Providencia, Santiago\n"
        "Experiencia en Power BI, Excel Avanzado, KPI comerciales y presupuestos.\n"
        + ("Control de gestión financiera y reporting ejecutivo " * 6),
    )
    doc.save(str(pdf_path))
    doc.close()

    master = _sample_master()
    resolved = storage.resolve_cv(master)
    audit = ats_analyzer.audit_pdf_ats(pdf_path, resolved)
    rv = audit.get("robotView")
    assert isinstance(rv, dict)
    assert rv["detectedName"] == "Camila Rojas Soto"
    assert rv["detectedEmail"] == "camila.rojas@ejemplo.cl"
    assert rv["estimatedYearsExp"] >= 4
    assert 15 <= rv["readabilityScore"] <= 100
    assert len(rv["topDetectedKeywords"]) >= 3


def test_fetch_full_job_text_trabajando_bne_and_ssrf(monkeypatch: pytest.MonkeyPatch):
    # SSRF block
    blocked = ats_analyzer.fetch_full_job_text("http://127.0.0.1:5050/secret")
    assert blocked["ok"] is False
    assert blocked["source"] == "blocked"

    class FakeResp:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    def fake_get(url, headers=None, timeout=None):
        if "trabajando.cl/api/ofertas/998877" in url:
            return FakeResp(200, {
                "nombreCargo": "Analista Control de Gestión",
                "nombreEmpresaFantasia": "CCU S.A.",
                "nombreComuna": "Las Condes",
                "descripcionOferta": "<p>Buscamos analista con manejo de Power BI, SAP ERP y control presupuestario.</p>",
                "requisitosMinimos": "<ul><li>Título Ingeniería Comercial</li><li>Excel Avanzado</li></ul>",
            })
        if "bne.gob.cl/api/ofertas/publica/112233" in url:
            return FakeResp(200, {
                "puesto": "Coordinador Administrativo",
                "empresario": {"nombreComercial": "Logística Sur"},
                "descripcion": "<p>Control de inventario, facturación electrónica y conciliación bancaria.</p>",
                "experiencia": "2 años",
            })
        return FakeResp(404, {})

    monkeypatch.setattr(ats_analyzer.requests, "get", fake_get)
    monkeypatch.setattr(ats_analyzer, "_validate_public_url", lambda u: u if u.startswith("https://") else None)

    r_trab = ats_analyzer.fetch_full_job_text("https://www.trabajando.cl/trabajo/analista-998877")
    assert r_trab["ok"] is True
    assert r_trab["source"] == "trabajando_api"
    assert "CCU S.A." in r_trab["company"]
    assert "Power BI" in r_trab["text"]

    r_bne = ats_analyzer.fetch_full_job_text("https://www.bne.cl/ofertas/112233")
    assert r_bne["ok"] is True
    assert r_bne["source"] == "bne_api"
    assert "facturación electrónica" in r_bne["text"]


def test_semantic_ats_and_non_destructive_adapt_patch(monkeypatch: pytest.MonkeyPatch):
    master = _sample_master()
    orig_snapshot = copy.deepcopy(master)
    resolved = storage.resolve_cv(master)

    monkeypatch.setattr(
        local_ai,
        "chat_json",
        lambda cfg, sys_p, usr_p, **kw: {
            "passProbability": 84,
            "verdict": "Buen calce con el rol.",
            "mustHaveMatched": ["Excel Avanzado", "Control de Gestión"],
            "mustHaveMissing": ["SAP ERP"],
            "niceToHaveMatched": ["Power BI"],
            "niceToHaveMissing": [],
            "synonymsDetected": [{"cvTerm": "reportes de KPI", "jobTerm": "tableros de control"}],
            "actionableTips": ["Destaca Power BI arriba."],
        },
    )
    sem = local_ai.semantic_ats_analysis(
        resolved,
        "Buscamos Analista de Control de Gestión con Excel Avanzado, Power BI y SAP ERP.",
    )
    assert sem["ok"] is True
    assert sem["analysis"]["passProbability"] == 84
    assert "SAP ERP" in sem["analysis"]["mustHaveMissing"]

    # Mock fetch_full_job_text and chat_json for adapt_cv_for_offer
    monkeypatch.setattr(
        ats_analyzer,
        "fetch_full_job_text",
        lambda url: {
            "ok": True,
            "title": "Analista Control de Gestión",
            "company": "CCU S.A.",
            "text": "Buscamos Analista con Power BI, tableros de control y seguimiento presupuestario mensual.",
            "source": "trabajando_api",
            "message": "ok",
        },
    )
    monkeypatch.setattr(
        local_ai,
        "chat_json",
        lambda cfg, sys_p, usr_p, **kw: {
            "tailoredHeadline": "Analista de Control de Gestión · Power BI & Presupuestos",
            "tailoredSummary": "Ingeniera Comercial enfocada en tableros de control Power BI y presupuesto.",
            "keywordsToAdd": ["Power BI", "Tableros de Control"],
            "bulletRewrites": [
                {
                    "sectionId": "sec-exp",
                    "itemId": "exp-1",
                    "bulletIndex": 0,
                    "original": "Elaboración de reportes mensuales de KPI comerciales y presupuestarios.",
                    "rewritten": "Diseño de tableros de control en Power BI y reportes mensuales de KPI presupuestarios.",
                }
            ],
            "bulletTips": ["Cuantifica ahorro logrado."],
            "estimatedAtsMatch": 91,
        },
    )

    adapted = local_ai.adapt_cv_for_offer(
        resolved,
        {"title": "Analista", "url": "https://www.trabajando.cl/trabajo/analista-123", "description": ""},
    )
    assert adapted["fetchedFullOffer"] is True
    assert adapted["estimatedAtsMatch"] == 91
    assert len(adapted["bulletRewrites"]) == 1

    patched_master = local_ai.apply_adaptation_patch_to_master(master, "preset-integral", "es", adapted)
    # Original master must remain 100% untouched
    assert master == orig_snapshot

    patched_resolved = storage.resolve_cv(patched_master, preset_id="preset-integral", lang="es")
    assert patched_resolved["personal"]["headline"] == "Analista de Control de Gestión · Power BI & Presupuestos"
    assert patched_resolved["skills"][0]["name"] == "Power BI"
    assert "tableros de control en Power BI" in patched_resolved["sections"][0]["items"][0]["bullets"][0]


def test_adapt_pdf_endpoint_generates_real_pdf_without_mutating_master(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    master = _sample_master()
    data_dir = tmp_path / "data"
    (data_dir / "assets").mkdir(parents=True)
    (data_dir / "backups").mkdir(parents=True)
    master_file = data_dir / "cv_master.json"
    monkeypatch.setattr(storage, "DATA_DIR", data_dir)
    monkeypatch.setattr(storage, "ASSETS_DIR", data_dir / "assets")
    monkeypatch.setattr(storage, "BACKUPS_DIR", data_dir / "backups")
    monkeypatch.setattr(storage, "MASTER_JSON", master_file)
    monkeypatch.setattr(app_mod, "ASSETS_DIR", data_dir / "assets")
    storage.save_master_data(copy.deepcopy(master), create_backup=False)
    before_bytes = master_file.read_bytes()

    server = make_server("127.0.0.1", 0, app_mod.app, threaded=True)
    port = server.server_port
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        import requests

        patch = {
            "tailoredHeadline": "Especialista Power BI & Control Presupuestario",
            "tailoredSummary": "Resumen adaptado exclusivo para esta postulación.",
            "keywordsToAdd": ["Power BI"],
            "bulletRewrites": [
                {
                    "sectionId": "sec-exp",
                    "itemId": "exp-1",
                    "bulletIndex": 0,
                    "original": "Elaboración de reportes mensuales de KPI comerciales y presupuestarios.",
                    "rewritten": "Automatización de tableros de KPI en Power BI para control presupuestario.",
                }
            ],
        }
        resp = requests.post(
            f"http://127.0.0.1:{port}/api/offer/adapt-pdf",
            json={
                "master": master,
                "presetId": "preset-integral",
                "lang": "es",
                "offerTitle": "Analista",
                "offerCompany": "CCU Chile",
                "patch": patch,
            },
            timeout=60,
        )
        assert resp.status_code == 200, resp.text
        assert resp.headers.get("Content-Type", "").startswith("application/pdf")
        assert "CV_ATS_Camila_Rojas_" in resp.headers.get("Content-Disposition", "")

        pdf_doc = pymupdf.open(stream=resp.content, filetype="pdf")
        text = "\n".join(p.get_text("text") for p in pdf_doc)
        pdf_doc.close()

        assert "Especialista Power BI & Control Presupuestario" in text
        assert "Automatización de tableros de KPI en Power BI" in text
        # On-disk master JSON must be completely untouched
        assert master_file.read_bytes() == before_bytes
    finally:
        server.shutdown()
