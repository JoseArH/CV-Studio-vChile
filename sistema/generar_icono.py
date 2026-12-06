"""Genera el icono moderno de CV Studio (multi-resolución .ico + PNG para la ventana/favicon)."""

from __future__ import annotations

import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent


def _lerp(a: float, b: float, t: float) -> int:
    return int(round(a + (b - a) * max(0.0, min(1.0, t))))


def build_icon(size: int = 1024) -> Image.Image:
    # 1. Base transparente + squircle moderno
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    pad = int(size * 0.055)
    box = [pad, pad, size - pad, size - pad]
    radius = int((size - 2 * pad) * 0.24)

    # Gradiente diagonal profundo (Obsidian -> Deep Indigo -> Petrol Cyan)
    grad = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    px = grad.load()
    c1 = (11, 18, 36)     # #0b1224
    c2 = (18, 41, 78)     # #12294e
    c3 = (14, 116, 144)   # #0e7490
    for y in range(size):
        for x in range(size):
            t = (x * 0.58 + y * 0.42) / size
            if t < 0.55:
                k = t / 0.55
                r, g, b = _lerp(c1[0], c2[0], k), _lerp(c1[1], c2[1], k), _lerp(c1[2], c2[2], k)
            else:
                k = (t - 0.55) / 0.45
                r, g, b = _lerp(c2[0], c3[0], k), _lerp(c2[1], c3[1], k), _lerp(c2[2], c3[2], k)
            px[x, y] = (r, g, b, 255)

    # Brillo radial sutil en la esquina superior derecha
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gx, gy = int(size * 0.78), int(size * 0.22)
    gr = int(size * 0.42)
    gd.ellipse([gx - gr, gy - gr, gx + gr, gy + gr], fill=(56, 189, 248, 95))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=int(size * 0.11)))
    grad = Image.alpha_composite(grad, glow)

    # Máscara redondeada
    mask = Image.new("L", (size, size), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle(box, radius=radius, fill=255)
    img.paste(grad, (0, 0), mask)

    # Borde vítreo interior sutil
    border_layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bd = ImageDraw.Draw(border_layer)
    bd.rounded_rectangle(
        [pad + 3, pad + 3, size - pad - 3, size - pad - 3],
        radius=radius - 3,
        outline=(255, 255, 255, 42),
        width=max(2, int(size * 0.008)),
    )
    img = Image.alpha_composite(img, border_layer)

    # 2. Tarjeta de CV minimalista (efecto hoja flotante con sombra suave)
    card_w = int(size * 0.49)
    card_h = int(size * 0.61)
    cx1 = int((size - card_w) * 0.47)
    cy1 = int((size - card_h) * 0.50)
    cx2, cy2 = cx1 + card_w, cy1 + card_h
    card_r = int(size * 0.055)

    shadow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle(
        [cx1 + int(size * 0.012), cy1 + int(size * 0.026), cx2 + int(size * 0.012), cy2 + int(size * 0.026)],
        radius=card_r,
        fill=(2, 6, 23, 125),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=int(size * 0.028)))
    img = Image.alpha_composite(img, shadow)

    # Tarjeta secundaria sutil detrás (sensación de doble formato ATS + Visual)
    back_card = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bcd = ImageDraw.Draw(back_card)
    off = int(size * 0.042)
    bcd.rounded_rectangle(
        [cx1 + off, cy1 - int(off * 0.55), cx2 + off, cy2 - int(off * 0.55)],
        radius=card_r,
        fill=(255, 255, 255, 34),
        outline=(255, 255, 255, 62),
        width=max(2, int(size * 0.006)),
    )
    img = Image.alpha_composite(img, back_card)

    # Tarjeta principal blanca limpia
    card = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    cd = ImageDraw.Draw(card)
    cd.rounded_rectangle([cx1, cy1, cx2, cy2], radius=card_r, fill=(248, 250, 252, 250))

    # Franja superior de acento en la tarjeta
    inner_pad = int(card_w * 0.13)
    av_d = int(card_w * 0.24)
    av_x1 = cx1 + inner_pad
    av_y1 = cy1 + int(card_h * 0.12)
    cd.ellipse([av_x1, av_y1, av_x1 + av_d, av_y1 + av_d], fill=(14, 165, 233, 255))
    # Silueta minimalista de persona dentro del avatar
    head_r = int(av_d * 0.19)
    hcx = av_x1 + av_d // 2
    hcy = av_y1 + int(av_d * 0.38)
    cd.ellipse([hcx - head_r, hcy - head_r, hcx + head_r, hcy + head_r], fill=(248, 250, 252, 255))
    sh_w = int(av_d * 0.52)
    sh_h = int(av_d * 0.32)
    cd.rounded_rectangle(
        [hcx - sh_w // 2, hcy + head_r + int(av_d * 0.05), hcx + sh_w // 2, hcy + head_r + sh_h],
        radius=int(sh_h * 0.5),
        fill=(248, 250, 252, 255),
    )

    # Líneas de encabezado junto al avatar
    tx1 = av_x1 + av_d + int(card_w * 0.08)
    tx2 = cx2 - inner_pad
    bar_h1 = int(card_h * 0.052)
    bar_h2 = int(card_h * 0.036)
    cd.rounded_rectangle([tx1, av_y1 + int(av_d * 0.14), tx2, av_y1 + int(av_d * 0.14) + bar_h1], radius=bar_h1 // 2, fill=(15, 23, 42, 230))
    cd.rounded_rectangle([tx1, av_y1 + int(av_d * 0.56), tx1 + int((tx2 - tx1) * 0.68), av_y1 + int(av_d * 0.56) + bar_h2], radius=bar_h2 // 2, fill=(100, 116, 139, 175))

    # Líneas de contenido del CV
    ly = av_y1 + av_d + int(card_h * 0.11)
    line_h = int(card_h * 0.042)
    gap = int(card_h * 0.085)
    widths = [1.0, 0.86, 0.94, 0.62]
    for i, frac in enumerate(widths):
        lx1 = cx1 + inner_pad
        lx2 = lx1 + int((card_w - 2 * inner_pad) * frac)
        col = (30, 41, 59, 195) if i == 0 else (148, 163, 184, 185)
        cd.rounded_rectangle([lx1, ly + i * gap, lx2, ly + i * gap + line_h], radius=line_h // 2, fill=col)

    img = Image.alpha_composite(img, card)

    # 3. Insignia circular moderna (Cyan -> Teal) con estrella/sparkle en esquina inferior derecha
    badge_d = int(size * 0.255)
    bx2 = cx2 + int(size * 0.065)
    by2 = cy2 + int(size * 0.035)
    bx1, by1 = bx2 - badge_d, by2 - badge_d

    bshadow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bsd = ImageDraw.Draw(bshadow)
    bsd.ellipse([bx1, by1 + int(size * 0.014), bx2, by2 + int(size * 0.014)], fill=(2, 6, 23, 130))
    bshadow = bshadow.filter(ImageFilter.GaussianBlur(radius=int(size * 0.018)))
    img = Image.alpha_composite(img, bshadow)

    badge = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bdraw = ImageDraw.Draw(badge)
    bdraw.ellipse([bx1, by1, bx2, by2], fill=(6, 182, 212, 255), outline=(248, 250, 252, 240), width=max(3, int(size * 0.014)))

    # Check moderno y limpio dentro de la insignia
    bcx = (bx1 + bx2) / 2
    bcy = (by1 + by2) / 2
    s = badge_d * 0.22
    pts = [
        (bcx - s * 0.95, bcy + s * 0.05),
        (bcx - s * 0.22, bcy + s * 0.78),
        (bcx + s * 1.05, bcy - s * 0.68),
    ]
    bdraw.line(pts, fill=(255, 255, 255, 255), width=max(4, int(badge_d * 0.135)), joint="curve")
    # Extremos redondeados del check
    r_cap = max(2, int(badge_d * 0.067))
    for px_c, py_c in pts:
        bdraw.ellipse([px_c - r_cap, py_c - r_cap, px_c + r_cap, py_c + r_cap], fill=(255, 255, 255, 255))

    img = Image.alpha_composite(img, badge)
    return img


def main() -> None:
    master = build_icon(1024)
    ico_path = ROOT / "sistema" / "cv_studio.ico"
    png_dir = ROOT / "static" / "img"
    png_dir.mkdir(parents=True, exist_ok=True)
    png_path = png_dir / "cv_studio_icon.png"

    master.resize((256, 256), Image.Resampling.LANCZOS).save(png_path, format="PNG")
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    master.save(ico_path, format="ICO", sizes=sizes)
    print(f"Icono generado: {ico_path} y {png_path}")


if __name__ == "__main__":
    main()
