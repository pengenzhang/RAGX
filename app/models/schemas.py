from __future__ import annotations
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


# Citation 是最终返回给用户的“证据引用”，用于说明答案来自哪个文件、哪一页、哪段文本。
class Citation(BaseModel):
    page: int
    text: str
    file_name: str
    score: float
    section_title: str = ""


# Query Rewrite 的追踪信息：面试里可以用它解释“改写有没有发生、为什么发生”。
class QueryRewriteTrace(BaseModel):
    original_question: str
    rewritten_question: str
    applied: bool = False
    strategy: Literal["identity", "heuristic", "llm"] = "identity"
    reason: str = ""


# 检索 trace 保存每个候选 chunk 在向量检索、BM25、融合和 rerank 阶段的分数。
# 它是定位 bad case 的关键：答案错了时可以判断是召回问题、重排问题还是生成问题。
class RetrievalTraceItem(BaseModel):
    chunk_id: str
    page: int
    file_name: str
    vector_score: float = 0.0
    bm25_score: float = 0.0
    fused_score: float = 0.0
    rerank_score: Optional[float] = None
    selected: bool = False


# 拒答 trace 保存拒答阈值和实际分数，方便解释系统为什么拒答。
class RefusalTrace(BaseModel):
    best_score: float = 0.0
    avg_score: float = 0.0
    support: float = 0.0
    top_score_threshold: float = 0.0
    avg_score_threshold: float = 0.0
    support_threshold: float = 0.0
    refused: bool = False
    reason: Optional[str] = None


# QueryRouteTrace 记录查询路由的分类结果和参数调整，便于追踪不同问题类型的检索策略。
class QueryRouteTrace(BaseModel):
    route_type: str = "general"
    candidate_k: int = 0
    top_k: int = 0
    vector_weight: float = 0.0
    bm25_weight: float = 0.0
    pre_refuse: bool = False
    enhance_keyword: bool = False


# PipelineTiming 用于记录每个阶段耗时，后续可以分析性能瓶颈。
class PipelineTiming(BaseModel):
    rewrite_ms: int = 0
    retrieval_ms: int = 0
    rerank_ms: int = 0
    generation_ms: int = 0
    total_ms: int = 0


# DocumentRecord 是文档级 metadata：记录原文件、解析状态、来源类型、页数和 chunk 数。
class DocumentRecord(BaseModel):
    doc_id: str
    file_name: str
    file_path: str
    status: Literal["uploaded", "indexed", "failed"]
    source_type: Literal["pdf_text", "ocr", "mixed", "ocr_placeholder", "text_file", "docx_text"]
    page_count: int
    chunk_count: int = 0


# ChunkRecord 是 RAG 检索的基本单位：真正进入向量库和 BM25 的是 chunk，不是整篇文档。
class ChunkRecord(BaseModel):
    chunk_id: str
    doc_id: str
    file_name: str
    page: int
    text: str
    token_count: int
    section_title: str = ""
    heading_path: List[str] = Field(default_factory=list)
    parent_chunk_id: str = ""


# 以下 Response/Request 模型用于 FastAPI 的接口入参和出参校验。
class UploadResponse(BaseModel):
    doc_id: str
    status: str
    file_name: str
    source_type: str
    page_count: int
    chunk_count: int


class DocumentDetailResponse(BaseModel):
    doc_id: str
    file_name: str
    status: str
    page_count: int
    chunk_count: int
    source_type: str


class DocumentSummary(BaseModel):
    doc_id: str
    file_name: str
    status: str
    page_count: int
    chunk_count: int
    source_type: str


class DocumentListResponse(BaseModel):
    items: List[DocumentSummary]


class AskRequest(BaseModel):
    mode: Literal["single", "multi", "all"] = "single"
    doc_ids: list[str] = Field(default_factory=list, description="文档ID列表，mode=single 时取第一个，mode=all 时忽略")
    question: str = Field(min_length=2)


# AskResponse 是问答接口最终返回给前端的结构。
# answer_mode 区分 grounded、fallback、refused，便于面试时说明答案生成的不同状态。
class AskResponse(BaseModel):
    answer: str
    citations: List[Citation]
    confidence: float
    refused: bool
    refusal_reason: Optional[str] = None
    rewritten_question: Optional[str] = None
    answer_mode: Literal["grounded", "fallback", "refused"] = "grounded"
    answer_note: Optional[str] = None


class RetrievedChunk(BaseModel):
    chunk_id: str
    page: int
    score: float


# QALogRecord 是问答日志的完整记录，比 AskResponse 更详细，主要服务于 bad case 分析和离线评测。
class QALogRecord(BaseModel):
    log_id: str
    doc_id: str | None = None
    question: str
    answer: str
    confidence: float
    refused: bool
    refusal_reason: Optional[str] = None
    citations: List[Citation]
    retrieved: List[RetrievedChunk]
    latency_ms: int
    created_at: str
    rewritten_question: str = ""
    answer_mode: Literal["grounded", "fallback", "refused"] = "grounded"
    answer_note: Optional[str] = None
    rewrite_trace: Optional[QueryRewriteTrace] = None
    query_route_trace: Optional[QueryRouteTrace] = None
    retrieval_trace: List[RetrievalTraceItem] = Field(default_factory=list)
    refusal_trace: Optional[RefusalTrace] = None
    pipeline_timing: Optional[PipelineTiming] = None


# 日志列表接口返回结构。
class QALogListResponse(BaseModel):
    items: List[QALogRecord]
    total: int


# 指标接口返回结构，用于展示总请求数、拒答率、平均置信度、平均延迟等项目级观测指标。
class QAMetricsResponse(BaseModel):
    total_queries: int
    answered_queries: int
    refused_queries: int
    refusal_rate: float
    avg_confidence: float
    avg_confidence_answered: float
    avg_confidence_refused: float
    avg_latency_ms: float
    avg_citations_answered: float
    refusal_reasons: Dict[str, int]
