"""Servicio de Carta de Recomendación con SenseNova IA.

Genera preguntas interactivas personalizadas a partir del perfil global del CV
(y opcionalmente de un enlace a una oferta laboral), y produce tanto borradores
completos listos para revisar/firmar como guías paso a paso para redactar la
carta uno mismo.
"""

from __future__ import annotations

import datetime as dt
import html
import ipaddress
import json
import re
import socket
import time
from typing import Any
from urllib.parse import urljoin, urlparse

import requests

from services.local_ai import (
    LocalAIError,
    _cv_context_for_ai,
    chat_json,
    discover,
    normalize_settings,
    resolve_model,
)

_RELATIONSHIP_LABELS: dict[str, str] = {
    "exjefatura": "Exjefatura directa / Supervisor",
    "gerencia": "Gerencia / Dirección",
    "colega": "Colega / Par de equipo",
    "cliente": "Cliente / Proveedor / Contraparte",
    "docente": "Docente / Tutor académico",
    "otro": "Otro vínculo profesional",
}

_TONE_LABELS: dict[str, str] = {
    "formal": "Formal corporativo",
    "cercano": "Cercano y profesional",
    "tecnico": "Técnico / Especialista",
}

_LANG_LABELS: dict[str, str] = {
    "es": "español",
    "en": "inglés",
    "pt": "portugués",
}

_MONTHS_ES = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)

_MONTHS_PT = (
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
)

_MONTHS_EN = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


def _as_text(value: Any, limit: int = 1000) -> str:
    if value is None:
        return ""
    if isinstance(value, (str, int, float)):
        return str(value).strip()[:limit]
    return ""


def _as_text_list(value: Any, *, limit: int = 8, item_limit: int = 600) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        text = ""
        if isinstance(item, (str, int, float)):
            text = str(item).strip()
        elif isinstance(item, dict):
            text = _as_text(item.get("text") or item.get("title") or item.get("value"), item_limit)
        if text:
            out.append(text[:item_limit])
        if len(out) >= limit:
            break
    return out


def _default_date_line(lang: str) -> str:
    today = dt.date.today()
    if lang == "en":
        return f"{_MONTHS_EN[today.month - 1]} {today.day}, {today.year}"
    if lang == "pt":
        return f"{today.day} de {_MONTHS_PT[today.month - 1]} de {today.year}"
    return f"Santiago, {today.day} de {_MONTHS_ES[today.month - 1]} de {today.year}"


def _is_public_ip(ip_str: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return not (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def _validate_public_url(raw_url: str) -> str | None:
    """Valida que la URL sea http/https y apunte únicamente a IPs públicas."""
    parsed = urlparse((raw_url or "").strip())
    if parsed.scheme.lower() not in ("http", "https"):
        return None
    host = (parsed.hostname or "").strip().lower()
    if not host or host in ("localhost", "localhost.localdomain"):
        return None

    # Si es literal IP, validar directo
    try:
        ipaddress.ip_address(host)
        return parsed.geturl() if _is_public_ip(host) else None
    except ValueError:
        pass

    port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        return None
    if not infos:
        return None
    for info in infos:
        ip_candidate = info[4][0].split("%", 1)[0]
        if not _is_public_ip(ip_candidate):
            return None
    return parsed.geturl()


def _extract_html_text(raw_html: str, max_chars: int = 2400) -> tuple[str, str]:
    title_match = re.search(r"<title[^>]*>(.*?)</title>", raw_html, flags=re.IGNORECASE | re.DOTALL)
    title = html.unescape(re.sub(r"\s+", " ", title_match.group(1)).strip())[:160] if title_match else ""
    cleaned = re.sub(
        r"<(script|style|noscript|svg|head)[^>]*>.*?</\1>",
        " ",
        raw_html,
        flags=re.IGNORECASE | re.DOTALL,
    )
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > max_chars:
        cleaned = cleaned[: max_chars - 3].rstrip() + "..."
    return title, cleaned


def fetch_offer_context(url: str, max_chars: int = 2400) -> dict[str, Any]:
    """Intenta leer texto resumido de un enlace de oferta con protección SSRF."""
    clean_url = (url or "").strip()
    if not clean_url:
        return {"ok": False, "status": "empty", "title": "", "text": "", "message": ""}

    unavailable_msg = (
        "No se pudo leer automáticamente el enlace (algunos portales bloquean el acceso automático "
        "o la dirección no es pública). Se usará tu perfil global y cualquier contexto adicional que escribas."
    )

    current_url = _validate_public_url(clean_url)
    if not current_url:
        return {
            "ok": False,
            "status": "unavailable",
            "title": "",
            "text": "",
            "message": unavailable_msg,
        }

    headers = {
        "User-Agent": _USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.8",
        "Accept-Language": "es-CL,es;q=0.9,en;q=0.8",
    }

    try:
        resp: requests.Response | None = None
        for _ in range(3):
            resp = requests.get(
                current_url,
                headers=headers,
                timeout=(4, 8),
                allow_redirects=False,
                stream=True,
            )
            if resp.status_code in (301, 302, 303, 307, 308):
                location = resp.headers.get("Location") or ""
                resp.close()
                next_url = urljoin(current_url, location)
                validated = _validate_public_url(next_url)
                if not validated:
                    return {
                        "ok": False,
                        "status": "unavailable",
                        "title": "",
                        "text": "",
                        "message": unavailable_msg,
                    }
                current_url = validated
                continue
            break

        if resp is None or resp.status_code != 200:
            if resp is not None:
                resp.close()
            return {
                "ok": False,
                "status": "unavailable",
                "title": "",
                "text": "",
                "message": unavailable_msg,
            }

        chunks: list[bytes] = []
        total = 0
        max_bytes = 250_000
        try:
            for chunk in resp.iter_content(chunk_size=16384):
                if not chunk:
                    continue
                remaining = max_bytes - total
                if remaining <= 0:
                    break
                chunks.append(chunk[:remaining])
                total += len(chunks[-1])
                if total >= max_bytes:
                    break
        finally:
            resp.close()

        encoding = resp.encoding or "utf-8"
        raw_text = b"".join(chunks).decode(encoding, errors="replace")
        title, text = _extract_html_text(raw_text, max_chars=max(400, int(max_chars or 2400)))
        if len(text) < 40:
            return {
                "ok": False,
                "status": "unavailable",
                "title": title,
                "text": "",
                "message": unavailable_msg,
            }
        return {
            "ok": True,
            "status": "loaded",
            "title": title,
            "text": text,
            "message": "Contexto de la oferta leído correctamente.",
        }
    except Exception:
        return {
            "ok": False,
            "status": "unavailable",
            "title": "",
            "text": "",
            "message": unavailable_msg,
        }


def _normalize_config(raw: dict[str, Any] | None, default_lang: str = "es") -> dict[str, str]:
    cfg = raw if isinstance(raw, dict) else {}
    mode = str(cfg.get("mode") or "full").strip().lower()
    if mode not in ("full", "guide"):
        mode = "full"
    relationship = str(cfg.get("relationship") or "exjefatura").strip().lower()
    if relationship not in _RELATIONSHIP_LABELS:
        relationship = "exjefatura"
    tone = str(cfg.get("tone") or "formal").strip().lower()
    if tone not in _TONE_LABELS:
        tone = "formal"
    lang = str(cfg.get("lang") or default_lang or "es").strip().lower()
    if lang not in _LANG_LABELS:
        lang = "es"
    return {
        "mode": mode,
        "relationship": relationship,
        "recommenderName": _as_text(cfg.get("recommenderName"), 120),
        "recommenderTitle": _as_text(cfg.get("recommenderTitle"), 120),
        "recommenderOrg": _as_text(cfg.get("recommenderOrg"), 140),
        "recommenderContact": _as_text(cfg.get("recommenderContact"), 140),
        "tone": tone,
        "lang": lang,
        "offerUrl": _as_text(cfg.get("offerUrl"), 600),
        "extraContext": _as_text(cfg.get("extraContext"), 1500),
    }


def _config_summary_for_prompt(cfg: dict[str, str]) -> str:
    lines = [
        f"- Modo elegido: {'Redacción completa por la app' if cfg['mode'] == 'full' else 'Recomendaciones y guía para redacción propia'}",
        f"- Vínculo con quien recomienda: {_RELATIONSHIP_LABELS[cfg['relationship']]}",
        f"- Tono deseado: {_TONE_LABELS[cfg['tone']]}",
        f"- Idioma de salida de la carta/guía: {_LANG_LABELS[cfg['lang']]} ({cfg['lang']})",
    ]
    if cfg["recommenderName"]:
        lines.append(f"- Nombre del recomendante: {cfg['recommenderName']}")
    if cfg["recommenderTitle"]:
        lines.append(f"- Cargo del recomendante: {cfg['recommenderTitle']}")
    if cfg["recommenderOrg"]:
        lines.append(f"- Empresa/Institución del recomendante: {cfg['recommenderOrg']}")
    if cfg["recommenderContact"]:
        lines.append(f"- Contacto del recomendante: {cfg['recommenderContact']}")
    if cfg["extraContext"]:
        lines.append(f"- Contexto adicional entregado por el usuario: {cfg['extraContext']}")
    return "\n".join(lines)


_QUESTIONS_SYSTEM = (
    "Eres un asesor experto de carrera y redacción ejecutiva. Tu misión es ayudar a construir "
    "un borrador honesto y sólido de carta de recomendación personal (escrita en 3.ª persona para "
    "que quien recomienda la revise y firme). "
    "Formula preguntas concretas, prácticas y personalizadas basadas en el CV real del usuario, "
    "evitando preguntar datos que ya estén completos. "
    "Escribe siempre las preguntas y ayudas en español claro. "
    "Devuelve únicamente un objeto JSON válido, sin markdown ni texto adicional."
)

_FALLBACK_QUESTIONS: list[dict[str, Any]] = [
    {
        "id": "q_period",
        "question": "¿Durante qué período y en qué proyectos o área trabajaron juntos directamente?",
        "why": "Da credibilidad inmediata en el primer párrafo de la carta al precisar el vínculo real.",
        "placeholder": "Ej. Entre marzo de 2023 y agosto de 2025 en proyectos de diseño y manufactura.",
        "quick_options": [
            "Más de 2 años en el mismo equipo",
            "Proyecto puntual de alto impacto",
            "Supervisión directa diaria",
        ],
    },
    {
        "id": "q_achievement",
        "question": "¿Qué logro, solución o responsabilidad concreta recuerdas que esta persona pueda respaldar?",
        "why": "Reemplaza adjetivos vagos por un hecho verificable que diferencia la carta.",
        "placeholder": "Ej. Reducción de errores de fabricación o coordinación exitosa de entregas críticas.",
        "quick_options": [
            "Mejora de procesos y tiempos",
            "Resolución de problemas técnicos complejos",
            "Liderazgo y coordinación con otras áreas",
        ],
    },
    {
        "id": "q_soft_skills",
        "question": "¿Qué cualidades humanas o forma de trabajar destacaría más de ti?",
        "why": "Las cartas de recomendación equilibran resultados técnicos con confiabilidad y trato diario.",
        "placeholder": "Ej. Autonomía, criterio técnico, comunicación clara bajo presión.",
        "quick_options": [
            "Responsabilidad y autonomía",
            "Comunicación clara y trabajo en equipo",
            "Proactividad y aprendizaje rápido",
        ],
    },
]


def _normalize_questions_payload(parsed: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    intro = _as_text(parsed.get("intro"), 400) or (
        "Responde estas preguntas breves para enfocar la carta en fortalezas reales y verificables."
    )
    raw_questions = parsed.get("questions") if isinstance(parsed.get("questions"), list) else []
    questions: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for idx, item in enumerate(raw_questions[:6], start=1):
        if not isinstance(item, dict):
            continue
        q_text = _as_text(item.get("question"), 320)
        if not q_text:
            continue
        qid = re.sub(r"[^a-zA-Z0-9_-]", "", _as_text(item.get("id"), 32)) or f"q{idx}"
        if qid in seen_ids:
            qid = f"q{idx}"
        seen_ids.add(qid)
        questions.append(
            {
                "id": qid,
                "question": q_text,
                "why": _as_text(item.get("why"), 280),
                "placeholder": _as_text(item.get("placeholder"), 200),
                "quick_options": _as_text_list(item.get("quick_options"), limit=4, item_limit=90),
            }
        )

    for fallback in _FALLBACK_QUESTIONS:
        if len(questions) >= 3:
            break
        if fallback["id"] not in seen_ids:
            seen_ids.add(fallback["id"])
            questions.append(dict(fallback))

    return intro, questions[:6]


def generate_questions(
    cv: dict[str, Any],
    settings: Any,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Genera 4-5 preguntas clave con SenseNova para preparar la carta de recomendación."""
    cfg_ai = normalize_settings(settings)
    cfg_letter = _normalize_config(config, default_lang=str(cv.get("lang") or "es"))
    offer_ctx = fetch_offer_context(cfg_letter["offerUrl"])
    cv_context = _cv_context_for_ai(cv, max_chars=4200)

    schema_text = (
        'Esquema exacto del JSON de salida:\n{\n'
        '  "intro": "breve frase de 1-2 líneas explicando qué buscarán estas preguntas",\n'
        '  "questions": [\n'
        '    {\n'
        '      "id": "q1",\n'
        '      "question": "pregunta clara para el usuario",\n'
        '      "why": "por qué sirve esta información en la carta",\n'
        '      "placeholder": "ejemplo breve de respuesta",\n'
        '      "quick_options": ["opción rápida 1", "opción rápida 2", "opción rápida 3"]\n'
        "    }\n"
        "  ]\n"
        "}"
    )

    offer_block = ""
    if offer_ctx["ok"] and offer_ctx["text"]:
        offer_block = (
            "\nCONTEXTO DE OFERTA OPCIONAL (usar solo como matiz secundario, "
            "manteniendo una perspectiva global del perfil):\n"
            f"Título página: {offer_ctx['title']}\n"
            f"{offer_ctx['text'][:1800]}\n"
        )
    elif cfg_letter["offerUrl"]:
        offer_block = (
            f"\nNOTA: El usuario ingresó el enlace {cfg_letter['offerUrl']}, "
            "pero no pudo leerse automáticamente; prioriza su perfil profesional global.\n"
        )

    user_prompt = (
        "Necesito formular entre 4 y 5 preguntas clave al candidato para preparar una carta de "
        "recomendación personal desde una perspectiva GLOBAL de su perfil profesional "
        "(destacando fortalezas transversales, ética de trabajo, impacto y trayectoria; sin "
        "encasillarse en un solo cargo salvo matiz opcional si hay oferta).\n"
        "No preguntes datos que ya están en la configuración inicial.\n\n"
        f"CONFIGURACIÓN INICIAL:\n{_config_summary_for_prompt(cfg_letter)}\n"
        f"{offer_block}\n"
        f"{schema_text}\n\n"
        f"PERFIL / CURRÍCULUM ACTUAL:\n{cv_context}"
    )

    started = time.time()
    parsed = chat_json(cfg_ai, _QUESTIONS_SYSTEM, user_prompt, max_tokens=1300, retries=1)
    intro, questions = _normalize_questions_payload(parsed)
    status = discover(cfg_ai)
    return {
        "ok": True,
        "providerId": cfg_ai["providerId"],
        "model": resolve_model(cfg_ai, status),
        "elapsedSec": round(time.time() - started, 1),
        "offerContext": offer_ctx,
        "intro": intro,
        "questions": questions,
    }


_FULL_SYSTEM = (
    "Eres un redactor ejecutivo especializado en cartas de recomendación profesionales. "
    "Redactas borradores honestos en 3.ª persona (voz de quien recomienda) listos para que la "
    "persona que recomienda los revise, ajuste si lo desea y firme. "
    "Prioriza una visión global y sólida de las fortalezas transversales, criterio, desempeño y "
    "valor humano/profesional del candidato, usando únicamente hechos reales de su CV y de sus "
    "respuestas (nunca inventes cargos, fechas ni métricas). "
    "Devuelve únicamente un objeto JSON válido, sin markdown ni explicaciones."
)

_GUIDE_SYSTEM = (
    "Eres un mentor de carrera y comunicación profesional. Tu tarea NO es escribir una carta "
    "cerrada, sino entregar recomendaciones claras, fortalezas con evidencia real, estructura "
    "párrafo por párrafo y frases disparadoras para que la persona redacte su propia carta de "
    "recomendación (en 3.ª persona para su recomendante). "
    "Escribe tus indicaciones en español claro (y si la carta objetivo está en otro idioma, "
    "sugiere las frases iniciales en ese idioma objetivo). "
    "Devuelve únicamente un objeto JSON válido, sin markdown ni explicaciones."
)


def _format_answers_for_prompt(answers: list[dict[str, Any]] | None) -> str:
    if not isinstance(answers, list) or not answers:
        return "El usuario optó por generar directamente usando solo su CV y configuración."
    lines: list[str] = []
    for item in answers[:10]:
        if not isinstance(item, dict):
            continue
        q = _as_text(item.get("question"), 300)
        a = _as_text(item.get("answer"), 800)
        if q and a:
            lines.append(f"- Pregunta: {q}\n  Respuesta: {a}")
    return "\n".join(lines) if lines else "Sin respuestas adicionales; basarse en el CV y la configuración."


def build_letter_plain_text(letter: dict[str, Any]) -> str:
    parts: list[str] = []
    if letter.get("date_line"):
        parts.append(str(letter["date_line"]).strip())
    header_lines = [
        str(letter.get("recipient_line") or "").strip(),
        str(letter.get("subject_line") or "").strip(),
    ]
    header_block = "\n".join(line for line in header_lines if line)
    if header_block:
        parts.append(header_block)
    if letter.get("salutation"):
        parts.append(str(letter["salutation"]).strip())
    for para in letter.get("paragraphs") or []:
        text = str(para).strip()
        if text:
            parts.append(text)
    if letter.get("closing"):
        parts.append(str(letter["closing"]).strip())
    sig_lines = [
        str(letter.get("signature_name") or "").strip(),
        str(letter.get("signature_title") or "").strip(),
        str(letter.get("signature_org") or "").strip(),
        str(letter.get("signature_contact") or "").strip(),
    ]
    sig_block = "\n".join(line for line in sig_lines if line)
    if sig_block:
        parts.append(sig_block)
    return "\n\n".join(parts).strip()


def _normalize_full_letter(parsed: dict[str, Any], cfg: dict[str, str]) -> dict[str, Any]:
    lang = cfg["lang"]
    default_recipient = {
        "es": "A quien corresponda,",
        "en": "To Whom It May Concern,",
        "pt": "A quem possa interessar,",
    }[lang]
    default_subject = {
        "es": "Carta de Recomendación Profesional",
        "en": "Letter of Professional Recommendation",
        "pt": "Carta de Recomendação Profissional",
    }[lang]
    default_salutation = {
        "es": "Estimado/a,",
        "en": "Dear Hiring Committee,",
        "pt": "Prezado(a),",
    }[lang]
    default_closing = {
        "es": "Atentamente,",
        "en": "Sincerely,",
        "pt": "Atenciosamente,",
    }[lang]

    raw_paragraphs = parsed.get("paragraphs")
    paragraphs: list[str] = []
    if isinstance(raw_paragraphs, list):
        for p in raw_paragraphs[:8]:
            t = _as_text(p, 1600)
            if t:
                paragraphs.append(t)
    elif isinstance(raw_paragraphs, str) and raw_paragraphs.strip():
        paragraphs = [blk.strip() for blk in raw_paragraphs.split("\n\n") if blk.strip()][:8]

    if not paragraphs:
        fallback_body = _as_text(parsed.get("body") or parsed.get("letter_text"), 5000)
        if fallback_body:
            paragraphs = [blk.strip() for blk in fallback_body.split("\n\n") if blk.strip()][:8]

    letter = {
        "date_line": _as_text(parsed.get("date_line"), 120) or _default_date_line(lang),
        "recipient_line": _as_text(parsed.get("recipient_line"), 160) or default_recipient,
        "subject_line": _as_text(parsed.get("subject_line"), 180) or default_subject,
        "salutation": _as_text(parsed.get("salutation"), 140) or default_salutation,
        "paragraphs": paragraphs,
        "closing": _as_text(parsed.get("closing"), 120) or default_closing,
        "signature_name": _as_text(parsed.get("signature_name"), 140)
        or cfg["recommenderName"]
        or "[Nombre de quien recomienda]",
        "signature_title": _as_text(parsed.get("signature_title"), 140) or cfg["recommenderTitle"],
        "signature_org": _as_text(parsed.get("signature_org"), 140) or cfg["recommenderOrg"],
        "signature_contact": _as_text(parsed.get("signature_contact"), 160) or cfg["recommenderContact"],
        "highlights_used": _as_text_list(parsed.get("highlights_used"), limit=6, item_limit=220),
        "review_tip": _as_text(parsed.get("review_tip"), 360)
        or "Comparte este borrador con quien te recomienda para que lo revise, ajuste si lo desea y lo firme.",
    }
    letter["plain_text"] = build_letter_plain_text(letter)
    return letter


def _normalize_guide(parsed: dict[str, Any]) -> dict[str, Any]:
    raw_strengths = parsed.get("key_strengths") if isinstance(parsed.get("key_strengths"), list) else []
    key_strengths: list[dict[str, str]] = []
    for item in raw_strengths[:6]:
        if isinstance(item, dict):
            title = _as_text(item.get("title"), 160)
            if not title:
                continue
            key_strengths.append(
                {
                    "title": title,
                    "evidence": _as_text(item.get("evidence"), 360),
                    "how_to_frame": _as_text(item.get("how_to_frame"), 400),
                }
            )
        elif isinstance(item, str) and item.strip():
            key_strengths.append({"title": item.strip()[:160], "evidence": "", "how_to_frame": ""})

    raw_sections = parsed.get("sections_guide") if isinstance(parsed.get("sections_guide"), list) else []
    sections_guide: list[dict[str, Any]] = []
    for sec in raw_sections[:6]:
        if not isinstance(sec, dict):
            continue
        title = _as_text(sec.get("title"), 160)
        if not title:
            continue
        sections_guide.append(
            {
                "title": title,
                "goal": _as_text(sec.get("goal"), 360),
                "tips": _as_text_list(sec.get("tips"), limit=5, item_limit=260),
                "starter_phrases": _as_text_list(sec.get("starter_phrases"), limit=4, item_limit=280),
            }
        )

    return {
        "strategy_summary": _as_text(parsed.get("strategy_summary"), 600),
        "key_strengths": key_strengths,
        "sections_guide": sections_guide,
        "avoid_list": _as_text_list(parsed.get("avoid_list"), limit=6, item_limit=240),
        "recommender_checklist": _as_text_list(parsed.get("recommender_checklist"), limit=6, item_limit=240),
    }


def generate_recommendation(
    cv: dict[str, Any],
    settings: Any,
    config: dict[str, Any] | None = None,
    answers: list[dict[str, Any]] | None = None,
    *,
    refinement: str = "",
    previous_draft: dict[str, Any] | None = None,
    offer_context_text: str = "",
) -> dict[str, Any]:
    """Genera la carta completa o la guía de recomendaciones usando SenseNova."""
    cfg_ai = normalize_settings(settings)
    cfg_letter = _normalize_config(config, default_lang=str(cv.get("lang") or "es"))
    cv_context = _cv_context_for_ai(cv, max_chars=4300)

    offer_text = _as_text(offer_context_text, 2400)
    if not offer_text and cfg_letter["offerUrl"]:
        fetched = fetch_offer_context(cfg_letter["offerUrl"])
        if fetched.get("ok") and fetched.get("text"):
            offer_text = str(fetched["text"])

    offer_block = ""
    if offer_text:
        offer_block = (
            "\nCONTEXTO DE OFERTA OPCIONAL (úsalos solo como énfasis sutil; la carta debe "
            "mantener valor global para el perfil completo del candidato):\n"
            f"{offer_text[:1800]}\n"
        )

    answers_block = _format_answers_for_prompt(answers)
    refinement_clean = _as_text(refinement, 600)
    started = time.time()

    if cfg_letter["mode"] == "full":
        schema_text = (
            'Esquema exacto del JSON de salida:\n{\n'
            f'  "date_line": "{_default_date_line(cfg_letter["lang"])}",\n'
            '  "recipient_line": "destinatario formal según el idioma",\n'
            '  "subject_line": "asunto breve de la carta",\n'
            '  "salutation": "saludo formal",\n'
            '  "paragraphs": ["párrafo 1", "párrafo 2", "párrafo 3", "párrafo 4"],\n'
            '  "closing": "fórmula de despedida",\n'
            '  "signature_name": "Nombre del recomendante o [Nombre de quien recomienda]",\n'
            '  "signature_title": "Cargo",\n'
            '  "signature_org": "Empresa / Institución",\n'
            '  "signature_contact": "Correo / Teléfono",\n'
            '  "highlights_used": ["fortaleza o logro 1", "fortaleza o logro 2"],\n'
            '  "review_tip": "consejo breve para enviar este borrador a quien recomienda"\n'
            "}"
        )
        refine_block = ""
        if refinement_clean:
            prev_text = ""
            if isinstance(previous_draft, dict):
                prev_text = _as_text(previous_draft.get("plain_text") or previous_draft.get("body"), 3200)
                if not prev_text and isinstance(previous_draft.get("paragraphs"), list):
                    prev_text = "\n\n".join(str(p) for p in previous_draft["paragraphs"])
            refine_block = (
                f"\nAJUSTE SOLICITADO POR EL USUARIO: {refinement_clean}\n"
                + (f"BORRADOR PREVIO A REFINAR:\n{prev_text}\n" if prev_text else "")
            )

        user_prompt = (
            f"Redacta una carta de recomendación profesional completa en {_LANG_LABELS[cfg_letter['lang']]} "
            "en 3.ª persona (desde la voz del recomendante), enfocada en una perspectiva GLOBAL de las "
            "fortalezas profesionales y humanas del candidato.\n"
            "Estructura recomendada: 3 a 4 párrafos claros (1. vínculo y contexto; 2. fortalezas técnicas "
            "y logros reales; 3. cualidades humanas, autonomía y colaboración; 4. recomendación firme y cierre).\n\n"
            f"CONFIGURACIÓN:\n{_config_summary_for_prompt(cfg_letter)}\n"
            f"{offer_block}\n"
            f"RESPUESTAS DEL USUARIO:\n{answers_block}\n"
            f"{refine_block}\n"
            f"{schema_text}\n\n"
            f"CURRÍCULUM DEL CANDIDATO:\n{cv_context}"
        )
        parsed = chat_json(cfg_ai, _FULL_SYSTEM, user_prompt, max_tokens=1800, retries=1)
        result_payload: dict[str, Any] = {"letter": _normalize_full_letter(parsed, cfg_letter)}
    else:
        schema_text = (
            'Esquema exacto del JSON de salida:\n{\n'
            '  "strategy_summary": "enfoque global recomendado en 2-3 frases",\n'
            '  "key_strengths": [\n'
            '    {"title": "fortaleza", "evidence": "evidencia real del CV", "how_to_frame": "cómo expresarla en 3.ª persona"}\n'
            "  ],\n"
            '  "sections_guide": [\n'
            '    {\n'
            '      "title": "1. Apertura y relación profesional",\n'
            '      "goal": "qué lograr en este párrafo",\n'
            '      "tips": ["consejo 1", "consejo 2"],\n'
            '      "starter_phrases": ["frase inicial sugerida 1", "frase inicial sugerida 2"]\n'
            "    }\n"
            "  ],\n"
            '  "avoid_list": ["qué evitar 1", "qué evitar 2"],\n'
            '  "recommender_checklist": ["qué confirmar con quien firma 1", "qué confirmar 2"]\n'
            "}"
        )
        user_prompt = (
            "Entrega recomendaciones concretas y una guía práctica para que el usuario escriba su propia "
            f"carta de recomendación (idioma objetivo de la carta: {_LANG_LABELS[cfg_letter['lang']]}). "
            "NO redactes una carta cerrada: entrega estrategia, fortalezas con evidencia real del CV, "
            "guía de 4 secciones/párrafos con frases iniciales sugeridas (en el idioma objetivo) y checklist "
            "para validar con quien recomienda.\n\n"
            f"CONFIGURACIÓN:\n{_config_summary_for_prompt(cfg_letter)}\n"
            f"{offer_block}\n"
            f"RESPUESTAS DEL USUARIO:\n{answers_block}\n\n"
            f"{schema_text}\n\n"
            f"CURRÍCULUM DEL CANDIDATO:\n{cv_context}"
        )
        parsed = chat_json(cfg_ai, _GUIDE_SYSTEM, user_prompt, max_tokens=1700, retries=1)
        result_payload = {"guide": _normalize_guide(parsed)}

    status = discover(cfg_ai)
    return {
        "ok": True,
        "mode": cfg_letter["mode"],
        "lang": cfg_letter["lang"],
        "providerId": cfg_ai["providerId"],
        "model": resolve_model(cfg_ai, status),
        "elapsedSec": round(time.time() - started, 1),
        **result_payload,
    }
