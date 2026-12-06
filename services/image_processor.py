"""Photo inspection, EXIF normalization, framing/cropping, and upload handling."""

from __future__ import annotations

import base64
import io
import os
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

from services.storage import ASSETS_DIR

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
NAVY_BG_RGBA = (30, 41, 59, 255)


def inspect_photo(path: str | Path | None) -> dict[str, Any]:
    if not path:
        return {
            "exists": False,
            "filename": "",
            "width": 0,
            "height": 0,
            "sizeKb": 0.0,
            "lowResWarning": False,
        }
    p = Path(path)
    if not p.exists() or not p.is_file():
        return {
            "exists": False,
            "filename": p.name,
            "width": 0,
            "height": 0,
            "sizeKb": 0.0,
            "lowResWarning": False,
        }
    size_kb = round(p.stat().st_size / 1024.0, 1)
    with Image.open(p) as im_raw:
        im = ImageOps.exif_transpose(im_raw)
        w, h = im.size
    return {
        "exists": True,
        "filename": p.name,
        "width": int(w),
        "height": int(h),
        "sizeKb": size_kb,
        "lowResWarning": (min(w, h) < 400 or size_kb < 20.0),
    }


def _normalize_image(im_raw: Image.Image) -> Image.Image:
    im = ImageOps.exif_transpose(im_raw)
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        rgba = im.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, NAVY_BG_RGBA)
        return Image.alpha_composite(bg, rgba).convert("RGB")
    return im.convert("RGB")


def save_uploaded_photo(
    file_bytes: bytes,
    filename: str = "foto.jpg",
    assets_dir: str | Path = ASSETS_DIR,
) -> dict[str, Any]:
    assets_path = Path(assets_dir)
    assets_path.mkdir(parents=True, exist_ok=True)

    ext = Path(filename or "foto.jpg").suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError(f"Formato de imagen no soportado ({ext}). Usa JPG, PNG o WebP.")

    target_path = assets_path / "foto.jpg"
    with Image.open(io.BytesIO(file_bytes)) as im_raw:
        im_rgb = _normalize_image(im_raw)
        im_rgb.save(target_path, format="JPEG", quality=95)

    return inspect_photo(target_path)


def render_cropped_data_uri(
    photo_cfg: dict[str, Any] | None,
    assets_dir: str | Path = ASSETS_DIR,
) -> str | None:
    cfg = photo_cfg or {}
    if not cfg.get("enabled", True):
        return None

    assets_path = Path(assets_dir)
    safe_name = os.path.basename(cfg.get("filename") or "foto.jpg")
    candidate = assets_path / safe_name
    if not candidate.exists():
        fallback = assets_path / "foto.jpg"
        if not fallback.exists():
            return None
        candidate = fallback

    zoom = max(1.0, min(2.5, float(cfg.get("zoom", 1.0))))
    offset_x = max(-50.0, min(50.0, float(cfg.get("offsetX", 0.0)))) / 50.0
    offset_y = max(-50.0, min(50.0, float(cfg.get("offsetY", 0.0)))) / 50.0

    with Image.open(candidate) as im_raw:
        im = _normalize_image(im_raw)
        w, h = im.size
        base_side = min(w, h)
        crop_side = max(16, min(base_side, int(round(base_side / zoom))))

        max_shift_x = max(0.0, (w - crop_side) / 2.0)
        max_shift_y = max(0.0, (h - crop_side) / 2.0)

        left = int(round((w - crop_side) / 2.0 + offset_x * max_shift_x))
        top = int(round((h - crop_side) / 2.0 + offset_y * max_shift_y))

        left = max(0, min(w - crop_side, left))
        top = max(0, min(h - crop_side, top))

        resample = getattr(Image, "Resampling", Image).LANCZOS
        im_cropped = im.crop((left, top, left + crop_side, top + crop_side)).resize((600, 600), resample)

        buf = io.BytesIO()
        im_cropped.save(buf, format="JPEG", quality=94)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/jpeg;base64,{b64}"
