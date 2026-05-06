from __future__ import annotations
from dataclasses import dataclass

from app.core.config import settings
from app.models.schemas import ChunkRecord
from app.services.cache.redis_client import RedisCache
from app.services.retrieval.bm25_store import BM25Retriever
from app.services.retrieval.chroma_store import ChromaVectorStore


@dataclass
class HybridSearchDebug:
    merged: list[tuple[ChunkRecord, float]]
    vector_scores: dict[str, float]
    bm25_scores: dict[str, float]
    fused_scores: dict[str, float]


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
        compute = lambda: self.search_debug(doc_id, query, top_k, vector_weight, bm25_weight).merged
        if self._cache and self._cache.enabled:
            key_suffix = f"{query}:{top_k}:{vector_weight}:{bm25_weight}"
            return self._cache.get_or_compute(doc_id, key_suffix, ttl=300, compute_fn=compute)
        return compute()

    def search_debug(
        self,
        doc_id: str,
        query: str,
        top_k: int,
        vector_weight: float | None = None,
        bm25_weight: float | None = None,
    ) -> HybridSearchDebug:
        # 允许外部传入权重覆盖（如 Query Router 动态调整），未传时使用配置默认值。
        vw = vector_weight if vector_weight is not None else settings.hybrid_vector_weight
        bw = bm25_weight if bm25_weight is not None else settings.hybrid_bm25_weight

        candidate_k = max(settings.hybrid_candidate_k, top_k)

        vector_results = self.vector_store.search(doc_id, query, candidate_k)
        bm25_results = self.bm25_retriever.search(doc_id, query, candidate_k)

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

    def search_by_doc_ids(
        self,
        doc_ids: list[str],
        query: str,
        top_k: int,
        vector_weight: float | None = None,
        bm25_weight: float | None = None,
    ) -> list[tuple[ChunkRecord, float]]:
        return self.search_debug_doc_ids(doc_ids, query, top_k, vector_weight, bm25_weight).merged

    def search_debug_doc_ids(
        self,
        doc_ids: list[str],
        query: str,
        top_k: int,
        vector_weight: float | None = None,
        bm25_weight: float | None = None,
    ) -> HybridSearchDebug:
        """search across a specific list of doc_ids."""
        vw = vector_weight if vector_weight is not None else settings.hybrid_vector_weight
        bw = bm25_weight if bm25_weight is not None else settings.hybrid_bm25_weight
        candidate_k = max(settings.hybrid_candidate_k, top_k)

        vector_results = self.vector_store.search_doc_ids(doc_ids, query, candidate_k)
        bm25_results = self.bm25_retriever.search_doc_ids(doc_ids, query, candidate_k)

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

    def _weighted_fuse(
        self,
        vector_results: list[tuple[ChunkRecord, float]],
        bm25_results: list[tuple[ChunkRecord, float]],
        vector_weight: float | None = None,
        bm25_weight: float | None = None,
    ) -> dict[str, float]:
        vw = vector_weight if vector_weight is not None else settings.hybrid_vector_weight
        bw = bm25_weight if bm25_weight is not None else settings.hybrid_bm25_weight

        vector_norm = self._normalize_scores(vector_results)
        bm25_norm = self._normalize_scores(bm25_results)

        all_ids = set(vector_norm.keys()) | set(bm25_norm.keys())
        fused: dict[str, float] = {}
        for chunk_id in all_ids:
            score = vw * vector_norm.get(chunk_id, 0.0) + bw * bm25_norm.get(chunk_id, 0.0)
            fused[chunk_id] = round(score, 4)
        return fused

    def _rrf_fuse(
        self,
        vector_results: list[tuple[ChunkRecord, float]],
        bm25_results: list[tuple[ChunkRecord, float]],
    ) -> dict[str, float]:
        k = settings.rrf_k
        vector_rank = {chunk.chunk_id: rank for rank, (chunk, _) in enumerate(vector_results, start=1)}
        bm25_rank = {chunk.chunk_id: rank for rank, (chunk, _) in enumerate(bm25_results, start=1)}

        all_ids = set(vector_rank.keys()) | set(bm25_rank.keys())
        fused: dict[str, float] = {}
        for chunk_id in all_ids:
            score = 0.0
            if chunk_id in vector_rank:
                score += 1.0 / (k + vector_rank[chunk_id])
            if chunk_id in bm25_rank:
                score += 1.0 / (k + bm25_rank[chunk_id])
            fused[chunk_id] = round(score, 4)
        return fused

    def _normalize_scores(self, results: list[tuple[ChunkRecord, float]]) -> dict[str, float]:
        if not results:
            return {}
        max_score = max(score for _, score in results)
        if max_score <= 0:
            return {}
        return {chunk.chunk_id: score / max_score for chunk, score in results}
