from __future__ import annotations
import logging
from dataclasses import dataclass

from app.core.config import settings
from app.models.schemas import ChunkRecord
from app.services.retrieval.tokenizer import tokenize_text


@dataclass
class RerankDebug:
    reranked: list[tuple[ChunkRecord, float]]
    coverage_scores: dict[str, float]
    base_scores: dict[str, float]
    final_scores: dict[str, float]
    rerank_mode: str = "rule"


class Reranker:
    def __init__(self) -> None:
        self._logger = logging.getLogger(__name__)
        self._bge_model = None
        if settings.rerank_mode == "bge":
            self._init_bge()

    def _init_bge(self) -> None:
        try:
            from FlagEmbedding import FlagReranker  # type: ignore[import-untyped]

            self._bge_model = FlagReranker(
                settings.bge_reranker_model,
                use_fp16=True,
            )
            self._logger.info(
                "BGE reranker loaded: %s",
                settings.bge_reranker_model,
            )
        except ImportError:
            self._logger.warning(
                "FlagEmbedding not installed. Install with: pip install FlagEmbedding\n"
                "Falling back to rule-based reranker.",
            )
        except Exception as exc:
            self._logger.warning(
                "Failed to load BGE reranker (%s): %s",
                settings.bge_reranker_model,
                exc,
            )

    def rerank(
        self,
        query: str,
        candidates: list[tuple[ChunkRecord, float]],
        top_k: int,
    ) -> list[tuple[ChunkRecord, float]]:
        return self.rerank_debug(query, candidates, top_k).reranked

    def rerank_debug(
        self,
        query: str,
        candidates: list[tuple[ChunkRecord, float]],
        top_k: int,
    ) -> RerankDebug:
        if not candidates:
            return RerankDebug(
                reranked=[], coverage_scores={}, base_scores={}, final_scores={}, rerank_mode="rule",
            )

        base_scores = {chunk.chunk_id: score for chunk, score in candidates}

        if not settings.rerank_enabled:
            kept = candidates[:top_k]
            return RerankDebug(
                reranked=kept,
                coverage_scores={},
                base_scores=base_scores,
                final_scores={chunk.chunk_id: score for chunk, score in kept},
                rerank_mode="disabled",
            )

        # 尝试 BGE 精排，失败时回退规则 rerank
        if self._bge_model is not None and settings.rerank_mode == "bge":
            try:
                return self._bge_rerank(query, candidates, top_k, base_scores)
            except Exception as exc:
                self._logger.warning("BGE rerank failed, falling back to rule rerank: %s", exc)

        return self._rule_rerank(query, candidates, top_k, base_scores)

    def _bge_rerank(
        self,
        query: str,
        candidates: list[tuple[ChunkRecord, float]],
        top_k: int,
        base_scores: dict[str, float],
    ) -> RerankDebug:
        pairs = [[query, chunk.text] for chunk, _ in candidates]
        bge_scores = self._bge_model.compute_score(pairs)

        if isinstance(bge_scores, (list, tuple)):
            bge_scores_list = list(bge_scores)
        else:
            bge_scores_list = [bge_scores]

        reranked: list[tuple[ChunkRecord, float]] = []
        for (chunk, _), bge_score in zip(candidates, bge_scores_list):
            score = round(float(bge_score), 4)
            reranked.append((chunk, score))

        reranked.sort(key=lambda item: item[1], reverse=True)
        reranked = reranked[:top_k]

        final_scores = {chunk.chunk_id: score for chunk, score in reranked}

        return RerankDebug(
            reranked=reranked,
            coverage_scores={},
            base_scores=base_scores,
            final_scores=final_scores,
            rerank_mode="bge",
        )

    def _rule_rerank(
        self,
        query: str,
        candidates: list[tuple[ChunkRecord, float]],
        top_k: int,
        base_scores: dict[str, float],
    ) -> RerankDebug:
        query_terms = set(tokenize_text(query))
        if not query_terms:
            kept = candidates[:top_k]
            return RerankDebug(
                reranked=kept,
                coverage_scores={},
                base_scores=base_scores,
                final_scores={chunk.chunk_id: score for chunk, score in kept},
                rerank_mode="rule",
            )

        reranked: list[tuple[ChunkRecord, float]] = []
        coverage_scores: dict[str, float] = {}
        final_scores: dict[str, float] = {}
        max_base_score = max(score for _, score in candidates) or 1.0

        for chunk, base_score in candidates:
            coverage = self._coverage_score(query_terms, chunk.text)
            coverage_scores[chunk.chunk_id] = round(coverage, 4)
            normalized_base = base_score / max_base_score
            final_score = (
                (1.0 - settings.rerank_alpha) * normalized_base
                + settings.rerank_alpha * coverage
            )
            final_score = round(final_score, 4)
            final_scores[chunk.chunk_id] = final_score
            reranked.append((chunk, final_score))

        reranked.sort(key=lambda item: item[1], reverse=True)
        reranked = reranked[:top_k]

        return RerankDebug(
            reranked=reranked,
            coverage_scores=coverage_scores,
            base_scores=base_scores,
            final_scores=final_scores,
            rerank_mode="rule",
        )

    def _coverage_score(self, query_terms: set[str], text: str) -> float:
        doc_terms = set(tokenize_text(text))
        if not doc_terms:
            return 0.0
        overlap = len(query_terms & doc_terms) / max(len(query_terms), 1)
        return min(
            overlap + (0.15 if any(term in text for term in query_terms if len(term) >= 2) else 0.0),
            1.0,
        )
