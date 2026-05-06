from __future__ import annotations
import math
from collections import Counter
from dataclasses import dataclass

from app.core.config import settings
from app.models.schemas import ChunkRecord
from app.repositories.sql_repository import SqlRepository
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
    def __init__(self, repository: SqlRepository) -> None:
        self.repository = repository
        self._cache: dict[str, BM25Index] = {}

    def invalidate(self, doc_id: str) -> None:
        self._cache.pop(doc_id, None)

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

    def search(self, doc_id: str, query: str, top_k: int) -> list[tuple[ChunkRecord, float]]:
        # BM25 只在指定 doc_id 的 chunks 中检索，和向量检索保持同样的文档隔离。
        chunks = self.repository.list_chunks(doc_id)
        if not chunks:
            return []

        # BM25 依赖分词结果；中文当前使用轻量 n-gram tokenizer。
        query_terms = self._tokenize(query)
        if not query_terms:
            return []

        # 使用缓存预计算的 BM25 统计量，避免每次检索重复 tokenize 所有 chunk。
        if doc_id not in self._cache:
            self._cache[doc_id] = self._build_index(chunks)
        index = self._cache[doc_id]

        scored: list[tuple[ChunkRecord, float]] = []
        for i, chunk in enumerate(chunks):
            score = self._bm25_score(
                query_terms=query_terms,
                term_freq=Counter(index.tokenized_docs[i]),
                doc_freq=index.doc_freq,
                total_docs=index.total_docs,
                doc_len=index.doc_lengths[i],
                avg_doc_len=max(index.avg_doc_len, 1.0),
            )
            if score > 0:
                scored.append((chunk, score))

        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:top_k]

    def search_doc_ids(self, doc_ids: list[str], query: str, top_k: int) -> list[tuple[ChunkRecord, float]]:
        """Search across a specific set of documents."""
        all_chunks: list[ChunkRecord] = []
        for did in doc_ids:
            all_chunks.extend(self.repository.list_chunks(did))
        if not all_chunks:
            return []

        query_terms = self._tokenize(query)
        if not query_terms:
            return []

        idx = self._build_index(all_chunks)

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

    def search_all(self, query: str, top_k: int) -> list[tuple[ChunkRecord, float]]:
        """Cross-document retrieval: search across all documents' chunks."""
        all_chunks = self.repository.list_all_chunks()
        if not all_chunks:
            return []

        query_terms = self._tokenize(query)
        if not query_terms:
            return []

        idx = self._build_index(all_chunks)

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

    def _bm25_score(
        self,
        query_terms: list[str],
        term_freq: Counter[str],
        doc_freq: Counter[str],
        total_docs: int,
        doc_len: int,
        avg_doc_len: float,
    ) -> float:
        score = 0.0
        for term in query_terms:
            tf = term_freq.get(term, 0)
            if tf <= 0:
                continue

            # idf 越高，说明词越稀有；长度归一化避免长 chunk 因词多而天然占优。
            df = doc_freq.get(term, 0)
            idf = math.log(1 + ((total_docs - df + 0.5) / (df + 0.5)))
            numerator = tf * (settings.bm25_k1 + 1)
            denominator = tf + settings.bm25_k1 * (
                1 - settings.bm25_b + settings.bm25_b * (doc_len / avg_doc_len)
            )
            score += idf * (numerator / max(denominator, 1e-9))
        return score

    def _tokenize(self, text: str) -> list[str]:
        # 单独包一层，方便后续替换成 jieba、pkuseg、HanLP 等更强中文分词器。
        return tokenize_text(text)
