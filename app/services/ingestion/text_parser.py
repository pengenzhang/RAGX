from __future__ import annotations
from pathlib import Path

try:
    from docx import Document
except ImportError:  # pragma: no cover - optional dependency at runtime
    Document = None


class TextParser:
    def extract_pages(self, file_path: Path) -> tuple[list[dict[str, int | str]], str]:
        suffix = file_path.suffix.lower()
        if suffix in {".txt", ".md"}:
            text = self._read_text(file_path)
            return [{"page": 1, "text": text}], "text_file"

        if suffix == ".docx":
            if Document is None:
                raise ValueError("DOCX support requires python-docx. Please install requirements first.")
            text = self._read_docx(file_path)
            return [{"page": 1, "text": text}], "docx_text"

        raise ValueError(f"Unsupported text format: {suffix}")

    def _read_text(self, file_path: Path) -> str:
        try:
            return file_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return file_path.read_text(encoding="utf-8", errors="ignore")

    def _read_docx(self, file_path: Path) -> str:
        document = Document(str(file_path))
        paragraphs = [paragraph.text.strip() for paragraph in document.paragraphs if paragraph.text.strip()]
        return "\n".join(paragraphs)
