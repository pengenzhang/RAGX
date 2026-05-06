from __future__ import annotations
from datetime import datetime, timezone

from sqlalchemy import Column, String, Integer, Float, DateTime, ForeignKey
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


class DocumentModel(Base):
    __tablename__ = "documents"

    doc_id = Column(String, primary_key=True)
    file_name = Column(String, nullable=False)
    file_path = Column(String, nullable=False)
    status = Column(String, nullable=False, default="indexed")
    source_type = Column(String, nullable=False)
    page_count = Column(Integer, nullable=False)
    chunk_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class ChunkModel(Base):
    __tablename__ = "chunks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    chunk_id = Column(String, unique=True, nullable=False)
    doc_id = Column(String, ForeignKey("documents.doc_id"), nullable=False)
    page = Column(Integer, nullable=False)
    text = Column(String, nullable=False)
    token_count = Column(Integer, nullable=False)
    section_title = Column(String, default="")
    heading_path = Column(String, default="[]")  # JSON array stored as string
    parent_chunk_id = Column(String, default="")


class QALogModel(Base):
    __tablename__ = "qa_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    log_id = Column(String, unique=True, nullable=False)
    doc_id = Column(String, nullable=True)
    question = Column(String, nullable=False)
    rewritten_question = Column(String, default="")
    answer = Column(String, nullable=False)
    confidence = Column(Float, default=0.0)
    refused = Column(Integer, default=0)
    refusal_reason = Column(String, nullable=True)
    answer_mode = Column(String, default="grounded")
    latency_ms = Column(Integer, default=0)
    created_at = Column(String, nullable=False)
    full_record = Column(String, nullable=False)  # full QALogRecord JSON
