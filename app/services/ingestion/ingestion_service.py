from __future__ import annotations
from pathlib import Path
from uuid import uuid4

from fastapi import UploadFile

from app.core.config import settings
from app.models.schemas import ChunkRecord, DocumentRecord
from app.repositories.sql_repository import SqlRepository
from app.services.ingestion.chunker import (
    Chunker,
    SentenceChunkResult,
    SentenceChunker,
    StructuredChunk,
    StructuredChunker,
)
from app.services.ingestion.pdf_parser import PDFParser
from app.services.ingestion.text_parser import TextParser
from app.services.ingestion.text_cleaner import TextCleaner
from app.services.cache.redis_client import RedisCache
from app.services.retrieval.bm25_store import BM25Retriever
from app.services.retrieval.chroma_store import ChromaVectorStore


class IngestionService:
    def __init__(
        self,
        repository: SqlRepository,
        vector_store: ChromaVectorStore,
        pdf_parser: PDFParser,
        text_parser: TextParser,
        text_cleaner: TextCleaner,
        chunker: Chunker,
        structured_chunker: StructuredChunker | None = None,
        sentence_chunker: SentenceChunker | None = None,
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
        self.sentence_chunker = sentence_chunker
        self.bm25_retriever = bm25_retriever
        self.cache_service = cache_service

    async def ingest_upload(self, file: UploadFile) -> DocumentRecord:
        # 每次上传生成独立 doc_id，用于隔离不同文档的 chunk、metadata 和向量索引。
        doc_id = f"doc_{uuid4().hex[:12]}"
        file_name = file.filename or f"{doc_id}.pdf"
        file_path = settings.upload_dir / f"{doc_id}_{file_name}"

        # 先把原始文件落盘，后续解析器统一从文件路径读取。
        content = await file.read()
        file_path.write_bytes(content)

        # 根据文件类型选择 PDF 解析/OCR 或普通文本解析。
        pages, source_type = self._extract_pages_by_type(file_path)

        # 保留 page 信息生成 chunk_id，后续引用可以准确映射回来源页码。
        chunks: list[ChunkRecord] = []
        use_structured = settings.structured_chunking and self.structured_chunker is not None
        use_small2big = settings.chunking_mode == "sentence_small2big" and self.sentence_chunker is not None

        for page_item in pages:
            page_number = int(page_item["page"])
            page_text = self.text_cleaner.clean(str(page_item["text"]))
            if not page_text:
                continue

            if use_small2big:
                result = self.sentence_chunker.split(page_text, doc_id, file_name, page_number)
                # minichunks 入向量索引，parent_chunks 只存 SQLite
                for mini_idx, sc in enumerate(result.minichunks, start=1):
                    parent_chunk_id = f"{doc_id}_{page_number}_parent_{mini_idx // 4 + 1}"
                    chunk_id = f"{doc_id}_{page_number}_mini_{mini_idx}"
                    chunks.append(
                        ChunkRecord(
                            chunk_id=chunk_id,
                            doc_id=doc_id,
                            file_name=file_name,
                            page=page_number,
                            text=sc.text,
                            token_count=len(sc.text.split()),
                            parent_chunk_id=parent_chunk_id,
                        )
                    )
                for parent_idx, pc in enumerate(result.parent_chunks, start=1):
                    parent_chunk_id = f"{doc_id}_{page_number}_parent_{parent_idx}"
                    chunks.append(
                        ChunkRecord(
                            chunk_id=parent_chunk_id,
                            doc_id=doc_id,
                            file_name=file_name,
                            page=page_number,
                            text=pc.text,
                            token_count=len(pc.text.split()),
                            parent_chunk_id="",
                        )
                    )

            elif use_structured:
                structured_chunks = self.structured_chunker.split_structured(page_text)
                for index, sc in enumerate(structured_chunks, start=1):
                    chunks.append(
                        ChunkRecord(
                            chunk_id=f"{doc_id}_{page_number}_{index}",
                            doc_id=doc_id,
                            file_name=file_name,
                            page=page_number,
                            text=sc.text,
                            token_count=len(sc.text.split()),
                            section_title=sc.section_title,
                            heading_path=sc.heading_path,
                        )
                    )
            else:
                for index, chunk_text in enumerate(self.chunker.split(page_text), start=1):
                    chunks.append(
                        ChunkRecord(
                            chunk_id=f"{doc_id}_{page_number}_{index}",
                            doc_id=doc_id,
                            file_name=file_name,
                            page=page_number,
                            text=chunk_text,
                            token_count=len(chunk_text.split()),
                        )
                    )

        document = DocumentRecord(
            doc_id=doc_id,
            file_name=file_name,
            file_path=str(Path(file_path).resolve()),
            status="indexed",
            source_type=source_type,
            page_count=len(pages),
            chunk_count=len(chunks),
        )

        # JSON 保存文档和 chunk metadata，ChromaDB 保存向量索引。
        # small2big 模式只索引 minichunk（有 parent_chunk_id 的），parent chunk 只存 SQLite。
        self.repository.save_document(document)
        self.repository.save_chunks(doc_id, chunks)
        if use_small2big:
            mini_chunks = [c for c in chunks if c.parent_chunk_id]
            self.vector_store.index_document(doc_id, mini_chunks)
        else:
            self.vector_store.index_document(doc_id, chunks)

        # 入库完成后通知 BM25 和 Redis 缓存失效
        if self.bm25_retriever:
            self.bm25_retriever.invalidate(doc_id)
        if self.cache_service:
            self.cache_service.invalidate_doc(doc_id)

        return document

    def _extract_pages_by_type(self, file_path: Path) -> tuple[list[dict[str, int | str]], str]:
        suffix = file_path.suffix.lower()
        # PDF 保留页粒度，并在抽不到文本时走 OCR 分支。
        if suffix == ".pdf":
            return self.pdf_parser.extract_pages(file_path)

        # 非 PDF 当前先统一成单页文本，简单稳定，但对 MD/DOCX 结构利用还不充分。
        if suffix in {".txt", ".md", ".docx"}:
            return self.text_parser.extract_pages(file_path)

        raise ValueError(f"Unsupported file format: {suffix}")
