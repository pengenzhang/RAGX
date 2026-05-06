from __future__ import annotations
from app.core.config import settings
from app.repositories.sql_repository import SqlRepository

from app.services.generation.qa_service import QAService
from app.services.generation.answer_generator import AnswerGenerator
from app.services.generation.metrics_service import QAMetricsService
from app.services.generation.query_rewriter import QueryRewriter
from app.services.generation.query_router import QueryRouter
from app.services.generation.refusal_guard import RefusalGuard
from app.services.cache.redis_client import RedisCache
from app.services.ingestion.chunker import Chunker, SentenceChunker, StructuredChunker
from app.services.ingestion.ingestion_service import IngestionService
from app.services.ingestion.ocr_service import OCRService
from app.services.ingestion.pdf_parser import PDFParser
from app.services.ingestion.text_parser import TextParser
from app.services.ingestion.text_cleaner import TextCleaner
from app.services.retrieval.bm25_store import BM25Retriever
from app.services.retrieval.chroma_store import ChromaVectorStore
from app.services.retrieval.embedding_service import EmbeddingService
from app.services.retrieval.hybrid_retriever import HybridRetriever
from app.services.retrieval.reranker import Reranker

# 依赖装配层：把 repository、解析器、检索器、生成器等核心对象统一创建好。
# API 层只需要 import 这里的 ingestion_service / qa_service，不需要关心每个模块如何初始化。
repository = SqlRepository(settings.metadata_dir)

# 检索相关组件：向量检索负责语义相似，BM25 负责关键词匹配，HybridRetriever 负责两路融合。
embedding_service = EmbeddingService()
vector_store = ChromaVectorStore(repository, embedding_service)
bm25_retriever = BM25Retriever(repository)
cache_service = RedisCache(settings.redis_url)
hybrid_retriever = HybridRetriever(
    vector_store=vector_store,
    bm25_retriever=bm25_retriever,
    cache=cache_service,
)
reranker = Reranker()
refusal_guard = RefusalGuard()
query_rewriter = QueryRewriter()
query_router = QueryRouter()

# 文档入库相关组件：解析 -> 清洗 -> chunk -> 保存 metadata -> 建向量索引。
ocr_service = OCRService()
pdf_parser = PDFParser(ocr_service=ocr_service)
text_parser = TextParser()
text_cleaner = TextCleaner()
chunker = Chunker()
structured_chunker = StructuredChunker()
sentence_chunker = SentenceChunker(
    mini_chunk_size=settings.mini_chunk_size,
    parent_chunk_size=settings.parent_chunk_size,
)
ingestion_service = IngestionService(
    repository=repository,
    vector_store=vector_store,
    pdf_parser=pdf_parser,
    text_parser=text_parser,
    text_cleaner=text_cleaner,
    chunker=chunker,
    structured_chunker=structured_chunker,
    sentence_chunker=sentence_chunker,
    bm25_retriever=bm25_retriever,
    cache_service=cache_service,
)

# 问答主链路：Query Rewrite -> 混合检索 -> Rerank -> 拒答判断 -> 生成答案 -> 记录日志。
answer_generator = AnswerGenerator()
qa_metrics_service = QAMetricsService()
qa_service = QAService(
    repository=repository,
    query_rewriter=query_rewriter,
    query_router=query_router,
    hybrid_retriever=hybrid_retriever,
    reranker=reranker,
    refusal_guard=refusal_guard,
    answer_generator=answer_generator,
)
