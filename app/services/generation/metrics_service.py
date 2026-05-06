from __future__ import annotations
from app.models.schemas import QALogRecord, QAMetricsResponse


class QAMetricsService:
    def build_metrics(self, logs: list[QALogRecord]) -> QAMetricsResponse:
        total = len(logs)
        if total == 0:
            return QAMetricsResponse(
                total_queries=0,
                answered_queries=0,
                refused_queries=0,
                refusal_rate=0.0,
                avg_confidence=0.0,
                avg_confidence_answered=0.0,
                avg_confidence_refused=0.0,
                avg_latency_ms=0.0,
                avg_citations_answered=0.0,
                refusal_reasons={},
            )

        answered = [log for log in logs if not log.refused]
        refused = [log for log in logs if log.refused]
        refusal_reasons: dict[str, int] = {}
        for log in refused:
            key = log.refusal_reason or "unspecified"
            refusal_reasons[key] = refusal_reasons.get(key, 0) + 1

        return QAMetricsResponse(
            total_queries=total,
            answered_queries=len(answered),
            refused_queries=len(refused),
            refusal_rate=round(len(refused) / total, 4),
            avg_confidence=round(self._avg([log.confidence for log in logs]), 4),
            avg_confidence_answered=round(self._avg([log.confidence for log in answered]), 4),
            avg_confidence_refused=round(self._avg([log.confidence for log in refused]), 4),
            avg_latency_ms=round(self._avg([log.latency_ms for log in logs]), 2),
            avg_citations_answered=round(self._avg([len(log.citations) for log in answered]), 2),
            refusal_reasons=refusal_reasons,
        )

    def _avg(self, values: list[float]) -> float:
        if not values:
            return 0.0
        return sum(values) / len(values)
