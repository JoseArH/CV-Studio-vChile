"""ATS PDF extractor, editorial/structural auditor, and Job Description keyword matcher."""

from __future__ import annotations

import datetime as dt
import html
import re
import unicodedata
from pathlib import Path
from typing import Any

import pymupdf
import requests

from services.recommendation_letter import _validate_public_url, fetch_offer_context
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
    "administración de empresas",
    "administracion de empresas",
    "control de gestión",
    "control de gestion",
    "conciliación bancaria",
    "conciliacion bancaria",
    "facturación electrónica",
    "facturacion electronica",
    "atención al cliente",
    "atencion al cliente",
    "ventas consultivas",
    "cadena de suministro",
    "supply chain",
    "control de inventario",
    "gestión de proyectos",
    "gestion de proyectos",
    "project management",
    "recursos humanos",
    "leyes sociales",
    "power bi",
    "sap erp",
    "sql server",
    "marketing digital",
    "gestión comercial",
    "gestion comercial",
    "mejora continua",
    "análisis financiero",
    "analisis financiero",
    "cuentas por pagar",
    "cuentas por cobrar",
    "licencia clase b",
    "inglés intermedio",
    "ingles intermedio",
    "inglés avanzado",
    "ingles avanzado",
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

    # 7. Chilean hygiene: RUT detection
    if re.search(r"\b\d{1,2}\.?\d{3}\.?\d{3}-[\dkK]\b", text):
        checks.append({
            "status": "warn",
            "title": "RUT detectado en el currículum",
            "detail": "En Chile ya no se recomienda incluir el RUT en el CV (protección de datos y filtros modernos). Quítalo salvo que la oferta lo exija.",
        })
    else:
        checks.append({
            "status": "pass",
            "title": "Sin RUT expuesto en el CV",
            "detail": "Cumple con las buenas prácticas actuales de privacidad en postulaciones en Chile.",
        })

    # 8. Chilean hygiene: Exact street address check
    loc_text = str(personal.get("location") or "").strip()
    header_slice = "\n".join(text.splitlines()[:12])
    street_pat = re.compile(
        r"\b(?:av\.?|avenida|calle|pasaje|psje\.?|pje\.?|villa|poblaci[oó]n|loteo)\s+[a-záéíóúñ0-9\s]{2,40}\s+#?\d{1,5}\b"
        r"|\b(?:depto\.?|dpto\.?|departamento|casa|block)\s*#?\d+[a-z]?\b",
        re.IGNORECASE,
    )
    if street_pat.search(loc_text) or street_pat.search(header_slice):
        checks.append({
            "status": "warn",
            "title": "Dirección particular exacta detectada",
            "detail": "Basta con indicar Comuna y Ciudad (ej. 'Ñuñoa, Santiago' o 'Temuco, Chile'). Evita poner calle y numeración por seguridad y sesgos de traslado.",
        })

    # 9. Chilean hygiene: Obsolete personal metadata
    text_folded = _fold(text)
    obsolete_hits = [
        label
        for pat, label in (
            (r"\bestado civil\b|\bsolter[oa]\b|\bcasad[oa]\b|\bdivorciad[oa]\b|\bviud[oa]\b", "estado civil"),
            (r"\bfecha de nacimiento\b|\bnacimiento\s*:", "fecha de nacimiento"),
            (r"\bedad\s*:\s*\d{2}\b", "edad"),
            (r"\bnacionalidad\s*:", "nacionalidad"),
            (r"\bpretensi[oó]n de renta\b|\bpretensiones de renta\b", "pretensión de renta"),
        )
        if re.search(pat, text_folded)
    ]
    if obsolete_hits:
        checks.append({
            "status": "warn",
            "title": "Datos personales obsoletos detectados",
            "detail": f"Se encontró referencia a: {', '.join(obsolete_hits)}. En CVs modernos no aportan valor y ocupan espacio clave.",
        })

    # 10. Chilean hygiene: Experience older than 15 years
    current_year = dt.date.today().year
    cutoff_year = current_year - 15
    old_roles: list[str] = []
    for sec in resolved_cv.get("sections") or []:
        if sec.get("type") != "experience":
            continue
        for item in sec.get("items") or []:
            if item.get("enabled") is False:
                continue
            dates_str = str(item.get("dates") or "")
            if any(tok in dates_str.lower() for tok in ("actualidad", "present", "presente", "hoy", "current")):
                continue
            years = [int(y) for y in re.findall(r"\b(19\d{2}|20\d{2})\b", dates_str)]
            if years and max(years) < cutoff_year:
                old_roles.append(f"{item.get('title') or 'Cargo'} ({max(years)})")
    if old_roles:
        checks.append({
            "status": "warn",
            "title": "Experiencias de más de 15 años activas",
            "detail": f"Considera sintetizar o desactivar en este enfoque roles anteriores a {cutoff_year}: {', '.join(old_roles[:3])}.",
        })

    # 11. ATS template 2-column parser warning
    ats_tpl = str((resolved_cv.get("layout") or {}).get("atsTemplate") or "ats_classic")
    if ats_tpl in ("ats_two_col_sidebar", "ats_two_col_balanced"):
        checks.append({
            "status": "warn",
            "title": "Plantilla ATS de 2 columnas activa",
            "detail": "Filtros corporativos estrictos (Workday, Taleo, Buk, Rankmi) leen con mayor precisión plantillas ATS de 1 columna lineal (ej. ATS Clásico o Harvard).",
        })

    robot_view = build_robot_view(extracted, resolved_cv, checks=checks)

    return {
        "extracted": extracted,
        "checks": checks,
        "robotView": robot_view,
    }


def _strip_offer_html(fragment: str) -> str:
    txt = re.sub(r"<(?:br|p|li|div|h[1-6])[^>]*>", "\n", fragment or "", flags=re.IGNORECASE)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = html.unescape(txt)
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in txt.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def fetch_full_job_text(url: str) -> dict[str, Any]:
    """Obtiene el texto completo de una oferta laboral en Chile o URL pública (con protección SSRF)."""
    clean_url = (url or "").strip()
    if not clean_url:
        return {"ok": False, "title": "", "company": "", "text": "", "source": "empty", "message": "Ingresa una URL."}

    validated = _validate_public_url(clean_url)
    if not validated:
        return {
            "ok": False,
            "title": "",
            "company": "",
            "text": "",
            "source": "blocked",
            "message": "URL inválida o no pública. Solo se permiten enlaces http/https públicos.",
        }

    low = validated.lower()
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "es-CL,es;q=0.9,en;q=0.8",
    }

    # 1. Trabajando.cl API pública
    if "trabajando.cl" in low:
        m_id = re.search(r"/trabajo/(?:.*?-)?(\d+)", low)
        if m_id:
            try:
                resp = requests.get(
                    f"https://www.trabajando.cl/api/ofertas/{m_id.group(1)}",
                    headers=headers,
                    timeout=9,
                )
                if resp.status_code == 200:
                    data = resp.json() if isinstance(resp.json(), dict) else {}
                    title = str(data.get("nombreCargo") or "").strip()
                    company = str(data.get("nombreEmpresaFantasia") or data.get("nombreEmpresa") or "").strip()
                    loc = str(data.get("nombreComuna") or data.get("nombreRegion") or "").strip()
                    req_txt = _strip_offer_html(str(data.get("requisitosMinimos") or ""))
                    desc_txt = _strip_offer_html(str(data.get("descripcionOferta") or ""))
                    parts = [p for p in (title, company, loc, desc_txt, req_txt) if p]
                    full_txt = "\n\n".join(parts)[:6000]
                    if len(full_txt) >= 40:
                        return {
                            "ok": True,
                            "title": title[:180],
                            "company": company[:120],
                            "text": full_txt,
                            "source": "trabajando_api",
                            "message": "Oferta completa cargada desde Trabajando.cl.",
                        }
            except (requests.RequestException, ValueError):
                pass

    # 2. Bolsa Nacional de Empleo (BNE) API pública
    if "bne.cl" in low or "bne.gob.cl" in low:
        m_bne = re.search(r"/ofertas?/(\d+)", low)
        if m_bne:
            try:
                resp = requests.get(
                    f"https://www.bne.gob.cl/api/ofertas/publica/{m_bne.group(1)}",
                    headers=headers,
                    timeout=9,
                )
                if resp.status_code == 200:
                    data = resp.json() if isinstance(resp.json(), dict) else {}
                    title = str(data.get("puesto") or "").strip()
                    emp = data.get("empresario") or {}
                    company = str(emp.get("nombreComercial") or emp.get("razonSocial") or "").strip()
                    desc_txt = _strip_offer_html(str(data.get("descripcion") or ""))
                    exp_req = str(data.get("experiencia") or "").strip()
                    parts = [p for p in (title, company, desc_txt, f"Experiencia: {exp_req}" if exp_req else "") if p]
                    full_txt = "\n\n".join(parts)[:6000]
                    if len(full_txt) >= 40:
                        return {
                            "ok": True,
                            "title": title[:180],
                            "company": company[:120],
                            "text": full_txt,
                            "source": "bne_api",
                            "message": "Oferta completa cargada desde BNE.",
                        }
            except (requests.RequestException, ValueError):
                pass

    # 3. Fallback general seguro (HTML con protección SSRF)
    ctx = fetch_offer_context(validated, max_chars=5500)
    if ctx.get("ok") and ctx.get("text"):
        return {
            "ok": True,
            "title": str(ctx.get("title") or "")[:180],
            "company": "",
            "text": str(ctx["text"]),
            "source": "html_extract",
            "message": "Texto de la oferta leído desde la URL.",
        }
    return {
        "ok": False,
        "title": str(ctx.get("title") or "")[:180],
        "company": "",
        "text": "",
        "source": "unavailable",
        "message": str(ctx.get("message") or "No se pudo leer la oferta automáticamente; pega el texto manualmente."),
    }


def build_robot_view(
    extracted: dict[str, Any],
    resolved_cv: dict[str, Any],
    checks: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Construye la vista estructurada de cómo un parser ATS corporativo lee el PDF generado."""
    text = str((extracted or {}).get("text") or "")
    links = list((extracted or {}).get("links") or [])
    personal = resolved_cv.get("personal") or {}

    email_m = re.search(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+", text)
    phone_m = re.search(r"(?:\+?56\s*9[\s-]?\d{4}[\s-]?\d{4}|\+?\d[\d\s\-]{7,15}\d)", text)
    linkedin_url = next((u for u in links if "linkedin.com" in u.lower()), "")
    if not linkedin_url:
        ln_m = re.search(r"linkedin\.com/in/[a-zA-Z0-9\-_%]+", text, re.IGNORECASE)
        linkedin_url = ln_m.group(0) if ln_m else ""

    # Años estimados de experiencia (uniendo rangos activos sin doble contar traslapes)
    cur_year = dt.date.today().year
    intervals: list[tuple[int, int]] = []
    for sec in resolved_cv.get("sections") or []:
        if sec.get("type") != "experience":
            continue
        for item in sec.get("items") or []:
            if item.get("enabled") is False:
                continue
            d_str = str(item.get("dates") or "")
            years = [int(y) for y in re.findall(r"\b(19\d{2}|20\d{2})\b", d_str)]
            is_cur = any(tok in d_str.lower() for tok in ("actualidad", "present", "presente", "hoy", "current"))
            if years:
                y_start = min(years)
                y_end = cur_year if is_cur else max(years)
                if y_end >= y_start:
                    intervals.append((y_start, y_end))
    merged_years = 0
    if intervals:
        intervals.sort()
        cur_s, cur_e = intervals[0]
        for s, e in intervals[1:]:
            if s <= cur_e:
                cur_e = max(cur_e, e)
            else:
                merged_years += max(1, cur_e - cur_s)
                cur_s, cur_e = s, e
        merged_years += max(1, cur_e - cur_s)

    # Top keywords extraídas del propio texto ATS
    top_keywords = _extract_jd_terms(text)[:10]

    # Puntaje de legibilidad basado en los checks
    score = 100
    for chk in checks or []:
        st = chk.get("status")
        if st == "fail":
            score -= 25
        elif st == "warn":
            score -= 8
    score = max(15, min(100, score))

    first_lines = [ln.strip() for ln in text.splitlines() if ln.strip()][:3]
    detected_name = str(personal.get("fullName") or (first_lines[0] if first_lines else "")).strip()
    detected_headline = str(personal.get("headline") or (first_lines[1] if len(first_lines) > 1 else "")).strip()

    return {
        "detectedName": detected_name,
        "detectedHeadline": detected_headline,
        "detectedLocation": str(personal.get("location") or "").strip(),
        "detectedEmail": email_m.group(0) if email_m else str(personal.get("email") or ""),
        "detectedPhone": phone_m.group(0).strip() if phone_m else str(personal.get("phone") or ""),
        "detectedLinkedin": linkedin_url,
        "estimatedYearsExp": merged_years,
        "wordCount": int((extracted or {}).get("wordCount") or 0),
        "pages": int((extracted or {}).get("pages") or 1),
        "readabilityScore": score,
        "topDetectedKeywords": top_keywords,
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
