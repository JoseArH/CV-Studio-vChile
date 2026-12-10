"""Pruebas de Fase 3 (v3.0.0): CRM, Timing Chile, Bolsas Corporativas, Radar Regional y Comparador/Kit/Entrevista."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

import app as app_mod
from services import career_hub, job_search, local_ai, storage


def test_crm_upsert_dedup_rates_and_followup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True)
    monkeypatch.setattr(storage, "DATA_DIR", data_dir)

    item1 = career_hub.upsert_application({
        "title": "Analista Administrativo",
        "company": "CCU",
        "portal": "Trabajando.cl",
        "url": "https://www.trabajando.cl/trabajo/analista-101/",
        "status": "queued",
    })
    assert item1["status"] == "queued"

    # Upsert same URL -> updates instead of duplicating
    item1_upd = career_hub.upsert_application({
        "title": "Analista Administrativo",
        "company": "CCU",
        "url": "https://www.trabajando.cl/trabajo/analista-101",
        "status": "applied",
    })
    assert item1_upd["id"] == item1["id"]
    assert item1_upd["status"] == "applied"

    item2 = career_hub.upsert_application({
        "title": "Jefe de Operaciones",
        "company": "Carozzi",
        "url": "https://www.bne.cl/ofertas/555",
        "status": "interview",
    })
    assert item2["status"] == "interview"

    # Simulate item1 applied 10 days ago for follow-up alert
    raw = career_hub.load_applications()
    for row in raw["items"]:
        if row["id"] == item1["id"]:
            row["appliedDate"] = (career_hub._santiago_now().date() - dt.timedelta(days=10)).isoformat()
    career_hub.save_applications(raw)

    summary = career_hub.get_applications_summary()
    assert summary["totalApplied"] == 2
    assert summary["responseRatePct"] == 50.0
    assert summary["interviewRatePct"] == 50.0
    assert item1["id"] in summary["followUpDueIds"]

    career_hub.set_daily_goal(15)
    assert career_hub.get_applications_summary()["dailyGoal"] == 15


def test_chile_timing_semaphore_windows():
    # Sunday 18:00 -> golden window
    sun_18 = dt.datetime(2026, 12, 13, 18, 0)
    r_sun = career_hub.get_chile_timing_status(sun_18)
    assert r_sun["status"] == "optimal"
    assert r_sun["recommendedAction"] == "apply_now"

    # Saturday 15:00 -> queue for Sunday afternoon
    sat_15 = dt.datetime(2026, 12, 12, 15, 0)
    r_sat = career_hub.get_chile_timing_status(sat_15)
    assert r_sat["status"] == "queue"
    assert r_sat["recommendedAction"] == "queue_sunday"

    # Tuesday 10:30 -> optimal
    tue_10 = dt.datetime(2026, 12, 15, 10, 30)
    r_tue = career_hub.get_chile_timing_status(tue_10)
    assert r_tue["status"] == "optimal"


def test_corporate_boards_and_offer_comparator():
    boards = career_hub.get_corporate_boards("control gestion")
    names = {b["name"] for b in boards["boards"]}
    assert "CCU" in names
    assert "Codelco" in names
    assert "Banco de Chile" in names
    assert "Cencosud" in names
    assert all("control+gestion" in b["url"] for b in boards["boards"])

    cmp_res = career_hub.compare_offers([
        {"title": "Cerca Casa", "company": "A", "netSalaryClp": 1150000, "travelMinOneWay": 15, "modality": "presencial", "benefitsScore": 4},
        {"title": "Lejos Metro", "company": "B", "netSalaryClp": 1220000, "travelMinOneWay": 75, "modality": "presencial", "benefitsScore": 3},
    ])
    assert cmp_res["recommendedIndex"] == 0
    assert cmp_res["offers"][0]["monthlyCommuteHours"] < cmp_res["offers"][1]["monthlyCommuteHours"]
    assert cmp_res["offers"][0]["effectiveHourlyClp"] > cmp_res["offers"][1]["effectiveHourlyClp"]


def test_job_search_strict_travel_filter_and_regional_radar(monkeypatch: pytest.MonkeyPatch):
    enriched = job_search._enrich_jobs_with_distance_and_time(
        [
            {"title": "Cerca", "location": "Providencia, RM", "modality": "Presencial", "matchScore": 80, "publishedText": "Hace 1 día"},
            {"title": "Lejos", "location": "Maipú, RM", "modality": "Presencial", "matchScore": 95, "publishedText": "Hace 15 días"},
            {"title": "Remoto", "location": "Chile", "modality": "Remoto", "matchScore": 85, "publishedText": "Hoy"},
        ],
        {"homeAddress": "Providencia", "transportMode": "transit"},
    )
    filtered = job_search._apply_filters_and_sort(enriched, {"maxTravelMinutes": 30, "sortBy": "strategic"})
    titles = [j["title"] for j in filtered]
    assert "Cerca" in titles
    assert "Remoto" in titles
    assert "Lejos" not in titles

    # Regional radar with mocked free portal fetchers
    monkeypatch.setattr(job_search, "_fetch_chiletrabajos", lambda t, m=10: [
        {"title": "Admin", "url": "https://www.chiletrabajos.cl/trabajo/1", "portal": "ChileTrabajos", "snippet": "Temuco, Araucanía"},
        {"title": "Analista", "url": "https://www.chiletrabajos.cl/trabajo/2", "portal": "ChileTrabajos", "snippet": "Las Condes, Santiago"},
    ])
    monkeypatch.setattr(job_search, "_fetch_trabajando_api", lambda t, m=18: [
        {"title": "Soporte", "url": "https://www.trabajando.cl/trabajo/a-3", "portal": "Trabajando.cl", "snippet": "100% Remoto Chile"},
    ])
    monkeypatch.setattr(job_search, "_fetch_bne_api", lambda t, m=16: [])
    monkeypatch.setattr(job_search, "_fetch_empleos_publicos", lambda t, m=12: [])
    monkeypatch.setattr(job_search, "_fetch_computrabajo", lambda t, m=10: [])
    monkeypatch.setattr(job_search, "_fetch_getonboard", lambda t, m=8: [])

    radar = job_search.run_regional_radar(
        {"personal": {"headline": "Administrador", "location": "Villarrica"}},
        keywords=["administracion"],
        home_location="Temuco",
    )
    assert radar["totalFound"] == 3
    by_id = {z["id"]: z["count"] for z in radar["zones"]}
    assert by_id["home"] == 1
    assert by_id["rm"] == 1
    assert by_id["remote"] == 1


def test_career_hub_endpoints_and_ai_kit_interview(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True)
    monkeypatch.setattr(storage, "DATA_DIR", data_dir)

    client = app_mod.app.test_client()
    assert client.get("/api/career/timing").status_code == 200
    assert client.get("/api/career/boards?q=sap").status_code == 200

    post_app = client.post("/api/applications", json={"title": "Analista", "company": "CCU", "status": "applied"})
    assert post_app.status_code == 200
    app_id = post_app.get_json()["item"]["id"]

    patch_app = client.patch(f"/api/applications/{app_id}", json={"status": "interview"})
    assert patch_app.status_code == 200
    assert patch_app.get_json()["item"]["status"] == "interview"

    cmp_resp = client.post("/api/career/compare", json={"offers": [{"title": "A", "netSalaryClp": 1000000, "travelMinOneWay": 20}]})
    assert cmp_resp.status_code == 200
    assert cmp_resp.get_json()["recommendedIndex"] == 0

    monkeypatch.setattr(
        local_ai,
        "chat_json",
        lambda cfg, sys_p, usr_p, **kw: {
            "recruiterMessage": "Hola, adjunto mi CV.",
            "whyCompanyAnswer": "Aporto en control de gestión.",
            "salaryRangeTip": "$1.100.000 - $1.300.000 líquido.",
            "technicalQuestions": [{"question": "¿Cómo armas un KPI?", "howToAnswer": "Menciona tu experiencia."}],
            "behavioralStarQuestions": [{"question": "Cuéntame un logro.", "starHint": "Usa STAR."}],
            "potentialWeaknesses": ["SAP"],
            "questionsToAsk": ["¿Cuál es el desafío del trimestre?"],
        },
    )
    kit = client.post("/api/career/kit", json={"offer": {"title": "Analista", "company": "CCU"}})
    assert kit.status_code == 200
    assert kit.get_json()["recruiterMessage"] == "Hola, adjunto mi CV."

    prep = client.post("/api/career/interview-prep", json={"offer": {"title": "Analista", "company": "CCU"}})
    assert prep.status_code == 200
    assert len(prep.get_json()["technicalQuestions"]) == 1


def test_max_age_days_and_plus_7_exception_ceiling():
    sample_jobs = [
        {"title": "Dentro 14d", "publishedText": "Hace 10 días", "matchScore": 80, "isExceptionHighlight": False},
        {"title": "Exc 20d", "publishedText": "Hace 20 días", "matchScore": 85, "isExceptionHighlight": True},
        {"title": "NoExc 20d", "publishedText": "Hace 20 días", "matchScore": 85, "isExceptionHighlight": False},
        {"title": "Muy vieja 25d", "publishedText": "Hace 25 días", "matchScore": 95, "isExceptionHighlight": True},
        {"title": "Exc 45d", "publishedText": "Hace 45 días", "matchScore": 90, "isExceptionHighlight": True},
        {"title": "Muy vieja 60d", "publishedText": "Hace 2 meses", "matchScore": 99, "isExceptionHighlight": True},
    ]

    # Default 14 days + allowExceptions=True -> ceiling 21 days (only if isExceptionHighlight)
    res_14 = job_search._apply_filters_and_sort(
        [dict(j) for j in sample_jobs],
        {"maxAgeDays": 14, "allowExceptions": True},
    )
    titles_14 = {j["title"] for j in res_14}
    assert titles_14 == {"Dentro 14d", "Exc 20d"}

    # Custom 40 days + allowExceptions=True -> ceiling 47 days
    res_40 = job_search._apply_filters_and_sort(
        [dict(j) for j in sample_jobs],
        {"maxAgeDays": 40, "allowExceptions": True},
    )
    titles_40 = {j["title"] for j in res_40}
    assert "Exc 45d" in titles_40
    assert "Muy vieja 60d" not in titles_40

    # Strict 14 days (allowExceptions=False)
    res_strict = job_search._apply_filters_and_sort(
        [dict(j) for j in sample_jobs],
        {"maxAgeDays": 14, "allowExceptions": False},
    )
    assert {j["title"] for j in res_strict} == {"Dentro 14d"}


def test_window_state_persistence_roundtrip(tmp_path: Path):
    from services import browser_opener

    state_file = tmp_path / "window_state.json"
    assert browser_opener.load_window_state(path=state_file) is None

    saved = browser_opener.save_window_state(
        {"maximized": True, "width": 1600, "height": 950, "x": 10, "y": 20},
        path=state_file,
    )
    assert saved["maximized"] is True
    loaded = browser_opener.load_window_state(path=state_file)
    assert loaded == {"maximized": True, "width": 1600, "height": 950, "x": 10, "y": 20}

    browser_opener.save_window_state(
        {"maximized": False, "width": 1280, "height": 800, "x": 120, "y": 80},
        path=state_file,
    )
    loaded2 = browser_opener.load_window_state(path=state_file)
    assert loaded2 == {"maximized": False, "width": 1280, "height": 800, "x": 120, "y": 80}


def test_offer_date_parsing_and_age_counter():
    import datetime as dt
    from services import job_search

    ref = dt.date(2026, 12, 10)
    assert job_search._parse_offer_date("24 de Noviembre de 2026") == dt.date(2026, 11, 24)
    assert job_search._parse_offer_date("2026-12-09") == dt.date(2026, 12, 9)
    assert job_search._parse_offer_date("10/12/2026") == dt.date(2026, 12, 10)

    assert job_search._estimate_offer_age_days("24 de Noviembre de 2026", ref_date=ref) == 16
    assert job_search._format_age_and_date("24 de Noviembre de 2026", 16, ref_date=ref) == (
        "Hace 16 días",
        "Publicado: 24 de noviembre de 2026",
    )
    assert job_search._format_age_and_date("10 de diciembre de 2026", 0, ref_date=ref) == (
        "Hoy",
        "Publicado: 10 de diciembre de 2026",
    )
    assert job_search._format_age_and_date("9 de diciembre de 2026", 1, ref_date=ref) == (
        "Hace 1 día",
        "Publicado: 9 de diciembre de 2026",
    )
