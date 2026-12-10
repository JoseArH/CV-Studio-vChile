"""Storage, legacy Excel migration, presets, translations, and atomic backups."""

from __future__ import annotations

import copy
import datetime as dt
import io
import json
import os
import re
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
MASTER_JSON = DATA_DIR / "cv_master.json"
ASSETS_DIR = DATA_DIR / "assets"
BACKUPS_DIR = DATA_DIR / "backups"
MAX_BACKUPS = 25
# Los autosaves (cada ~350 ms mientras se teclea) no crean un respaldo por
# pulsación: como mínimo uno cada 90 s. Las acciones destructivas envían una
# etiqueta explícita y siempre respaldan.
AUTOSAVE_BACKUP_MIN_INTERVAL_SEC = 90

# Catálogo cerrado de plantillas visuales y tipografías (debe coincidir con
# static/js/cv_renderer.js y static/css/cv_print.css).
PALETTE_IDS = (
    "steel_cyan",
    "graphite_blue",
    "slate_amber",
    "forest_teal",
    "burgundy_copper",
    "midnight_violet",
    "sand_terracotta",
    "mono_graphite",
    "ocean_deep",
    "rose_plum",
    "industrial_orange",
    "cobalt_gold",
    "emerald_brass",
    "nordic_ice",
    "espresso_cream",
    "charcoal_crimson",
    "olive_sage",
    "navy_coral",
    "teal_mustard",
    "pearl_indigo",
)
# 15 fuentes recomendadas para currículums, ordenadas de la MÁS a la MENOS
# recomendada según consenso de reclutadores y compatibilidad ATS.
# Debe coincidir con static/js/cv_renderer.js y static/css/cv_print.css.
FONT_IDS = (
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
TEMPLATE_IDS = (
    "auto",
    "sidebar_left",
    "sidebar_right",
    "sidebar_light",
    "banner",
    "banner_center",
    "band",
    "header_photo_right",
    "split_executive",
    "timeline_modern",
    "modular_cards",
    "compact_two_col",
    "swiss_minimal",
    "executive_ribbon",
)
ATS_TEMPLATE_IDS = (
    "ats_classic",
    "ats_harvard",
    "ats_modern",
    "ats_executive",
    "ats_compact",
    "ats_latex_icons",
    "ats_two_col_sidebar",
    "ats_two_col_balanced",
    "ats_swiss_dates",
    "ats_tech_inline",
)
UI_THEMES = ("dark", "light", "auto")
UI_PALETTES = (
    "obsidian_cyan",
    "espresso_bronze",
    "plum_rose",
    "pine_slate",
    "titanium_ice",
    "crimson_noir",
)
FONT_SCALE_IDS = ("compact", "recommended", "large")
SIDE_MARGIN_IDS = ("recommended", "wide", "extra_wide")
SUPPORTED_LANGUAGES = ("es", "en", "pt")
AI_PROVIDERS = ("auto", "sensenova", "mistral", "openrouter", "groq", "custom")
DEFAULT_SENSENOVA_KEY = os.environ.get("SENSENOVA_API_KEY") or ""


def ensure_data_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)


def default_layout() -> dict[str, Any]:
    return {
        "mode": "auto",
        "pageTarget": "auto",
        "page2Style": "auto",
        "skillStyle": "auto",
        "density": "auto",
        "educationColumns": "auto",
        "allowZoneMigration": True,
        "palette": "steel_cyan",
        "fontFamily": "calibri",
        "atsFontFamily": "calibri",
        "fontScale": "recommended",
        "sideMargin": "recommended",
        "template": "auto",
        "atsTemplate": "ats_classic",
        "paperSize": "letter",
        "openAfterExport": True,
    }


def default_ui() -> dict[str, Any]:
    return {"theme": "dark", "palette": "obsidian_cyan"}


def default_ai() -> dict[str, Any]:
    return {
        "providerId": "sensenova",
        "model": "sensenova-6.8-flash",
        "endpoints": {
            "auto": "https://token.sensenova.ai/v1",
            "sensenova": "https://token.sensenova.ai/v1",
            "mistral": "https://api.mistral.ai/v1",
            "openrouter": "https://openrouter.ai/api/v1",
            "groq": "https://api.groq.com/openai/v1",
            "custom": "http://127.0.0.1:8000/v1",
        },
        "timeoutSec": 120,
        "temperature": 0.2,
    }


def apply_defaults(data: dict[str, Any]) -> dict[str, Any]:
    """Completa claves nuevas sin tocar los datos existentes del usuario.

    Se ejecuta al cargar y al guardar, de modo que los respaldos antiguos
    (anteriores a las plantillas / tema / IA) se migran solos.
    """
    if not isinstance(data, dict):
        return data
    if not isinstance(data.get("layout"), dict):
        data["layout"] = {}
    layout = data["layout"]
    layout["palette"] = layout.get("palette") if layout.get("palette") in PALETTE_IDS else "steel_cyan"
    layout["fontFamily"] = layout.get("fontFamily") if layout.get("fontFamily") in FONT_IDS else "calibri"
    layout["atsFontFamily"] = (
        layout.get("atsFontFamily")
        if layout.get("atsFontFamily") in FONT_IDS
        else layout["fontFamily"]
    )
    layout["fontScale"] = layout.get("fontScale") if layout.get("fontScale") in FONT_SCALE_IDS else "recommended"
    layout["sideMargin"] = layout.get("sideMargin") if layout.get("sideMargin") in SIDE_MARGIN_IDS else "recommended"
    layout["template"] = layout.get("template") if layout.get("template") in TEMPLATE_IDS else "auto"
    layout["atsTemplate"] = layout.get("atsTemplate") if layout.get("atsTemplate") in ATS_TEMPLATE_IDS else "ats_classic"
    layout["paperSize"] = "a4" if layout.get("paperSize") == "a4" else "letter"
    layout.setdefault("mode", "auto")
    layout.setdefault("pageTarget", "auto")
    layout.setdefault("page2Style", "auto")
    layout.setdefault("skillStyle", "auto")
    layout.setdefault("density", "auto")
    layout.setdefault("educationColumns", "auto")
    layout.setdefault("allowZoneMigration", True)
    layout.setdefault("openAfterExport", True)

    if not isinstance(data.get("ui"), dict):
        data["ui"] = default_ui()
    else:
        if data["ui"].get("theme") not in UI_THEMES:
            data["ui"]["theme"] = "dark"
        if data["ui"].get("palette") not in UI_PALETTES:
            data["ui"]["palette"] = "obsidian_cyan"

    if not isinstance(data.get("ai"), dict):
        data["ai"] = default_ai()
    else:
        ai = data["ai"]
        if ai.get("providerId") not in AI_PROVIDERS:
            ai["providerId"] = "sensenova"
            ai["model"] = "sensenova-6.8-flash"
        if not isinstance(ai.get("model"), str):
            ai["model"] = ""
        if ai.get("providerId") == "sensenova" and ai.get("model") in ("", "sensenova-6.8-flash-lite"):
            ai["model"] = "sensenova-6.8-flash"
        # La API key vive internamente en el backend / .env, nunca en el JSON del usuario ni en la UI.
        ai.pop("apiKey", None)
        if not isinstance(ai.get("endpoints"), dict):
            ai["endpoints"] = default_ai()["endpoints"]
        else:
            base = default_ai()["endpoints"]
            clean_eps = {}
            for key, value in base.items():
                clean_eps[key] = ai["endpoints"].get(key) or value
            ai["endpoints"] = clean_eps
        try:
            ai["timeoutSec"] = max(20, min(600, int(float(ai.get("timeoutSec") or 120))))
        except (TypeError, ValueError):
            ai["timeoutSec"] = 120
        try:
            ai["temperature"] = max(0.0, min(1.0, float(ai.get("temperature") if ai.get("temperature") is not None else 0.2)))
        except (TypeError, ValueError):
            ai["temperature"] = 0.2

    if not isinstance(data.get("sections"), list):
        data["sections"] = []
    if not isinstance(data.get("skills"), list):
        data["skills"] = []
    if not isinstance(data.get("presets"), list) or not data["presets"]:
        data["presets"] = _default_presets()
    else:
        for p in data["presets"]:
            if isinstance(p, dict) and p.get("id") == "preset-integral":
                cur_name = str(p.get("name") or "").strip()
                if cur_name in ("", "Perfil Importado (Base)", "Perfil Integral (Base)"):
                    p["name"] = "Enfoque Base"
    data.setdefault("activeLanguage", "es")
    data.setdefault("activePresetId", data["presets"][0].get("id", "preset-integral"))
    if not isinstance(data.get("translations"), dict):
        data["translations"] = {}
    if not isinstance(data["translations"].get("en"), dict):
        data["translations"]["en"] = _default_en_translations()
    if not isinstance(data["translations"].get("pt"), dict):
        data["translations"]["pt"] = {"personal": {}, "qrLabel": "", "sections": {}, "skills": {}, "presets": {}}
    data["version"] = max(int(data.get("version") or 1), 2)
    return data


def _clean_bullets(text: str | None) -> list[str]:
    if not text:
        return []
    bullets: list[str] = []
    for raw in str(text).replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        # Strip leading bullet markers (•, -, *, ·, ▪) without stripping leading numbers/decimals
        while line and line[0] in ("•", "-", "*", "·", "▪"):
            line = line[1:].strip()
        if line:
            bullets.append(line)
    return bullets


def _level_to_label(level: float) -> str:
    if level >= 92:
        return "Experto"
    if level >= 78:
        return "Avanzado"
    if level >= 60:
        return "Intermedio"
    return "Básico"


def _date_sort_key(dates_str: str) -> tuple[int, int, int, int]:
    """Return descending-friendly key (end_year, end_month, start_year, start_month)."""
    txt = (dates_str or "").strip()
    if not txt:
        return (0, 0, 0, 0)
    lower = txt.lower()
    is_current = any(tok in lower for tok in ("actualidad", "present", "presente", "hoy", "current"))

    matches = re.findall(r"(?:(\d{1,2})[/\-])?(\d{4})", txt)
    if not matches:
        return (9999 if is_current else 0, 12 if is_current else 0, 0, 0)

    parsed: list[tuple[int, int]] = []
    for m_str, y_str in matches:
        y = int(y_str)
        m = int(m_str) if m_str else 12
        parsed.append((y, m))

    start_y, start_m = parsed[0]
    if is_current:
        end_y, end_m = 9999, 12
    elif len(parsed) >= 2:
        end_y, end_m = parsed[-1]
    else:
        end_y, end_m = parsed[0]

    return (end_y, end_m, start_y, start_m)


def sort_items_chronologically(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(items, key=lambda it: _date_sort_key(it.get("dates", "")), reverse=True)


def _infer_tags(text: str) -> list[str]:
    known = [
        ("DFM", "DFM"),
        ("chapa metálica", "Chapa Metálica"),
        ("solidworks", "SolidWorks"),
        ("autocad", "AutoCAD"),
        ("solidcraft", "SolidCraft"),
        ("dxf", "DXF"),
        ("pdf", "PDF"),
        ("javascript", "JavaScript"),
        ("node.js", "Node.js"),
        ("postgresql", "PostgreSQL"),
        ("open-source", "Open-Source"),
        ("código abierto", "Open-Source"),
    ]
    low = text.lower()
    tags: list[str] = []
    for needle, label in known:
        if needle in low and label not in tags:
            tags.append(label)
    return tags[:5]


def _parse_xlsx_sheet_cells(source: str | Path | bytes | io.BytesIO) -> dict[int, dict[str, Any]]:
    """Parse 01_DATOS (or first sheet) from an .xlsx file using Python stdlib only."""
    if isinstance(source, (bytes, bytearray)):
        zf_input: Any = io.BytesIO(source)
    elif isinstance(source, io.BytesIO):
        zf_input = source
    else:
        zf_input = str(source)

    ns_main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    ns = {"m": ns_main}

    with zipfile.ZipFile(zf_input, "r") as z:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in z.namelist():
            ss_root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in ss_root.findall(f".//{{{ns_main}}}si"):
                parts = [t.text or "" for t in si.findall(f".//{{{ns_main}}}t")]
                shared_strings.append("".join(parts))

        target_sheet_path = "xl/worksheets/sheet1.xml"
        if "xl/workbook.xml" in z.namelist():
            wb_root = ET.fromstring(z.read("xl/workbook.xml"))
            sheets = wb_root.findall(f".//{{{ns_main}}}sheet")
            for idx, sh in enumerate(sheets, start=1):
                if sh.attrib.get("name", "").strip().upper() == "01_DATOS":
                    candidate = f"xl/worksheets/sheet{idx}.xml"
                    if candidate in z.namelist():
                        target_sheet_path = candidate
                    break

        sheet_root = ET.fromstring(z.read(target_sheet_path))
        rows: dict[int, dict[str, Any]] = {}
        for row_el in sheet_root.findall(".//m:row", ns):
            r_num = int(row_el.attrib.get("r", "0"))
            if not r_num:
                continue
            row_map: dict[str, Any] = {}
            for cell in row_el.findall("m:c", ns):
                ref = cell.attrib.get("r", "")
                col = "".join(ch for ch in ref if ch.isalpha())
                ctype = cell.attrib.get("t", "")
                v_el = cell.find("m:v", ns)
                is_el = cell.find("m:is", ns)
                val: Any = None
                if ctype == "s" and v_el is not None and v_el.text is not None:
                    idx = int(v_el.text)
                    val = shared_strings[idx] if idx < len(shared_strings) else ""
                elif ctype == "inlineStr" and is_el is not None:
                    val = "".join(t.text or "" for t in is_el.findall(".//m:t", ns))
                elif v_el is not None:
                    val = v_el.text
                if val is not None:
                    row_map[col] = val
            if row_map:
                rows[r_num] = row_map
        return rows


def _parse_ats_skill_lines(raw_text: str, default_group: str) -> list[tuple[str, str, str]]:
    """Return list of (category, skill_name, group) parsed from 'Cat: a, b, c' lines."""
    parsed: list[tuple[str, str, str]] = []
    for line in _clean_bullets(raw_text):
        if ":" in line:
            cat, rest = line.split(":", 1)
            cat = cat.strip()
        else:
            cat, rest = ("General", line)
        group = default_group
        if "idioma" in cat.lower() or "language" in cat.lower():
            group = "language"
        elif any(k in cat.lower() for k in ("competencia", "blanda", "soft", "aptitud")):
            group = "soft"
        # Split on comma cleanly while respecting parentheses
        for token in [t.strip().rstrip(".") for t in rest.split(",")]:
            if token:
                parsed.append((cat, token, group))
    return parsed


def _default_en_translations() -> dict[str, Any]:
    return {
        "personal": {
            "headline": "Industrial Designer | Manufacturing Validation, Sheet Metal & Technical CAD Analysis",
            "location": "Santiago, Chile",
            "summary": (
                "Industrial Designer (USACH) with over 6 years of experience in technical drawing analysis, "
                "Design for Manufacturing (DFM) validation, and sheet metal process standardization. Proven track "
                "record approving parts and assemblies for over 1,000 industrial developments (electrical enclosures, "
                "ATM chassis, and cabinets). Combining advanced mastery of SolidWorks, AutoCAD, and Excel with "
                "software development to streamline costing, 3D modeling, and engineering office workflows."
            ),
        },
        "qrLabel": "LinkedIn / Portfolio",
        "sections": {
            "sec-exp": {
                "title": "Manufacturing & Design Experience",
                "atsTitle": "Professional Experience",
                "items": {
                    "exp-1": {
                        "title": "Manufacturing Design & Validation",
                        "subtitle": "APPSA - Bosca Industrial",
                        "dates": "04/2019 – Present",
                        "bullets": [
                            "Technical evaluation of constructive parameters and final manufacturing sign-off for industrial products.",
                            "Validation across more than 1,000 sheet-metal production processes, including electrical enclosure bodies and ATM chassis frames.",
                            "Design for Manufacturing (DFM) feasibility control and technical criteria standardization between engineering and shop floor.",
                        ],
                    },
                    "exp-2": {
                        "title": "Product Designer",
                        "subtitle": "Fundación Teletón",
                        "dates": "04/2019 – 07/2019",
                        "bullets": [
                            "Design and development of custom assistive hardware for national Paralympic boccia athletes.",
                            "End-to-end project execution from technical design through physical fabrication and operational delivery.",
                        ],
                    },
                    "exp-3": {
                        "title": "Industrial Designer (Internship)",
                        "subtitle": "Bosca Chile S.A.",
                        "dates": "10/2018 – 02/2019",
                        "bullets": [
                            "Review and adjustment of manufacturing methods across existing product lines within the R&D department.",
                            "Update of technical parameters and production drawings to optimize manufacturing workflows.",
                        ],
                    },
                },
            },
            "sec-proy": {
                "title": "CAD Automation",
                "atsTitle": "CAD Automation & Innovation Projects",
                "items": {
                    "proy-1": {
                        "title": "2D Drawing Interpretation & Automated 3D Generation Software (Beta)",
                        "subtitle": "Self-Developed (SolidCraft Open-Source)",
                        "dates": "2025 – Present",
                        "bullets": [
                            "Application capable of parsing PDF, DXF, and image files, interpreting geometry, and automatically generating 3D parts via SolidCraft.",
                            "Open-source architecture (zero extra CAD license overhead), accelerating part breakdown, material take-off, and engineering office workflows.",
                        ],
                    },
                },
            },
            "sec-edu": {
                "title": "Academic Background",
                "atsTitle": "Education",
                "items": {
                    "edu-1": {
                        "title": "Industrial Design",
                        "subtitle": "Universidad de Santiago de Chile (USACH)",
                        "dates": "2017 – 2019",
                    },
                    "edu-2": {
                        "title": "Full Stack JavaScript Developer",
                        "subtitle": "Talento Digital Chile – Adalid",
                        "dates": "05/2024 – 11/2024",
                    },
                    "edu-3": {
                        "title": "UX/UI Design",
                        "subtitle": "Talento Digital Chile – Adalid",
                        "dates": "04/2023 – 08/2023",
                    },
                    "edu-4": {
                        "title": "Sociology (Previous Studies)",
                        "subtitle": "Universidad de Chile",
                        "dates": "2015 – 2016",
                    },
                },
            },
        },
        "skills": {
            "sk-1": {"name": "SolidWorks", "atsName": "SolidWorks", "category": "CAD & Manufacturing", "levelLabel": "Advanced"},
            "sk-2": {"name": "AutoCAD", "atsName": "AutoCAD", "category": "CAD & Manufacturing", "levelLabel": "Advanced"},
            "sk-3": {"name": "Manufacturing Validation (DFM)", "atsName": "Manufacturing feasibility validation (DFM)", "category": "CAD & Manufacturing", "levelLabel": "Expert"},
            "sk-4": {"name": "DXF/PDF Drawing Interpretation", "atsName": "DXF/PDF technical drawing interpretation", "category": "CAD & Manufacturing", "levelLabel": "Expert"},
            "sk-5": {"name": "Advanced Excel", "atsName": "Advanced Excel", "category": "Automation & Data", "levelLabel": "Advanced"},
            "sk-6": {"name": "CAD / JS Automation", "atsName": "CAD / JS Automation", "category": "Automation & Data", "levelLabel": "Advanced"},
            "sk-7": {"name": "JavaScript", "atsName": "JavaScript", "category": "Automation & Data", "levelLabel": "Advanced"},
            "sk-8": {"name": "Node.js", "atsName": "Node.js", "category": "Automation & Data", "levelLabel": "Upper-Intermediate"},
            "sk-9": {"name": "PostgreSQL", "atsName": "PostgreSQL", "category": "Automation & Data", "levelLabel": "Upper-Intermediate"},
            "sk-10": {"name": "Git", "atsName": "Git", "category": "Automation & Data", "levelLabel": "Advanced"},
            "sk-11": {"name": "Illustrator / Photoshop", "atsName": "Adobe Illustrator, Photoshop", "category": "Technical & Graphic Design", "levelLabel": "Advanced"},
            "sk-12": {"name": "Figma", "atsName": "Figma", "category": "Technical & Graphic Design", "levelLabel": "Upper-Intermediate"},
            "sk-13": {"name": "Analytical Thinking", "atsName": "Analytical thinking", "category": "Core Competencies", "levelLabel": "Outstanding"},
            "sk-14": {"name": "Technical Drawing", "atsName": "Technical drawing", "category": "Core Competencies", "levelLabel": "Advanced"},
            "sk-15": {"name": "Fast Learning", "atsName": "Fast learner", "category": "Core Competencies", "levelLabel": "Outstanding"},
            "sk-16": {"name": "Accountability & Teamwork", "atsName": "Accountability & collaborative communication", "category": "Core Competencies", "levelLabel": "Outstanding"},
            "sk-17": {"name": "English", "atsName": "English (B2 — Upper-Intermediate / Technical Reading)", "category": "Languages", "levelLabel": "B2 — Upper-Intermediate / Technical Reading"},
        },
        "presets": {
            "preset-integral": {
                "headline": None,
                "summary": None,
            },
            "preset-manufactura": {
                "headline": "Industrial Designer | Sheet Metal Manufacturing, DFM Validation & Engineering Office",
                "summary": (
                    "Industrial Designer (USACH) with 6+ years validating manufacturing feasibility (DFM) and "
                    "standardizing sheet-metal production processes. Approved over 1,000 industrial developments "
                    "(electrical enclosures, ATM structures, cabinets) bridging CAD engineering and plant operations "
                    "with SolidWorks, AutoCAD, and custom automation tools."
                ),
            },
            "preset-dev-cad": {
                "headline": "CAD Automation Developer & Industrial Designer | Full-Stack JS, SolidCraft & DXF/PDF",
                "summary": (
                    "Industrial Designer (USACH) & Full-Stack JavaScript Developer specializing in CAD automation, "
                    "2D/3D technical geometry parsing (DXF/PDF to 3D), and engineering office software. Creator of "
                    "SolidCraft Open-Source, combining 6+ years of sheet-metal DFM expertise with Node.js, PostgreSQL, "
                    "and custom engineering tooling."
                ),
            },
        },
    }


def _default_presets() -> list[dict[str, Any]]:
    return [
        {
            "id": "preset-integral",
            "name": "Enfoque Base",
            "description": "Enfoque principal: sirve como CV base y define los datos de contacto y secciones compartidas con el resto de enfoques.",
            "overrides": {
                "headline": None,
                "summary": None,
                "sectionOrder": None,
                "disabledSections": [],
                "disabledItems": [],
                "visualSkills": None,
                "atsSkills": None,
                "layout": {},
            },
        },
        {
            "id": "preset-manufactura",
            "name": "Manufactura, Chapa Metálica y DFM",
            "description": "Enfocado en Oficina Técnica, SolidWorks, AutoCAD, validación DFM y procesos industriales.",
            "overrides": {
                "headline": "Diseñador Industrial | Chapa Metálica, Validación DFM y Oficina Técnica CAD",
                "summary": (
                    "Diseñador Industrial (USACH) con más de 6 años de experiencia validando factibilidad de "
                    "manufactura (DFM) y estandarizando procesos productivos en chapa metálica. Trayectoria aprobando "
                    "más de 1.000 desarrollos industriales (cajas eléctricas, estructuras de cajeros y gabinetes) con "
                    "SolidWorks, AutoCAD, Excel avanzado y herramientas de automatización técnica."
                ),
                "sectionOrder": ["sec-exp", "sec-proy", "sec-edu"],
                "disabledSections": [],
                "disabledItems": [],
                "visualSkills": ["sk-1", "sk-2", "sk-3", "sk-5", "sk-6", "sk-11", "sk-13", "sk-14", "sk-15", "sk-17"],
                "atsSkills": None,
                "layout": {},
            },
        },
        {
            "id": "preset-dev-cad",
            "name": "Automatización CAD & Dev Full-Stack",
            "description": "Prioriza SolidCraft Open-Source, JavaScript, Node.js, PostgreSQL, Git y automatización DXF/PDF.",
            "overrides": {
                "headline": "Desarrollador Automatización CAD & Diseñador Industrial | Full-Stack JS, SolidCraft & DXF/PDF",
                "summary": (
                    "Diseñador Industrial (USACH) y Desarrollador Full Stack JavaScript especializado en automatización "
                    "de planos (DXF/PDF a 3D), software para oficina técnica y optimización de procesos industriales. "
                    "Creador de SolidCraft Open-Source, uniendo 6+ años de experiencia en manufactura con JavaScript, "
                    "Node.js, PostgreSQL, Git y SolidWorks/AutoCAD."
                ),
                "sectionOrder": ["sec-proy", "sec-exp", "sec-edu"],
                "disabledSections": [],
                "disabledItems": [],
                "visualSkills": ["sk-6", "sk-7", "sk-8", "sk-9", "sk-10", "sk-1", "sk-2", "sk-5", "sk-13", "sk-17"],
                "atsSkills": None,
                "layout": {},
            },
        },
    ]


LAST_LOAD_WARNING = ""


_FONT_SIGNATURES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "calibri": (("calibri",), ("calibri.ttf",)),
    "arial": (("arial",), ("arial.ttf",)),
    "segoe": (("segoe ui",), ("segoeui.ttf",)),
    "georgia": (("georgia",), ("georgia.ttf",)),
    "cambria": (("cambria",), ("cambria.ttc", "cambriab.ttf")),
    "garamond": (("garamond",), ("gara.ttf",)),
    "times": (("times new roman",), ("times.ttf",)),
    "verdana": (("verdana",), ("verdana.ttf",)),
    "trebuchet": (("trebuchet ms",), ("trebuc.ttf",)),
    "tahoma": (("tahoma",), ("tahoma.ttf",)),
    "palatino": (("palatino linotype",), ("pala.ttf",)),
    "candara": (("candara",), ("candara.ttf",)),
    "corbel": (("corbel",), ("corbel.ttf",)),
    "book_antiqua": (("book antiqua",), ("bkant.ttf",)),
    "century_gothic": (("century gothic",), ("gothic.ttf",)),
    "dubai": (("dubai",), ("dubai-regular.ttf", "dubai-medium.ttf")),
    "constantia": (("constantia",), ("constan.ttf",)),
    "franklin_gothic": (("franklin gothic medium", "franklin gothic"), ("framd.ttf",)),
}


def detect_installed_fonts() -> list[str]:
    """Detecta desde Windows/sistema qué fuentes del catálogo están realmente instaladas."""
    reg_names: set[str] = set()
    font_files: set[str] = set()

    if os.name == "nt":
        try:
            import winreg

            for root_hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    with winreg.OpenKey(root_hive, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts") as key:
                        idx = 0
                        while True:
                            try:
                                name, val, _ = winreg.EnumValue(key, idx)
                                reg_names.add(str(name).lower())
                                if isinstance(val, str):
                                    font_files.add(Path(val).name.lower())
                                idx += 1
                            except OSError:
                                break
                except OSError:
                    continue
        except Exception:
            pass

        fonts_dir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        if fonts_dir.is_dir():
            try:
                for p in fonts_dir.iterdir():
                    font_files.add(p.name.lower())
            except OSError:
                pass
    else:
        for base in (Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), Path.home() / ".fonts"):
            if base.is_dir():
                for p in base.rglob("*"):
                    if p.suffix.lower() in (".ttf", ".otf", ".ttc"):
                        font_files.add(p.name.lower())

    if not reg_names and not font_files:
        return list(FONT_IDS)

    installed: list[str] = []
    for fid in FONT_IDS:
        names, files = _FONT_SIGNATURES.get(fid, ((), ()))
        hit_file = any(fn in font_files for fn in files)
        hit_reg = any(any(rn.startswith(prefix) for rn in reg_names) for prefix in names)
        if hit_file or hit_reg:
            installed.append(fid)
    return installed


def _validate_sections_and_skills(sections: Any, skills: Any, prefix: str = "") -> list[str]:
    errors: list[str] = []
    if sections is not None and not isinstance(sections, list):
        errors.append(f"'{prefix}sections' debe ser una lista.")
    if skills is not None and not isinstance(skills, list):
        errors.append(f"'{prefix}skills' debe ser una lista.")
    for sec in sections or []:
        if not isinstance(sec, dict):
            errors.append(f"Cada sección en '{prefix}sections' debe ser un objeto.")
            break
        items = sec.get("items", [])
        if items is not None and not isinstance(items, list):
            errors.append(f"La sección '{sec.get('id', '?')}' tiene 'items' que no es lista.")
            break
        if any(not isinstance(item, dict) for item in (items or [])[:200]):
            errors.append(f"La sección '{sec.get('id', '?')}' contiene ítems inválidos.")
            break
    for sk in skills or []:
        if not isinstance(sk, dict):
            errors.append(f"Cada habilidad en '{prefix}skills' debe ser un objeto.")
            break
    return errors


def validate_master_structure(data: Any) -> list[str]:
    """Valida los tipos estructurales mínimos del JSON maestro.

    Devuelve la lista de problemas detectados (vacía si es válido). Se aplica
    al guardar, importar y restaurar para no persistir un JSON que dejaría la
    aplicación inutilizable (los respaldos deben seguir siendo restaurables).
    """
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["El JSON raíz debe ser un objeto."]
    if not isinstance(data.get("personal"), (dict, type(None))):
        errors.append("'personal' debe ser un objeto.")
    if data.get("presets") is not None and not isinstance(data.get("presets"), list):
        errors.append("'presets' debe ser una lista.")
    errors.extend(_validate_sections_and_skills(data.get("sections"), data.get("skills")))
    for preset in data.get("presets") or []:
        if not isinstance(preset, dict):
            errors.append("Cada enfoque debe ser un objeto.")
            break
        ov = preset.get("overrides")
        if isinstance(ov, dict):
            if ov.get("personal") is not None and not isinstance(ov.get("personal"), dict):
                errors.append(f"El enfoque '{preset.get('id', '?')}' tiene 'personal' inválido.")
                break
            errors.extend(
                _validate_sections_and_skills(
                    ov.get("sections"),
                    ov.get("skills"),
                    prefix=f"presets[{preset.get('id', '?')}].overrides.",
                )
            )
    if errors:
        return errors[:10]
    if data.get("layout") is not None and not isinstance(data.get("layout"), dict):
        errors.append("'layout' debe ser un objeto.")
    if data.get("translations") is not None and not isinstance(data.get("translations"), dict):
        errors.append("'translations' debe ser un objeto.")
    return errors[:10]


def _recover_master_from_backups() -> dict[str, Any] | None:
    for path in sorted(BACKUPS_DIR.glob("cv_master_*.json"), key=lambda p: p.name, reverse=True):
        try:
            with open(path, "r", encoding="utf-8") as handle:
                candidate = json.load(handle)
        except Exception:
            continue
        if not validate_master_structure(candidate):
            return apply_defaults(candidate)
    return None


def import_from_xlsx(source: str | Path | bytes | io.BytesIO) -> dict[str, Any]:
    """Import legacy Plantilla_CV_Jose_Aravena.xlsx into the unified Single-Source-of-Truth JSON schema."""
    rows = _parse_xlsx_sheet_cells(source)

    def cell(r: int, col: str, default: str = "") -> str:
        val = rows.get(r, {}).get(col, default)
        return str(val).strip() if val is not None else default

    personal = {
        "fullName": cell(3, "B", "JOSÉ IGNACIO ARAVENA HERNÁNDEZ"),
        "headline": cell(4, "B", ""),
        "phone": cell(5, "B", ""),
        "email": cell(6, "B", ""),
        "linkedin": cell(7, "B", ""),
        "website": "",
        "location": cell(8, "B", ""),
        "summary": cell(9, "B", ""),
    }

    hab_ats_raw = cell(10, "B", "")
    apt_ats_raw = cell(11, "B", "")

    raw_sections: dict[str, list[dict[str, Any]]] = {
        "EXP": [],
        "PROY": [],
        "EDU": [],
        "SKILL_TEC": [],
        "APTITUD": [],
    }

    for r_num in sorted(rows.keys()):
        if r_num < 15:
            continue
        rmap = rows[r_num]
        activo = str(rmap.get("B", "")).strip().lower()
        sec = str(rmap.get("C", "")).strip().upper()
        titulo = str(rmap.get("D", "")).strip()
        if activo not in ("sí", "si", "s", "yes", "1", "true") or sec not in raw_sections or not titulo:
            continue

        orden_raw = rmap.get("A", 999)
        try:
            orden = float(orden_raw)
        except (ValueError, TypeError):
            orden = 999.0

        sub = str(rmap.get("E", "")).strip()
        fec = str(rmap.get("F", "")).strip()
        desc = str(rmap.get("G", "")).strip()

        raw_sections[sec].append({
            "orden": orden,
            "fila": r_num,
            "title": titulo,
            "sub": sub,
            "dates": fec,
            "desc": desc,
        })

    for sec in raw_sections:
        raw_sections[sec].sort(key=lambda x: (x["orden"], x["fila"]))

    # Build Experience items (sorted reverse chronologically so Teletón 04-07/2019 precedes Bosca 10/2018-02/2019)
    exp_items: list[dict[str, Any]] = []
    for idx, item in enumerate(sort_items_chronologically(raw_sections["EXP"]), start=1):
        bullets = _clean_bullets(item["desc"])
        exp_items.append({
            "id": f"exp-{idx}",
            "enabled": True,
            "title": item["title"],
            "subtitle": item["sub"],
            "dates": item["dates"],
            "location": "",
            "url": "",
            "tags": _infer_tags(" ".join([item["title"], item["sub"], *bullets])),
            "bullets": bullets,
        })

    proy_items: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_sections["PROY"], start=1):
        bullets = _clean_bullets(item["desc"])
        proy_items.append({
            "id": f"proy-{idx}",
            "enabled": True,
            "title": item["title"],
            "subtitle": item["sub"],
            "dates": item["dates"],
            "location": "",
            "url": "",
            "tags": _infer_tags(" ".join([item["title"], item["sub"], *bullets])),
            "bullets": bullets,
        })

    edu_items: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_sections["EDU"], start=1):
        edu_items.append({
            "id": f"edu-{idx}",
            "enabled": True,
            "title": item["title"],
            "subtitle": item["sub"],
            "dates": item["dates"],
            "location": "",
            "url": "",
            "tags": [],
            "bullets": _clean_bullets(item["desc"]),
        })

    sections = [
        {
            "id": "sec-exp",
            "type": "experience",
            "title": "Experiencia en Manufactura y Diseño",
            "atsTitle": "Experiencia Profesional",
            "zoneAffinity": "main",
            "enabled": True,
            "items": exp_items,
        },
        {
            "id": "sec-proy",
            "type": "projects",
            "title": "Automatización CAD",
            "atsTitle": "Proyectos de Automatización e Innovación CAD",
            "zoneAffinity": "main",
            "enabled": True,
            "items": proy_items,
        },
        {
            "id": "sec-edu",
            "type": "education",
            "title": "Formación Académica",
            "atsTitle": "Formación Académica",
            "zoneAffinity": "main",
            "enabled": True,
            "items": edu_items,
        },
    ]

    # Build Single-Source-of-Truth skills[] merging SKILL_TEC, APTITUD, and ATS B10/B11
    skills: list[dict[str, Any]] = []
    sk_counter = 1

    def add_skill(
        name: str,
        category: str,
        group: str,
        level: float,
        level_label: str,
        show_visual: bool,
        show_ats: bool,
        ats_name: str | None = None,
    ) -> None:
        nonlocal sk_counter
        skills.append({
            "id": f"sk-{sk_counter}",
            "name": name,
            "atsName": ats_name or name,
            "category": category,
            "group": group,
            "level": max(0, min(100, int(round(level)))),
            "levelLabel": level_label,
            "showInVisual": show_visual,
            "showInAts": show_ats,
            "enabled": True,
        })
        sk_counter += 1

    # Check if this matches José's structure for optimal enriched categories & unified skills
    visual_tec_names = [x["title"] for x in raw_sections["SKILL_TEC"]]
    visual_apt_names = [x["title"] for x in raw_sections["APTITUD"]]

    def find_level(items: list[dict[str, Any]], keyword: str, default: float = 85.0) -> float:
        for it in items:
            if keyword.lower() in it["title"].lower():
                try:
                    return float(it["sub"])
                except (ValueError, TypeError):
                    return default
        return default

    if any("solidworks" in n.lower() for n in visual_tec_names) and any("pensamiento" in n.lower() for n in visual_apt_names):
        sw_lvl = find_level(raw_sections["SKILL_TEC"], "solidworks", 90)
        cad_lvl = find_level(raw_sections["SKILL_TEC"], "autocad", 90)
        dfm_lvl = find_level(raw_sections["SKILL_TEC"], "manufactura", 95)
        xls_lvl = find_level(raw_sections["SKILL_TEC"], "excel", 85)
        aut_lvl = find_level(raw_sections["SKILL_TEC"], "automatiz", 80)
        ill_lvl = find_level(raw_sections["SKILL_TEC"], "illustrator", 80)

        ana_lvl = find_level(raw_sections["APTITUD"], "analítico", 95)
        dib_lvl = find_level(raw_sections["APTITUD"], "dibujo", 90)
        apr_lvl = find_level(raw_sections["APTITUD"], "aprendizaje", 90)
        ing_lvl = find_level(raw_sections["APTITUD"], "inglés", 85)

        add_skill("SolidWorks", "CAD y Manufactura", "technical", sw_lvl, _level_to_label(sw_lvl), True, True)
        add_skill("AutoCAD", "CAD y Manufactura", "technical", cad_lvl, _level_to_label(cad_lvl), True, True)
        add_skill("Validación Manufactura (DFM)", "CAD y Manufactura", "technical", dfm_lvl, _level_to_label(dfm_lvl), True, True, "validación de parámetros de fabricación (DFM)")
        add_skill("Lectura e Interpretación de Planos DXF/PDF", "CAD y Manufactura", "technical", 95, "Experto", False, True, "lectura e interpretación de planos DXF/PDF")

        add_skill("Excel Avanzado", "Automatización y Datos", "technical", xls_lvl, _level_to_label(xls_lvl), True, True, "Excel avanzado")
        add_skill("Automatización CAD / JS", "Automatización y Datos", "technical", aut_lvl, _level_to_label(aut_lvl), True, False)
        add_skill("JavaScript", "Automatización y Datos", "technical", 80, "Avanzado", False, True)
        add_skill("Node.js", "Automatización y Datos", "technical", 75, "Intermedio-Alto", False, True)
        add_skill("PostgreSQL", "Automatización y Datos", "technical", 75, "Intermedio-Alto", False, True)
        add_skill("Git", "Automatización y Datos", "technical", 80, "Avanzado", False, True)

        add_skill("Illustrator / Photoshop", "Diseño Técnico y Gráfico", "technical", ill_lvl, _level_to_label(ill_lvl), True, True, "Adobe Illustrator, Photoshop")
        add_skill("Figma", "Diseño Técnico y Gráfico", "technical", 75, "Intermedio-Alto", False, True)

        add_skill("Pensamiento Analítico", "Competencias", "soft", ana_lvl, "Destacado", True, True, "Pensamiento analítico")
        add_skill("Dibujo Técnico", "Competencias", "soft", dib_lvl, _level_to_label(dib_lvl), True, True, "dibujo técnico")
        add_skill("Aprendizaje Rápido", "Competencias", "soft", apr_lvl, "Destacado", True, True, "aprendizaje rápido")
        add_skill("Responsabilidad y Trato Cordial", "Competencias", "soft", 95, "Destacado", False, True, "responsabilidad y trato cordial")

        add_skill("Idioma Inglés", "Idiomas", "language", ing_lvl, "B2 — Intermedio Alto / Lectura Técnica", True, True, "Inglés (B2 — Intermedio Alto / Lectura Técnica)")
    else:
        # Generic fallback parser for any arbitrary Excel file
        seen_names: set[str] = set()
        for item in raw_sections["SKILL_TEC"]:
            try:
                lvl = float(item["sub"])
            except (ValueError, TypeError):
                lvl = 80.0
            seen_names.add(item["title"].lower())
            add_skill(item["title"], "Habilidades Técnicas", "technical", lvl, _level_to_label(lvl), True, True)

        for item in raw_sections["APTITUD"]:
            try:
                lvl = float(item["sub"])
            except (ValueError, TypeError):
                lvl = 85.0
            is_lang = "ingl" in item["title"].lower() or "idioma" in item["title"].lower()
            grp = "language" if is_lang else "soft"
            cat = "Idiomas" if is_lang else "Competencias"
            seen_names.add(item["title"].lower())
            add_skill(item["title"], cat, grp, lvl, _level_to_label(lvl), True, True)

        for raw_block, grp in ((hab_ats_raw, "technical"), (apt_ats_raw, "soft")):
            for cat, tok, tok_grp in _parse_ats_skill_lines(raw_block, grp):
                if not any(tok.lower() in s or s in tok.lower() for s in seen_names):
                    seen_names.add(tok.lower())
                    add_skill(tok, cat, tok_grp, 80, "Avanzado", False, True)

    master: dict[str, Any] = {
        "version": 1,
        "activeLanguage": "es",
        "activePresetId": "preset-integral",
        "personal": personal,
        "photo": {
            "enabled": True,
            "filename": "foto.jpg",
            "shape": "square",
            "zoom": 1.0,
            "offsetX": 0,
            "offsetY": -14,
        },
        "qr": {
            "enabled": False,
            "url": personal["linkedin"] or "",
            "label": "LinkedIn / Portafolio",
        },
        "layout": default_layout(),
        "sections": sections,
        "skills": skills,
        "presets": _default_presets(),
        "translations": {
            "en": _default_en_translations(),
        },
        "ui": default_ui(),
        "ai": default_ai(),
    }
    return master


def _last_backup_age_seconds() -> float | None:
    try:
        files = sorted(BACKUPS_DIR.glob("cv_master_*.json"), key=lambda p: p.name, reverse=True)
    except OSError:
        return None
    if not files:
        return None
    try:
        return dt.datetime.now().timestamp() - files[0].stat().st_mtime
    except OSError:
        return None


def create_backup_snapshot(data: dict[str, Any], label: str = "") -> str | None:
    ensure_data_dirs()
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    suffix = f"_{re.sub(r'[^a-zA-Z0-9_-]', '', label)}" if label else ""
    filename = f"cv_master_{stamp}{suffix}.json"
    path = BACKUPS_DIR / filename
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    backups = sorted(BACKUPS_DIR.glob("cv_master_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in backups[MAX_BACKUPS:]:
        try:
            old.unlink()
        except OSError:
            pass
    return filename


def list_backups() -> list[dict[str, Any]]:
    ensure_data_dirs()
    result: list[dict[str, Any]] = []
    paths = sorted(BACKUPS_DIR.glob("cv_master_*.json"), key=lambda x: x.name, reverse=True)
    for p in paths:
        try:
            stat = p.stat()
        except OSError:
            continue
        result.append({
            "filename": p.name,
            "modifiedAt": dt.datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
            "sizeKb": round(stat.st_size / 1024, 1),
        })
    return result


def restore_backup(filename: str) -> dict[str, Any]:
    safe_name = os.path.basename(filename)
    path = BACKUPS_DIR / safe_name
    if not path.exists() or not safe_name.endswith(".json"):
        raise FileNotFoundError(f"Respaldo no encontrado: {safe_name}")
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as exc:
        raise ValueError(f"El respaldo no contiene JSON válido: {exc}") from exc
    structure_errors = validate_master_structure(data)
    if structure_errors:
        raise ValueError("El respaldo tiene una estructura inválida: " + "; ".join(structure_errors[:3]))
    save_master_data(data, create_backup=True, backup_label="pre_restore")
    return data


def load_master_data() -> dict[str, Any]:
    global LAST_LOAD_WARNING
    ensure_data_dirs()
    if MASTER_JSON.exists():
        try:
            with open(MASTER_JSON, "r", encoding="utf-8") as f:
                data = json.load(f)
            structure_errors = validate_master_structure(data)
            if structure_errors:
                raise ValueError("; ".join(structure_errors[:3]))
            # Migración en memoria: añade claves nuevas (tema, tipografía, IA local)
            # sin reescribir el archivo en cada lectura.
            return apply_defaults(data)
        except Exception as exc:  # JSON corrupto o estructura inválida
            recovered = _recover_master_from_backups()
            if recovered is not None:
                LAST_LOAD_WARNING = (
                    "El archivo principal del CV estaba dañado y se cargó el respaldo válido más reciente. "
                    f"Detalle: {exc}"
                )
                return recovered
            try:
                stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
                MASTER_JSON.replace(DATA_DIR / f"cv_master_corrupto_{stamp}.json")
            except OSError:
                pass
            LAST_LOAD_WARNING = (
                "El archivo principal del CV estaba dañado y no había respaldos válidos: se inició un CV vacío. "
                f"El archivo original se conservó. Detalle: {exc}"
            )

    legacy_xlsx = BASE_DIR / "Plantilla_CV_Jose_Aravena.xlsx"
    if legacy_xlsx.exists():
        data = import_from_xlsx(legacy_xlsx)
        save_master_data(data, create_backup=True, backup_label="migrated")
        return data

    # Fallback empty starter structure
    data = {
        "version": 1,
        "activeLanguage": "es",
        "activePresetId": "preset-integral",
        "personal": {
            "fullName": "",
            "headline": "",
            "phone": "",
            "email": "",
            "linkedin": "",
            "website": "",
            "location": "",
            "summary": "",
        },
        "photo": {"enabled": True, "filename": "foto.jpg", "shape": "square", "zoom": 1.0, "offsetX": 0, "offsetY": 0},
        "qr": {"enabled": False, "url": "", "label": "Portafolio / LinkedIn"},
        "layout": default_layout(),
        "sections": [],
        "skills": [],
        "presets": _default_presets(),
        "translations": {"en": _default_en_translations()},
        "ui": default_ui(),
        "ai": default_ai(),
    }
    apply_defaults(data)
    save_master_data(data, create_backup=False)
    return data


def save_master_data(data: dict[str, Any], create_backup: bool = True, backup_label: str = "") -> dict[str, Any]:
    ensure_data_dirs()
    if isinstance(data, dict):
        apply_defaults(data)
    if create_backup and MASTER_JSON.exists():
        should_backup = bool(backup_label)
        if not should_backup:
            age = _last_backup_age_seconds()
            should_backup = age is None or age >= AUTOSAVE_BACKUP_MIN_INTERVAL_SEC
        if should_backup:
            try:
                with open(MASTER_JSON, "r", encoding="utf-8") as f:
                    prev = json.load(f)
                if prev != data:
                    create_backup_snapshot(prev, label=backup_label)
            except Exception:
                pass

    fd, tmp_path = tempfile.mkstemp(dir=str(DATA_DIR), prefix=".cv_master_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, MASTER_JSON)
    except Exception:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise
    return data


_SHARED_CONTACT_FIELDS = ("fullName", "phone", "email", "location", "linkedin", "website")


def resolve_cv(
    master_data: dict[str, Any],
    preset_id: str | None = None,
    lang: str | None = None,
) -> dict[str, Any]:
    """Resolve active language translations + preset overrides into a render-ready CV object."""
    data = copy.deepcopy(master_data)
    active_lang = (lang or data.get("activeLanguage") or "es").lower()
    active_preset_id = preset_id or data.get("activePresetId") or "preset-integral"

    presets = data.get("presets") or []
    preset = next((p for p in presets if p.get("id") == active_preset_id), None)
    if not preset and presets:
        preset = presets[0]
        active_preset_id = preset.get("id", "preset-integral")

    overrides = (preset or {}).get("overrides") or {}
    is_independent = bool(
        overrides.get("independent")
        or isinstance(overrides.get("sections"), list)
        or isinstance(overrides.get("skills"), list)
    )
    translations = (
        {}
        if is_independent
        else ((data.get("translations") or {}).get(active_lang, {}) if active_lang != "es" else {})
    )

    personal = copy.deepcopy(data.get("personal") or {})
    if isinstance(overrides.get("personal"), dict):
        for k, v in overrides["personal"].items():
            if k in _SHARED_CONTACT_FIELDS:
                if not personal.get(k) and v:
                    personal[k] = v
                continue
            if is_independent:
                if v is not None:
                    personal[k] = v
            elif v is not None and v != "":
                personal[k] = v
    if translations and isinstance(translations.get("personal"), dict):
        for k, v in translations["personal"].items():
            if v is not None and v != "":
                personal[k] = v

    qr = copy.deepcopy(data.get("qr") or {})
    if translations and translations.get("qrLabel"):
        qr["label"] = translations["qrLabel"]

    photo = copy.deepcopy(data.get("photo") or {})
    layout = copy.deepcopy(data.get("layout") or {})
    if isinstance(overrides.get("layout"), dict):
        layout.update({k: v for k, v in overrides["layout"].items() if v is not None})
    # Sanea los ids visuales: cualquier valor desconocido cae al valor seguro.
    layout["palette"] = layout.get("palette") if layout.get("palette") in PALETTE_IDS else "steel_cyan"
    layout["fontFamily"] = layout.get("fontFamily") if layout.get("fontFamily") in FONT_IDS else "calibri"
    layout["atsFontFamily"] = (
        layout.get("atsFontFamily")
        if layout.get("atsFontFamily") in FONT_IDS
        else layout["fontFamily"]
    )
    layout["fontScale"] = layout.get("fontScale") if layout.get("fontScale") in FONT_SCALE_IDS else "recommended"
    layout["sideMargin"] = layout.get("sideMargin") if layout.get("sideMargin") in SIDE_MARGIN_IDS else "recommended"
    layout["template"] = layout.get("template") if layout.get("template") in TEMPLATE_IDS else "auto"
    layout["atsTemplate"] = layout.get("atsTemplate") if layout.get("atsTemplate") in ATS_TEMPLATE_IDS else "ats_classic"
    layout["paperSize"] = "a4" if layout.get("paperSize") == "a4" else "letter"

    # Apply language translations to sections & items (using preset independent sections + shared Base sections)
    sec_trans = (translations.get("sections") or {}) if translations else {}
    if isinstance(overrides.get("sections"), list):
        sections_raw = copy.deepcopy(overrides["sections"])
        excluded_shared = set(overrides.get("excludedSharedSections") or [])
        base_shared = [
            s for s in (data.get("sections") or [])
            if isinstance(s, dict)
            and s.get("sharedAcrossPresets") is True
            and s.get("id") not in excluded_shared
        ]
        for bsec in base_shared:
            bid = bsec.get("id")
            idx_existing = next((i for i, s in enumerate(sections_raw) if s.get("id") == bid), None)
            if idx_existing is not None:
                sections_raw[idx_existing] = copy.deepcopy(bsec)
            else:
                sections_raw.append(copy.deepcopy(bsec))
    else:
        raw_sections = data.get("sections")
        sections_raw = copy.deepcopy(raw_sections) if isinstance(raw_sections, list) else []
    for sec in sections_raw:
        st = sec_trans.get(sec.get("id", ""), {})
        if st:
            if st.get("title"):
                sec["title"] = st["title"]
            if st.get("atsTitle"):
                sec["atsTitle"] = st["atsTitle"]
            items_trans = st.get("items") or {}
            for item in sec.get("items") or []:
                it = items_trans.get(item.get("id", ""), {})
                if it:
                    for field in ("title", "subtitle", "dates", "location", "bullets"):
                        if field in it and it[field] is not None:
                            item[field] = it[field]

    # Apply language translations to skills (using preset independent skills if present)
    sk_trans = (translations.get("skills") or {}) if translations else {}
    raw_skills = overrides.get("skills") if isinstance(overrides.get("skills"), list) else data.get("skills")
    skills_raw = copy.deepcopy(raw_skills) if isinstance(raw_skills, list) else []
    for sk in skills_raw:
        tr = sk_trans.get(sk.get("id", ""), {})
        if tr:
            for field in ("name", "atsName", "category", "levelLabel"):
                if tr.get(field):
                    sk[field] = tr[field]

    # Apply preset headline/summary overrides
    if active_lang == "es":
        if overrides.get("headline"):
            personal["headline"] = overrides["headline"]
        if overrides.get("summary"):
            personal["summary"] = overrides["summary"]
    else:
        p_trans = ((translations.get("presets") or {}).get(active_preset_id) or {}) if translations else {}
        if p_trans.get("headline"):
            personal["headline"] = p_trans["headline"]
        elif overrides.get("headline"):
            personal["headline"] = overrides["headline"]
        if p_trans.get("summary"):
            personal["summary"] = p_trans["summary"]
        elif overrides.get("summary"):
            personal["summary"] = overrides["summary"]

    disabled_secs = set(overrides.get("disabledSections") or [])
    disabled_items = set(overrides.get("disabledItems") or [])

    # Order sections according to preset.sectionOrder if specified
    sec_order = overrides.get("sectionOrder")
    if isinstance(sec_order, list) and sec_order:
        order_idx = {sid: i for i, sid in enumerate(sec_order)}
        sections_raw.sort(key=lambda s: order_idx.get(s.get("id", ""), 999))

    resolved_sections: list[dict[str, Any]] = []
    for sec in sections_raw:
        if not sec.get("enabled", True) or sec.get("id") in disabled_secs:
            continue
        active_items = [
            it for it in (sec.get("items") or [])
            if it.get("enabled", True) and it.get("id") not in disabled_items
        ]
        if not active_items:
            continue
        sec_copy = copy.deepcopy(sec)
        sec_copy["items"] = active_items
        resolved_sections.append(sec_copy)

    visual_override = overrides.get("visualSkills")
    ats_override = overrides.get("atsSkills")
    visual_set = set(visual_override) if isinstance(visual_override, list) else None
    ats_set = set(ats_override) if isinstance(ats_override, list) else None

    resolved_skills: list[dict[str, Any]] = []
    for sk in skills_raw:
        if not sk.get("enabled", True):
            continue
        sk_copy = copy.deepcopy(sk)
        if visual_set is not None:
            sk_copy["showInVisual"] = sk_copy.get("id") in visual_set
        if ats_set is not None:
            sk_copy["showInAts"] = sk_copy.get("id") in ats_set
        resolved_skills.append(sk_copy)

    return {
        "lang": active_lang,
        "presetId": active_preset_id,
        "presetName": (preset or {}).get("name", "Perfil Integral"),
        "personal": personal,
        "photo": photo,
        "qr": qr,
        "layout": layout,
        "sections": resolved_sections,
        "skills": resolved_skills,
    }
