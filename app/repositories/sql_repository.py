from __future__ import annotations
import json
from pathlib import Path

from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.database import DocumentModel, ChunkModel, QALogModel
from app.models.schemas import ChunkRecord, DocumentRecord, QALogRecord

MAX_QA_LOG_ROWS = 2000


class SqlRepository:
    def __init__(self, metadata_dir: Path) -> None:
        self.metadata_dir = metadata_dir
        self.metadata_dir.mkdir(parents=True, exist_ok=True)

    def save_document(self, record: DocumentRecord) -> None:
        session = SessionLocal()
        try:
            model = DocumentModel(
                doc_id=record.doc_id,
                file_name=record.file_name,
                file_path=record.file_path,
                status=record.status,
                source_type=record.source_type,
                page_count=record.page_count,
                chunk_count=record.chunk_count,
            )
            session.merge(model)
            session.commit()
        finally:
            session.close()

    def list_documents(self) -> list[DocumentRecord]:
        session = SessionLocal()
        try:
            rows = session.query(DocumentModel).order_by(DocumentModel.created_at.desc()).all()
            return [
                DocumentRecord(
                    doc_id=r.doc_id,
                    file_name=r.file_name,
                    file_path=r.file_path,
                    status=r.status,
                    source_type=r.source_type,
                    page_count=r.page_count,
                    chunk_count=r.chunk_count,
                )
                for r in rows
            ]
        finally:
            session.close()

    def get_document(self, doc_id: str) -> DocumentRecord | None:
        session = SessionLocal()
        try:
            r = session.query(DocumentModel).filter(DocumentModel.doc_id == doc_id).first()
            if not r:
                return None
            return DocumentRecord(
                doc_id=r.doc_id,
                file_name=r.file_name,
                file_path=r.file_path,
                status=r.status,
                source_type=r.source_type,
                page_count=r.page_count,
                chunk_count=r.chunk_count,
            )
        finally:
            session.close()

    def save_chunks(self, doc_id: str, chunks: list[ChunkRecord]) -> None:
        session = SessionLocal()
        try:
            session.query(ChunkModel).filter(ChunkModel.doc_id == doc_id).delete()
            for chunk in chunks:
                session.add(ChunkModel(
                    chunk_id=chunk.chunk_id,
                    doc_id=chunk.doc_id,
                    page=chunk.page,
                    text=chunk.text,
                    token_count=chunk.token_count,
                    section_title=chunk.section_title or "",
                    heading_path=json.dumps(chunk.heading_path, ensure_ascii=False),
                    parent_chunk_id=chunk.parent_chunk_id or "",
                ))
            session.commit()
        finally:
            session.close()

    def get_chunk(self, chunk_id: str) -> ChunkRecord | None:
        """按 chunk_id 查询单个 chunk（用于 small-to-big 的 parent expansion）。"""
        session = SessionLocal()
        try:
            r = session.query(ChunkModel).filter(ChunkModel.chunk_id == chunk_id).first()
            if not r:
                return None
            return ChunkRecord(
                chunk_id=r.chunk_id,
                doc_id=r.doc_id,
                file_name="",
                page=r.page,
                text=r.text,
                token_count=r.token_count,
                section_title=r.section_title or "",
                heading_path=json.loads(r.heading_path) if r.heading_path else [],
                parent_chunk_id=r.parent_chunk_id or "",
            )
        finally:
            session.close()

    def list_chunks(self, doc_id: str) -> list[ChunkRecord]:
        session = SessionLocal()
        try:
            rows = session.query(ChunkModel).filter(ChunkModel.doc_id == doc_id).all()
            return [
                ChunkRecord(
                    chunk_id=r.chunk_id,
                    doc_id=r.doc_id,
                    file_name="",
                    page=r.page,
                    text=r.text,
                    token_count=r.token_count,
                    section_title=r.section_title or "",
                    heading_path=json.loads(r.heading_path) if r.heading_path else [],
                    parent_chunk_id=r.parent_chunk_id or "",
                )
                for r in rows
            ]
        finally:
            session.close()

    def list_all_chunks(self) -> list[ChunkRecord]:
        """Cross-document retrieval: return chunks from all documents."""
        session = SessionLocal()
        try:
            rows = session.query(ChunkModel).all()
            return [
                ChunkRecord(
                    chunk_id=r.chunk_id,
                    doc_id=r.doc_id,
                    file_name="",
                    page=r.page,
                    text=r.text,
                    token_count=r.token_count,
                    section_title=r.section_title or "",
                    heading_path=json.loads(r.heading_path) if r.heading_path else [],
                    parent_chunk_id=r.parent_chunk_id or "",
                )
                for r in rows
            ]
        finally:
            session.close()

    def get_chunks_by_ids(self, chunk_ids: list[str]) -> list[ChunkRecord]:
        """批量按 chunk_id 查询（用于 parent expansion）。"""
        if not chunk_ids:
            return []
        session = SessionLocal()
        try:
            rows = session.query(ChunkModel).filter(ChunkModel.chunk_id.in_(chunk_ids)).all()
            chunk_map: dict[str, ChunkRecord] = {}
            for r in rows:
                chunk_map[r.chunk_id] = ChunkRecord(
                    chunk_id=r.chunk_id,
                    doc_id=r.doc_id,
                    file_name="",
                    page=r.page,
                    text=r.text,
                    token_count=r.token_count,
                    section_title=r.section_title or "",
                    heading_path=json.loads(r.heading_path) if r.heading_path else [],
                    parent_chunk_id=r.parent_chunk_id or "",
                )
            return [chunk_map[cid] for cid in chunk_ids if cid in chunk_map]
        finally:
            session.close()

    def save_qa_log(self, log: QALogRecord) -> None:
        session = SessionLocal()
        try:
            session.add(QALogModel(
                log_id=log.log_id,
                doc_id=log.doc_id,
                question=log.question,
                rewritten_question=log.rewritten_question or "",
                answer=log.answer,
                confidence=log.confidence,
                refused=1 if log.refused else 0,
                refusal_reason=log.refusal_reason,
                answer_mode=log.answer_mode,
                latency_ms=log.latency_ms,
                created_at=log.created_at,
                full_record=json.dumps(log.model_dump(), ensure_ascii=False, default=str),
            ))
            session.commit()
            self._trim_qa_logs(session)
        finally:
            session.close()

    def list_qa_logs(self, limit: int | None = None) -> list[QALogRecord]:
        session = SessionLocal()
        try:
            query = session.query(QALogModel).order_by(QALogModel.id.desc())
            if limit is not None and limit > 0:
                query = query.limit(limit)
            rows = query.all()
            result: list[QALogRecord] = []
            for r in reversed(rows):
                data = json.loads(r.full_record)
                result.append(QALogRecord.model_validate(data))
            return result
        finally:
            session.close()

    def _trim_qa_logs(self, session: Session) -> None:
        count = session.query(QALogModel).count()
        if count > MAX_QA_LOG_ROWS:
            subq = session.query(QALogModel.id).order_by(QALogModel.id.desc()).limit(MAX_QA_LOG_ROWS).subquery()
            session.query(QALogModel).filter(QALogModel.id.notin_(subq)).delete(synchronize_session=False)
            session.commit()
