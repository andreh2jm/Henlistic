"""Change-gated screenshots so unchanged frames are not sent to the model."""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageDraw, ImageStat

THUMB = (96, 60)
DEFAULT_THRESHOLD = 1.5


def black_out_regions(png_bytes: bytes, regions: list[tuple[int, int, int, int]]) -> bytes:
    """Paint password / secure rectangles black. Regions are x, y, w, h."""
    if not regions:
        return png_bytes
    img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    draw = ImageDraw.Draw(img)
    for x, y, w, h in regions:
        draw.rectangle([x, y, x + max(w, 1), y + max(h, 1)], fill=(0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _thumb(png_bytes: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(png_bytes)).convert("L")
    return img.resize(THUMB, Image.Resampling.BILINEAR)


def diff_score(prev: bytes | None, current: bytes) -> float:
    if prev is None:
        return 255.0
    a = _thumb(prev)
    b = _thumb(current)
    return float(ImageStat.Stat(ImageChops.difference(a, b)).mean[0])


def frame_id(png_bytes: bytes) -> str:
    return hashlib.sha256(png_bytes).hexdigest()[:16]


@dataclass
class ChangeGate:
    threshold: float = DEFAULT_THRESHOLD
    last_png: bytes | None = None
    last_sent: bytes | None = None
    skipped: int = 0
    sent: int = 0

    def consider(self, png_bytes: bytes) -> tuple[bool, float]:
        """Return (should_send, score). First frame always sends."""
        score = diff_score(self.last_png, png_bytes)
        self.last_png = png_bytes
        if self.last_sent is None or score >= self.threshold:
            self.last_sent = png_bytes
            self.sent += 1
            return True, score
        self.skipped += 1
        return False, score
