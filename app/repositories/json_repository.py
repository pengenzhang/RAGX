from __future__ import annotations
import json
from pathlib import Path

from app.models.schemas import ChunkRecord, DocumentRecord, QALogRecord


class JsonRepository:
    def __init__(self, metadata_dir: Path) -> None:
        self.metadata_dir = metadata_dir
        self.documents_path = metadata_dir / "documents.json"
        self.qa_logs_path = metadata_dir / "qa_logs.json"
        self.chunks_dir = metadata_dir / "chunks"
        self.metadata_dir.mkdir(parents=True, exist_ok=True)
        self.chunks_dir.mkdir(parents=True, exist_ok=True)
        if not self.documents_path.exists():
            self.documents_path.write_text("[]", encoding="utf-8")
        if not self.qa_logs_path.exists():
            self.qa_logs_path.write_text("[]", encoding="utf-8")

    def save_document(self, record: DocumentRecord) -> None:
        documents = self._load_documents()
        documents = [item for item in documents if item.doc_id != record.doc_id]
        documents.append(record)
        self._write_documents(documents)

    def list_documents(self) -> list[DocumentRecord]:
        return self._load_documents()

    def get_document(self, doc_id: str) -> DocumentRecord | None:
        for document in self._load_documents():
            if document.doc_id == doc_id:
                return document
        return None

    def save_chunks(self, doc_id: str, chunks: list[ChunkRecord]) -> None:
        chunks_path = self.chunks_dir / f"{doc_id}.json"
        payload = [chunk.model_dump() for chunk in chunks]
        chunks_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def list_chunks(self, doc_id: str) -> list[ChunkRecord]:
        chunks_path = self.chunks_dir / f"{doc_id}.json"
        if not chunks_path.exists():
            return []
        data = json.loads(chunks_path.read_text(encoding="utf-8"))
        return [ChunkRecord.model_validate(item) for item in data]

    def save_qa_log(self, log: QALogRecord) -> None:
        logs = self._load_qa_logs()
        logs.append(log)
        payload = [item.model_dump() for item in logs]
        self.qa_logs_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def list_qa_logs(self, limit: int | None = None) -> list[QALogRecord]:
        logs = self._load_qa_logs()
        if limit is None or limit <= 0:
            return logs
        return logs[-limit:]

    def _load_documents(self) -> list[DocumentRecord]:
        data = json.loads(self.documents_path.read_text(encoding="utf-8"))
        return [DocumentRecord.model_validate(item) for item in data]

    def _write_documents(self, documents: list[DocumentRecord]) -> None:
        payload = [document.model_dump() for document in documents]
        self.documents_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _load_qa_logs(self) -> list[QALogRecord]:
        data = json.loads(self.qa_logs_path.read_text(encoding="utf-8"))
        return [QALogRecord.model_validate(item) for item in data]
