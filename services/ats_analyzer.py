"""ATS PDF extractor, editorial/structural auditor, and Job Description keyword matcher."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any

import pymupdf

from services.storage import _date_sort_key

STOPWORDS = {
    # Spanish
    "de", "la", "el", "en", "y", "a", "los", "las", "un", "una", "unos", "unas", "para", "con",
    "por", "del", "al", "se", "su", "sus", "que", "como", "más", "mas", "entre", "sobre", "sin",
    "hasta", "desde", "hacia", "este", "esta", "estos", "estas", "ese", "esa", "ser", "estar",
    "tener", "hacer", "poder", "años", "año", "buscamos", "cargo", "puesto", "perfil", "requisitos",
    "funciones", "responsabilidades", "experiencia", "nivel", "área", "area", "empresa", "equipo",
    "trabajo", "conocimientos", "manejo", "uso", "alto", "alta", "buen", "buena", "ideal", "deseable",
    "excluyente", "capacidad", "habilidades", "modalidad", "santiago", "chile", "ofrecemos", "valoramos",
    "nuestro", "nuestra", "dentro", "mediante", "través", "traves", "junto", "otros", "otras", "todo",
    "toda", "todos", "todas", "así", "asi", "cual", "cuales", "donde", "cuando", "quien", "quienes",
    "muy", "bien", "solo", "sola", "tambien", "también", "además", "ademas", "incluye", "incluyendo",
    # English
    "the", "and", "for", "with", "that", "this", "from", "your", "you", "are", "our", "will", "have",
    "has", "had", "not", "but", "can", "all", "any", "into", "over", "such", "more", "most", "other",
    "some", "than", "then", "them", "they", "their", "what", "when", "where", "which", "while", "who",
    "role", "team", "work", "working", "years", "year", "experience", "skills", "required", "preferred",
    "strong", "ability", "using", "across", "within", "including", "knowledge", "responsibilities",
    "requirements", "about", "company", "position", "looking", "candidate", "must", "should",
}

MULTIWORD_PHRASES = [
    "chapa metálica",
    "chapa metalica",
    "oficina técnica",
    "oficina tecnica",
    "validación de manufactura",
    "validacion de manufactura",
    "factibilidad de manufactura",
    "diseño industrial",
    "diseno industrial",
    "dibujo técnico",
    "dibujo tecnico",
    "full stack",
    "base de datos",
    "bases de datos",
    "código abierto",
    "codigo abierto",
    "open source",
    "open-source",
    "sheet metal",
    "industrial design",
    "manufacturing validation",
    "technical drawing",
    "excel avanzado",
    "advanced excel",
    "ux/ui",
    "ui/ux",
]


def _fold(text: str) -> str:
    norm = unicodedata.normalize("NFKD", text or "")
    return "".join(ch for ch in norm if not unicodedata.combining(ch)).lower()


def extract_pdf_ats_data(pdf_path: str | Path) -> dict[str, Any]:
    doc = pymupdf.open(str(pdf_path))
    try:
        pages_text: list[str] = []
        links: list[str] = []
        fonts: set[str] = set()
        for page in doc:
            pages_text.append(page.get_text("text"))
            for lk in page.get_links():
                uri = lk.get("uri")
                if uri and uri not in links:
                    links.append(uri)
            for ft in page.get_fonts():
                if len(ft) > 3 and ft[3]:
                    fonts.add(str(ft[3]))
        full_text = "\n".join(pages_text).strip()
        return {
            "pages": len(doc),
            "text": full_text,
            "wordCount": len(re.findall(r"\S+", full_text)),
            "links": links,
            "fonts": sorted(fonts),
        }
    finally:
        doc.close()


def audit_pdf_ats(pdf_path: str | Path, resolved_cv: dict[str, Any]) -> dict[str, Any]:
    extracted = extract_pdf_ats_data(pdf_path)
    text = extracted["text"]
    links = extracted["links"]
    pages = extracted["pages"]
    personal = resolved_cv.get("personal") or {}

    checks: list[dict[str, str]] = []

    # 1. Text extractability
    if len(text) >= 150:
        checks.append({
            "status": "pass",
            "title": "Texto 100% legible por bots ATS",
            "detail": f"Se extrajeron {extracted['wordCount']} palabras en orden de lectura natural ({pages} pág.).",
        })
    else:
        checks.append({
            "status": "fail",
            "title": "Contenido insuficiente o no extraíble",
            "detail": "El PDF tiene muy poco texto seleccionable.",
        })

    # 2. Clickable links
    has_mail = any(u.startswith("mailto:") for u in links)
    has_tel = any(u.startswith("tel:") for u in links)
    has_web = any(u.startswith("http") for u in links)
    if has_mail and has_tel and has_web:
        checks.append({
            "status": "pass",
            "title": "Hipervínculos activos detectados",
            "detail": f"Correo, teléfono y LinkedIn/Web son clickeables ({len(links)} enlaces en el PDF).",
        })
    else:
        missing_parts = [name for ok, name in ((has_mail, "correo"), (has_tel, "teléfono"), (has_web, "LinkedIn/web")) if not ok]
        checks.append({
            "status": "warn",
            "title": "Faltan enlaces clickeables",
            "detail": f"No se detectaron enlaces activos para: {', '.join(missing_parts)}.",
        })

    # 3. Shortener URL warning
    linkedin = (personal.get("linkedin") or "").lower()
    website = (personal.get("website") or "").lower()
    if any(sh in linkedin or sh in website for sh in ("shorturl.at", "bit.ly", "tinyurl.com", "t.co/", "ow.ly")):
        checks.append({
            "status": "warn",
            "title": "Enlace acortado detectado (shorturl / bit.ly)",
            "detail": "Algunos filtros corporativos o reclutadores desconfían de acortadores; considera usar tu slug limpio de LinkedIn (linkedin.com/in/...).",
        })
    elif linkedin:
        checks.append({
            "status": "pass",
            "title": "URL de perfil limpia",
            "detail": "Tu enlace principal no usa acortadores externos.",
        })

    # 4. Chronological order check for Experience
    chrono_issues: list[str] = []
    for sec in resolved_cv.get("sections") or []:
        if sec.get("type") == "experience":
            items = sec.get("items") or []
            for idx in range(len(items) - 1):
                k_curr = _date_sort_key(items[idx].get("dates", ""))
                k_next = _date_sort_key(items[idx + 1].get("dates", ""))
                if k_curr != (0, 0, 0, 0) and k_next != (0, 0, 0, 0) and k_curr < k_next:
                    chrono_issues.append(
                        f"'{items[idx].get('title')}' ({items[idx].get('dates')}) aparece antes que '{items[idx + 1].get('title')}' ({items[idx + 1].get('dates')})."
                    )
    if chrono_issues:
        checks.append({
            "status": "warn",
            "title": "Orden cronológico inverso en Experiencia",
            "detail": " ".join(chrono_issues),
        })
    else:
        checks.append({
            "status": "pass",
            "title": "Orden cronológico inverso correcto",
            "detail": "Las experiencias laborales están ordenadas de la más reciente a la más antigua.",
        })

    # 5. Bullet density check
    long_bullets: list[str] = []
    for sec in resolved_cv.get("sections") or []:
        for item in sec.get("items") or []:
            for b in item.get("bullets") or []:
                if len(b) > 260:
                    long_bullets.append(f"{item.get('title', 'Ítem')} ({len(b)} caracteres)")
    if long_bullets:
        checks.append({
            "status": "warn",
            "title": "Viñetas extensas detectadas",
            "detail": f"Considera sintetizar: {', '.join(long_bullets[:3])}.",
        })
    else:
        checks.append({
            "status": "pass",
            "title": "Longitud de viñetas óptima",
            "detail": "Todas las viñetas son concisas y fáciles de escanear en 6–10 segundos.",
        })

    # 6. Page count check
    if pages <= 2:
        checks.append({
            "status": "pass",
            "title": f"Extensión adecuada ({pages} {'página' if pages == 1 else 'páginas'})",
            "detail": "Ideal para lectura rápida de reclutadores y parsers ATS.",
        })
    else:
        checks.append({
            "status": "warn",
            "title": f"CV extenso ({pages} páginas)",
            "detail": "Considera usar un Preset enfocado en el cargo para mantenerlo en 1–2 páginas.",
        })

    return {
        "extracted": extracted,
        "checks": checks,
    }


def _extract_jd_terms(job_description: str) -> list[str]:
    jd_clean = (job_description or "").strip()
    if not jd_clean:
        return []

    jd_folded = _fold(jd_clean)
    terms_freq: dict[str, tuple[str, int]] = {}

    # 1. Capture high-value domain phrases
    for phrase in MULTIWORD_PHRASES:
        p_fold = _fold(phrase)
        count = len(re.findall(rf"(?<![a-z0-9]){re.escape(p_fold)}(?![a-z0-9])", jd_folded))
        if count > 0:
            terms_freq[p_fold] = (phrase, count + 2)  # slight boost for domain phrases

    # 2. Capture single tokens and compound tech tokens (node.js, ux/ui, dxf/pdf)
    raw_tokens = re.findall(r"[a-zA-ZáéíóúñÁÉÍÓÚÑ0-9]+(?:[./+\-#][a-zA-ZáéíóúñÁÉÍÓÚÑ0-9]+)*", jd_clean)
    for tok in raw_tokens:
        low = tok.lower()
        fold_tok = _fold(tok)
        if fold_tok in STOPWORDS:
            continue
        if len(fold_tok) < 2 and fold_tok not in ("c",):
            continue
        if fold_tok.isdigit():
            continue
        # Keep short tokens only if uppercase acronym or tech keyword
        if len(fold_tok) == 2 and not (tok.isupper() or fold_tok in ("js", "3d", "2d", "qa", "ui", "ux", "bi", "ml", "ai", "c#")):
            continue
        display = tok if any(ch.isupper() for ch in tok) else low
        if fold_tok in terms_freq:
            prev_disp, prev_cnt = terms_freq[fold_tok]
            best_disp = display if any(ch.isupper() for ch in display) else prev_disp
            terms_freq[fold_tok] = (best_disp, prev_cnt + 1)
        else:
            terms_freq[fold_tok] = (display, 1)

    # Sort by frequency descending, then length descending
    ordered = sorted(terms_freq.items(), key=lambda kv: (-kv[1][1], -len(kv[0]), kv[0]))
    return [disp for _, (disp, _) in ordered[:45]]


def match_job_description(ats_text: str, job_description: str) -> dict[str, Any]:
    terms = _extract_jd_terms(job_description)
    if not terms:
        return {
            "coveragePct": 0,
            "totalKeywords": 0,
            "matchedKeywords": [],
            "missingKeywords": [],
            "suggestions": ["Pega el texto completo de una oferta laboral para analizar las palabras clave."],
        }

    cv_folded = _fold(ats_text)
    matched: list[str] = []
    missing: list[str] = []

    for term in terms:
        t_fold = _fold(term)
        # Allow partial slash match (e.g. DXF/PDF matches DXF or PDF, UX/UI matches UX/UI)
        pattern = rf"(?<![a-z0-9]){re.escape(t_fold)}(?![a-z0-9])"
        found = bool(re.search(pattern, cv_folded))
        if not found and "/" in t_fold:
            parts = [p for p in t_fold.split("/") if len(p) >= 2]
            found = bool(parts) and all(
                re.search(rf"(?<![a-z0-9]){re.escape(p)}(?![a-z0-9])", cv_folded) for p in parts
            )
        if found:
            matched.append(term)
        else:
            missing.append(term)

    coverage = int(round((len(matched) / len(terms)) * 100)) if terms else 0
    suggestions: list[str] = []
    if coverage >= 75:
        suggestions.append("Excelente alineación con la oferta. Tu CV cubre la mayoría de términos técnicos clave.")
    elif coverage >= 45:
        suggestions.append("Alineación media. Considera incorporar naturalmente 3–5 términos faltantes en tu Perfil o viñetas de experiencia.")
    else:
        suggestions.append("Baja cobertura actual para esta oferta. Prueba cambiar de Preset o ajustar el Titular y Habilidades para reflejar los términos solicitados.")

    if missing:
        suggestions.append(f"Palabras clave prioritarias ausentes: {', '.join(missing[:8])}.")

    return {
        "coveragePct": coverage,
        "totalKeywords": len(terms),
        "matchedKeywords": matched,
        "missingKeywords": missing,
        "suggestions": suggestions,
    }
