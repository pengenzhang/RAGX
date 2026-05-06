# RAGX 系统升级设计

日期：2026-05-05

## 概述

本设计覆盖 5 项升级，按依赖关系排序：BM25 持久化缓存 → SQLite+SQLAlchemy 持久化层 → 跨文档检索 → Redis 缓存。每项独立可交付。

---

## 1. BM25 持久化缓存

### 现状痛点

每次 `BM25Retriever.search()` 都全量扫描文档 chunks，重新分词、计算 term_freq、doc_freq、avg_doc_len。文档量大时 O(n) 计算不可接受。

### 方案

在 BM25Retriever 内部维护 `_cache: dict[str, dict]`，key 为 doc_id，value 为预计算统计量。

**缓存内容：**
```python
{
    "tokenized_docs": list[list[str]],   # 每个 chunk 的分词结果
    "doc_lengths": list[int],            # 每个 chunk 的 token 数
    "avg_doc_len": float,                # 平均文档长度
    "doc_freq": dict[str, int],          # 词 → 包含该词的文档数
}
```

**接口变化：**
- `BM25Retriever.search()` — 查 cache，miss 则构建后回写
- `BM25Retriever.invalidate(doc_id: str)` — 清除指定文档的缓存

**失效时机：**
- `IngestionService.ingest_upload()` 入库成功后调用 `bm25_retriever.invalidate(doc_id)`

### 文件更改

| 文件 | 改动 |
|------|------|
| `app/services/retrieval/bm25_store.py` | 加 `_cache` / `invalidate()` / search 查缓存逻辑 |
| `app/services/ingestion/ingestion_service.py` | 入库成功后调用 invalidate |
| `app/services/dependencies.py` | 无变化（BM25Retriever 接口不变）|

---

## 2. SQLite + SQLAlchemy 持久化层

### 现状痛点

JSON 文件不支持并发写入、不支持条件查询、日志无限增长。是最核心的底层瓶颈。

### 方案

新增 SqlRepository 替代 JsonRepository，接口签名完全一致，业务代码零改动。

### Schema

```sql
CREATE TABLE documents (
    doc_id TEXT PRIMARY KEY,
    file_name TEXT NOT NULL,
    file_path TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'indexed',
    source_type TEXT NOT NULL,
    page_count INTEGER NOT NULL,
    chunk_count INTEGER NOT NULL DEFAULT 0,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chunk_id TEXT UNIQUE NOT NULL,
    doc_id TEXT NOT NULL REFERENCES documents(doc_id),
    page INTEGER NOT NULL,
    text TEXT NOT NULL,
    token_count INTEGER NOT NULL,
    section_title TEXT DEFAULT '',
    heading_path TEXT DEFAULT '[]',
    FOREIGN KEY (doc_id) REFERENCES documents(doc_id)
);

CREATE TABLE qa_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    log_id TEXT UNIQUE NOT NULL,
    doc_id TEXT NOT NULL,
    question TEXT NOT NULL,
    rewritten_question TEXT DEFAULT '',
    answer TEXT NOT NULL,
    confidence REAL DEFAULT 0.0,
    refused INTEGER DEFAULT 0,
    refusal_reason TEXT,
    answer_mode TEXT DEFAULT 'grounded',
    latency_ms INTEGER DEFAULT 0,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    full_record TEXT NOT NULL
);

CREATE INDEX idx_chunks_doc_id ON chunks(doc_id);
CREATE INDEX idx_qa_logs_doc_id ON qa_logs(doc_id);
CREATE INDEX idx_qa_logs_created_at ON qa_logs(created_at);
```

### 设计取舍

- **full_record 存 JSON** — QALogRecord 的 retrieval_trace / refusal_trace 等嵌套结构不拆表，整体存 JSON。扁平字段（question / answer / confidence / refused）做索引列供列表查询和过滤。

### 日志滚动

SqlRepository 在 `save_qa_log()` 后检查总行数，超过阈值（默认 2000 条）时删除最旧记录：
```sql
DELETE FROM qa_logs WHERE id NOT IN (
    SELECT id FROM qa_logs ORDER BY id DESC LIMIT 2000
);
```

### SQLite 配置

- `check_same_thread=False` — 允许 FastAPI 多线程访问
- WAL journal mode — 提高并发读性能
- `CONNECTION_TIMEOUT=10`

### 新增文件

| 文件 | 用途 |
|------|------|
| `app/models/database.py` | SQLAlchemy ORM 模型定义（Base / DocumentModel / ChunkModel / QALogModel）|
| `app/database.py` | 引擎创建 / SessionLocal / get_db 依赖 |
| `app/repositories/sql_repository.py` | SqlRepository 实现 8 个方法 |

### 更改文件

| 文件 | 改动 |
|------|------|
| `app/services/dependencies.py` | 替换 `JsonRepository(settings.metadata_dir)` → `SqlRepository(settings.metadata_dir)` |
| `app/core/config.py` | 新增 `DATABASE_URL` 配置（默认 `sqlite:///./data/metadata/ragx.db`）|
| `requirements.txt` | 新增 `sqlalchemy` |
| `app/main.py` | 启动时执行 `Base.metadata.create_all()` |

### 迁移说明

现有 JSON 数据不会自动迁移到 SQLite。提供迁移脚本 `scripts/migrate_json_to_sqlite.py`：读 JSON → 写 SQLite。同目录可用。

---

## 3. 跨文档检索

### 现状痛点

问答接口必须传 `doc_id`，用户只能对单个已知文档提问。无法在不知道文档归属的情况下检索全部知识库。

### 方案

`doc_id` 改为可选，不传时自动跨所有文档检索。

### 接口变化

```python
class AskRequest(BaseModel):
    doc_id: str | None = None   # None = 跨文档检索
    question: str = Field(min_length=2)
```

### QAService 逻辑

```python
def answer_question_debug(self, doc_id: str | None, question: str):
    if doc_id:
        # 现有单文档检索逻辑不变
        hybrid_debug = self.hybrid_retriever.search_debug(doc_id, ...)
    else:
        # 跨文档检索：不加 doc_id 过滤
        hybrid_debug = self.hybrid_retriever.search_debug_all(...)
```

### 新增方法

- `ChromaVectorStore.search_all()` — 去掉 `where={"doc_id": doc_id}` 条件
- `BM25Retriever.search_all()` — 在所有文档的 chunks 上检索
- `HybridRetriever.search_debug_all()` — 组合上述两路

### 文件更改

| 文件 | 改动 |
|------|------|
| `app/models/schemas.py` | `AskRequest.doc_id` 改为 `str \| None` |
| `app/services/retrieval/chroma_store.py` | 新增 `search_all()` |
| `app/services/retrieval/bm25_store.py` | 新增 `search_all()` |
| `app/services/retrieval/hybrid_retriever.py` | 新增 `search_debug_all()` 和 `search_all()` |
| `app/services/generation/qa_service.py` | 路由分支判断 doc_id |
| `app/api/routes/qa.py` | 接口层 doc_id 可选 |
| `app/services/dependencies.py` | 无变化 |

---

## 4. Redis 缓存

### 现状痛点

相同或相似 Query 重复走完整检索链路，包括 embedding 查询（~200ms/次）、BM25 计算、RRF 融合和 rerank。

### 方案

装饰器模式缓存检索结果。Key 为 query+doc_id 的 MD5，Value 为序列化的候选列表。

### Key 设计

```
retrieve:{md5(query + doc_id)} → JSON 序列化的 list[tuple[ChunkRecord, float]]
retrieve:{md5(query)}          → 跨文档模式（doc_id=None）
```

- TTL: 300 秒（5 分钟）
- 入库后按 doc_id 前缀批量 invalidate

### 缓存层设计

```python
# app/services/cache/redis_client.py
class RedisCache:
    def __init__(self, redis_url: str):
        self.client = redis.from_url(redis_url)
    
    def get_or_compute(self, key: str, ttl: int, compute_fn):
        cached = self.client.get(key)
        if cached:
            return json.loads(cached)
        result = compute_fn()
        self.client.setex(key, ttl, json.dumps(result))
        return result
    
    def invalidate_doc(self, doc_id: str):
        # 按前缀批量删除
        for key in self.client.scan_iter(f"retrieve:*{doc_id}*"):
            self.client.delete(key)
```

### 注入方式

`HybridRetriever` 构造时可选传入 `RedisCache` 实例，有则套缓存，没有则走正常逻辑。**不强制依赖 Redis。**

```python
class HybridRetriever:
    def __init__(self, vector_store, bm25_retriever, cache: RedisCache | None = None):
        self.cache = cache
    
    def search_debug(self, ...):
        if self.cache:
            key = f"retrieve:{md5(query+doc_id)}"
            return self.cache.get_or_compute(key, ttl=300, compute_fn=self._do_search)
        return self._do_search(...)
```

### 失效时机

- `IngestionService.ingest_upload()` 完成后调用 `cache.invalidate_doc(doc_id)`

### 新增/更改文件

| 文件 | 改动 |
|------|------|
| `app/services/cache/__init__.py` | 空 |
| `app/services/cache/redis_client.py` | RedisCache 类 |
| `app/services/retrieval/hybrid_retriever.py` | 可选缓存注入 |
| `app/services/ingestion/ingestion_service.py` | 入库后 invalidate 缓存 |
| `app/services/dependencies.py` | 初始化 RedisCache（如果有 Redis URL）|
| `app/core/config.py` | 新增 `REDIS_URL` 配置（默认空，为空时不启用）|
| `requirements.txt` | 新增 `redis` |

---

## 5. 日志滚动（已纳入 SQLite 方案）

当 `qa_logs` 表行数超过阈值（默认 2000），`save_qa_log()` 自动清理最旧记录。由 SqlRepository 内建，无需独立实现。

---

## 实施顺序

| 顺序 | 项目 | 依赖 | 影响范围 |
|------|------|------|---------|
| 1 | BM25 持久化缓存 | 无 | 2 个文件 |
| 2 | SQLite + SQLAlchemy | 无 | 6 个文件（3 新增 + 3 修改）|
| 3 | 跨文档检索 | SQLite 完成后 | 5 个文件 |
| 4 | Redis 缓存 | 无（可选注入）| 6 个文件（3 新增 + 3 修改）|

每项完成后均可独立测试和上线。

---

## 测试策略

- BM25 缓存：跑现有 `run_rag_eval.py`，对比前后输出一致
- SQLite：跑同样的入库 + 问答流程，对比 JSON 和 SQLite 返回一致
- 跨文档：curl 分别测试有 doc_id 和无 doc_id 的 ask 接口
- Redis：断网模拟 Redis 不可用，验证降级到无缓存模式
