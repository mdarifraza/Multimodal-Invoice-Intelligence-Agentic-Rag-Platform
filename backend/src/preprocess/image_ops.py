"""Scan clean-up (denoise + deskew). Only applied to pages without a native text layer."""
from __future__ import annotations

import numpy as np
from PIL import Image

try:
    import cv2
except Exception:  # noqa: BLE001
    cv2 = None  # type: ignore[assignment]


def estimate_skew(gray: np.ndarray) -> float:
    """Angle in degrees (small) estimated from the minimum-area rectangle of ink pixels."""
    coords = np.column_stack(np.where(gray < 160))
    if len(coords) < 200:
        return 0.0
    angle = cv2.minAreaRect(coords.astype(np.float32))[-1]
    angle = -(90 + angle) if angle < -45 else -angle
    return float(angle) if abs(angle) <= 15 else 0.0


def preprocess_image(img: Image.Image) -> Image.Image:
    if cv2 is None:
        return img
    gray = cv2.cvtColor(np.asarray(img.convert("RGB")), cv2.COLOR_RGB2GRAY)
    gray = cv2.fastNlMeansDenoising(gray, None, h=10)
    angle = estimate_skew(gray)
    if abs(angle) > 0.3:
        h, w = gray.shape
        m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
        gray = cv2.warpAffine(gray, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return Image.fromarray(gray).convert("RGB")


def preprocess_pages(pages):  # noqa: ANN001, ANN201
    for p in pages:
        if len(p.native_words) < 3:        # scan -> clean it up
            p.image = preprocess_image(p.image)
    return pages
