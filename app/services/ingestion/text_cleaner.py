from __future__ import annotations
import re


class TextCleaner:
    def clean(self, text: str) -> str:
        normalized = text.replace("\u3000", " ")
        normalized = re.sub(r"[ \t]+", " ", normalized)
        normalized = re.sub(r"\n{3,}", "\n\n", normalized)
        return normalized.strip()
