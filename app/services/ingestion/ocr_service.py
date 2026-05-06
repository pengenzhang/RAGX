from __future__ import annotations
from io import BytesIO
from typing import Any

import numpy as np
from PIL import Image

from app.core.config import settings

try:
    from paddleocr import PaddleOCR
except ImportError:  # pragma: no cover - optional dependency at runtime
    PaddleOCR = None


class OCRService:
    def __init__(self) -> None:
        self._engine: PaddleOCR | None = None

    @property
    def available(self) -> bool:
        return PaddleOCR is not None

    def extract_page_text(self, page: Any) -> str:
        if not self.available:
            return ""

        if self._engine is None:
            self._engine = PaddleOCR(lang=settings.ocr_language, use_doc_orientation_classify=False)

        import fitz

        pixmap = page.get_pixmap(matrix=fitz.Matrix(2.0, 2.0), alpha=False)
        image = Image.open(BytesIO(pixmap.tobytes("png"))).convert("RGB")
        image_array = np.array(image)
        result = self._engine.predict(image_array)
        return self._flatten_result(result)

    def _flatten_result(self, result: Any) -> str:
        texts: list[str] = []

        def walk(value: Any) -> None:
            if isinstance(value, str):
                stripped = value.strip()
                if stripped:
                    texts.append(stripped)
                return
            if isinstance(value, dict):
                for item in value.values():
                    walk(item)
                return
            if isinstance(value, (list, tuple)):
                for item in value:
                    walk(item)

        walk(result)

        deduplicated: list[str] = []
        for item in texts:
            if item not in deduplicated:
                deduplicated.append(item)
        return "\n".join(deduplicated)
