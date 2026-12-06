"""Headless Chromium/Edge PDF generation, PyMuPDF metadata post-processing, and telemetry."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
import re
import shutil
import subprocess
import time
import sys
import tempfile
import unicodedata
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import pymupdf


BROWSER_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]


def find_browser() -> str | None:
    for path in BROWSER_CANDIDATES:
        if os.path.exists(path):
            return path
    for cmd in ("msedge", "chrome", "google-chrome", "chromium"):
        found = shutil.which(cmd)
        if found:
            return found
    return None


def _slugify_person_name(full_name: str) -> str:
    norm = unicodedata.normalize("NFKD", full_name or "")
    ascii_str = "".join(ch for ch in norm if not unicodedata.combining(ch))
    words = [re.sub(r"[^a-zA-Z0-9]", "", w) for w in ascii_str.split()]
    words = [w for w in words if w]
    if not words:
        return "Curriculum"
    first = words[0].capitalize()
    if len(words) >= 4:
        surname = words[2].capitalize()
        return f"{first}_{surname}"
    if len(words) >= 2:
        surname = words[1].capitalize()
        return f"{first}_{surname}"
    return first


def build_export_filenames(resolved_cv: dict[str, Any], lang: str | None = None) -> tuple[str, str]:
    personal = resolved_cv.get("personal") or {}
    slug = _slugify_person_name(personal.get("fullName", ""))
    active_lang = (lang or resolved_cv.get("lang") or "es").lower()
    suffix = "_EN" if active_lang == "en" else ""
    return (
        f"CV_01_ATS_{slug}{suffix}.pdf",
        f"CV_02_Visual_{slug}{suffix}.pdf",
    )


def render_url_to_pdf(url: str, out_pdf_path: str | Path, timeout: int = 35) -> Path:
    browser = find_browser()
    if not browser:
        raise RuntimeError(
            "No se encontró Microsoft Edge ni Google Chrome en el equipo para exportar PDFs."
        )

    out_path = Path(out_pdf_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_profile = tempfile.mkdtemp(prefix="cv_studio_edge_")
    try:
        res = None
        # Algunas versiones de Edge/Chrome terminan con codigo 0 sin escribir el PDF
        # (modo headless nuevo, antivirus, carga lenta): reintentar con otros modos
        # y esperar a que el archivo aparezca en disco.
        for mode in ("--headless=new", "--headless=old", "--headless"):
            cmd = [
                browser,
                mode,
                "--disable-gpu",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-extensions",
                "--no-pdf-header-footer",
                "--run-all-compositor-stages-before-draw",
                "--virtual-time-budget=15000",
                f"--user-data-dir={tmp_profile}",
                f"--print-to-pdf={str(out_path)}",
                url,
            ]
            try:
                res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
            except subprocess.TimeoutExpired:
                res = None
            deadline = time.time() + 6
            while time.time() < deadline:
                if out_path.exists() and out_path.stat().st_size > 0:
                    break
                time.sleep(0.3)
            if out_path.exists() and out_path.stat().st_size > 0:
                break
        if not out_path.exists() or out_path.stat().st_size == 0:
            code = res.returncode if res is not None else "timeout"
            detail = ((res.stderr or res.stdout) if res is not None else "")[:300]
            raise RuntimeError(
                f"El motor PDF ({Path(browser).name}) no pudo generar {out_path.name} "
                f"(codigo {code}). Detalle: {detail}"
            )
        return out_path
    finally:
        shutil.rmtree(tmp_profile, ignore_errors=True)


def postprocess_pdf(
    tmp_pdf: str | Path,
    final_pdf: str | Path,
    metadata: dict[str, str],
) -> dict[str, Any]:
    tmp_path = Path(tmp_pdf)
    final_path = Path(final_pdf)
    final_path.parent.mkdir(parents=True, exist_ok=True)

    sibling_tmp = final_path.with_name(f".{final_path.stem}.tmp.pdf")
    if sibling_tmp.exists():
        try:
            sibling_tmp.unlink()
        except OSError:
            pass

    doc = pymupdf.open(str(tmp_path))
    try:
        clean_meta = {
            "title": metadata.get("title", final_path.stem),
            "author": metadata.get("author", ""),
            "subject": metadata.get("subject", "Currículum Vitae"),
            "keywords": metadata.get("keywords", ""),
            "creator": metadata.get("creator", "CV Studio — Acero & Corte Láser"),
        }
        doc.set_metadata(clean_meta)
        doc.save(str(sibling_tmp), garbage=3, deflate=True)
    finally:
        doc.close()

    try:
        os.replace(str(sibling_tmp), str(final_path))
    except PermissionError as exc:
        if sibling_tmp.exists():
            try:
                sibling_tmp.unlink()
            except OSError:
                pass
        raise PermissionError(
            f"El archivo '{final_path.name}' está abierto en otro programa (por ejemplo, un visor PDF o navegador). "
            "Ciérralo e intenta exportar nuevamente."
        ) from exc

    return inspect_pdf_telemetry(final_path)


def inspect_pdf_telemetry(pdf_path: str | Path) -> dict[str, Any]:
    p = Path(pdf_path)
    doc = pymupdf.open(str(p))
    try:
        links: list[str] = []
        fonts: set[str] = set()
        text_chars = 0
        for page in doc:
            text_chars += len(page.get_text().strip())
            for lk in page.get_links():
                uri = lk.get("uri")
                if uri and uri not in links:
                    links.append(uri)
            for ft in page.get_fonts():
                if len(ft) > 3 and ft[3]:
                    fonts.add(str(ft[3]))
        pages = len(doc)
        rect = doc[0].rect if pages > 0 else None
        return {
            "path": str(p),
            "filename": p.name,
            "pages": pages,
            "pageWidthPt": round(rect.width, 1) if rect else 0,
            "pageHeightPt": round(rect.height, 1) if rect else 0,
            "linksCount": len(links),
            "links": links,
            "fonts": sorted(fonts),
            "sizeKb": round(p.stat().st_size / 1024.0, 1),
            "textChars": text_chars,
        }
    finally:
        doc.close()


def _fold_text(text: str) -> str:
    norm = unicodedata.normalize("NFKD", text or "")
    plain = "".join(ch for ch in norm if not unicodedata.combining(ch)).lower()
    plain = re.sub(r"\s+", " ", plain)
    # Un salto de línea después de un guion ("Full-\nStack") no debe alterar
    # la comparación con el texto esperado.
    plain = re.sub(r"-\s+", "-", plain)
    return plain.strip()


def _expected_content_fragments(resolved_cv: dict[str, Any], variant: str) -> list[str]:
    """Textos que sí o sí deben aparecer en el PDF (protección contra recortes)."""
    personal = resolved_cv.get("personal") or {}
    fragments: list[str] = []
    seen: set[str] = set()

    def add(value: Any) -> None:
        text = str(value or "").strip()
        if len(text) < 3 or text in seen:
            return
        seen.add(text)
        fragments.append(text)

    add(personal.get("fullName"))
    add(personal.get("headline"))
    add(personal.get("summary"))

    for sec in resolved_cv.get("sections") or []:
        title = sec.get("atsTitle") if variant == "ats" else sec.get("title")
        add(title or sec.get("title"))
        for item in sec.get("items") or []:
            add(item.get("title"))
            add(item.get("subtitle"))
            for bullet in item.get("bullets") or []:
                add(bullet)

    for skill in resolved_cv.get("skills") or []:
        if skill.get("enabled") is False:
            continue
        if variant == "ats":
            if skill.get("showInAts") is False:
                continue
            add(skill.get("atsName") or skill.get("name"))
        else:
            if skill.get("showInVisual") is False:
                continue
            add(skill.get("name"))
    return fragments


def verify_pdf_content(pdf_path: str | Path, resolved_cv: dict[str, Any], variant: str) -> dict[str, Any]:
    """Comprueba que el texto extraído del PDF contenga el contenido esperado.

    Si el layout midió de menos o una fuente nueva cambió las métricas, el PDF
    se recorta en silencio (``overflow: hidden``). Esta verificación posterior
    lo detecta y lo reporta al usuario al exportar.
    """
    path = Path(pdf_path)
    doc = pymupdf.open(str(path))
    try:
        pages = len(doc)
        text = "\n".join(page.get_text("text") for page in doc)
    finally:
        doc.close()
    folded = _fold_text(text)
    fragments = _expected_content_fragments(resolved_cv, variant)
    missing = [fragment for fragment in fragments if _fold_text(fragment) not in folded]
    return {
        "ok": not missing,
        "variant": variant,
        "checked": len(fragments),
        "missingCount": len(missing),
        "missing": missing[:10],
        "textChars": len(text.strip()),
        "pages": pages,
    }


def _build_pdf_metadata(resolved_cv: dict[str, Any], variant: str) -> dict[str, str]:
    personal = resolved_cv.get("personal") or {}
    full_name = personal.get("fullName", "").strip()
    headline = personal.get("headline", "").strip()
    skills = [s.get("name", "") for s in (resolved_cv.get("skills") or []) if s.get("enabled", True)]
    label = "ATS" if variant == "ats" else "Visual"
    return {
        "title": f"CV {label} - {full_name}" if full_name else f"CV {label}",
        "author": full_name,
        "subject": headline or f"Currículum Vitae ({label})",
        "keywords": ", ".join(skills[:16]),
        "creator": "CV Studio — Acero & Corte Láser",
    }


def open_file_system(path: str | Path) -> None:
    target = str(Path(path).resolve())
    if not os.path.exists(target):
        return
    try:
        if sys.platform.startswith("win"):
            os.startfile(target)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", target])
        else:
            subprocess.Popen(["xdg-open", target])
    except Exception:
        pass


def export_both_pdfs(
    base_url: str,
    resolved_cv: dict[str, Any],
    output_dir: str | Path,
    preset_id: str,
    lang: str,
    open_files: bool = True,
) -> dict[str, Any]:
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ats_name, vis_name = build_export_filenames(resolved_cv, lang=lang)
    ats_final = out_dir / ats_name
    vis_final = out_dir / vis_name

    query = urlencode({"preset": preset_id, "lang": lang})
    base = base_url.rstrip("/")
    ats_url = f"{base}/print/ats?{query}"
    vis_url = f"{base}/print/visual?{query}"

    tmp_dir = Path(tempfile.mkdtemp(prefix="cv_studio_pdf_"))
    try:
        tmp_ats = tmp_dir / "ats_raw.pdf"
        tmp_vis = tmp_dir / "vis_raw.pdf"

        with ThreadPoolExecutor(max_workers=2) as pool:
            fut_ats = pool.submit(render_url_to_pdf, ats_url, tmp_ats)
            fut_vis = pool.submit(render_url_to_pdf, vis_url, tmp_vis)
            fut_ats.result()
            fut_vis.result()

        ats_info = postprocess_pdf(tmp_ats, ats_final, _build_pdf_metadata(resolved_cv, "ats"))
        vis_info = postprocess_pdf(tmp_vis, vis_final, _build_pdf_metadata(resolved_cv, "visual"))
        ats_info["verification"] = verify_pdf_content(ats_final, resolved_cv, "ats")
        vis_info["verification"] = verify_pdf_content(vis_final, resolved_cv, "visual")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    if open_files:
        open_file_system(ats_final)
        open_file_system(vis_final)

    return {
        "ats": ats_info,
        "visual": vis_info,
    }
