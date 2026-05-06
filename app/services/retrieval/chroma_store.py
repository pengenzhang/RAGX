from __future__ import annotations
import logging
from typing import Any

import chromadb

from app.core.config import settings
from app.models.schemas import ChunkRecord
from app.repositories.sql_repository import SqlRepository
from app.services.retrieval.embedding_service import EmbeddingService


class ChromaVectorStore:
    def __init__(self, repository: SqlRepository, embedding_service: EmbeddingService) -> None:
        self.repository = repository
        self.embedding_service = embedding_service
        self._logger = logging.getLogger(__name__)
        try:
            # 优先使用持久化 Chroma，索引会保存在 data/chroma，服务重启后仍可复用。
            self.client = chromadb.PersistentClient(path=str(settings.chroma_dir.resolve()))
            self.storage_mode = "persistent"
        except Exception as exc:
            # 如果本地 Chroma 目录被锁或损坏，退回内存模式，保证服务仍能启动演示。
            self.client = chromadb.Client()
            self.storage_mode = "memory"
            self._logger.warning(
                "Failed to initialize persistent Chroma store; using in-memory mode instead: %s",
                exc,
            )
        self.collection = self.client.get_or_create_collection(name=settings.chroma_collection_name)

    def index_document(self, doc_id: str, chunks: list[ChunkRecord]) -> None:
        if not chunks:
            return

        # 重复入库同一个 doc_id 前先删旧索引，避免向量库里残留过期 chunk。
        self._delete_document(doc_id)
        ids = [chunk.chunk_id for chunk in chunks]
        documents = [chunk.text for chunk in chunks]
        embeddings = self.embedding_service.embed_texts(documents)
        # metadata 负责可追溯性：检索命中后能知道来自哪个文档、哪一页。
        metadatas = [
            {
                "doc_id": chunk.doc_id,
                "file_name": chunk.file_name,
                "page": chunk.page,
                "token_count": chunk.token_count,
                "section_title": chunk.section_title or "",
                "parent_chunk_id": chunk.parent_chunk_id or "",
            }
            for chunk in chunks
        ]
        self.collection.add(ids=ids, documents=documents, embeddings=embeddings, metadatas=metadatas)

    def search(self, doc_id: str, query: str, top_k: int) -> list[tuple[ChunkRecord, float]]:
        # where={"doc_id": doc_id} 是多文档隔离，防止检索串到其他文档。
        result = self.collection.query(
            query_embeddings=[self.embedding_service.embed_query(query)],
            n_results=top_k,
            where={"doc_id": doc_id},
        )
        ids = result.get("ids", [[]])[0]
        distances = result.get("distances", [[]])[0]
        if not ids:
            return []

        # Chroma 返回的是 id 和距离；完整 chunk 文本仍以 repository 中的 ChunkRecord 为准。
        chunks_by_id = {chunk.chunk_id: chunk for chunk in self.repository.list_chunks(doc_id)}
        scored_results: list[tuple[ChunkRecord, float]] = []
        for chunk_id, distance in zip(ids, distances):
            chunk = chunks_by_id.get(chunk_id)
            if not chunk:
                continue
            score = self._distance_to_score(distance)
            scored_results.append((chunk, score))

        scored_results.sort(key=lambda item: item[1], reverse=True)
        return scored_results

    def search_all(self, query: str, top_k: int) -> list[tuple[ChunkRecord, float]]:
        """Cross-document retrieval: no doc_id filter."""
        result = self.collection.query(
            query_embeddings=[self.embedding_service.embed_query(query)],
            n_results=top_k,
        )
        ids = result.get("ids", [[]])[0]
        distances = result.get("distances", [[]])[0]
        if not ids:
            return []

        # Collect doc_ids from metadata, then load chunks for those docs
        metadatas = result.get("metadatas", [[]])[0]
        doc_ids = set()
        for meta in metadatas:
            if meta and "doc_id" in meta:
                doc_ids.add(meta["doc_id"])

        all_chunks: dict[str, ChunkRecord] = {}
        for did in doc_ids:
            for chunk in self.repository.list_chunks(did):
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

    def search_doc_ids(self, doc_ids: list[str], query: str, top_k: int) -> list[tuple[ChunkRecord, float]]:
        """Search across a specific set of documents by doc_id list."""
        result = self.collection.query(
            query_embeddings=[self.embedding_service.embed_query(query)],
            n_results=top_k,
            where={"doc_id": {"$in": doc_ids}},
        )
        ids = result.get("ids", [[]])[0]
        distances = result.get("distances", [[]])[0]
        if not ids:
            return []

        all_chunks: dict[str, ChunkRecord] = {}
        for did in doc_ids:
            for chunk in self.repository.list_chunks(did):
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

    def _delete_document(self, doc_id: str) -> None:
        # Chroma 删除需要先按 metadata 查到 ids，再按 ids 删除。
        existing = self.collection.get(where={"doc_id": doc_id})
        ids = existing.get("ids", [])
        if ids:
            self.collection.delete(ids=ids)

    def _distance_to_score(self, distance: Any) -> float:
        # Chroma 返回的是距离，距离越小越相似；这里转换成越大越好的 score。
        try:
            numeric = float(distance)
        except (TypeError, ValueError):
            return 0.0
        return round(1.0 / (1.0 + numeric), 4)
