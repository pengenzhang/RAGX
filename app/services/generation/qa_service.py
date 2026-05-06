from __future__ import annotations
from datetime import datetime, timezone
from time import perf_counter
from uuid import uuid4

from app.core.config import settings
from app.models.schemas import (
    AskResponse,
    ChunkRecord,
    Citation,
    PipelineTiming,
    QALogRecord,
    RefusalTrace,
    RetrievalTraceItem,
    RetrievedChunk,
)
from app.repositories.sql_repository import SqlRepository
from app.services.generation.answer_generator import AnswerGenerator
from app.services.generation.query_rewriter import QueryRewriter
from app.services.generation.query_router import QueryRouter
from app.services.generation.refusal_guard import RefusalGuard
from app.services.retrieval.hybrid_retriever import HybridRetriever
from app.services.retrieval.reranker import Reranker


class QAService:
    def __init__(
        self,
        repository: SqlRepository,
        query_rewriter: QueryRewriter,
        query_router: QueryRouter,
        hybrid_retriever: HybridRetriever,
        reranker: Reranker,
        refusal_guard: RefusalGuard,
        answer_generator: AnswerGenerator,
    ) -> None:
        self.repository = repository
        self.query_rewriter = query_rewriter
        self.query_router = query_router
        self.hybrid_retriever = hybrid_retriever
        self.reranker = reranker
        self.refusal_guard = refusal_guard
        self.answer_generator = answer_generator

    def answer_question(self, mode: str, doc_ids: list[str], question: str) -> AskResponse:
        # 普通问答入口：拿到 response 后顺手保存问答日志。
        response, log = self.answer_question_debug(mode, doc_ids, question)
        self.repository.save_qa_log(log)
        return response

    def answer_question_debug(self, mode: str, doc_ids: list[str], question: str) -> tuple[AskResponse, QALogRecord]:
        # Debug 入口会返回 response + 完整日志，离线评测脚本依赖这里的中间 trace。
        started = perf_counter()

        # 1. Query Rewrite：把用户问题改写成更适合检索的形式。
        rewrite_started = perf_counter()
        rewrite_result = self.query_rewriter.rewrite(question)
        rewritten_question = rewrite_result.rewritten_question
        rewrite_ms = int((perf_counter() - rewrite_started) * 1000)

        # 2. Query Router：判断问题类型，动态调整检索参数。
        route_started = perf_counter()
        route_result = self.query_router.route(rewritten_question)
        route_trace = route_result.trace
        route_ms = int((perf_counter() - route_started) * 1000)

        # 越界问题提前拒答，不进入检索流程。
        if route_trace.pre_refuse:
            route_refusal = RefusalTrace(
                best_score=0.0, avg_score=0.0, support=0.0,
                top_score_threshold=0.0, avg_score_threshold=0.0, support_threshold=0.0,
                refused=True, reason="out_of_scope_route",
            )
            route_answer = "当前问题不在文档覆盖范围内，系统已拒答。"
            route_note = f"Query Router 识别到越界问题（{route_trace.route_type}），提前拒答。"
            response = AskResponse(
                answer=route_answer, citations=[],
                confidence=0.0, refused=True,
                refusal_reason="out_of_scope_route",
                rewritten_question=(rewritten_question if rewritten_question != question else None),
                answer_mode="refused", answer_note=route_note,
            )
            route_retrieval_trace: list = []
            log_doc_id = doc_ids[0] if doc_ids else None
            log = self._build_log(
                doc_id=log_doc_id, original_question=question, response=response,
                candidates=[], latency_ms=int((perf_counter() - started) * 1000),
                rewritten_question=rewritten_question,
                rewrite_trace=rewrite_result.trace, query_route_trace=route_trace,
                retrieval_trace=route_retrieval_trace, refusal_trace=route_refusal,
                pipeline_timing=PipelineTiming(
                    rewrite_ms=rewrite_ms, retrieval_ms=0, rerank_ms=0, generation_ms=0,
                    total_ms=int((perf_counter() - started) * 1000),
                ),
            )
            return response, log

        # route_trace 中的参数覆盖 candidate_k 和 top_k。
        route_candidate_k = route_trace.candidate_k or max(settings.top_k, settings.rerank_candidate_k)
        route_top_k = route_trace.top_k or settings.top_k
        candidate_k = max(route_candidate_k, route_top_k)

        # 3. 混合召回：按 mode 选择检索范围（单文档 / 多文档 / 全部文档）。
        retrieval_started = perf_counter()
        if mode == "single":
            doc_id = doc_ids[0]
            hybrid_debug = self.hybrid_retriever.search_debug(
                doc_id, rewritten_question, candidate_k,
                vector_weight=route_trace.vector_weight if route_trace.vector_weight > 0 else None,
                bm25_weight=route_trace.bm25_weight if route_trace.bm25_weight > 0 else None,
            )
        elif mode == "multi":
            hybrid_debug = self.hybrid_retriever.search_debug_doc_ids(
                doc_ids, rewritten_question, candidate_k,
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

        # 4. Rerank：在候选集里重新排序，选出最终给生成器的证据。
        rerank_started = perf_counter()
        rerank_debug = self.reranker.rerank_debug(rewritten_question, hybrid_debug.merged, route_top_k)
        rerank_ms = int((perf_counter() - rerank_started) * 1000)

        # 4.5 Small-to-Big expansion：如果命中的是 minichunk，扩为 parent chunk 提供更完整的上下文。
        expanded = self._maybe_expand_parents(rerank_debug.reranked)

        # citations 是生成答案的证据，也是最终返回给用户的引用来源。
        citations = [
            Citation(
                page=chunk.page,
                text=chunk.text,
                file_name=chunk.file_name,
                score=round(score, 4),
                section_title=chunk.section_title or "",
            )
            for chunk, score in expanded
        ]

        # 5. 生成前先做拒答判断，避免证据不足时让大模型自由编造。
        refusal_decision = self.refusal_guard.evaluate(rewritten_question, citations)
        refusal_trace = RefusalTrace(
            best_score=refusal_decision.best_score,
            avg_score=refusal_decision.avg_score,
            support=refusal_decision.support,
            top_score_threshold=settings.retrieval_score_threshold,
            avg_score_threshold=settings.refusal_min_avg_score,
            support_threshold=settings.refusal_min_support,
            refused=refusal_decision.refused,
            reason=refusal_decision.reason,
        )

        generation_ms = 0
        if refusal_decision.refused:
            # 拒答时不进入 LLM 生成阶段，同时隐藏 citations，避免弱证据误导用户。
            answer = self._build_refusal_answer(refusal_trace)
            answer_mode = "refused"
            answer_note = self._build_refusal_note(refusal_trace)
            visible_citations: list[Citation] = []
        else:
            # 5. 证据足够时，生成器基于 citations 生成 grounded answer。
            generation_started = perf_counter()
            generation_result = self.answer_generator.generate(rewritten_question, citations)
            generation_ms = int((perf_counter() - generation_started) * 1000)
            answer = generation_result.answer
            answer_mode = generation_result.mode
            answer_note = generation_result.note
            visible_citations = citations

        latency_ms = int((perf_counter() - started) * 1000)
        best_score = citations[0].score if citations else 0.0

        response = AskResponse(
            answer=answer,
            citations=visible_citations,
            confidence=round(best_score, 4),
            refused=refusal_decision.refused,
            refusal_reason=refusal_decision.reason,
            rewritten_question=(rewritten_question if rewritten_question != question else None),
            answer_mode=answer_mode,
            answer_note=answer_note,
        )

        # retrieval_trace 把向量分数、BM25 分数、融合分数和 rerank 分数放到同一条日志里。
        retrieval_trace = self._build_retrieval_trace(
            hybrid_debug=hybrid_debug,
            rerank_scores=rerank_debug.final_scores,
            selected_chunks={chunk.chunk_id for chunk, _ in rerank_debug.reranked},
        )

        log_doc_id = doc_ids[0] if doc_ids else None
        log = self._build_log(
            doc_id=log_doc_id,
            original_question=question,
            response=response,
            candidates=rerank_debug.reranked,
            latency_ms=latency_ms,
            rewritten_question=rewritten_question,
            rewrite_trace=rewrite_result.trace,
            query_route_trace=route_trace,
            retrieval_trace=retrieval_trace,
            refusal_trace=refusal_trace,
            pipeline_timing=PipelineTiming(
                rewrite_ms=rewrite_ms,
                retrieval_ms=retrieval_ms,
                rerank_ms=rerank_ms,
                generation_ms=generation_ms,
                total_ms=latency_ms,
            ),
        )
        return response, log

    def _maybe_expand_parents(
        self,
        reranked: list[tuple[ChunkRecord, float]],
    ) -> list[tuple[ChunkRecord, float]]:
        """Small-to-Big: 如果 chunk 带 parent_chunk_id，替换为 parent chunk 并去重。"""
        parent_ids = list({c.parent_chunk_id for c, _ in reranked if c.parent_chunk_id})
        if not parent_ids:
            return reranked

        parent_chunks = self.repository.get_chunks_by_ids(parent_ids)
        parent_map = {pc.chunk_id: pc for pc in parent_chunks}

        # 用 parent chunk 替换 minichunk，同 parent 只保留最高分
        seen: set[str] = set()
        expanded: list[tuple[ChunkRecord, float]] = []
        for chunk, score in reranked:
            pid = chunk.parent_chunk_id
            if not pid:
                if chunk.chunk_id not in seen:
                    seen.add(chunk.chunk_id)
                    expanded.append((chunk, score))
            else:
                parent = parent_map.get(pid)
                if parent and pid not in seen:
                    seen.add(pid)
                    expanded.append((parent, score))
                elif not parent and chunk.chunk_id not in seen:
                    seen.add(chunk.chunk_id)
                    expanded.append((chunk, score))
        return expanded

    def _build_log(
        self,
        doc_id: str | None,
        original_question: str,
        response: AskResponse,
        candidates: list[tuple[ChunkRecord, float]],
        latency_ms: int,
        rewritten_question: str,
        rewrite_trace,
        query_route_trace,
        retrieval_trace: list[RetrievalTraceItem],
        refusal_trace: RefusalTrace,
        pipeline_timing: PipelineTiming,
    ) -> QALogRecord:
        # 日志保留“原始问题”和“改写后问题”，方便排查 Query Rewrite 是否改偏。
        retrieved = [
            RetrievedChunk(
                chunk_id=chunk.chunk_id,
                page=chunk.page,
                score=round(score, 4),
            )
            for chunk, score in candidates
        ]
        return QALogRecord(
            log_id=f"log_{uuid4().hex[:12]}",
            doc_id=doc_id,
            question=original_question,
            answer=response.answer,
            confidence=response.confidence,
            refused=response.refused,
            refusal_reason=response.refusal_reason,
            citations=response.citations,
            retrieved=retrieved,
            latency_ms=latency_ms,
            created_at=datetime.now(timezone.utc).isoformat(),
            rewritten_question=rewritten_question,
            answer_mode=response.answer_mode,
            answer_note=response.answer_note,
            rewrite_trace=rewrite_trace,
            query_route_trace=query_route_trace,
            retrieval_trace=retrieval_trace,
            refusal_trace=refusal_trace,
            pipeline_timing=pipeline_timing,
        )

    def _build_retrieval_trace(
        self,
        hybrid_debug,
        rerank_scores: dict[str, float],
        selected_chunks: set[str],
    ) -> list[RetrievalTraceItem]:
        # 按融合分数从高到低记录候选，selected=True 表示最终进入 citations。
        chunk_order = sorted(
            hybrid_debug.fused_scores.items(),
            key=lambda item: item[1],
            reverse=True,
        )
        chunk_map = {chunk.chunk_id: chunk for chunk, _ in hybrid_debug.merged}
        trace_items: list[RetrievalTraceItem] = []
        for chunk_id, fused_score in chunk_order:
            chunk = chunk_map.get(chunk_id)
            if not chunk:
                continue
            trace_items.append(
                RetrievalTraceItem(
                    chunk_id=chunk.chunk_id,
                    page=chunk.page,
                    file_name=chunk.file_name,
                    vector_score=round(hybrid_debug.vector_scores.get(chunk_id, 0.0), 4),
                    bm25_score=round(hybrid_debug.bm25_scores.get(chunk_id, 0.0), 4),
                    fused_score=round(fused_score, 4),
                    rerank_score=(round(rerank_scores.get(chunk_id, 0.0), 4) if chunk_id in rerank_scores else None),
                    selected=chunk_id in selected_chunks,
                )
            )
        return trace_items

    def _build_refusal_answer(self, refusal_trace: RefusalTrace) -> str:
        # 面向用户的拒答文案：不暴露太多内部实现，但说明拒答原因。
        if refusal_trace.reason == "no_evidence":
            return "当前没有检索到可支撑答案的文档证据，系统已拒答。"
        if refusal_trace.reason == "low_top_score":
            return (
                "当前检索到的最相关证据分数过低，无法保证回答可靠性，系统已拒答。"
            )
        if refusal_trace.reason == "low_avg_score":
            return (
                "当前多条候选证据整体相关性偏低，无法形成稳定支撑，系统已拒答。"
            )
        if refusal_trace.reason == "low_query_support":
            return (
                "当前证据和问题关键词重合度不足，系统判断证据支撑不够，因此拒答。"
            )
        return "当前证据不足以可靠回答该问题，系统已拒答。"

    def _build_refusal_note(self, refusal_trace: RefusalTrace) -> str:
        # 面向调试/演示的拒答说明：把实际分数和阈值一起返回，便于解释。
        return (
            f"拒答原因：{refusal_trace.reason or 'unknown'}；"
            f"top_score={refusal_trace.best_score} / threshold={refusal_trace.top_score_threshold}；"
            f"avg_score={refusal_trace.avg_score} / threshold={refusal_trace.avg_score_threshold}；"
            f"support={refusal_trace.support} / threshold={refusal_trace.support_threshold}。"
        )
