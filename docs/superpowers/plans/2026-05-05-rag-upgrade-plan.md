# RAGX 系统升级实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 完成 BM25 持久化缓存、SQLite+SQLAlchemy 持久化层、跨文档检索、Redis 缓存 4 项升级

**Architecture:** 每项独立可交付，按 1→2→3→4 顺序实现。后两项依赖前两项但不冲突。

**Tech Stack:** SQLAlchemy 2.x + SQLite, redis-py, pytest

---

## File Structure

### 新增文件
| 文件 | 职责 |
|------|------|
| `app/models/database.py` | SQLAlchemy ORM 模型（DocumentModel / ChunkModel / QALogModel）|
| `app/database.py` | 引擎创建、SessionLocal、get_db |
| `app/repositories/sql_repository.py` | SqlRepository（替代 JsonRepository 的同接口实现）|
| `app/services/cache/__init__.py` | 空包 |
| `app/services/cache/redis_client.py` | RedisCache 类 |
| `scripts/migrate_json_to_sqlite.py` | 一次性迁移脚本：JSON → SQLite |

### 修改文件
| 文件 | 改动 |
|------|------|
| `app/services/retrieval/bm25_store.py` | 加 `_cache` + `invalidate()` + search 查缓存 |
| `app/services/ingestion/ingestion_service.py` | 入库后调 invalidate BM25/Redis |
| `app/core/config.py` | 新增 `DATABASE_URL`、`REDIS_URL` |
| `requirements.txt` | 新增 `sqlalchemy`、`redis` |
| `app/services/dependencies.py` | 替换 repository 实现 + 可选注入 RedisCache |
| `app/services/retrieval/chroma_store.py` | 新增 `search_all()` |
| `app/services/retrieval/hybrid_retriever.py` | 新增 `search_all/search_debug_all` + 可选 Redis 缓存 |
| `app/models/schemas.py` | `AskRequest.doc_id` 改为 `str \| None` |
| `app/services/generation/qa_service.py` | 无 doc_id 时走跨文档分支 |
| `app/api/routes/qa.py` | 接口层 doc_id 可选 |
| `app/main.py` | 启动时建表 |

---

### Task 1: BM25 持久化缓存

**Files:**
- Modify: `app/services/retrieval/bm25_store.py:1-83`
- Modify: `app/services/ingestion/ingestion_service.py:96-101`

- [ ] **Step 1: 给 BM25Retriever 加缓存和 invalidate 方法**

在 `bm25_store.py` 顶部加 `BM25Index` dataclass，`BM25Retriever.__init__` 加 `_cache` 字典，加 `invalidate()` 方法，改 `search()` 先用缓存。

```python
from __future__ import annotations
import math
from collections import Counter
from dataclasses import dataclass, field

from app.core.config import settings
from app.models.schemas import ChunkRecord
from app.repositories.json_repository import JsonRepository
from app.services.retrieval.tokenizer import tokenize_text


@dataclass
class BM25Index:
    """预计算的 BM25 统计量。"""
    tokenized_docs: list[list[str]]
    doc_lengths: list[int]
    avg_doc_len: float
    doc_freq: Counter[str]
    total_docs: int


class BM25Retriever:
    def __init__(self, repository: JsonRepository) -> None:
        self.repository = repository
        self._cache: dict[str, BM25Index] = {}

    def invalidate(self, doc_id: str) -> None:
        self._cache.pop(doc_id, None)

    def search(self, doc_id: str, query: str, top_k: int) -> list[tuple[ChunkRecord, float]]:
        chunks = self.repository.list_chunks(doc_id)
        if not chunks:
            return []

        query_terms = self._tokenize(query)
        if not query_terms:
            return []

        # 从缓存读取或构建 BM25 统计
        idx = self._cache.get(doc_id)
        if idx is None:
            idx = self._build_index(chunks)
            self._cache[doc_id] = idx

        scored: list[tuple[ChunkRecord, float]] = []
        for i, chunk in enumerate(chunks):
            score = self._bm25_score(
                query_terms=query_terms,
                term_freq=Counter(idx.tokenized_docs[i]),
                doc_freq=idx.doc_freq,
                total_docs=idx.total_docs,
                doc_len=idx.doc_lengths[i],
                avg_doc_len=max(idx.avg_doc_len, 1.0),
            )
            if score > 0:
                scored.append((chunk, score))

        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:top_k]

    def _build_index(self, chunks: list[ChunkRecord]) -> BM25Index:
        tokenized_docs = [self._tokenize(chunk.text) for chunk in chunks]
        doc_lengths = [len(tokens) for tokens in tokenized_docs]
        avg_doc_len = sum(doc_lengths) / len(doc_lengths) if doc_lengths else 1.0
        doc_freq: Counter[str] = Counter()
        for tokens in tokenized_docs:
            doc_freq.update(set(tokens))
        return BM25Index(
            tokenized_docs=tokenized_docs,
            doc_lengths=doc_lengths,
            avg_doc_len=avg_doc_len,
            doc_freq=doc_freq,
            total_docs=len(chunks),
        )

    # _bm25_score, _tokenize unchanged from existing code
```
保留现有的 `_bm25_score()` 和 `_tokenize()` 方法不变。

- [ ] **Step 2: IngestionService 入库后调 invalidate**

在 [ingestion_service.py:96](app/services/ingestion/ingestion_service.py) 的 `repository.save_chunks()` 和 `vector_store.index_document()` 后面加一行：

```python
# Task 1: BM25缓存 - 入库后调用
import sys
sys.modules[__name__].bm25_retriever = None  # 实际通过 dependencies 注入

# 实际修改 ingest_upload 末尾，在 return 前加：
# if hasattr(self, 'bm25_retriever') and self.bm25_retriever:
#     self.bm25_retriever.invalidate(doc_id)
```

但更好的方式：在 `IngestionService` 构造时接收 `bm25_retriever` 参数：

```python
class IngestionService:
    def __init__(
        self,
        repository: JsonRepository,
        vector_store: ChromaVectorStore,
        pdf_parser: PDFParser,
        text_parser: TextParser,
        text_cleaner: TextCleaner,
        chunker: Chunker,
        structured_chunker: StructuredChunker | None = None,
        bm25_retriever: BM25Retriever | None = None,
        cache_service: RedisCache | None = None,
    ) -> None:
        self.repository = repository
        self.vector_store = vector_store
        self.pdf_parser = pdf_parser
        self.text_parser = text_parser
        self.text_cleaner = text_cleaner
        self.chunker = chunker
        self.structured_chunker = structured_chunker
        self.bm25_retriever = bm25_retriever
        self.cache_service = cache_service

    async def ingest_upload(self, file: UploadFile) -> DocumentRecord:
        # ... existing code ...

        # 入库完成后，通知下游缓存失效
        if self.bm25_retriever:
            self.bm25_retriever.invalidate(doc_id)

        return document
```

在 [dependencies.py](app/services/dependencies.py) 中传入：
```python
ingestion_service = IngestionService(
    repository=repository,
    vector_store=vector_store,
    pdf_parser=pdf_parser,
    text_parser=text_parser,
    text_cleaner=text_cleaner,
    chunker=chunker,
    structured_chunker=structured_chunker,
    bm25_retriever=bm25_retriever,  # 新增
)
```

- [ ] **Step 3: 验证**

```bash
# 启动服务
python run.py

# 上传文档 → 入库 → 提问
curl -X POST http://localhost:8000/api/v1/qa/ask \
  -H "Content-Type: application/json" \
  -d '{"doc_id":"doc_6404657041c6","question":"抗战精神的内涵是什么"}'
```
观察第二次提问是否更快（BM25 命中缓存）。

---

### Task 2: SQLite + SQLAlchemy 持久化层

**Files:**
- Create: `app/models/database.py`
- Create: `app/database.py`
- Create: `app/repositories/sql_repository.py`
- Create: `scripts/migrate_json_to_sqlite.py`
- Modify: `app/core/config.py:42-47`
- Modify: `app/services/dependencies.py:22-25`
- Modify: `app/main.py:8-17`
- Modify: `requirements.txt`

- [ ] **Step 1: 创建 SQLAlchemy ORM 模型**

```python
# app/models/database.py
from __future__ import annotations
from datetime import datetime, timezone

from sqlalchemy import Column, String, Integer, Float, DateTime, ForeignKey, create_engine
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
    heading_path = Column(String, default="[]")  # JSON 数组


class QALogModel(Base):
    __tablename__ = "qa_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    log_id = Column(String, unique=True, nullable=False)
    doc_id = Column(String, nullable=False)
    question = Column(String, nullable=False)
    rewritten_question = Column(String, default="")
    answer = Column(String, nullable=False)
    confidence = Column(Float, default=0.0)
    refused = Column(Integer, default=0)
    refusal_reason = Column(String, nullable=True)
    answer_mode = Column(String, default="grounded")
    latency_ms = Column(Integer, default=0)
    created_at = Column(String, nullable=False)
    full_record = Column(String, nullable=False)  # 完整 QALogRecord JSON
```

- [ ] **Step 2: 创建 engine 和数据库工具函数**

```python
# app/database.py
from __future__ import annotations
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.models.database import Base


engine = create_engine(
    settings.database_url,
    connect_args={"check_same_thread": False},  # SQLite 多线程
    pool_pre_ping=True,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False)


def init_db() -> None:
    """启动时调用，创建所有表。"""
    Base.metadata.create_all(bind=engine)


def get_db():
    """FastAPI 依赖注入用。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
```

- [ ] **Step 3: 在 config.py 加 DATABASE_URL**

```python
# app/core/config.py 中新增
database_url: str = Field(default="sqlite:///./data/metadata/ragx.db", alias="DATABASE_URL")
```

- [ ] **Step 4: 实现 SqlRepository**

```python
# app/repositories/sql_repository.py
from __future__ import annotations
import json
from pathlib import Path
from typing import Any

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
            # 先删旧 chunks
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
                ))
            session.commit()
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
                )
                for r in rows
            ]
        finally:
            session.close()

    def list_all_chunks(self) -> list[ChunkRecord]:
        """跨文档检索时用：返回所有文档的 chunks。"""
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
                )
                for r in rows
            ]
        finally:
            session.close()

    def _chunk_record_from_row(self, r: ChunkModel) -> ChunkRecord:
        return ChunkRecord(
            chunk_id=r.chunk_id,
            doc_id=r.doc_id,
            file_name="",
            page=r.page,
            text=r.text,
            token_count=r.token_count,
            section_title=r.section_title or "",
            heading_path=json.loads(r.heading_path) if r.heading_path else [],
        )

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
            # 日志滚动：超过 MAX_QA_LOG_ROWS 行时删最旧记录
            self._trim_qa_logs(session)
        finally:
            session.close()

    def list_qa_logs(self, limit: int | None = None) -> list[QALogRecord]:
        session = SessionLocal()
        try:
            query = session.query(QALogModel).order_by(QALogModel.id.desc())
            if limit and limit > 0:
                query = query.limit(limit)
            rows = query.all()
            result: list[QALogRecord] = []
            for r in reversed(rows):  # 恢复正序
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
```

- [ ] **Step 5: 替换 dependencies.py 中的 JsonRepository → SqlRepository**

```python
# app/services/dependencies.py:22-25
# 把：
# repository = JsonRepository(settings.metadata_dir)
# 换成：
from app.database import init_db
init_db()  # 确保表已创建
from app.repositories.sql_repository import SqlRepository
repository = SqlRepository(settings.metadata_dir)
```

- [ ] **Step 6: 在 main.py 启动时建表**

```python
# app/main.py:8-17 中 create_app 函数加 init_db() 调用
from app.database import init_db

def create_app() -> FastAPI:
    init_db()  # 启动时创建 SQLite 表
    app = FastAPI(...)
    ...
```

- [ ] **Step 7: 安装依赖**

```bash
pip install sqlalchemy
```

- [ ] **Step 8: 创建迁移脚本（一次性使用）**

```python
# scripts/migrate_json_to_sqlite.py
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

    # 迁移 documents.json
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

    # 迁移 chunks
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

    # 迁移 qa_logs.json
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
```

- [ ] **Step 9: 验证**

```bash
python scripts/migrate_json_to_sqlite.py
# 启动服务
python run.py
# 测试文档列表
curl http://localhost:8000/api/v1/documents
# 测试问答
curl -X POST http://localhost:8000/api/v1/qa/ask \
  -H "Content-Type: application/json" \
  -d '{"doc_id":"doc_6404657041c6","question":"抗战精神的内涵是什么"}'
```

---

### Task 3: 跨文档检索

**Files:**
- Modify: `app/models/schemas.py:125-128`
- Modify: `app/services/retrieval/chroma_store.py:54-77`
- Modify: `app/services/retrieval/bm25_store.py`
- Modify: `app/services/retrieval/hybrid_retriever.py:18-77`
- Modify: `app/services/generation/qa_service.py:45-96`
- Modify: `app/api/routes/qa.py:10-19`

- [ ] **Step 1: AskRequest 加可选 doc_id**

```python
# app/models/schemas.py:125-128
class AskRequest(BaseModel):
    doc_id: str | None = Field(default=None, description="文档ID，不传则跨文档检索")
    question: str = Field(min_length=2)
```

- [ ] **Step 2: ChromaVectorStore 加 search_all**

```python
# app/services/retrieval/chroma_store.py
def search_all(self, query: str, top_k: int) -> list[tuple[ChunkRecord, float]]:
    """跨文档检索：不限 doc_id。"""
    result = self.collection.query(
        query_embeddings=[self.embedding_service.embed_query(query)],
        n_results=top_k,
    )
    ids = result.get("ids", [[]])[0]
    distances = result.get("distances", [[]])[0]
    if not ids:
        return []

    # 收集所有涉及的 doc_id
    metadatas = result.get("metadatas", [[]])[0]
    doc_ids = set()
    for meta in metadatas:
        if meta and "doc_id" in meta:
            doc_ids.add(meta["doc_id"])

    # 从各自文档加载 chunks
    from app.repositories.json_repository import JsonRepository
    from app.core.config import settings
    repo = JsonRepository(settings.metadata_dir)
    all_chunks: dict[str, ChunkRecord] = {}
    for did in doc_ids:
        for chunk in repo.list_chunks(did):
            all_chunks[chunk.chunk_id] = chunk

    scored_results: list[tuple[ChunkRecord, float]] = []
    for chunk_id, distance in zip(ids, distances):
        chunk = all_chunks.get(chunk_id)
        if not chunk:
            continue
        score = self._distance_to_score(distance)
        scored_results.append((chunk, score))

    scored_results.sort(key=lambda item: item[1], reverse=True)
    return scored_results
```

- [ ] **Step 3: BM25Retriever 加 search_all**

```python
# app/services/retrieval/bm25_store.py
def search_all(self, query: str, top_k: int) -> list[tuple[ChunkRecord, float]]:
    """跨文档检索：在所有文档的 chunks 上检索。"""
    from app.repositories.json_repository import JsonRepository
    from app.core.config import settings
    repo = JsonRepository(settings.metadata_dir)

    all_chunks: list[ChunkRecord] = []
    for doc in repo.list_documents():
        all_chunks.extend(repo.list_chunks(doc.doc_id))

    if not all_chunks:
        return []

    query_terms = self._tokenize(query)
    if not query_terms:
        return []

    idx = BM25Index(
        tokenized_docs=[self._tokenize(c.text) for c in all_chunks],
        doc_lengths=[len(self._tokenize(c.text)) for c in all_chunks],
        avg_doc_len=0.0,
        doc_freq=Counter(),
        total_docs=len(all_chunks),
    )
    idx.avg_doc_len = sum(idx.doc_lengths) / len(idx.doc_lengths)
    for tokens in idx.tokenized_docs:
        idx.doc_freq.update(set(tokens))

    scored: list[tuple[ChunkRecord, float]] = []
    for i, chunk in enumerate(all_chunks):
        score = self._bm25_score(
            query_terms=query_terms,
            term_freq=Counter(idx.tokenized_docs[i]),
            doc_freq=idx.doc_freq,
            total_docs=idx.total_docs,
            doc_len=idx.doc_lengths[i],
            avg_doc_len=max(idx.avg_doc_len, 1.0),
        )
        if score > 0:
            scored.append((chunk, score))

    scored.sort(key=lambda item: item[1], reverse=True)
    return scored[:top_k]
```

- [ ] **Step 4: HybridRetriever 加 search_all 方法**

```python
# app/services/retrieval/hybrid_retriever.py
def search_all(
    self,
    query: str,
    top_k: int,
    vector_weight: float | None = None,
    bm25_weight: float | None = None,
) -> list[tuple[ChunkRecord, float]]:
    return self.search_debug_all(query, top_k, vector_weight, bm25_weight).merged

def search_debug_all(
    self,
    query: str,
    top_k: int,
    vector_weight: float | None = None,
    bm25_weight: float | None = None,
) -> HybridSearchDebug:
    vw = vector_weight if vector_weight is not None else settings.hybrid_vector_weight
    bw = bm25_weight if bm25_weight is not None else settings.hybrid_bm25_weight
    candidate_k = max(settings.hybrid_candidate_k, top_k)

    vector_results = self.vector_store.search_all(query, candidate_k)
    bm25_results = self.bm25_retriever.search_all(query, candidate_k)

    vector_raw_scores = {chunk.chunk_id: score for chunk, score in vector_results}
    bm25_raw_scores = {chunk.chunk_id: score for chunk, score in bm25_results}

    chunks: dict[str, ChunkRecord] = {}
    for chunk, _ in vector_results:
        chunks[chunk.chunk_id] = chunk
    for chunk, _ in bm25_results:
        chunks[chunk.chunk_id] = chunk

    if settings.hybrid_fusion_method == "rrf":
        fused_scores = self._rrf_fuse(vector_results, bm25_results)
    else:
        fused_scores = self._weighted_fuse(vector_results, bm25_results, vw, bw)

    merged = [
        (chunks[chunk_id], score)
        for chunk_id, score in fused_scores.items()
        if score > 0
    ]
    merged.sort(key=lambda item: item[1], reverse=True)
    merged = merged[:top_k]

    return HybridSearchDebug(
        merged=merged,
        vector_scores=vector_raw_scores,
        bm25_scores=bm25_raw_scores,
        fused_scores=fused_scores,
    )
```

- [ ] **Step 5: qa_service 加无 doc_id 分支**

在 [qa_service.py:61-95](app/services/generation/qa_service.py)，`answer_question()` 签名改为 `doc_id: str | None`：

```python
def answer_question(self, doc_id: str | None, question: str) -> AskResponse:
    response, log = self.answer_question_debug(doc_id, question)
    self.repository.save_qa_log(log)
    return response
```

在 `answer_question_debug()` 中，紧接 rewrite 和 route 之后，混合检索前加分支：

```python
# 3. 混合检索
retrieval_started = perf_counter()
if doc_id:
    hybrid_debug = self.hybrid_retriever.search_debug(
        doc_id, rewritten_question, candidate_k,
        vector_weight=route_trace.vector_weight if route_trace.vector_weight > 0 else None,
        bm25_weight=route_trace.bm25_weight if route_trace.bm25_weight > 0 else None,
    )
else:
    hybrid_debug = self.hybrid_retriever.search_debug_all(
        rewritten_question, candidate_k,
        vector_weight=route_trace.vector_weight if route_trace.vector_weight > 0 else None,
        bm25_weight=route_trace.bm25_weight if route_trace.bm25_weight > 0 else None,
    )
retrieval_ms = int((perf_counter() - retrieval_started) * 1000)
```

同样，route 中的 `doc_id` 也要处理——当前 route 在 retrieval 之前：

```python
# 2. Query Router
route_result = self.query_router.route(rewritten_question)
# ... 检查 doc_id 存在性（只在 doc_id 不为 None 时检查文档是否存在）
if doc_id:
    document = self.repository.get_document(doc_id)
    if not document:
        # 返回 404 由 API 层处理；这里抛异常由上层 catch
        raise ValueError(f"Document {doc_id} not found")
```

实际上 better way: 把文档存在性检查放在 API 路由层（`qa.py`），只在有 `doc_id` 时校验。

- [ ] **Step 6: API 路由层处理可选 doc_id**

```python
# app/api/routes/qa.py:10-19
@router.post("/ask", response_model=AskResponse)
def ask_question(payload: AskRequest) -> AskResponse:
    if payload.doc_id:
        document = repository.get_document(payload.doc_id)
        if not document:
            raise HTTPException(status_code=404, detail="Document not found.")
        if document.status != "indexed":
            raise HTTPException(status_code=409, detail="Document is not ready for question answering.")

    return qa_service.answer_question(payload.doc_id, payload.question)
```

- [ ] **Step 7: 验证**

```bash
# 有 doc_id 的单文档问答（和之前一样）
curl -X POST http://localhost:8000/api/v1/qa/ask \
  -H "Content-Type: application/json" \
  -d '{"doc_id":"doc_6404657041c6","question":"抗战精神的内涵是什么"}'

# 无 doc_id 的跨文档问答
curl -X POST http://localhost:8000/api/v1/qa/ask \
  -H "Content-Type: application/json" \
  -d '{"question":"BERT模型的核心机制是什么"}'
```

---

### Task 4: Redis 缓存

**Files:**
- Create: `app/services/cache/__init__.py`（空）
- Create: `app/services/cache/redis_client.py`
- Modify: `app/services/retrieval/hybrid_retriever.py:18-24`
- Modify: `app/services/ingestion/ingestion_service.py:18-35`
- Modify: `app/services/dependencies.py:28-35`
- Modify: `app/core/config.py`
- Modify: `requirements.txt`

- [ ] **Step 1: 空包**

```python
# app/services/cache/__init__.py
```

- [ ] **Step 2: RedisCache 类**

```python
# app/services/cache/redis_client.py
from __future__ import annotations
import hashlib
import json
from typing import Any, Callable

from app.core.config import settings


class RedisCache:
    """可选缓存层：有 Redis 时加速检索，没有时透明降级。"""

    def __init__(self, redis_url: str = "") -> None:
        self._client: Any = None
        self._enabled = False
        if redis_url:
            try:
                import redis
                self._client = redis.from_url(redis_url, decode_responses=True)
                self._client.ping()  # 验证连接
                self._enabled = True
            except Exception:
                self._enabled = False

    @property
    def enabled(self) -> bool:
        return self._enabled

    def get_or_compute(self, key_prefix: str, ttl: int, compute_fn: Callable[[], Any]) -> Any:
        if not self._enabled:
            return compute_fn()

        cache_key = self._make_key(key_prefix)
        cached = self._client.get(cache_key)
        if cached is not None:
            try:
                return json.loads(cached)
            except (json.JSONDecodeError, TypeError):
                pass

        result = compute_fn()
        try:
            self._client.setex(cache_key, ttl, json.dumps(result, ensure_ascii=False, default=str))
        except Exception:
            pass
        return result

    def invalidate_doc(self, doc_id: str) -> None:
        if not self._enabled:
            return
        try:
            for key in self._client.scan_iter(f"retrieve:*{doc_id}*"):
                self._client.delete(key)
        except Exception:
            pass

    def _make_key(self, prefix: str) -> str:
        return f"retrieve:{hashlib.md5(prefix.encode()).hexdigest()}"
```

- [ ] **Step 3: config.py 加 REDIS_URL**

```python
# app/core/config.py
redis_url: str = Field(default="", alias="REDIS_URL")
```

- [ ] **Step 4: HybridRetriever 可选缓存注入**

```python
# app/services/retrieval/hybrid_retriever.py
class HybridRetriever:
    def __init__(self, vector_store: ChromaVectorStore, bm25_retriever: BM25Retriever,
                 cache: RedisCache | None = None) -> None:
        self.vector_store = vector_store
        self.bm25_retriever = bm25_retriever
        self._cache = cache

    def search(
        self,
        doc_id: str,
        query: str,
        top_k: int,
        vector_weight: float | None = None,
        bm25_weight: float | None = None,
    ) -> list[tuple[ChunkRecord, float]]:
        if self._cache and self._cache.enabled:
            key = f"{doc_id}:{query}:{top_k}:{vector_weight}:{bm25_weight}"
            return self._cache.get_or_compute(key, ttl=300, compute_fn=lambda: self.search_debug(doc_id, query, top_k, vector_weight, bm25_weight).merged)
        return self.search_debug(doc_id, query, top_k, vector_weight, bm25_weight).merged
```

- [ ] **Step 5: dependencies.py 注入**

```python
# app/services/dependencies.py
from app.services.cache.redis_client import RedisCache

cache_service = RedisCache(settings.redis_url)

hybrid_retriever = HybridRetriever(
    vector_store=vector_store,
    bm25_retriever=bm25_retriever,
    cache=cache_service,
)

ingestion_service = IngestionService(
    repository=repository,
    vector_store=vector_store,
    pdf_parser=pdf_parser,
    text_parser=text_parser,
    text_cleaner=text_cleaner,
    chunker=chunker,
    structured_chunker=structured_chunker,
    bm25_retriever=bm25_retriever,
    cache_service=cache_service,
)
```

- [ ] **Step 6: IngestionService 入库后 invalidate Redis**

```python
# app/services/ingestion/ingestion_service.py
# 在 ingest_upload 末尾，invalidate BM25 之后：
if self.cache_service:
    self.cache_service.invalidate_doc(doc_id)
```

- [ ] **Step 7: Redis 安装和验证**

```bash
pip install redis
# 确认 Redis Server 已运行（或 Docker: docker run -d -p 6379:6379 redis:7-alpine）
# 设置环境变量
export REDIS_URL=redis://localhost:6379/0
python run.py
```

---

## 执行顺序和测试验证

```
Task 1 (BM25 缓存) → 跑 eval 确认输出一致
  ↓
Task 2 (SQLite) → 迁移数据 → 跑同样的 QA 对比返回一致
  ↓
Task 3 (跨文档) → curl 测试有/无 doc_id 两种模式
  ↓
Task 4 (Redis) → 开/关 Redis 分别测响应时间
```

每项完成后均可独立测试。
