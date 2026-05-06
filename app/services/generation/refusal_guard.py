from __future__ import annotations
from dataclasses import dataclass

from app.core.config import settings
from app.models.schemas import Citation
from app.services.retrieval.tokenizer import tokenize_text


@dataclass
class RefusalDecision:
    best_score: float
    avg_score: float
    support: float
    refused: bool
    reason: str | None


class RefusalGuard:
    def should_refuse(
        self,
        question: str,
        citations: list[Citation],
    ) -> tuple[bool, str | None]:
        decision = self.evaluate(question, citations)
        return decision.refused, decision.reason

    def evaluate(self, question: str, citations: list[Citation]) -> RefusalDecision:
        # 没有任何证据时直接拒答，这是 RAG 防幻觉的第一道线。
        if not citations:
            return RefusalDecision(
                best_score=0.0,
                avg_score=0.0,
                support=0.0,
                refused=True,
                reason="no_evidence",
            )

        # best_score 看最强证据，avg_score 看多条证据整体质量，support 看问题词是否被证据覆盖。
        best_score = citations[0].score
        sample = citations[: min(3, len(citations))]
        avg_score = sum(citation.score for citation in sample) / len(sample)
        support = self._evidence_support(question, sample)

        # top1 太低：说明最相关证据也不可靠。
        if best_score < settings.retrieval_score_threshold:
            return RefusalDecision(
                best_score=round(best_score, 4),
                avg_score=round(avg_score, 4),
                support=round(support, 4),
                refused=True,
                reason="low_top_score",
            )

        # 平均分太低：说明候选证据整体支撑不稳定。
        if avg_score < settings.refusal_min_avg_score:
            return RefusalDecision(
                best_score=round(best_score, 4),
                avg_score=round(avg_score, 4),
                support=round(support, 4),
                refused=True,
                reason="low_avg_score",
            )

        # 关键词支撑不足：防止高分 chunk 只是语义相近，但没有真正覆盖问题要点。
        if support < settings.refusal_min_support:
            return RefusalDecision(
                best_score=round(best_score, 4),
                avg_score=round(avg_score, 4),
                support=round(support, 4),
                refused=True,
                reason="low_query_support",
            )

        return RefusalDecision(
            best_score=round(best_score, 4),
            avg_score=round(avg_score, 4),
            support=round(support, 4),
            refused=False,
            reason=None,
        )

    def _evidence_support(self, question: str, citations: list[Citation]) -> float:
        # 用轻量 token overlap 估计“证据是否覆盖问题关键词”，不是语义判断，只是拒答辅助信号。
        query_terms = set(tokenize_text(question))
        if len(query_terms) <= 1:
            return 1.0

        evidence_terms: set[str] = set()
        for citation in citations:
            evidence_terms.update(tokenize_text(citation.text))

        if not evidence_terms:
            return 0.0

        overlap = len(query_terms & evidence_terms)
        return overlap / len(query_terms)
