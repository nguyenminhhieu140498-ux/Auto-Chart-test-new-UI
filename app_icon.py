"""Generate clean cross-platform app icons (.png, .ico, .icns) for installers & UI."""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw


def render_app_icon_image(size: int = 1024) -> Image.Image:
    """Render a crisp modern cosmetic-charting app icon at the given resolution."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = int(size * 0.06)
    radius = int(size * 0.22)
    # Deep royal-indigo rounded square background with subtle inner glow
    draw.rounded_rectangle(
        [pad, pad, size - pad, size - pad],
        radius=radius,
        fill=(22, 46, 88, 255),
        outline=(59, 130, 246, 255),
        width=max(2, size // 64),
    )

    inner = int(size * 0.14)
    card_bottom = int(size * 0.86)
    draw.rounded_rectangle(
        [inner, inner, size - inner, card_bottom],
        radius=int(size * 0.10),
        fill=(248, 250, 252, 255),
    )

    # Shaded tolerance band (multi-spec steps)
    left = int(size * 0.20)
    right = int(size * 0.80)
    mid1 = int(size * 0.38)
    mid2 = int(size * 0.62)

    band_rgba = (56, 189, 248, 55)
    draw.rectangle([left, int(size * 0.34), mid1, int(size * 0.68)], fill=band_rgba)
    draw.rectangle([mid1, int(size * 0.26), mid2, int(size * 0.74)], fill=band_rgba)
    draw.rectangle([mid2, int(size * 0.34), right, int(size * 0.68)], fill=band_rgba)

    # Stepped USL / LSL red lines
    lw_spec = max(3, size // 80)
    red = (220, 38, 38, 255)
    usl_pts = [
        (left, int(size * 0.34)), (mid1, int(size * 0.34)),
        (mid1, int(size * 0.26)), (mid2, int(size * 0.26)),
        (mid2, int(size * 0.34)), (right, int(size * 0.34)),
    ]
    lsl_pts = [
        (left, int(size * 0.68)), (mid1, int(size * 0.68)),
        (mid1, int(size * 0.74)), (mid2, int(size * 0.74)),
        (mid2, int(size * 0.68)), (right, int(size * 0.68)),
    ]
    draw.line(usl_pts, fill=red, width=lw_spec, joint="curve")
    draw.line(lsl_pts, fill=red, width=lw_spec, joint="curve")

    # Green target center line
    green = (22, 163, 74, 255)
    draw.line(
        [(left, int(size * 0.51)), (right, int(size * 0.51))],
        fill=green,
        width=max(2, size // 96),
    )

    # Smooth blue measurement curve (Pass)
    blue = (37, 99, 235, 255)
    pass_pts = [
        (left, int(size * 0.55)),
        (int(size * 0.30), int(size * 0.46)),
        (int(size * 0.42), int(size * 0.52)),
        (int(size * 0.52), int(size * 0.43)),
        (int(size * 0.65), int(size * 0.56)),
        (right, int(size * 0.48)),
    ]
    draw.line(pass_pts, fill=blue, width=max(4, size // 44), joint="curve")

    # Highlighted peak node
    dot_r = max(4, size // 36)
    px, py = int(size * 0.52), int(size * 0.43)
    draw.ellipse([px - dot_r, py - dot_r, px + dot_r, py + dot_r], fill=blue, outline=(255, 255, 255, 255), width=max(2, size // 128))
    return img


def ensure_app_icons(assets_dir: Path) -> dict[str, Path]:
    """Generate icon.png, icon.ico, and (on macOS) icon.icns inside assets_dir."""
    assets_dir.mkdir(parents=True, exist_ok=True)
    png_path = assets_dir / "app_icon.png"
    ico_path = assets_dir / "app_icon.ico"
    icns_path = assets_dir / "app_icon.icns"

    base = render_app_icon_image(1024)
    base.save(png_path, format="PNG")
    base.save(
        ico_path,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    base.save(
        icns_path,
        format="ICNS",
        sizes=[(16, 16), (32, 32), (64, 64), (128, 128), (256, 256), (512, 512), (1024, 1024)],
    )

    return {"png": png_path, "ico": ico_path, "icns": icns_path}


if __name__ == "__main__":
    out = ensure_app_icons(Path(__file__).resolve().parent / "assets")
    print("Generated icons:", out)
