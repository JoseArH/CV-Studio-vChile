"""Pruebas de Fase 1 (v3.0.0): Router Multi-IA, BYOK y Auditor de Higiene Chilena."""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf
import pytest

import app as app_mod
from services import ats_analyzer, local_ai


def test_allowlist_and_openrouter_curated_models():
    assert local_ai.validate_endpoint("https://api.mistral.ai/v1")
    assert local_ai.validate_endpoint("https://openrouter.ai/api/v1")
    assert local_ai.validate_endpoint("https://api.groq.com/openai/v1")
    assert local_ai.validate_endpoint("https://token.sensenova.ai/v1")

    with pytest.raises(local_ai.LocalAIError):
        local_ai.validate_endpoint("https://untrusted-host.example.com/v1")

    curated = local_ai.OPENROUTER_CURATED_FREE_MODELS
    assert len(curated) == 3
    assert all(m["id"].endswith(":free") for m in curated)
    companies = {m["company"] for m in curated}
    assert len(companies) == 3


def test_auto_rotation_and_failover_on_429(monkeypatch: pytest.MonkeyPatch):
    local_ai._PROVIDER_COOLDOWN.clear()
    monkeypatch.setattr(
        local_ai,
        "_load_dotenv_key",
        lambda k: {
            "MISTRAL_API_KEY": "mkey-test",
            "OPENROUTER_API_KEY": "orkey-test",
        }.get(k, ""),
    )
    monkeypatch.setattr(local_ai, "_record_usage", lambda *a, **kw: None)

    called_urls: list[str] = []

    class FakeResp:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload
            self.text = json.dumps(payload)

        def json(self):
            return self._payload

    def fake_post(url, headers=None, json=None, timeout=None, allow_redirects=False):
        called_urls.append(f"{url}|{json.get('model')}")
        # First call returns 429; second succeeds
        if len(called_urls) == 1:
            return FakeResp(429, {"error": "rate_limited"})
        return FakeResp(200, {
            "choices": [{"message": {"content": '{"ok": true}'}, "finish_reason": "stop"}],
            "usage": {"total_tokens": 12},
        })

    monkeypatch.setattr(local_ai.requests, "post", fake_post)

    out = local_ai.chat(
        {"providerId": "auto", "model": "auto-rotate"},
        [{"role": "user", "content": "hola"}],
        json_mode=True,
    )
    assert '"ok": true' in out
    assert len(called_urls) == 2
    assert called_urls[0] != called_urls[1]


def test_byok_save_get_clear_preserves_other_keys(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# Comentario\nTAVILY_API_KEY=tvly-keep-me\nJOB_SEARCH_PASSWORD=1234\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("MISTRAL_API_KEY", "")
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    status = local_ai.save_byok_keys(
        {
            "MISTRAL_API_KEY": "mstrl_secret_12345678",
            "OPENROUTER_API_KEY": "sk-or-secret-abcdef99",
            "TAVILY_API_KEY": "should-be-ignored",
        },
        env_path=env_file,
    )
    assert status["MISTRAL_API_KEY"]["configured"] is True
    assert "mstr" in status["MISTRAL_API_KEY"]["masked"]
    assert "12345678" not in status["MISTRAL_API_KEY"]["masked"]
    assert status["OPENROUTER_API_KEY"]["configured"] is True

    raw = env_file.read_text(encoding="utf-8")
    assert "TAVILY_API_KEY=tvly-keep-me" in raw
    assert "JOB_SEARCH_PASSWORD=1234" in raw
    assert "should-be-ignored" not in raw

    # Clear Mistral
    status2 = local_ai.save_byok_keys({"MISTRAL_API_KEY": "__CLEAR__"}, env_path=env_file)
    assert status2["MISTRAL_API_KEY"]["configured"] is False
    assert status2["OPENROUTER_API_KEY"]["configured"] is True

    # Endpoint /api/ai/keys
    monkeypatch.setattr(local_ai, "_candidate_dotenv_paths", lambda: [env_file])
    client = app_mod.app.test_client()
    r_get = client.get("/api/ai/keys")
    assert r_get.status_code == 200
    payload = r_get.get_json()
    assert payload["ok"] is True
    assert payload["keys"]["OPENROUTER_API_KEY"]["configured"] is True
    assert "sk-or-secret-abcdef99" not in json.dumps(payload)


def test_chilean_hygiene_checks_in_ats_audit(tmp_path: Path):
    pdf_path = tmp_path / "hygiene.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text(
        (72, 72),
        "Juan Perez\n"
        "RUT: 16.543.210-K\n"
        "Av. Irarrázaval 2401, Depto 502, Ñuñoa\n"
        "Estado civil: Soltero | Edad: 36 años\n"
        "Administrador de Empresas con experiencia en control de gestión y facturación electrónica.\n"
        + ("experiencia laboral detallada en administración y finanzas " * 8),
    )
    doc.save(str(pdf_path))
    doc.close()

    resolved_cv = {
        "personal": {
            "fullName": "Juan Perez",
            "location": "Av. Irarrázaval 2401, Ñuñoa",
            "linkedin": "https://www.linkedin.com/in/juanperez",
        },
        "layout": {"atsTemplate": "ats_two_col_sidebar"},
        "sections": [
            {
                "type": "experience",
                "items": [
                    {
                        "title": "Asistente Administrativo",
                        "dates": "03/2005 – 11/2008",
                        "enabled": True,
                        "bullets": ["Gestión documental y apoyo contable."],
                    }
                ],
            }
        ],
    }

    audit = ats_analyzer.audit_pdf_ats(pdf_path, resolved_cv)
    titles = {c["title"]: c["status"] for c in audit["checks"]}
    assert titles.get("RUT detectado en el currículum") == "warn"
    assert titles.get("Dirección particular exacta detectada") == "warn"
    assert titles.get("Datos personales obsoletos detectados") == "warn"
    assert titles.get("Experiencias de más de 15 años activas") == "warn"
    assert titles.get("Plantilla ATS de 2 columnas activa") == "warn"
