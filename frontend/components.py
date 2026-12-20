from __future__ import annotations

import io

from PIL import Image, ImageDraw

THRESHOLD = 0.85


def draw_boxes(png: bytes, provenance: dict, confidence: dict, only: str | None = None, page: int = 0) -> Image.Image:
    """Overlay provenance boxes on the page image. Green = confident, orange = borderline, red = low confidence."""
    img = Image.open(io.BytesIO(png)).convert("RGB")
    draw = ImageDraw.Draw(img, "RGBA")
    w, h = img.size
    for field, boxes in provenance.items():
        if only and field != only:
            continue
        conf = confidence.get(field, 0.0)
        rgb = (34, 160, 80) if conf >= THRESHOLD else (230, 140, 20) if conf >= 0.6 else (210, 40, 40)
        for b in boxes:
            if b["page"] != page:
                continue
            xy = (b["x0"] * w - 2, b["y0"] * h - 2, b["x1"] * w + 2, b["y1"] * h + 2)
            draw.rectangle(xy, outline=rgb + (255,), fill=rgb + (45,), width=2)
            draw.text((xy[0], max(xy[1] - 11, 0)), f"{field} {conf:.2f}", fill=rgb + (255,))
    return img
