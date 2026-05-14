# RAGX：OCR + RAG 文档问答系统

一个面向文档问答场景的 **OCR + RAG** 系统。上传文档（PDF/TXT/MD/DOCX）后，系统自动解析、分块、建索引，支持混合检索 + 重排 + 拒答 + LLM 生成，返回带引用页码的答案。配有完整的面试问答笔记，帮助理解 RAG 各环节的设计思路。

## 快速开始

### 1. 前置条件

- **Python** 3.10~3.12（PaddleOCR/torch 兼容性最好）
- **Redis** ≥ 6.x（可选，不配也能跑，仅影响检索缓存）

### 2. 环境 & 依赖

```bash
python -m venv venv                          # 创建虚拟环境
venv\Scripts\activate   # Windows           # 激活
source venv/bin/activate # macOS/Linux

pip install -r requirements.txt              # 安装依赖
# 国内镜像: pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
```

### 3. 配置 API Key

```bash
cp .env.example .env   # 创建 .env（.env 已在 .gitignore 中，需要你手动新建）
```

**唯一必填项** — 阿里云百炼 API Key：

```ini
DASHSCOPE_API_KEY=sk-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

> 不配 Key 也能启动，但 LLM 会退化为拼接原文，Embedding 退化为 Hash 向量，检索精度大幅下降。

获取方式：[阿里云百炼](https://bailian.console.aliyun.com/) → 开通模型服务 → 创建 API Key。

可选修改项（`.env` 中均有默认值）：

```ini
LLM_MODEL=qwen3.6-flash          # 默认，也可换 qwen3-max
REDIS_URL=redis://localhost:6379/0   # 不配则缓存自动降级
RERANK_MODE=bge                  # 需额外安装 FlagEmbedding + torch
```

### 4. 运行

```bash
python run.py
# 或 uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

浏览器打开 `http://localhost:8000` → 上传文档 → 提问。

```bash
# 健康检查
curl http://localhost:8000/health   # → {"status": "ok"}
```

### 5. Docker（可选）

```bash
docker compose up --build
```

### 6. 可选依赖

- **PaddleOCR**（已含在 requirements.txt，首次运行自动下载 15MB 模型）
  - Windows 安装报错时：先 `pip install paddlepaddle==3.0.0b1 -i https://www.paddlepaddle.org.cn/packages/stable/cpu/`
- **BGE Reranker**：`pip install torch --index-url https://download.pytorch.org/whl/cpu && pip install FlagEmbedding>=1.2.0`，然后在 `.env` 设 `RERANK_MODE=bge`

---

## 项目架构速览

FastAPI 入口
  ├─ app/main.py           — 应用创建、静态文件挂载、路由注册
  ├─ app/api/router.py     — 路由分发（/documents, /qa）
  │
  ├─ app/api/routes/
  │   ├─ documents.py      — 上传/列表/详情 3 个接口
  │   └─ qa.py             — 问答/日志/指标 3 个接口
  │
  ├─ app/models/
  │   ├─ schemas.py        — 16 个 Pydantic 模型，贯穿全链路
  │   └─ database.py       — SQLAlchemy ORM 模型（DocumentModel / ChunkModel / QALogModel）
  │
  ├─ app/database.py       — 引擎创建 / SessionLocal / init_db
  │
  ├─ app/repositories/
  │   └─ sql_repository.py — SQLite + SQLAlchemy 持久化层（替代本地 JSON）
  │
  ├─ app/services/
  │   ├─ cache/
  │   │   └─ redis_client.py  — RedisCache 可选缓存（无 Redis 时自动降级）
  │   │
  │   ├─ ingestion/        — 文档入库子链路
  │   │   ├─ pdf_parser.py       — PyMuPDF 提取 + OCR 回退
  │   │   ├─ ocr_service.py      — PaddleOCR（可选）
  │   │   ├─ text_parser.py      — TXT/MD/DOCX 解析
  │   │   ├─ text_cleaner.py     — 空格清洗
  │   │   ├─ chunker.py          — 固定窗口 + 结构化分块（双模式）
  │   │   └─ ingestion_service.py— 入库总调度（含 BM25/Redis 缓存失效）
  │   │
  │   ├─ retrieval/         — 检索子链路
  │   │   ├─ tokenizer.py        — 轻量中英文分词（英文+中文2-gram/3-gram）
  │   │   ├─ embedding_service.py— 阿里云百炼 Embedding + MD5 Hash 回退
  │   │   ├─ chroma_store.py     — ChromaDB 持久化 + 内存回退
  │   │   ├─ bm25_store.py       — 自实现 BM25 + 预计算缓存
  │   │   ├─ hybrid_retriever.py — RRF 融合 / 加权融合 双模式 + Redis 缓存
  │   │   └─ reranker.py         — BGE Cross-Encoder / 规则精排 双模式
  │   │
  │   └─ generation/        — 问答生成子链路
  │       ├─ query_rewriter.py   — 启发式改写 + LLM 改写 双模式
  │       ├─ query_router.py     — 7 类问题启发式路由 + 动态参数调整
  │       ├─ qa_service.py       — 问答主链路调度器（支持跨文档检索）
  │       ├─ refusal_guard.py    — 3 层拒答规则（top1/平均分/关键词支撑）
  │       ├─ answer_generator.py — LLM 生成 + 本地回退 双模式
  │       └─ metrics_service.py  — 问答指标聚合
  │
  └─ app/services/dependencies.py — 依赖装配（项目总配线板）


这个 README 不是“功能宣传版”，而是“带你读懂代码版”。

目标只有一个：

**让你看完后能明白这个 RAG 项目每个模块在做什么、为什么这样做、代码里是怎么实现的。**


---

## 1. 这个项目到底是什么

这是一个面向文档问答场景的 `OCR + RAG` 系统。

用户上传文档后，系统会：

1. 解析文档
2. 必要时做 OCR
3. 清洗文本
4. 切成 chunk
5. 做 embedding
6. 建索引
7. 用户提问时做检索
8. 重排候选结果
9. 生成答案
10. 返回引用、页码、置信度和拒答结果

一句话：

**它不是一个单纯聊天机器人，而是一个“基于文档证据回答问题”的系统。**

---

## 2. 完整数据流全景：从上传到回答

整个系统由 **三条管线** 串联而成，每条管线包含若干子模块。以下以"调用链"粒度展示每个步骤经过的文件和函数。

### 2.1 文档入库管线（Ingestion Pipeline）

```
用户 POST /api/v1/documents/upload (form-data: file)
  │
  ├─ app/api/routes/documents.py
  │   └─ upload_document()
  │      └─ ingestion_service.ingest_upload(file)
  │
  ├─ app/services/ingestion/ingestion_service.py
  │   └─ ingest_upload()
  │      ├─ ① 生成 doc_id = "doc_{uuid4().hex[:12]}"
  │      ├─ ② 文件落盘到 data/uploads/{doc_id}_{filename}
  │      ├─ ③ _extract_pages_by_type()
  │      │    ├─ .pdf  → pdf_parser.extract_pages()
  │      │    │          ├─ fitz.open(file_path)
  │      │    │          └─ 对每页:
  │      │    │               ├─ page.get_text("text") → source="pdf_text"
  │      │    │               └─ 失败则 ocr_service.extract_page_text()
  │      │    │                    ├─ page.get_pixmap(Matrix(2.0)) → 144DPI
  │      │    │                    ├─ PaddleOCR.predict(image_array)
  │      │    │                    └─ _flatten_result() → 去重合并
  │      │    └─ .txt/.md/.docx → text_parser.extract_pages()
  │      │
  │      ├─ ④ 对每页文本:
  │      │    ├─ text_cleaner.clean()
  │      │    │    ├─ 全角空格→半角
  │      │    │    ├─ 多空格→单空格
  │      │    │    └─ 多换行→双换行
  │      │    ├─ (mode=structured) structured_chunker.split_structured()
  │      │    │    └─ 按标题结构分组，保留 heading_path
  │      │    ├─ (mode=fixed) chunker.split(chunk_size=500, overlap=80)
  │      │    │    └─ 固定窗口滑动切分
  │      │    └─ (mode=sentence_small2big) sentence_chunker.split()
  │      │         ├─ 按句子边界分割 → 聚合为 minichunk (~200字符)
  │      │         ├─ 合并 minichunk → parent chunk (~800字符)
  │      │         └─ minichunk 带 parent_chunk_id 指针
  │      │
  │      ├─ ⑤ 构建 ChunkRecord[]
  │      │    ├─ fixed/structured: chunk_id = "{doc_id}_{page}_{index}"
  │      │    └─ small2big: minichunk 含 parent_chunk_id，parent 只存 SQLite
  │      │
  │      ├─ ⑥ 持久化
  │      │    ├─ repository.save_document()     → SQLite documents 表
  │      │    ├─ repository.save_chunks()       → SQLite chunks 表
  │      │    └─ vector_store.index_document()
  │      │         ├─ embedding_service.embed_texts()
  │      │         │    ├─ (有 key) 阿里云百炼 text-embedding-v4
  │      │         │    └─ (无 key) MD5 Hash → BoW → L2 归一化
  │      │         └─ chroma.collection.add()
  │      │
  │      └─ ⑦ 缓存失效
  │           ├─ bm25_retriever.invalidate()
  │           └─ cache_service.invalidate_doc()
  │
  └─ 返回 DocumentRecord → 用户看到"上传成功，状态=indexed"
```

### 2.2 问答管线（QA Pipeline）

```
用户 POST /api/v1/qa/ask (JSON: {mode, doc_ids, question})
  │
  ├─ app/api/routes/qa.py
  │   └─ ask_question(payload: AskRequest)
  │      ├─ 校验文档存在 + 状态=indexed
  │      └─ qa_service.answer_question(mode, doc_ids, question)
  │
  ├─ app/services/generation/qa_service.py
  │   └─ answer_question_debug()
  │      │
  │      │  ╔══════════════════════════════════════╗
  │      │  ║  ① Query Rewrite（改写）             ║
  │      │  ╚══════════════════════════════════════╝
  │      ├─ query_rewriter.rewrite()
  │      │    ├─ (默认) heuristic: 去停用词、拆疑问句
  │      │    └─ (可选) LLM 模式
  │      └─ 产出 rewritten_question
  │
  │      │  ╔══════════════════════════════════════╗
  │      │  ║  ② Query Router（路由+越界拒答）    ║
  │      │  ╚══════════════════════════════════════╝
  │      ├─ query_router.route()
  │      │    ├─ 正则匹配 8 类问题，每类对应不同检索参数:
  │      │    │    ├─ definition   → cand=10, top=3, v=0.7, b=0.3
  │      │    │    ├─ procedure    → cand=12, top=4, v=0.5, b=0.5
  │      │    │    ├─ time_location→ cand=10, top=3, v=0.4, b=0.6
  │      │    │    ├─ department   → cand=10, top=3, v=0.3, b=0.7
  │      │    │    ├─ permission   → cand=8,  top=2, v=0.7, b=0.3
  │      │    │    ├─ comparison   → cand=10, top=3, v=0.8, b=0.2
  │      │    │    ├─ out_of_scope → pre_refuse=True  ← 提前拦截
  │      │    │    └─ general      → cand=8,  top=3, v=0.7, b=0.3
  │      │    └─ ❌ 越界问题直接拒答，省掉后续全流程
  │      │
  │      │  ╔══════════════════════════════════════╗
  │      │  ║  ③ Hybrid Retrieval（混合检索）     ║
  │      │  ╚══════════════════════════════════════╝
  │      ├─ hybrid_retriever.search_debug()
  │      │    ├─ 向量支路:
  │      │    │    ├─ embedding_service.embed_query() → 1024 维
  │      │    │    └─ chroma_store.search()
  │      │    │         └─ _distance_to_score() → 1/(1+d)
  │      │    │
  │      │    ├─ BM25 支路:
  │      │    │    ├─ tokenizer.tokenize_text()
  │      │    │    ├─ BM25Retriever._build_index() → 预计算统计量
  │      │    │    └─ _bm25_score(idf, tf× (k₁+1)/(tf+k₁(1-b+b×len/avg)))
  │      │    │
  │      │    └─ 融合（选其一）:
  │      │         ├─ (默认) RRF: score = 1/(60+rank_v) + 1/(60+rank_b)
  │      │         └─ (可选) 加权: 归一化后 0.7v + 0.3b
  │      │
  │      │  ╔══════════════════════════════════════╗
  │      │  ║  ④ Reranker（重排）                 ║
  │      │  ╚══════════════════════════════════════╝
  │      ├─ reranker.rerank_debug()
  │      │    ├─ (默认) 规则重排:
  │      │    │    coverage = |查询词 ∩ 文档词| / |查询词|
  │      │    │    final   = 0.6 × 归一化基础分 + 0.4 × coverage
  │      │    └─ (可选) BGE: FlagReranker.compute_score()
  │      │
  │      │  ╔══════════════════════════════════════╗
  │      │  ║  ⑤ RefusalGuard（拒答判断）         ║
  │      │  ╚══════════════════════════════════════╝
  │      ├─ refusal_guard.evaluate()
  │      │    ├─ 关卡 0: citations 为空                   → no_evidence
  │      │    ├─ 关卡 1: best_score < 0.12                → low_top_score
  │      │    ├─ 关卡 2: avg_score (top 3) < 0.08         → low_avg_score
  │      │    └─ 关卡 3: 关键词支撑率 < 0.05              → low_query_support
  │      │    ❌ 任一关卡触发 → 直接拒答，不进 LLM
  │      │
  │      │  ╔══════════════════════════════════════╗
  │      │  ║  ⑥ Answer Generator（生成答案）     ║
  │      │  ╚══════════════════════════════════════╝
  │      └─ answer_generator.generate()
  │           ├─ (有 key) LLM: qwen3.6-flash + citations 作为上下文
  │           └─ (无 key) 本地回退: 拼接最相关证据文本
  │
  ├─ ⑦ 构建 AskResponse → 返回答案/引用/置信度/拒答原因
  │
  └─ ⑧ 保存 QALog → SQLite qa_logs 表
       └─ 包含完整 PipelineTiming（各阶段耗时）
```

### 2.3 数据模型全景

| 层 | 技术 | 用途 |
|----|------|------|
| API 校验 | Pydantic（schemas.py） | 请求/响应格式定义与校验 |
| 持久化 | SQLAlchemy + SQLite（database.py） | documents / chunks / qa_logs 三表 |
| 向量索引 | ChromaDB（chroma_store.py） | embedding → 相似度检索 |
| 检索缓存 | Redis（可选，自动降级） | 混合检索结果缓存 |

---

## 3. 先看整体主链路

## 3.1 文档入库链路

```text
上传文件
  -> 判断文件类型
  -> 文本解析 / OCR
  -> 文本清洗
  -> chunk 切分（结构化分块 / 固定窗口）
  -> 保存文档元数据和 chunk（含 section_title / heading_path）
  -> 做 embedding
  -> 写入 Chroma（含 section 信息）
```

## 3.2 问答链路

```text
用户提问
  -> Query Rewrite（改写为适合检索的查询）
  -> Query Router（判断问题类型，动态调整检索策略）
  -> 混合检索（BM25 + Chroma + RRF 融合排序）
  -> rerank（规则精排 / BGE-Reranker）
  -> 构造 citations（含 section 信息）
  -> refusal guard 判断是否拒答 / 路由提前拒答
  -> LLM 生成答案 / 本地回退回答
  -> 记录问答日志（含完整 trace）
  -> 返回答案、引用、置信度、拒答原因、问题类型
```

这个项目最重要的不是“调用了一次模型 API”，而是：

- 文档处理链路
- 检索链路
- 引用链路
- 拒答链路
- 日志与评测链路

---

## 4. 项目现在做到哪里了

当前这个仓库已经不是空骨架，而是一个能跑通的 Workflow 版 RAG 系统。

已经完成的能力包括：

- `FastAPI` 服务入口
- 文档上传接口
- 支持 `PDF / TXT / MD / DOCX`
- 文本 PDF 解析
- 扫描件 OCR 分支
- 文本清洗与结构化分块（标题/编号识别 + heading_path）
- `Chroma` 向量索引
- `BM25 + Chroma` 混合检索 + RRF 融合排序 + **BM25 持久化缓存**
- rerank（规则精排 / BGE-Reranker 双模式）
- 引用与页码返回（含 section_title）
- Query Router 查询路由（7 种问题类型动态策略）
- 多规则拒答 + 越界问题提前拒答
- 问答日志与完整 trace（含路由/检索/拒答/pipeline 耗时）
- 基础评测指标 + RAGAS 标准评测
- **SQLite + SQLAlchemy 持久化层**（替代本地 JSON，支持并发和条件查询）
- **显式模式切换的跨文档检索**（single / multi / all 三种模式，不再用 doc_id 隐式控制）
- **Redis 缓存**（可选的检索结果缓存，无 Redis 时自动降级）
- **日志自动滚动**（qa_logs 超过 2000 条自动清理最旧记录）
- **前端重设计**（左-右布局 + 文档多选 + 对话历史保留）

当前还没有做的重点包括：

- `MySQL`
- 正式 `Dockerfile / Docker Compose`
- 更完整的异步任务体系
- 企业级权限隔离

所以你可以把它理解成：

**现在已经是“能演示、能讲清”的版本，但还不是“企业服务升级版”。**

---

## 5. 先从入口看项目怎么启动

文件：

- [app/main.py](/d:/Code/Python/LLM项目/RAG/app/main.py)

这里做了几件很基础但很关键的事：

1. 创建 `FastAPI` 应用
2. 挂载静态前端页面
3. 注册 API 路由
4. 提供 `/health` 健康检查
5. 把首页指向前端页面

你可以把它理解成：

- `main.py` 决定“这个项目作为 Web 服务怎么跑起来”

---

## 6. 依赖装配层：项目的”总配线板”

文件：

- [app/services/dependencies.py](/d:/Code/Python/LLM项目/RAG/app/services/dependencies.py)

这是这个项目非常值得看的一层。

这里把所有核心模块实例化并串起来：

- `JsonRepository`
- `EmbeddingService`
- `ChromaVectorStore`
- `BM25Retriever`
- `HybridRetriever`（支持 RRF / 加权融合）
- `Reranker`（支持规则 / BGE 双模式）
- `RefusalGuard`
- `QueryRewriter`
- `QueryRouter`（7 种问题类型路由）
- `OCRService`
- `PDFParser`
- `TextParser`
- `TextCleaner`
- `Chunker` / `StructuredChunker`
- `IngestionService`
- `AnswerGenerator`
- `QAMetricsService`
- `QAService`

这层的作用是：

**把“入库模块、检索模块、生成模块、评测模块”真正接成一个系统。**

如果你想快速搞懂项目组件关系，这个文件是最值得读的之一。

---

## 7. 配置层：项目的可调参数都在这里

文件：

- [app/core/config.py](/d:/Code/Python/LLM项目/RAG/app/core/config.py)

这里集中管理了：

- 数据目录
- 上传目录
- 元数据目录
- Chroma 目录
- chunk 大小和 overlap
- 检索参数
- rerank 参数
- 拒答阈值
- OCR 语言
- LLM / embedding 模型配置
- API Key 和超时配置

这一层的意义是：

- 不把参数写死在业务代码里
- 后面调 chunk、调 top-k、调拒答规则时更方便

升级后新增了以下配置参数：

- `HYBRID_FUSION_METHOD` — 融合方式：`rrf`（基于排名）或 `weighted`（加权归一化）
- `RRF_K` — RRF 平滑参数
- `RERANK_MODE` — 精排模式：`rule`（规则）或 `bge`（模型）
- `BGE_RERANKER_MODEL` — BGE reranker 模型名
- `STRUCTURED_CHUNKING` — 是否启用结构化分块
- `CHUNKING_MODE` — 分块模式：`structured`（结构化）、`fixed`（固定窗口）、`sentence_small2big`（句子级+小大块）
- `MINI_CHUNK_SIZE` — 小大块模式下 minichunk 的目标字符数（默认 200）
- `PARENT_CHUNK_SIZE` — 小大块模式下 parent chunk 的目标字符数（默认 800）

你现在可以重点记住这些参数的作用：

- `CHUNK_SIZE` / `CHUNK_OVERLAP` / `CHUNKING_MODE`
- `MINI_CHUNK_SIZE` / `PARENT_CHUNK_SIZE`
- `TOP_K` / `HYBRID_CANDIDATE_K`
- `HYBRID_VECTOR_WEIGHT` / `HYBRID_BM25_WEIGHT`
- `RERANK_ALPHA`
- `RETRIEVAL_SCORE_THRESHOLD`
- `REFUSAL_MIN_AVG_SCORE` / `REFUSAL_MIN_SUPPORT`

---

## 8. 数据模型层：系统里流转的数据长什么样

文件：

- [app/models/schemas.py](/d:/Code/Python/LLM项目/RAG/app/models/schemas.py)

这里定义了项目中的核心结构：

- `DocumentRecord` / `ChunkRecord` / `Citation`
- `AskRequest` / `AskResponse`
- `QALogRecord` / `QAMetricsResponse`
- `QueryRewriteTrace` / `QueryRouteTrace` / `RetrievalTraceItem` / `RefusalTrace` / `PipelineTiming`

这些模型的作用是：

- 让数据结构统一
- 让 API 输入输出更清楚
- 让 trace 体系完整记录每个阶段的中间结果

比如这个项目里最重要的几个结构是：

### `ChunkRecord`

表示文档切分后的一个片段：

- 属于哪个文档、来自哪一页
- 文本内容、token_count
- `section_title` — 所在章节标题（结构化分块后）
- `heading_path` — 标题层级路径，如 `["第一章", "第一条"]`

### `Citation`

表示回答时引用的证据：

- 页码、原文片段、文件名、分数
- `section_title` — 证据来源的章节名

### `QueryRouteTrace`

记录查询路由的分类结果：

- `route_type` — 问题类型（definition / procedure / 等）
- `candidate_k` / `top_k` / `vector_weight` / `bm25_weight` — 动态调整后的参数
- `pre_refuse` — 是否提前拒答（out_of_scope 时）
- `enhance_keyword` — 是否增强关键词检索

这就是为什么系统最后能返回"答案 + 引用来源 + 章节信息"。

---

## 9. 持久化层：SQLite + SQLAlchemy

文件：

- [app/models/database.py](/d:/Code/Python/LLM项目/RAG/app/models/database.py) — ORM 模型定义
- [app/database.py](/d:/Code/Python/LLM项目/RAG/app/database.py) — 引擎创建 / SessionLocal / init_db
- [app/repositories/sql_repository.py](/d:/Code/Python/LLM项目/RAG/app/repositories/sql_repository.py) — SqlRepository 实现

当前仓库使用 **SQLite + SQLAl.hemy 2.x** 作为持久化层，替代了早期的本地 JSON 文件方案。

### Schema 设计

三张表：

- `documents` — 文档元数据（doc_id PK、file_name、page_count、chunk_count、source_type 等）
- `chunks` — 文档分块（chunk_id UNIQUE、doc_id FK、text、token_count、section_title、heading_path）
- `qa_logs` — 问答日志（log_id UNIQUE、question、answer、confidence、refused、full_record 等）

关键设计：

- `heading_path` 存 JSON 字符串，读写时 `json.dumps` / `json.loads` 转换
- `full_record` 存完整 `QALogRecord` 的 JSON，嵌套结构（retrieval_trace / refusal_trace）不拆表
- 扁平字段（question / answer / confidence）做索引列供列表查询和过滤

### 并发与性能

- `check_same_thread=False` — 允许 FastAPI 多线程访问
- WAL journal mode — 提高并发读性能
- 日志自动滚动 — `save_qa_log()` 检查总行数，超过 2000 条时删除最旧记录

### 迁移说明

现有 JSON 数据可通过迁移脚本导入 SQLite：

```bash
python scripts/migrate_json_to_sqlite.py
```

脚本会读取 `data/metadata/documents.json`、`chunks/*.json`、`qa_logs.json`，写入 SQLite 后即可切换。JSON 文件保留作为备份。

---

## 10. 文档入库模块：为什么上传后能变成可检索文本

核心文件：

- [app/services/ingestion/ingestion_service.py](/d:/Code/Python/LLM项目/RAG/app/services/ingestion/ingestion_service.py)
- [app/services/ingestion/pdf_parser.py](/d:/Code/Python/LLM项目/RAG/app/services/ingestion/pdf_parser.py)
- [app/services/ingestion/ocr_service.py](/d:/Code/Python/LLM项目/RAG/app/services/ingestion/ocr_service.py)
- [app/services/ingestion/text_parser.py](/d:/Code/Python/LLM项目/RAG/app/services/ingestion/text_parser.py)
- [app/services/ingestion/text_cleaner.py](/d:/Code/Python/LLM项目/RAG/app/services/ingestion/text_cleaner.py)
- [app/services/ingestion/chunker.py](/d:/Code/Python/LLM项目/RAG/app/services/ingestion/chunker.py)

## 10.1 `IngestionService` 在做什么

它是文档入库的总调度器。

主要流程是：

1. 生成 `doc_id`
2. 保存上传文件到 `data/uploads`
3. 按文件类型提取页面文本
4. 清洗每页文本
5. 把每页文本切成多个 chunk
6. 生成 `ChunkRecord`
7. 保存文档和 chunk 元数据
8. 调用向量库建立索引

也就是说：

**`IngestionService` 负责把“一个上传文件”变成“可检索的 chunk 集合”。**

## 10.2 `PDFParser` 为什么重要

它负责判断一个 PDF 页到底怎么取文本。

实现逻辑非常清楚：

- 如果 `page.get_text("text")` 能直接取到文本，就走文本 PDF 分支
- 如果拿不到文本，就调用 `OCRService`
- 如果 OCR 也没成功，就放一个 placeholder

它最后还会给文档打上 `source_type`：

- `pdf_text`
- `ocr`
- `mixed`
- `ocr_placeholder`

这层的作用是：

**统一处理文本 PDF 和扫描件 PDF。**

## 10.3 `OCRService` 在做什么

它做的事情是：

1. 把 PDF 页渲染成图片
2. 用 `PaddleOCR` 做识别
3. 把 OCR 结果压平成纯文本
4. 做简单去重

为什么要单独拆这个类：

- 让 OCR 成为独立能力
- 后面换 OCR 实现会更方便

## 10.4 `TextParser` 在做什么

它负责处理非 PDF 文本类文件：

- `.txt`
- `.md`
- `.docx`

这部分设计很简单：

- `txt / md` 直接读文本
- `docx` 用 `python-docx` 抽段落
- 当前统一当成单页文本源处理

## 10.5 `TextCleaner` 在做什么

现在的清洗逻辑很轻：

- 替换全角空格
- 合并多余空格
- 合并过多空行

这层当前不复杂，但它的意义很大：

- 防止脏文本直接进入 chunking 和 embedding

## 10.6 `Chunker` / `StructuredChunker` 在做什么

项目现在支持两种切分模式，通过 `STRUCTURED_CHUNKING` 配置切换：

### 固定窗口切分（`Chunker`）

原来的默认方式：

- 按固定 `chunk_size` + `overlap` 切分
- 简单稳定，但不保留文档结构

### 结构化分块（`StructuredChunker`）

按标题结构的智能切分方式，对制度条款、报告类文档更友好：

1. **标题识别**：支持 Markdown 标题（`#`/`##`）、中文文章标题（第X章/第X条）、中文编号（一、二、/(一)(二)）
2. **按标题分组**：内容组织到最近标题下，保留 `heading_path` 层级
3. **过长 section 二次切分**：超过 `chunk_size` 1.5 倍的 section 按固定窗口再切
4. **Metadata 同步**：`ChunkRecord` 写入 `section_title` / `heading_path`，Chroma metadata 同步记录

它的作用是：

- 同一条制度条款不再被硬切断
- 标题和正文关系得以保留
- 引用可以追溯到具体章节

### 句子级感知分块 + Small-to-Big 检索（`SentenceChunker`）

新增的第三模式，通过 `CHUNKING_MODE=sentence_small2big` 开启。设计目标：**检索精度与上下文完整性的平衡**。

**分块阶段：**

```
文本 → 按句子边界分割（。！？.!? + 段落）
     → 聚合句子到 minichunk（~200 字符）→ 用于向量检索（精度高）
     → 合并 minichunk 到 parent chunk（~800 字符）→ 用于 LLM 上下文（信息完整）
```

- 每个 minichunk 记录 `parent_chunk_id` 指向所属 parent chunk
- 只有 minichunk 进入 ChromaDB 索引
- parent chunk 只存 SQLite，不占向量索引空间

**检索阶段（小→大扩上下文）：**

```
用户提问
  → 检索命中 minichunk（精准，聚焦单一主题）
  → 通过 parent_chunk_id 查出 parent chunk（完整上下文）
  → 去重后送入 Reranker + LLM
```

**面试价值：** 这个设计解决了 RAG 中"检索精度 vs 上下文完整"的矛盾。minichunk 小则向量聚焦（精确率↑），parent chunk 大为 LLM 提供足够信息（召回率↑）。两阶段的 trade-off 是面试高频考点。

---

## 11. embedding 和索引层：为什么文档能被语义检索

核心文件：

- [app/services/retrieval/embedding_service.py](/d:/Code/Python/LLM项目/RAG/app/services/retrieval/embedding_service.py)
- [app/services/retrieval/chroma_store.py](/d:/Code/Python/LLM项目/RAG/app/services/retrieval/tokenizer.py)

## 11.1 `EmbeddingService` 在做什么

它负责把文本变成向量。

当前实现有两层：

### 第一层：优先走真实 embedding 模型

如果配置了 API Key，就调用：

- 阿里云百炼兼容接口
- `text-embedding-v4`

### 第二层：如果外部 embedding 不可用，就回退到本地 embedding

本地回退实现不是“真 embedding 模型”，而是一个轻量的 hash 向量方案：

- 先分词
- 统计 token 频次
- 用 `md5` 把 token 哈希到固定维度
- 做归一化

这层的意义不是追求最好效果，而是：

**即使没有外部 embedding 服务，整个系统仍然能跑。**

## 11.2 `ChromaVectorStore` 在做什么

它负责：

- 建立向量索引
- 删除旧索引
- 把 chunk 写入 Chroma
- 按 query 做向量检索

值得注意的点：

### 它支持持久化和回退

默认优先用：

- `chromadb.PersistentClient`

如果本地持久化初始化失败，就回退到：

- 内存模式 `chromadb.Client()`

这说明作者已经考虑到了：

- 本地向量库文件损坏
- 文件被占用
- 演示环境不稳定

### 它为什么还要依赖 repository

因为 Chroma 返回的是 id 和距离，不直接返回完整业务对象。

所以它还会：

- 再去本地 repository 里把 `chunk_id -> ChunkRecord` 映射回来

这样后面才能继续走 citations、页码和日志链路。

---

## 12. 检索层：为什么不是只靠向量检索

核心文件：

- [app/services/retrieval/bm25_store.py](/d:/Code/Python/LLM项目/RAG/app/services/retrieval/bm25_store.py)
- [app/services/retrieval/hybrid_retriever.py](/d:/Code/Python/LLM项目/RAG/app/services/retrieval/hybrid_retriever.py)
- [app/services/retrieval/reranker.py](/d:/Code/Python/LLM项目/RAG/app/services/retrieval/reranker.py)
- [app/services/retrieval/tokenizer.py](/d:/Code/Python/LLM项目/RAG/app/services/retrieval/tokenizer.py)

## 12.1 `tokenizer.py` 为什么重要

这个项目没有直接依赖外部分词器，而是自己实现了一个轻量 tokenizer。

逻辑是：

- 英文 / 数字：按 `[a-z0-9_]+` 取 token
- 中文：保留整段中文块
- 同时生成中文 2-gram 和 3-gram

这层的作用是：

- 让 BM25 和本地 embedding 回退模式都能更好支持中文

## 12.2 `BM25Retriever` 在做什么

它是一个纯本地实现的 BM25 检索器。

做的事情包括：

- 从 repository 取出当前文档的所有 chunk
- 分词
- 统计词频和文档频率
- 按 BM25 公式算分
- 返回 top-k

为什么要有 BM25：

- 向量检索擅长语义相近
- BM25 更擅长关键词、术语、编号这类字面命中

## 12.3 `HybridRetriever` 在做什么

它把：

- 向量检索结果
- BM25 检索结果

做融合。支持两种融合模式：

### 模式一：RRF 融合排序（默认）

RRF（Reciprocal Rank Fusion）是一种基于排名的融合策略：

$$ \text{RRF score} = \sum \frac{1}{k + \text{rank}_i} $$

- 将向量检索排名和 BM25 排名分别代入 RRF 公式
- 对分数尺度不敏感，比加权归一化更稳定
- 某一路分数异常高时不会影响最终排序

### 模式二：加权融合

1. 分别取候选
2. 把两边的分数做 min-max 归一化
3. 按 `HYBRID_VECTOR_WEIGHT` / `HYBRID_BM25_WEIGHT` 加权求和
4. 合并排序

这里的核心思想是：

**让语义检索和关键词检索互补。**

当 Query Router 介入时，还可以根据问题类型动态调整向量/BM25 权重。

## 12.4 `Reranker` 在做什么

项目现在支持两级 rerank 策略，通过 `RERANK_MODE` 配置切换：

### BGE 模型精排（`RERANK_MODE=bge`）

- 使用 `BAAI/bge-reranker-v2-m3` cross-encoder 模型
- 对 query 和每个候选 chunk 做深度语义匹配打分
- 比规则 rerank 更适合语义相关但关键词不一致的场景
- 依赖：`pip install FlagEmbedding`（需 torch）

### 规则精排（`RERANK_MODE=rule`，默认）

轻量规则版 reranker，思路是：

- 先取基础检索分
- 再看 query terms 在 chunk 里的覆盖度
- 如果有直接子串命中，再给一点 bonus
- 最后按融合分重新排序

### 自动回退

BGE 模式加载失败或推理异常时，自动回退到规则精排，保证链路不中断。

这层为什么重要：

- 检索阶段重在"别漏"
- rerank 阶段重在"把最适合回答的证据提前"

---

## 13. 生成层：为什么能回答、为什么有时会拒答

核心文件：

- [app/services/generation/qa_service.py](/d:/Code/Python/LLM项目/RAG/app/services/generation/qa_service.py)
- [app/services/generation/answer_generator.py](/d:/Code/Python/LLM项目/RAG/app/services/generation/answer_generator.py)
- [app/services/generation/refusal_guard.py](/d:/Code/Python/LLM项目/RAG/app/services/generation/refusal_guard.py)
- [app/services/generation/metrics_service.py](/d:/Code/Python/LLM项目/RAG/app/services/generation/metrics_service.py)

## 13.1 `QAService` 是问答主链路调度器

这个类最关键。

它把整个问答流程串起来：

1. **Query Rewrite** — 改写问题为更适合检索的形式（如去掉礼貌用语）
2. **Query Router** — 判断问题类型（definition / procedure / out_of_scope 等），动态调整检索参数
3. **混合检索** — ChromaDB 向量检索 + BM25 关键词检索，按 RRF/加权融合
4. **Rerank** — 规则精排或 BGE-Reranker，选出最终证据
5. **生成 citations** — 构造含 section_title 的引用列表
6. **RefusalGuard** — 判断证据是否充分，或路由阶段是否已提前拒答
7. **AnswerGenerator** — LLM 生成答案 / 本地回退
8. **保存问答日志** — 记录完整 trace（路由、检索、拒答、耗时）

所以：

**`QAService` 就是这个项目真正的问答总控。**

每次问答都会产生一条完整的 `QALogRecord`，包含：
- `rewrite_trace` — 改写前后对比
- `query_route_trace` — 问题类型和参数调整
- `retrieval_trace` — 每个候选的向量分、BM25 分、融合分、rerank 分
- `refusal_trace` — 拒答阈值和实际分数
- `pipeline_timing` — 各阶段耗时

## 13.2 `RefusalGuard` 在做什么

它不是只靠 prompt 让模型拒答，而是单独做规则判断。

规则主要包括：

- 没有 citations -> 拒答
- top1 分数太低 -> 拒答
- top 几个证据平均分太低 -> 拒答
- query 和证据支撑度太弱 -> 拒答

这层的价值非常大：

- 拒答不再完全依赖模型“自觉”
- 可以把风险控制前置到生成前

## 13.3 `AnswerGenerator` 在做什么

它负责两种回答模式：

### 模式一：正常调用 LLM

如果配置了 API Key：

- 构造 system prompt
- 把 citations 组织成证据上下文
- 调阿里云百炼兼容接口生成答案

### 模式二：本地回退回答

如果没有 API Key 或外部服务失败：

- 不让系统直接崩掉
- 自动退回到基于最相关证据的本地回答模式

这层设计对演示特别友好，因为：

**即使没配模型服务，整个项目也仍然能跑。**

## 13.4 `QAMetricsService` 在做什么

它负责把问答日志聚合成一些核心指标：

- 总问答数
- 回答数
- 拒答数
- 拒答率
- 平均置信度
- 平均时延
- 平均引用数
- 拒答原因分布

这层的意义是：

- 项目不只是“跑通”
- 还能“量化观察效果”

---

## 14. API 层：外部怎么和系统交互

核心文件：

- [app/api/routes/documents.py](/d:/Code/Python/LLM项目/RAG/app/api/routes/documents.py)
- [app/api/routes/qa.py](/d:/Code/Python/LLM项目/RAG/app/api/routes/qa.py)

## 14.1 文档相关接口

### `POST /api/v1/documents/upload`

作用：

- 上传文件
- 校验文件格式
- 触发入库

### `GET /api/v1/documents`

作用：

- 列出所有文档摘要信息

### `GET /api/v1/documents/{doc_id}`

作用：

- 查看指定文档的详细信息

## 14.2 问答相关接口

### `POST /api/v1/qa/ask`

作用：

- 传入 `{mode, doc_ids, question}`，返回 `{answer, citations, confidence, refused, refusal_reason}`
- `mode` 支持三种模式：
  - `"single"` — 单文档检索，`doc_ids` 传一个文档 ID
  - `"multi"` — 多文档检索，`doc_ids` 传多个文档 ID
  - `"all"` — 跨全部文档检索，`doc_ids` 传空数组
- 模式切换在前端通过左侧面板的 radio 按钮操作

### `GET /api/v1/qa/logs`

作用：

- 查看最近问答日志

### `GET /api/v1/qa/metrics`

作用：

- 查看聚合评测指标

---

## 15. 前端层：为什么还能直接在页面上演示

目录：

- [app/static](</d:/Code/Python/LLM项目/RAG/app/static>)

### 布局

前端采用 **左-右两栏布局**：

- **左侧面板** — 文档管理区
  - 上传文档表单
  - 检索模式切换（全部文档 / 单文档 / 多文档）
  - 文档列表（含勾选框，根据模式切换点选/多选行为）
- **右侧对话区** — 问答交互区
  - 对话历史完整保留（页面刷新后清空，session 级别）
  - 每条消息展示 meta 标签（拒答/已回答/本地回退）和置信度
  - 引用证据折叠展示（页码、分数、原文片段）

### 设计思路

- 不再用 `doc_id` 字段是否为空来隐式判断检索范围
- 用户通过 radio 按钮显式选择检索模式，前端根据模式切换文档勾选行为

---

## 16. 数据目录：为什么你会看到这些文件

目录：

- [data/uploads](</d:/Code/Python/LLM项目/RAG/data/uploads>)
- [data/metadata](</d:/Code/Python/LLM项目/RAG/data/metadata>)
- [data/chroma](</d:/Code/Python/LLM项目/RAG/data/chroma>)

分别代表：

### `data/uploads`

原始上传文件

### `data/metadata`

本地持久化目录（由 SqlRepository 管理）：

- `ragx.db` — SQLite 数据库文件（documents / chunks / qa_logs 三张表）
- 同时保留 JSON 备份目录结构，可通过迁移脚本导入

### `data/chroma`

Chroma 的向量索引文件

---

## 17. 评测脚本：为什么这个项目不是只有界面

文件：

- [scripts/evaluate_logs.py](/d:/Code/Python/LLM项目/RAG/scripts/evaluate_logs.py) — 从问答日志聚合观测指标
- [scripts/run_rag_eval.py](/d:/Code/Python/LLM项目/RAG/scripts/run_rag_eval.py) — 分层自定义评测（retrieval_hit / rerank_hit / keyword_recall / refusal 指标）
- [scripts/run_ragas_eval.py](/d:/Code/Python/LLM项目/RAG/scripts/run_ragas_eval.py) — RAGAS 标准指标评测
- [eval/dataset.v1.jsonl](/d:/Code/Python/LLM项目/RAG/eval/dataset.v1.jsonl) — 标注评测集

### 自定义评测 vs RAGAS 评测

两者定位互补：

| | 自定义评测（run_rag_eval） | RAGAS 评测（run_ragas_eval） |
|---|---|---|
| 关注点 | 链路内部指标 | 标准化外部指标 |
| 核心指标 | retrieval_hit / rerank_hit / keyword_recall / refusal F1 | Faithfulness / Context Recall / Answer Relevancy / Context Precision |
| 使用场景 | 定位检索/拒答问题 | 评估答案质量和忠实度 |

这里的意义是：

- 项目不只是"主观觉得答得还行"
- 而是用两种维度的量化指标驱动策略迭代

```bash
# 自定义链路评测
python scripts/run_rag_eval.py

# RAGAS 标准评测
python scripts/run_ragas_eval.py --skip-refused

# 保存 bad case 详情
python scripts/run_ragas_eval.py --save-details ragas_details.json
```

### 评测结果（RAGAS）

最近一次评测时间：**2026-05-05**（模型：qwen3-max）

```json
{
  "total_cases": 30,
  "evaluated_cases": 28,
  "skipped_cases": 2,
  "ragas_scores": {
    "faithfulness": 0.9235,
    "context_recall": 0.9286,
    "context_precision": 0.881
  }
}
```

- **faithfulness（忠实度）0.9235** — 答案高度基于提供的上下文，几乎没有臆测
- **context_recall（上下文召回率）0.9286** — 上下文覆盖了 ground_truth 中绝大多数关键信息
- **context_precision（上下文精确率）0.881** — 引用证据与问题相关度较高
- answer_relevancy 因 embedding API 兼容性问题当前输出 NaN，待修复

30 条测试中 2 条被跳过（拒答），实际评估 28 条。

### 评测结果（自定义链路评测）

最近一次评测时间：**2026-05-05**（模型：qwen3-max）

```json
{
  "total_cases": 30,
  "answered_cases": 28,
  "retrieval_hit_at_candidate_k": 0.9333,
  "rerank_hit_at_top_k": 0.9333,
  "generation_hit_rate": 0.8929,
  "avg_generation_keyword_recall": 0.8333,
  "refusal_precision": 1.0,
  "refusal_recall": 1.0,
  "refusal_f1": 1.0,
  "query_rewrite_applied_rate": 0.0
}
```

- **retrieval_hit 0.9333 / rerank_hit 0.9333** — 候选召回和精排后都覆盖了 93.3% 的期望页码，rerank 没有丢失命中
- **generation_hit_rate 0.8929 / avg_keyword_recall 0.8333** — 89.3% 的答案命中了至少一个关键词，平均覆盖 83.3% 的期望关键词
- **refusal F1 1.0** — 拒答判断完全正确（2 条应拒 case 全部拒绝，无不应当拒的误拒）
- **query_rewrite_applied 0.0** — 当前数据集问题不需要改写

你可以把这层理解成：

**从 demo 走向工程化的第一步。**

---

## 18. 这个项目最值得你学的点

如果你不是想立刻改代码，而是想通过这个项目真正学懂 RAG，我最建议你重点抓这几个点：

### 1. `IngestionService`

学”文档为什么能变成可检索 chunk”，尤其是结构化分块的标题识别策略

### 2. `HybridRetriever`

学”为什么不只靠向量检索”，RRF 融合排序相比于加权归一化的优势

### 3. `QueryRouter`

学”为什么企业 RAG 系统需要对问题做分类处理”，以及如何用启发式规则无模型依赖地实现路由

### 4. `Reranker`

学”为什么检索后还需要精排”，以及 BGE cross-encoder 与规则 rerank 的各自适用场景

### 5. `RefusalGuard`

学”为什么拒答不能只靠 prompt”，以及越界问题提前拒答的设计

### 6. `QAMetricsService` + `scripts/run_ragas_eval.py`

学”为什么项目不能只停留在能回答，还要能评测”，以及自定义指标和 RAGAS 标准指标如何互补

---

## 19. 当前架构的优点和短板

## 19.1 优点

- 主链路完整，支持 Query Router 动态策略 + RRF 融合排序 + BGE 精排
- 代码职责拆分清楚，每个模块独立可测
- 文档入库支持结构化分块，保留章节关系
- trace 体系完善（路由 / 检索 / 拒答 / 耗时），bad case 定位方便
- 评测体系健全（自定义链路指标 + RAGAS 标准指标）
- 即使没配外部模型，项目仍然能运行

## 19.2 短板

- 没有正式 Docker 化
- 还没有更完整的异步任务体系
- 更像”高质量面试项目”，还不是”更完整企业服务”

---

## 20. 你接下来该怎么读这个项目

如果你是为了”学懂”，推荐阅读顺序：

1. [app/services/dependencies.py](/d:/Code/Python/LLM项目/RAG/app/services/dependencies.py)
2. [app/services/ingestion/ingestion_service.py](/d:/Code/Python/LLM项目/RAG/app/services/ingestion/ingestion_service.py)
3. [app/services/ingestion/chunker.py](/d:/Code/Python/LLM项目/RAG/app/services/ingestion/chunker.py) — 关注 StructuredChunker
4. [app/services/retrieval/hybrid_retriever.py](/d:/Code/Python/LLM项目/RAG/app/services/retrieval/hybrid_retriever.py) — 关注 RRF 融合
5. [app/services/retrieval/reranker.py](/d:/Code/Python/LLM项目/RAG/app/services/retrieval/reranker.py) — 关注双模式设计
6. [app/services/generation/query_router.py](/d:/Code/Python/LLM项目/RAG/app/services/generation/query_router.py) — 新增
7. [app/services/generation/qa_service.py](/d:/Code/Python/LLM项目/RAG/app/services/generation/qa_service.py) — 主链路调度
8. [app/services/generation/refusal_guard.py](/d:/Code/Python/LLM项目/RAG/app/services/generation/refusal_guard.py)
9. [app/services/generation/answer_generator.py](/d:/Code/Python/LLM项目/RAG/app/services/generation/answer_generator.py)
10. [app/api/routes/documents.py](/d:/Code/Python/LLM项目/RAG/app/api/routes/documents.py)
11. [app/api/routes/qa.py](/d:/Code/Python/LLM项目/RAG/app/api/routes/qa.py)

这个顺序的逻辑是：

- 先看系统怎么装起来
- 再看文档怎么进系统
- 再看怎么检索
- 再看怎么生成和拒答
- 最后看 API 怎么暴露出来

---

## 21. 一句话总结

这个项目最值得你学的，不是“接了一个模型接口”，而是：

**它把 OCR、文档处理、chunking、embedding、混合检索、重排、拒答、引用、日志和评测，串成了一条完整的 RAG 应用链路。**
