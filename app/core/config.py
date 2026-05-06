from __future__ import annotations
from pathlib import Path

from pydantic import Field

try:
    from pydantic_settings import BaseSettings, SettingsConfigDict

    class Settings(BaseSettings):
        model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

        app_name: str = Field(default="RAGX", alias="APP_NAME")
        app_env: str = Field(default="dev", alias="APP_ENV")
        data_dir: Path = Field(default=Path("./data"), alias="DATA_DIR")
        upload_dir: Path = Field(default=Path("./data/uploads"), alias="UPLOAD_DIR")
        metadata_dir: Path = Field(default=Path("./data/metadata"), alias="METADATA_DIR")
        chroma_dir: Path = Field(default=Path("./data/chroma"), alias="CHROMA_DIR")
        chroma_collection_name: str = Field(default="ragx_chunks_v2", alias="CHROMA_COLLECTION_NAME")
        chunk_size: int = Field(default=500, alias="CHUNK_SIZE")
        chunk_overlap: int = Field(default=80, alias="CHUNK_OVERLAP")
        structured_chunking: bool = Field(default=True, alias="STRUCTURED_CHUNKING")
        chunking_mode: str = Field(default="structured", alias="CHUNKING_MODE")
        mini_chunk_size: int = Field(default=200, alias="MINI_CHUNK_SIZE")
        parent_chunk_size: int = Field(default=800, alias="PARENT_CHUNK_SIZE")
        top_k: int = Field(default=3, alias="TOP_K")
        hybrid_candidate_k: int = Field(default=8, alias="HYBRID_CANDIDATE_K")
        hybrid_fusion_method: str = Field(default="rrf", alias="HYBRID_FUSION_METHOD")
        rrf_k: int = Field(default=60, alias="RRF_K")
        hybrid_vector_weight: float = Field(default=0.7, alias="HYBRID_VECTOR_WEIGHT")
        hybrid_bm25_weight: float = Field(default=0.3, alias="HYBRID_BM25_WEIGHT")
        bm25_k1: float = Field(default=1.5, alias="BM25_K1")
        bm25_b: float = Field(default=0.75, alias="BM25_B")
        rerank_enabled: bool = Field(default=True, alias="RERANK_ENABLED")
        rerank_mode: str = Field(default="rule", alias="RERANK_MODE")
        rerank_candidate_k: int = Field(default=8, alias="RERANK_CANDIDATE_K")
        rerank_alpha: float = Field(default=0.4, alias="RERANK_ALPHA")
        bge_reranker_model: str = Field(default="BAAI/bge-reranker-v2-m3", alias="BGE_RERANKER_MODEL")
        retrieval_score_threshold: float = Field(default=0.12, alias="RETRIEVAL_SCORE_THRESHOLD")
        refusal_min_avg_score: float = Field(default=0.08, alias="REFUSAL_MIN_AVG_SCORE")
        refusal_min_support: float = Field(default=0.05, alias="REFUSAL_MIN_SUPPORT")
        query_rewrite_enabled: bool = Field(default=True, alias="QUERY_REWRITE_ENABLED")
        query_rewrite_mode: str = Field(default="heuristic", alias="QUERY_REWRITE_MODE")
        ocr_language: str = Field(default="ch", alias="OCR_LANGUAGE")
        dashscope_api_key: str = Field(default="", alias="DASHSCOPE_API_KEY")
        llm_base_url: str = Field(default="https://dashscope.aliyuncs.com/compatible-mode/v1", alias="LLM_BASE_URL")
        llm_model: str = Field(default="qwen3.6-flash", alias="LLM_MODEL")
        embedding_model: str = Field(default="text-embedding-v4", alias="EMBEDDING_MODEL")
        embedding_dimensions: int = Field(default=1024, alias="EMBEDDING_DIMENSIONS")
        llm_timeout: int = Field(default=60, alias="LLM_TIMEOUT")
        llm_trust_env_proxy: bool = Field(default=False, alias="LLM_TRUST_ENV_PROXY")
        database_url: str = Field(default="sqlite:///./data/metadata/ragx.db", alias="DATABASE_URL")
        redis_url: str = Field(default="", alias="REDIS_URL")

except ImportError:
    from pydantic.v1 import BaseSettings, Field as V1Field

    class Settings(BaseSettings):
        app_name: str = V1Field(default="RAGX", alias="APP_NAME")
        app_env: str = V1Field(default="dev", alias="APP_ENV")
        data_dir: Path = V1Field(default=Path("./data"), alias="DATA_DIR")
        upload_dir: Path = V1Field(default=Path("./data/uploads"), alias="UPLOAD_DIR")
        metadata_dir: Path = V1Field(default=Path("./data/metadata"), alias="METADATA_DIR")
        chroma_dir: Path = V1Field(default=Path("./data/chroma"), alias="CHROMA_DIR")
        chroma_collection_name: str = V1Field(default="ragx_chunks_v2", alias="CHROMA_COLLECTION_NAME")
        chunk_size: int = V1Field(default=500, alias="CHUNK_SIZE")
        chunk_overlap: int = V1Field(default=80, alias="CHUNK_OVERLAP")
        structured_chunking: bool = V1Field(default=True, alias="STRUCTURED_CHUNKING")
        chunking_mode: str = V1Field(default="structured", alias="CHUNKING_MODE")
        mini_chunk_size: int = V1Field(default=200, alias="MINI_CHUNK_SIZE")
        parent_chunk_size: int = V1Field(default=800, alias="PARENT_CHUNK_SIZE")
        top_k: int = V1Field(default=3, alias="TOP_K")
        hybrid_candidate_k: int = V1Field(default=8, alias="HYBRID_CANDIDATE_K")
        hybrid_fusion_method: str = V1Field(default="rrf", alias="HYBRID_FUSION_METHOD")
        rrf_k: int = V1Field(default=60, alias="RRF_K")
        hybrid_vector_weight: float = V1Field(default=0.7, alias="HYBRID_VECTOR_WEIGHT")
        hybrid_bm25_weight: float = V1Field(default=0.3, alias="HYBRID_BM25_WEIGHT")
        bm25_k1: float = V1Field(default=1.5, alias="BM25_K1")
        bm25_b: float = V1Field(default=0.75, alias="BM25_B")
        rerank_enabled: bool = V1Field(default=True, alias="RERANK_ENABLED")
        rerank_mode: str = V1Field(default="rule", alias="RERANK_MODE")
        rerank_candidate_k: int = V1Field(default=8, alias="RERANK_CANDIDATE_K")
        rerank_alpha: float = V1Field(default=0.4, alias="RERANK_ALPHA")
        bge_reranker_model: str = V1Field(default="BAAI/bge-reranker-v2-m3", alias="BGE_RERANKER_MODEL")
        retrieval_score_threshold: float = V1Field(default=0.12, alias="RETRIEVAL_SCORE_THRESHOLD")
        refusal_min_avg_score: float = V1Field(default=0.08, alias="REFUSAL_MIN_AVG_SCORE")
        refusal_min_support: float = V1Field(default=0.05, alias="REFUSAL_MIN_SUPPORT")
        query_rewrite_enabled: bool = V1Field(default=True, alias="QUERY_REWRITE_ENABLED")
        query_rewrite_mode: str = V1Field(default="heuristic", alias="QUERY_REWRITE_MODE")
        ocr_language: str = V1Field(default="ch", alias="OCR_LANGUAGE")
        dashscope_api_key: str = V1Field(default="", alias="DASHSCOPE_API_KEY")
        llm_base_url: str = V1Field(default="https://dashscope.aliyuncs.com/compatible-mode/v1", alias="LLM_BASE_URL")
        llm_model: str = V1Field(default="qwen3.6-flash", alias="LLM_MODEL")
        embedding_model: str = V1Field(default="text-embedding-v4", alias="EMBEDDING_MODEL")
        embedding_dimensions: int = V1Field(default=1024, alias="EMBEDDING_DIMENSIONS")
        llm_timeout: int = V1Field(default=60, alias="LLM_TIMEOUT")
        llm_trust_env_proxy: bool = V1Field(default=False, alias="LLM_TRUST_ENV_PROXY")
        database_url: str = V1Field(default="sqlite:///./data/metadata/ragx.db", alias="DATABASE_URL")
        redis_url: str = V1Field(default="", alias="REDIS_URL")

        class Config:
            env_file = ".env"
            env_file_encoding = "utf-8"
            extra = "ignore"
            allow_population_by_field_name = True


settings = Settings()
settings.data_dir.mkdir(parents=True, exist_ok=True)
settings.upload_dir.mkdir(parents=True, exist_ok=True)
settings.metadata_dir.mkdir(parents=True, exist_ok=True)
settings.chroma_dir.mkdir(parents=True, exist_ok=True)
