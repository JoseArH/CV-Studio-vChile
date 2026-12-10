"""Pruebas del sistema de actualizaciones desde GitHub y aislamiento de claves por Tier."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

import app as app_mod
from services import device_id, job_search, local_ai, updater


def test_version_comparison_and_repo_normalization():
    assert updater.is_newer_version("2.0.1", "2.0.0") is True
    assert updater.is_newer_version("v2.1.0", "2.0.9") is True
    assert updater.is_newer_version("2.0.0", "2.0.0") is False
    assert updater.is_newer_version("1.9.9", "2.0.0") is False

    assert updater.normalize_repo_slug("usuario/cv-studio") == "usuario/cv-studio"
    assert updater.normalize_repo_slug("https://github.com/usuario/cv-studio.git") == "usuario/cv-studio"
    assert updater.normalize_repo_slug("https://evil.example.com/u/r") == ""


def test_stage_and_apply_update_preserves_data_and_env(tmp_path: Path):
    # Simula instalación existente con datos del usuario y archivo .env privado
    install_dir = tmp_path / "install"
    (install_dir / "data").mkdir(parents=True)
    (install_dir / "data" / "cv_master.json").write_text('{"personal":{"fullName":"Usuario Real"}}', encoding="utf-8")
    (install_dir / ".env").write_text("SENSENOVA_API_KEY=mi-clave-privada\n", encoding="utf-8")
    (install_dir / "app.py").write_text("# old app", encoding="utf-8")
    (install_dir / "version.json").write_text('{"version":"2.0.0"}', encoding="utf-8")

    # Crea ZIP estilo GitHub archive intentando colar data/ y .env maliciosos/sobrescritos
    zip_path = tmp_path / "release.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("cv-studio-main/app.py", "# new app v2.1.0")
        zf.writestr("cv-studio-main/version.json", '{"version":"2.1.0"}')
        zf.writestr("cv-studio-main/data/cv_master.json", '{"personal":{"fullName":"BORRADO"}}')
        zf.writestr("cv-studio-main/.env", "SENSENOVA_API_KEY=ROTA\n")
        zf.writestr("cv-studio-main/.env.example", "SENSENOVA_API_KEY=\n")

    staged = updater.stage_zip_update(zip_path, tmp_path / "staging")
    copied = updater.apply_staged_files_directly(staged, install_dir)

    assert copied == 3  # app.py, version.json, .env.example
    assert (install_dir / "app.py").read_text(encoding="utf-8") == "# new app v2.1.0"
    assert json.loads((install_dir / "version.json").read_text(encoding="utf-8"))["version"] == "2.1.0"
    # Datos personales y .env privados intactos
    assert "Usuario Real" in (install_dir / "data" / "cv_master.json").read_text(encoding="utf-8")
    assert "mi-clave-privada" in (install_dir / ".env").read_text(encoding="utf-8")


def test_access_tiers_without_hardcoded_secrets(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    # Sin variables ni .env -> Tier 3 (cero claves)
    for var in ("SENSENOVA_API_KEY", "MISTRAL_API_KEY", "OPENROUTER_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY", "TAVILY_API_KEY", "JOB_SEARCH_PASSWORD"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(local_ai, "_candidate_dotenv_paths", lambda: [tmp_path / "missing.env"])

    assert local_ai.get_sensenova_key() == ""
    assert job_search.is_job_search_configured() is False
    tier3 = local_ai.get_access_tier_status()
    assert tier3["tier"] == "tier3"
    assert tier3["hasSenseNova"] is False
    assert tier3["hasMistral"] is False
    assert tier3["hasJobSearch"] is False

    # Tier 2 (Media): SenseNova + Mistral en .env externo
    env_file = tmp_path / ".env"
    env_file.write_text("SENSENOVA_API_KEY=test-sn-key\nMISTRAL_API_KEY=test-ms-key\n", encoding="utf-8")
    monkeypatch.setattr(local_ai, "_candidate_dotenv_paths", lambda: [env_file])

    assert local_ai.get_sensenova_key() == "test-sn-key"
    assert local_ai.get_mistral_key() == "test-ms-key"
    assert job_search.is_job_search_configured() is False
    tier2 = local_ai.get_access_tier_status()
    assert tier2["tier"] == "tier2"
    assert tier2["hasSenseNova"] is True
    assert tier2["hasMistral"] is True
    assert tier2["hasJobSearch"] is False

    # Tier 1 (Full): Gemini + Multi-IA (sin requerir contraseña 8554)
    env_file.write_text(
        "SENSENOVA_API_KEY=test-sn-key\n"
        "MISTRAL_API_KEY=test-ms-key\n"
        "OPENROUTER_API_KEY=test-or-key\n"
        "GEMINI_API_KEY=test-gem-key\n"
        "TAVILY_API_KEY=test-tv-key\n",
        encoding="utf-8",
    )
    assert job_search.is_job_search_configured() is True
    tier1 = local_ai.get_access_tier_status()
    assert tier1["tier"] == "tier1"
    assert tier1["hasOpenRouter"] is True
    assert tier1["hasJobSearch"] is True


def test_api_update_status_endpoint(monkeypatch: pytest.MonkeyPatch):
    updater.clear_update_cache()
    monkeypatch.delenv("CV_UPDATE_REPO", raising=False)
    client = app_mod.app.test_client()
    resp = client.get("/api/update/status?force=1")
    assert resp.status_code == 200
    payload = resp.get_json()
    assert payload["ok"] is True
    assert payload["currentVersion"]
    assert "accessTier" in payload


def test_device_code_deterministic_and_endpoint():
    c1 = device_id.derive_device_code("11111111-2222-3333-4444-555555555555")
    c2 = device_id.derive_device_code("11111111-2222-3333-4444-555555555555")
    c3 = device_id.derive_device_code("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")
    assert c1 == c2
    assert c1 != c3
    assert len(c1) == 9 and c1[4] == "-"
    assert device_id.normalize_device_code(c1.lower().replace("-", " ")) == c1

    client = app_mod.app.test_client()
    r = client.get("/api/device-code")
    assert r.status_code == 200
    data = r.get_json()
    assert data["ok"] is True
    assert len(data["code"]) == 9 and data["code"][4] == "-"


def test_api_open_url_uses_default_browser_and_validates_scheme(monkeypatch: pytest.MonkeyPatch):
    opened: list[str] = []
    monkeypatch.setattr(app_mod, "_open_url_in_default_browser", lambda u: opened.append(u))
    client = app_mod.app.test_client()

    ok_resp = client.post("/api/open-url", json={"url": "https://www.trabajando.cl/oferta/123"})
    assert ok_resp.status_code == 200
    assert ok_resp.get_json()["ok"] is True
    assert opened == ["https://www.trabajando.cl/oferta/123"]

    for bad in ("", "javascript:alert(1)", "file:///C:/Windows/win.ini", "ftp://example.com"):
        bad_resp = client.post("/api/open-url", json={"url": bad})
        assert bad_resp.status_code == 400
        assert bad_resp.get_json()["ok"] is False
    assert len(opened) == 1


def test_publish_release_version_suggestions():
    from services import publish_release

    assert publish_release._suggest_next_version("2.2.1", "patch") == "2.2.2"
    assert publish_release._suggest_next_version("2.2.1", "minor") == "2.3.0"
    assert publish_release._suggest_next_version("2.2.1", "major") == "3.0.0"


def test_browser_opener_parses_exe_and_focuses_new_or_existing(monkeypatch: pytest.MonkeyPatch):
    from services import browser_opener

    assert browser_opener.parse_browser_exe_names(
        r'"C:\Program Files\Google\Chrome\Application\chrome.exe" --single-argument %1'
    ) == {"chrome.exe"}
    assert browser_opener.parse_browser_exe_names(
        r'"C:\Users\User\AppData\Local\Programs\Opera\launcher.exe" -noautoupdate -- "%1"'
    ) == {"launcher.exe", "opera.exe"}
    assert browser_opener.parse_browser_exe_names("") == set()

    focused: list[int] = []
    monkeypatch.setattr(browser_opener.time, "sleep", lambda _s: None)
    monkeypatch.setattr(browser_opener, "_maximize_and_focus_window", lambda h: focused.append(h))

    # Caso 1: navegador estaba apagado -> aparece nueva ventana 202
    calls = {"n": 0}
    def fake_list_new(_exes, _excl):
        calls["n"] += 1
        return [202] if calls["n"] >= 2 else []

    monkeypatch.setattr(browser_opener, "_list_visible_browser_windows", fake_list_new)
    browser_opener._focus_browser_after_open({"chrome.exe"}, [], {101})
    assert focused == [202, 202]

    # Caso 2: navegador ya estaba abierto detrás/minimizado (ventana 303) -> enfoca 303
    focused.clear()
    monkeypatch.setattr(browser_opener, "_list_visible_browser_windows", lambda _exes, _excl: [303])
    browser_opener._focus_browser_after_open({"chrome.exe"}, [303], {101})
    assert focused == [303, 303]


def test_get_default_browser_exes_prefers_shell_assoc(monkeypatch: pytest.MonkeyPatch):
    from services import browser_opener

    assert browser_opener.parse_browser_exe_names(
        r'"C:\Program Files\Mozilla Firefox\firefox.exe" -osint -url "%1"'
    ) == {"firefox.exe"}

    monkeypatch.setattr(browser_opener.os, "name", "nt")
    monkeypatch.setattr(
        browser_opener,
        "_query_shell_assoc_exes",
        lambda scheme: {"brave.exe"} if scheme == "https" else set(),
    )
    assert browser_opener.get_default_browser_exes() == {"brave.exe"}
