from __future__ import annotations
import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
METADATA_DIR = PROJECT_ROOT / "data" / "metadata"

from app.database import SessionLocal, init_db
from app.models.database import DocumentModel, ChunkModel, QALogModel


def migrate():
    init_db()
    session = SessionLocal()

    # migrate documents.json
    docs_path = METADATA_DIR / "documents.json"
    if docs_path.exists():
        docs = json.loads(docs_path.read_text(encoding="utf-8"))
        for item in docs:
            session.merge(DocumentModel(
                doc_id=item["doc_id"],
                file_name=item["file_name"],
                file_path=item["file_path"],
                status=item["status"],
                source_type=item["source_type"],
                page_count=item["page_count"],
                chunk_count=item.get("chunk_count", 0),
            ))
        print(f"Migrated {len(docs)} documents")

    # migrate chunks
    chunks_dir = METADATA_DIR / "chunks"
    if chunks_dir.exists():
        count = 0
        for f in sorted(chunks_dir.glob("*.json")):
            chunks = json.loads(f.read_text(encoding="utf-8"))
            for item in chunks:
                session.add(ChunkModel(
                    chunk_id=item["chunk_id"],
                    doc_id=item["doc_id"],
                    page=item["page"],
                    text=item["text"],
                    token_count=item["token_count"],
                    section_title=item.get("section_title", ""),
                    heading_path=json.dumps(item.get("heading_path", []), ensure_ascii=False),
                ))
                count += 1
        print(f"Migrated {count} chunks")

    # migrate qa_logs.json
    logs_path = METADATA_DIR / "qa_logs.json"
    if logs_path.exists():
        logs = json.loads(logs_path.read_text(encoding="utf-8"))
        for item in logs:
            session.add(QALogModel(
                log_id=item["log_id"],
                doc_id=item["doc_id"],
                question=item["question"],
                rewritten_question=item.get("rewritten_question", ""),
                answer=item.get("answer", ""),
                confidence=item.get("confidence", 0.0),
                refused=1 if item.get("refused") else 0,
                refusal_reason=item.get("refusal_reason"),
                answer_mode=item.get("answer_mode", "grounded"),
                latency_ms=item.get("latency_ms", 0),
                created_at=item.get("created_at", ""),
                full_record=json.dumps(item, ensure_ascii=False, default=str),
            ))
        print(f"Migrated {len(logs)} QA logs")

    session.commit()
    session.close()
    print("Migration complete!")


if __name__ == "__main__":
    migrate()
