from __future__ import annotations
from pathlib import Path

from app.services.ingestion.ocr_service import OCRService


class PDFParser:
    def __init__(self, ocr_service: OCRService) -> None:
        self.ocr_service = ocr_service

    def extract_pages(self, file_path: Path) -> tuple[list[dict[str, int | str]], str]:
        try:
            import fitz
        except ImportError as exc:
            raise ValueError(
                "PDF parsing is unavailable because PyMuPDF failed to load. "
                "Please fix PyMuPDF installation before uploading PDF files."
            ) from exc

        pages: list[dict[str, int | str]] = []
        source_types: set[str] = set()

        with fitz.open(file_path) as document:
            for index, page in enumerate(document, start=1):
                text = page.get_text("text").strip()
                if not text:
                    text = self.ocr_service.extract_page_text(page)
                    if text:
                        source_types.add("ocr")
                    else:
                        text = (
                            "[OCR placeholder] This page appears to be scanned, but PaddleOCR is not installed "
                            "or did not return text. Install PaddleOCR and paddlepaddle to enable OCR."
                        )
                        source_types.add("ocr_placeholder")
                else:
                    source_types.add("pdf_text")

                pages.append({"page": index, "text": text})

        if source_types == {"pdf_text"}:
            source_type = "pdf_text"
        elif source_types == {"ocr"}:
            source_type = "ocr"
        elif "pdf_text" in source_types and "ocr" in source_types:
            source_type = "mixed"
        elif "ocr_placeholder" in source_types and "pdf_text" not in source_types:
            source_type = "ocr_placeholder"
        else:
            source_type = "mixed"

        return pages, source_type
