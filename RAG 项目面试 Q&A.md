# RAGX 项目面试 Q&A

> 说明：本文档围绕简历上的 **RAGX 智能文档问答系统** 项目，按 RAG 流程逐个模块讲解。重点是**让你面试时能把每个模块为什么存在、怎么实现、亮点在哪里讲清楚**。

---

## 00. 旅游智能助手场景题（最新面试真题）

### QA1：对于旅游场景的智能助手，短中长期记忆分别存什么？

A：以旅游助手的典型场景为例——用户说"帮我看看明天北京到上海的航班，上次订的东航，还是选早班机"。

**① 短期记忆（Short-term Memory）—— 当前会话内有效**

| 类型 | 具体存什么 | 例子 |
|------|-----------|------|
| 当前对话消息 | 用户输入、助手回复的原始消息列表 | "帮我看看明天北京到上海的航班" |
| 当前会话状态 | 当前在哪个流程步骤、已填和未填的信息 | flow=flight_search, step=参数确认中 |
| 临时查询结果 | 刚查到的航班列表、价格、余票 | [{flight:MU5101,time:08:00,price:800},...] |
| 临时交互数据 | 用户在当前对话中做的选择 | 用户选了三亚，还没确认下单 |

```
对话："帮我订酒店"
  → state.flow = "hotel_booking", state.step = "collecting_params"
对话："三亚的，海景房"
  → state.params.city = "三亚", state.params.room_type = "海景房"
对话："算了，看看机票吧"
  → state.flow = "flight_search", state.step = "restart"
    ↑ 之前选的酒店参数清空，但对话历史保留（用户可以反悔）
```

**② 中期记忆（Medium-term Memory）—— 跨会话，数天~数周内有效**

| 类型 | 具体存什么 | 例子 |
|------|-----------|------|
| 最近行程摘要 | 用户最近几次出行的关键信息 | "用户上周查了日本机票，最终没下单" |
| 近期偏好变化 | 用户近期表现出的临时偏好 | "用户最近两次都选了靠窗座位" |
| 未完成的订单 | 上次会话没完成的预订 | "用户上次订三亚酒店到最后一步没付款" |
| 近期反馈 | 用户对最近一次旅行的评价 | "用户上次投诉了酒店房间太吵" |

```json
{
  "session_id": "sess_789",
  "recent_trips": [
    {"destination": "三亚", "date": "2026-04", "status": "completed", "feedback": "酒店满意，航班延误"},
    {"destination": "日本", "date": "2026-05", "status": "abandoned", "reason": "价格太高"}
  ],
  "recent_preferences": {
    "preferred_seat": "靠窗",
    "preferred_airline": "东航",
    "trend": "最近开始倾向早班机"
  },
  "pending_orders": [
    {"type": "hotel", "city": "三亚", "step": "payment", "created_at": "2026-05-07"}
  ]
}
```

**③ 长期记忆（Long-term Memory）—— 永久保存，持续累积**

| 类型 | 具体存什么 | 例子 |
|------|-----------|------|
| 用户身份信息 | 姓名、联系方式、会员等级 | "张三、金卡会员、国航知音卡号" |
| 稳定偏好 | 不会频繁变化的个人习惯 | "素食主义者、偏好商务座、不接受吸烟房" |
| 敏感信息 | 需要谨慎处理的关键事实 | "对花生过敏、有恐高症、需要轮椅服务" |
| 历史行为模式 | 长期稳定的行为规律 | "每年春节都去海南、出差必选洲际酒店" |
| 累积旅行记录 | 所有历史行程 | "2024年出行12次，最常去的是上海和深圳" |

```json
{
  "user_id": "u_10086",
  "profile": {
    "name": "张三",
    "level": "金卡",
    "contact": "138xxxx",
    "dietary_restrictions": ["素食"],
    "allergies": ["花生"],
    "disabilities": null
  },
  "stable_preferences": {
    "flight": {"prefer_airline": "东航", "seat": "靠窗", "cabin": "商务舱"},
    "hotel": {"prefer_brand": "洲际", "room_type": "行政房", "include_breakfast": true},
    "payment": {"default_method": "支付宝", "invoice_required": true}
  },
  "travel_history": [
    {"date": "2026-04", "destination": "三亚", "type": "leisure", "hotel": "三亚洲际"},
    {"date": "2026-02", "destination": "上海", "type": "business", "hotel": "上海浦东丽思卡尔顿"},
  ]
}
```

**面试话术：** 三层记忆的核心区别是**生命周期**。短期存"正在做的事"（会话级），中期存"最近做过的事"（跨会话但会过期），长期存"用户是谁"（永久）。划分依据不是数据结构，而是**多久过期**。用旅游的例子说：短期知道用户正在看哪个航班，中期知道用户上周搜了日本但没买，长期知道用户是国航金卡会员、对花生过敏。

---

### QA2：对于旅游场景的智能助手，短中长期记忆分别怎么存？

A：三类记忆对应完全不同的存储方案，选择的依据是**访问速度和持久化需求的平衡**。

**① 短期记忆——在内存 + LLM 上下文里**

```
存储位置：LLM 的 Context Window（prompt 拼接历史消息）
         + In-memory dict / Redis（存当前会话状态）

数据结构：List[Message]（对话历史）+ TypedDict（当前流程状态）

存多少：  受模型上下文限制（如 128K tokens），超过后做截断或摘要

怎么读写：
  # 对话历史拼接进 prompt
  messages = [
    {"role": "system", "content": system_prompt_with_memory},
    {"role": "user", "content": user_input},
  ]
  # 当前流程状态放 Redis（key = session_id, TTL = 30min）
  redis.set(f"session:{session_id}:flow", json.dumps(state), ex=1800)

过期策略：会话结束或 30 分钟无操作自动过期
```

**② 中期记忆——存 Redis / SQLite，带 TTL**

```
存储位置：Redis（速度快，自然支持 TTL 过期）
         或 SQLite（更可靠，适合低成本场景）

数据结构：JSON 序列化的摘要文本 + key-value

存多少：  每次存储 200~500 字摘要，每条 TTL 7 天

怎么写（对话结束时的记忆压缩）：
  1. 调用 LLM 把本轮对话压缩成结构化摘要
  2. 提取关键信息：目的地、偏好变化、未完成事项
  3. 存入 Redis，TTL = 7 天
  4. 同一用户的新摘要覆盖旧摘要，或追加保留最近 N 条

  def save_medium_term(session_id: str, conversation: list):
      # LLM 压缩摘要
      summary = llm.chat(f"""提取旅游对话的关键信息：
          1. 用户查询了哪些目的地？
          2. 表现出了什么偏好？（航司、座位、酒店品牌等）
          3. 有没有未完成的订单？
          输出 JSON。""", messages=conversation)

      # 存入 Redis，7 天过期
      redis.setex(f"memory:medium:{user_id}", 604800, summary)

怎么读（新会话开始时）：
  1. 用户发起新对话
  2. 从 Redis 读取中期记忆
  3. 如果有，拼进 system prompt："以下是用户近期的旅行偏好：{summary}"
  4. 用户不用重复说"我要靠窗座位"

过期策略：TTL 7 天或用户主动清空
          不需要永久保留"上周搜了什么"这类低价值信息
```

**③ 长期记忆——存 PostgreSQL + 向量数据库**

```
存储位置：
  - 结构化字段（姓名、会员等级、偏好）→ PostgreSQL 关系表
  - 非结构化记忆（"用户对花生过敏"）→ 向量数据库（ChromaDB/Qdrant）

数据结构：
  - 关系表：users（用户信息）、user_preferences（偏好）、travel_history（历史行程）
  - 向量库：memory_embeddings（文本描述 + 向量）

存多少：  全部历史，不做主动删除
          结构化数据几百行，向量数据几千~几万条

怎么写：
  # 结构化数据直接写 SQL
  INSERT INTO user_preferences (user_id, preference_type, preference_value)
  VALUES ('u_10086', 'prefer_airline', '东航')
  ON CONFLICT (user_id, preference_type) DO UPDATE SET preference_value = '东航';

  # 非结构化记忆写向量库
  memory_text = "用户对花生过敏"
  vector = embedding_model.encode(memory_text)
  chroma_collection.add(
      ids=["memory_u_10086_001"],
      documents=[memory_text],
      embeddings=[vector],
      metadatas=[{"user_id": "u_10086", "type": "allergy", "timestamp": "2026-05-09"}]
  )

怎么读：
  # 结构化偏好直接 SQL 查询
  prefs = db.query("SELECT * FROM user_preferences WHERE user_id = 'u_10086'")

  # 非结构化记忆向量检索（新对话时查询相关记忆）
  query_vec = embedding_model.encode("用户的饮食禁忌")
  related_memories = chroma_collection.query(
      query_embeddings=[query_vec],
      where={"user_id": "u_10086"},
      n_results=5
  )

  # 合并后拼入 system prompt
  system_prompt = f"""
  ## 用户画像
  姓名：张三 | 会员等级：金卡
  偏好航司：东航 | 偏好座位：靠窗
  
  ## 相关记忆
  - 用户对花生过敏（2026-01-15 记录）
  - 用户每次订酒店都选含早餐的（从 10 次历史订单推测）
  
  ## 近期行程
  - 2026-04 去了三亚（入住三亚洲际）
  - 当前有未支付的三亚酒店订单
  """

过期策略：不主动删除
          用户可手动编辑/删除特定记忆
          长时间（如 2 年）未使用的偏好标记为"待确认"
```

**三种存储方案对比：**

| | 短期记忆 | 中期记忆 | 长期记忆 |
|--|---------|---------|---------|
| 存在哪 | LLM 上下文 + Redis | Redis / SQLite | PostgreSQL + 向量库 |
| 数据结构 | Message 列表 + TypedDict | JSON 摘要 | 关系表 + 向量 |
| TTL | 30 分钟 / 会话结束 | 7 天 | 永久 |
| 读时机 | 每次 LLM 调用 | 新会话开始时 | 新会话开始时 |
| 写时机 | 每轮对话 | 会话结束时压缩 | 确认信息后写入 |
| 容量 | ~128K tokens | 每条 ~500 字 | 无限累积 |
| 成本 | 低（内存） | 低（Redis） | 高（需要 DB 和维护） |

**面试话术（完整回答）：**

> "旅游场景的记忆存储，核心原则是**越快的存越短，越慢的存越久**。
>
> 短期记忆放 LLM 上下文 + Redis——用户正在看的航班、正在填的订单状态，会话结束或 30 分钟过期。够快，不需要持久化。
>
> 中期记忆放 Redis 带 TTL——用户上周搜了日本但没买，这个信息有价值但不需要永久保留。每次对话结束时 LLM 压缩成摘要存进去，TTL 7 天，下次对话开始时读出来拼进 system prompt。用户就不用每次都重复说'我要靠窗'。
>
> 长期记忆放 PostgreSQL + 向量库——用户的会员等级、饮食禁忌、历史出行记录，这些都是永久资产。结构化偏好直接 SQL 查，非结构化记忆（如'用户对花生过敏'）向量化存储，新对话开始时检索相关记忆增强 prompt。
>
> 三层配合的效果是：用户说'老样子'，短期记忆知道当前会话在聊什么，中期知道最近几次选了早班机，长期知道用户的稳定偏好——三合一才能理解'老样子'到底是什么意思。"

A：RAGX 是一个 **端到端 OCR+RAG 文档问答系统**，支持 PDF（文本/扫描件）、TXT、MD、DOCX 上传，通过文档解析 → 三种可切换 Chunking 策略 → 混合检索 → 重排 → 拒答 → 生成这一完整 pipeline，实现**基于文档证据的可靠问答**，并配套自定义 + RAGAS 双体系离线评测定量分析效果。

### Q2：核心解决什么问题？

A：普通大模型会凭自身知识回答，容易**幻觉**；RAG 的思路是先**从文档里检索证据**，再让模型基于证据回答。RAGX 进一步加入了 **Small-to-Big 检索**（兼顾精度和上下文完整性）、**多级拒答**（降低无依据作答风险）、**引用返回**（答案可追溯）和**双体系评测**（定量驱动优化）。

### Q3：主链路是什么？

两条管线：

```
📦 文档入库管线：
上传 → 解析(PDF/OCR/TXT/MD/DOCX) → 清洗 → chunk（三种策略可选）
→ 构建 ChunkRecord（含 parent_chunk_id）→ 保存 SQLite → 写入 ChromaDB

❓ 问答管线：
用户提问 → Query Rewrite → Query Router（7类问题动态调参）
→ 混合检索（ChromaDB向量 + BM25 关键词，RRF/加权融合）
→ Rerank（规则/BGE 双模式）→ Small-to-Big 扩展（minichunk→parent）
→ Refusal Guard 拒答判断 → Answer Generator 生成 → 返回+日志
```

---

## 1. 三种 Chunking 策略（简历亮点①）

### Q4：你的项目支持哪三种 Chunking？

A：通过 `CHUNKING_MODE` 配置项一键切换：

| 模式 | 做法 | 适用场景 |
|------|------|---------|
| `fixed` | 固定窗口 + overlap 滑动切分 | 通用场景，简单稳定 |
| `structured` | 按标题/编号识别，保留 heading_path | 制度条款、报告类文档 |
| `sentence_small2big` | 句子级分割 → minichunk(~200字) → parent chunk(~800字) | 需要兼顾检索精度和上下文完整性 |

### Q5：Small-to-Big 是什么？为什么这么做？

A：这是简历的核心亮点。本质是**父子索引（Parent-Child Retrieval）**——用两套大小不同的 chunk 分别服务检索和生成。

### Q5.1：具体怎么实现的？父索引存 SQLite，需要时再调回？

**入库阶段：**

```
文本按句子边界切分 → 聚合句子到 minichunk（~200字）
                  → 合并相邻 4 个 minichunk 成 parent chunk（~800字）
```

```python
# ingestion_service.py 简化逻辑
minichunk_1 = "文本内容。第二句话。"  # parent_chunk_id = doc_1_page_1_parent_1
minichunk_2 = "第三句话。第四句话。"  # parent_chunk_id = doc_1_page_1_parent_1
# ↑ 每个 minichunk 都有 parent_chunk_id 指针指向所属 parent
# ↓ parent chunk 没有 parent_chunk_id（空字符串）
parent_1   = "文本内容。第二句话。第三句话。第四句话。"  # chunk_id = doc_1_page_1_parent_1
```

**存哪里？—— 两类存储：**

```
minichunk → 入 ChromaDB 向量索引，带 parent_chunk_id 指针
            只存 minichunk 的向量，ChromaDB 里没有 parent chunk

parent chunk → 只存 SQLite chunks 表，不做 embedding
               不占向量索引空间，也没有向量
```

```python
# ChromaDB 只存 minichunk
chroma_collection.add(
    ids=["doc_1_page_1_mini_1"],
    documents=["文本内容。第二句话。"],
    embeddings=[0.1, 0.5, ...],  # 只有 minichunk 有向量
    metadatas=[{"parent_chunk_id": "doc_1_page_1_parent_1", ...}],
)

# parent chunk 只存 SQLite，不做 embedding
repository.save_chunks([
    ChunkRecord(chunk_id="doc_1_page_1_parent_1",
                text="文本内容。第二句话。第三句话。第四句话。",
                parent_chunk_id=""),
])
```

**检索阶段（需要时再调回）：**

```
用户提问
  → 向量检索命中 minichunk（小，200字，聚焦，精度高）
  → 收集所有命中的 parent_chunk_id
  → 去 SQLite 批量查回 parent chunk
  → 同 parent 去重，只保留最高分
  → 送 Reranker + LLM
  → LLM 最终看到的是 parent chunk（大，800字，上下文完整）
```

```python
# qa_service.py _maybe_expand_parents() 简化逻辑
def _maybe_expand_parents(self, reranked):
    # ① 收集所有需要查的 parent_chunk_id
    parent_ids = list({c.parent_chunk_id for c, _ in reranked if c.parent_chunk_id})

    # ② 从 SQLite 批量查回 parent chunk
    parent_chunks = repository.get_chunks_by_ids(parent_ids)
    parent_map = {pc.chunk_id: pc for pc in parent_chunks}

    # ③ 替换：minichunk → parent，同 parent 去重保留最高分
    expanded = []
    seen = set()
    for chunk, score in reranked:
        pid = chunk.parent_chunk_id
        if pid:  # 是 minichunk → 替换为 parent
            parent = parent_map.get(pid)
            if parent and pid not in seen:
                seen.add(pid)
                expanded.append((parent, score))
        else:  # 普通 chunk → 直接保留
            if chunk.chunk_id not in seen:
                seen.add(chunk.chunk_id)
                expanded.append((chunk, score))
    return expanded
```

**面试话术：** 父子索引的本质就是"小的检索、大的生成"。入库时同时造两种 chunk——minichunk 入向量库做精准检索，parent chunk 只存 SQLite 省空间。检索命中 minichunk 后通过 parent_chunk_id 回 SQLite 查出完整的 parent chunk 给 LLM。既保证了检索精度（minichunk 小，语义聚焦），又保证了上下文完整（parent chunk 大，信息全）。

**解决什么问题：** RAG 里 chunk 大小的 trade-off：
- chunk 太小 → 检索准但上下文不够，LLM 看不懂
- chunk 太大 → 上下文够但检索容易偏，混入无关内容

Small-to-Big 用 minichunk 检索（精确率↑），命中后展开为 parent chunk（召回率↑），**两全其美**。

**面试话术：** 常规 RAG 只有一个 chunk size，要么小要么大。Small-to-Big 用两套大小——小的检索、大的生成，在检索精度和上下文完整性之间取得了更好的平衡。

### Q6：Minichunk 和 Parent chunk 怎么存的？

A：minichunk 入 ChromaDB 向量索引（带 `parent_chunk_id` 指针），parent chunk 只存 SQLite，不占向量索引空间。检索命中 minichunk 后，通过 `repository.get_chunks_by_ids()` 批量查出 parent chunk。

### Q6.5：ChromaDB 里具体存了什么？数据类型是什么？

A：ChromaDB 是向量数据库，存的是 **文本 + 向量 + metadata** 三元组。每次 `index_document()` 调用时：

```python
# chroma_store.py 核心代码
self.collection.add(
    ids=[chunk_id, ...],           # 字符串，如 "doc_xxx_3_mini_0"
    documents=[chunk_text, ...],    # 字符串，chunk 的原始文本
    embeddings=[vector, ...],       # float[]，1024 维向量
    metadatas=[                     # dict，存结构化信息
        {
            "doc_id": "doc_xxx",          # 文档ID，用于检索过滤
            "file_name": "制度文件.pdf",   # 来源文件名
            "page": 3,                     # 页码，整数
            "token_count": 128,            # token 数，整数
            "section_title": "第一章",     # 章节标题，字符串
            "parent_chunk_id": "doc_xxx_3_parent_0",  # Small-to-Big 指针
        },
    ]
)
```

**存储类型总结：**

| 字段 | ChromaDB 类型 | Python 类型 | 用途 |
|------|-------------|-----------|------|
| `ids` | 字符串主键 | `str` | 检索后映射回完整 ChunkRecord |
| `documents` | 字符串 | `str` | 检索匹配的文本，也可不存（只存 embeddings） |
| `embeddings` | float 数组 | `list[float]` | 1024 维向量，检索核心 |
| `metadatas` | 嵌套字典 | `dict` | 过滤条件 + 追溯信息 |

**关键设计：**
- 重复入库同一 doc_id 前先 **删除旧索引**（`_delete_document()`），避免向量库残留过期数据
- 使用 **doc_id 过滤**（`where={"doc_id": doc_id}`）保证多文档隔离
- 距离转分数：`score = 1 / (1 + distance)`，ChromaDB 返回的是 L2 距离，越小越相似，转成 0~1 分数

> **关于 L2 距离和余弦相似度：** 大多数 RAG 系统用余弦相似度（只关注向量方向，不关注长度），但 ChromaDB 默认用 L2 距离。如果 embedding 向量做过 L2 归一化（即每个向量长度缩放到 1），两者排序等价。项目中 `_distance_to_score()` 用 L2 转分，实际语义相似度效果等同于余弦。

### Q6.6：embedding 检索的具体计算流程是怎样的？计算量大吗？

A：用户提问时：

```
用户问题："什么是 K-Means？"
      ↓ embedding 模型
query 向量 [0.2, 0.5, 0.8, ...]（1024 维）
      ↓ ChromaDB 内部做 ANN 相似度搜索
和库里每个 chunk 向量计算相似度（约几毫秒）
      ↓  
chunk_1 [0.1, 0.4, 0.7, ...] → 相似度 0.92 ← 最相关
chunk_2 [0.9, 0.2, 0.3, ...] → 相似度 0.45
chunk_3 [0.8, 0.1, 0.2, ...] → 相似度 0.38
...
      ↓
返回 top_k 个最相似 chunk
```

不是"问题和 chunk 原文比"，而是"问题向量和每个 chunk 向量做相似度计算"。

**计算量取决于 chunk 数量，不是文档长度。** 100 页文档约 100~200 个 chunk，ChromaDB 用 ANN 索引查询只需几毫秒。真正需要担心性能的是百万级以上规模，需要 FAISS GPU 索引或 Milvus/Qdrant 等分布式方案。目前项目规模无需担心计算量问题。

**面试话术：** ChromaDB 不负责生成答案，只做"找证据"。它的核心操作就两个——`add()` 写入索引、`query()` 检索相似。文档通过 doc_id 隔离，检索用 where 条件限定范围，返回的距离分数转成 0~1 的 relevance score 供下游使用。

### Q6.7：常用的向量数据库还有哪些？各有什么特点？

A：三类主流选择：

| 类型 | 代表 | 特点 |
|------|------|------|
| **轻量/本地** | ChromaDB、FAISS、Annoy | 无需单独部署，适合个人项目和小团队 |
| **专业向量库** | Milvus、Qdrant、Weaviate、Pinecone | 分布式、百亿级、适合生产环境 |
| **传统DB+向量插件** | pgvector、Elasticsearch 8.x | 省中间件，天然支持混合检索 |

**推荐场景：**

```
个人项目/学习演示 → ChromaDB（简单、Python 原生、不用部署）
大规模生产环境     → Milvus / Qdrant（分布式、高并发）
已有 PostgreSQL   → pgvector（省一个中间件，Postgres 自带向量能力）
需要全文+向量混合  → Elasticsearch（原生支持 BM25 关键词 + 向量检索）
```

**面试话术：** 我项目用 ChromaDB 因为轻量、Python 原生、持久化够用。但我知道生产环境一般用 Milvus 或 Qdrant，或者用 pgvector 省掉额外中间件。选型要看数据规模、部署成本和是否需要混合检索。

---

## 2. PDF 解析和 OCR

### Q7：PDF 怎么解析的？

A：`PDFParser` 用 PyMuPDF 逐页读取，优先 `page.get_text("text")`。抽不到文字的页面（扫描件）自动回退 PaddleOCR，打标签区分来源（pdf_text / ocr / mixed）。

**面试话术：** 我没有对所有 PDF 强行走 OCR，而是先试文本抽取，抽不到再 OCR。这样兼顾速度和准确率。

### Q8：OCR 怎么实现的？

A：`OCRService` 把 PDF 页渲染成图片（`page.get_pixmap(Matrix(2.0))` → 144DPI），用 PaddleOCR 识别，再 `_flatten_result()` 去重合并成纯文本。

### Q8.5：PaddleOCR 的识别原理是什么？

A：PaddleOCR 是百度开源的 OCR 系统，分三步：

```
输入图片 → ① 文本检测 → ② 文本识别 → ③ 后处理
```

**① 文本检测（DBNet）：** 用卷积网络检测图片中哪些区域有文字，输出每个文字区域的位置框。DBNet 用概率图区分不同文字块，能处理重叠或倾斜的文字。

**② 文本识别（CRNN + Attention）：** 对每个检测到的文字框，用 CRNN（卷积+循环神经网络）识别出字符序列。PaddleOCR 内置中英文+常见符号的字符集。

**③ 后处理：** 把识别结果拼成文本行，项目里的 `_flatten_result()` 做去重合并。

**面试话术：** OCR 不是魔法，它分检测和识别两步。检测错了（如把表格线当成文字），识别肯定错。OCR 质量取决于图片清晰度（144DPI）、文字排版和模型预训练效果。我项目只做去重，不做 OCR 后的校对纠错，这是当前边界。

---

## 3. 混合检索（简历亮点②）

### Q9：为什么做混合检索，不只用向量？

A：向量检索擅长**语义相似**（"薪资待遇"→"工资福利"），但可能漏精确关键词；BM25 擅长**术语/编号/专有名词**（"第28条"、"K-Means"）。两者互补更稳定。

### Q10：两路分数怎么融合？RRF 和加权融合具体怎么算？

A：支持 RRF 和加权融合两种，核心区别是：**RRF 基于排名（不看分数绝对值），加权融合基于分数（需要先归一化）**。

**① RRF（Reciprocal Rank Fusion）—— 基于排名融合**

```python
# 不关注分数本身，只看排名
score_v = 1 / (60 + rank_v)    # 向量路得分
score_b = 1 / (60 + rank_b)    # BM25 路得分
final_score = score_v + score_b
```

- `rank_v` = 该 chunk 在向量检索结果中排第几名
- `rank_b` = 该 chunk 在 BM25 检索结果中排第几名
- K=60 是平滑常数，防止排名太靠后的 chunk 分数被压到接近零

**例子：** 某 chunk 在向量路排第 2，BM25 路排第 5：
```
score = 1/(60+2) + 1/(60+5) = 1/62 + 1/65 ≈ 0.0161 + 0.0154 = 0.0315
```

**优点：** 不依赖分数归一化是否准确，因为只看排名。即使向量分数和 BM25 分数尺度完全不同，RRF 也能稳定融合。

---

**② 加权融合 —— 基于分数融合**

```python
# 需要先归一化，让两路分数在相近尺度上
norm_v = normalize(vector_scores)   # 缩放 0~1
norm_b = normalize(bm25_scores)     # 缩放 0~1
final_score = weight_v × norm_v + weight_b × norm_b
```

- `weight_v = 0.7`（向量权重），`weight_b = 0.3`（BM25 权重）
- 归一化方式：min-max 或 z-score

**优点：** 权重可调。比如定义类问题可以 v=0.8/b=0.2 偏语义，部门类问题可以 v=0.3/b=0.7 偏关键词。Query Router 就是利用这个特点做动态调参。

---

**对比总结：**

| | RRF | 加权融合 |
|--|-----|---------|
| 输入 | 排名（不看分数） | 归一化后的分数 |
| 鲁棒性 | 强，不受分数尺度影响 | 依赖归一化是否合理 |
| 灵活性 | 无法调权重 | 权重可调，适配不同问题 |
| 场景 | 通用融合，简单稳定 | 需要精细控制权重的场景 |

### Q11：Query Router 具体怎么实现的？

A：核心在 `query_router.py`，用**正则匹配**判断问题类型：

```python
patterns = {
    "definition":    [r"什么是", r"的定义", r"是指"],
    "procedure":     [r"怎么", r"如何", r"步骤", r"流程"],
    "permission":    [r"能否", r"是否可以", r"权限", r"允许"],
    "comparison":    [r"区别", r"对比", r"vs", r"哪个更"],
    "time_location": [r"什么时候", r"在哪里", r"何时", r"何地"],
    "department":    [r"哪个部门", r"谁负责", r"归属"],
    "out_of_scope":  [r"你好", r"你是谁", r"今天天气"],
}
```

命中后，每类问题对应一组检索参数（candidate_k、top_k、vector_weight、bm25_weight）：
| 类型 | 候选数 | top-k | 向量权重 | BM25权重 |
|------|--------|-------|---------|---------|
| definition | 10 | 3 | 0.7 | 0.3 |
| procedure | 12 | 4 | 0.5 | 0.5 |
| permission | 8 | 2 | 0.7 | 0.3 |
| comparison | 10 | 3 | 0.8 | 0.2 |
| time_location | 10 | 3 | 0.4 | 0.6 |
| department | 10 | 3 | 0.3 | 0.7 |
| out_of_scope | — | — | 越界提前拒答 | |

**面试话术：** 不是所有问题都用同一套参数。定义类偏语义（v=0.7, b=0.3），部门类偏关键词（v=0.3, b=0.7），越界问题不走检索直接拒答。路由的正则覆盖有限，后续可以升级为 LLM 分类或小模型分类。

> **注意：** Query Router 的权重调整（v=0.7/b=0.3 等）只在**加权融合模式**下生效。RRF 模式只看排名，不认权重。但 candidate_k、top_k 和越界拒答在两种融合模式下都生效。项目默认用 RRF（更鲁棒），所以权重调整相当于预留的扩展能力。

---

## 4. Rerank（重排）

### Q12：Rerank 做了什么？两种模式具体怎么做？

A：从混合检索的候选集里**重新排序**，选出最相关的 top-k 作为生成证据。支持双模式：

**① 规则模式（Rule Rerank）：**

检索分 + query 词覆盖率的二次排序。具体步骤：

```
输入：混合检索返回的候选 [chunk1(分0.8), chunk2(分0.5), chunk3(分0.3)...]

第一步：对 query 做 tokenize（分词）
"K-Means 原理是什么" → ["K-Means", "原理", "是", "什么"]

第二步：对每个候选 chunk，计算 query 词在 chunk 中的覆盖率
chunk1 文本："K-Means 是一种无监督聚类算法"
→ query词 ∩ chunk词 = {"K-Means"}（去停用词后）
→ coverage = 1/3 ≈ 0.33

chunk2 文本："今天天气很好"
→ coverage = 0/3 = 0

第三步：融合分数，重排序
alpha = 0.4（RERANK_ALPHA）
final = (1-alpha) × 归一化检索分 + alpha × coverage
      = 0.6 × 归一化检索分 + 0.4 × coverage

第四步：按 final 分数降序取 top_k
```

**优势：** 检索分低的 chunk 如果关键词匹配好，可能被顶上。简单、可解释、无额外模型成本。

**局限：** 只看词面重合，不能理解"K-Means"和"K均值聚类"是同一个意思。

---

**② BGE 模式（Cross-Encoder Rerank）：**

加载独立的 `BAAI/bge-reranker-v2-m3` 模型，对 query 和每个 chunk **成对打分**。

```
输入：[query, chunk1]、[query, chunk2]、[query, chunk3]

模型同时读两者，直接输出相关性分数（不是向量！是分数）：
[query="K-Means 原理", chunk1="K-Means 是无监督聚类"] → 0.92
[query="K-Means 原理", chunk2="K-Means 迭代更新质心"] → 0.85
[query="K-Means 原理", chunk3="今天天气很好"]         → 0.05

按分数排序取 top_k
```

**为什么 BGE 比规则更准：** Cross-Encoder 能理解 query 和 chunk 之间的语义交互。规则模式必须有词命中才能加分，BGE 即使 chunk 没有 query 原文词，只要语义相关就能得高分。

**为什么 BGE 慢：** 不能缓存。每个候选都要和 query 拼起来单独过一遍模型。只适合对少量候选（8~12 个）精排，不能全库跑。

**自动回退：** BGE 加载失败或推理异常时自动 fallback 到规则模式，系统不崩溃。

### Q12.5：规则模式的词覆盖率具体怎么算？

A：不是简单"词在不在"。具体步骤：

```
1. 对 query 做 tokenize（和 BM25 共用 tokenizer）
2. 对每个候选 chunk 做同样的 tokenize
3. coverage_score = |query token ∩ chunk token| / |query token总数|
4. final_score = alpha × 归一化检索分 + (1-alpha) × coverage_score
```

**为什么有效：** 如果 chunk 包含和 query 相同的关键词（如问"K-Means 原理"，chunk 里出现"K-Means"、"聚类"），coverage 就高，把相关 chunk 排前面。

**局限：** 只看词面重合，不能理解"K-Means"和"K均值聚类"是同一个东西。这就是后续要升级 BGE Reranker 的原因。

### Q12.6：BGE Reranker 项目里实际实现了吗？

A：**已经实现了。** 在 `reranker.py` 中，通过 `FlagEmbedding` 包加载 `BAAI/bge-reranker-v2-m3` 模型。配置 `RERANK_MODE=bge` 即可启用。

```python
# reranker.py 实际代码
class Reranker:
    def __init__(self):
        if settings.rerank_mode == "bge":
            from FlagEmbedding import FlagReranker
            self._bge_model = FlagReranker(
                settings.bge_reranker_model, use_fp16=True
            )

    def _bge_rerank(self, query, candidates, top_k):
        # 把 query 和每个 chunk 拼成对，一起输入模型打分
        pairs = [[query, chunk.text] for chunk, _ in candidates]
        bge_scores = self._bge_model.compute_score(pairs)
        # 按分数排序取 top_k
```

BGE 挂了时会**自动回退规则 rerank**，保证系统不崩溃。

### Q12.7：BGE Reranker 和 embedding 模型有什么区别？

A：**两者是不同的模型，不能复用。**

| | Embedding（双塔） | BGE Reranker（Cross-Encoder） |
|--|-----------------|------------------------------|
| 输入 | query 单独编向量，chunk 单独编向量 | query 和 chunk 拼在一起输入 |
| 计算 | 算余弦相似度 | 模型同时读两者，输出相关性分 |
| 速度 | 快，适合全库召回 | 慢，适合对少量候选精排 |
| 依赖包 | 调用 API 或本地 hash | `FlagEmbedding`（`pip install` 即可） |

**典型两阶段：** Embedding 全库召回 → BGE Reranker 对候选逐对打分 → 选 top-3 给 LLM。

### Q12.8：双塔和 Cross-Encoder 具体是什么？

A：这是两种模型架构：

**双塔（Two-Tower）—— Embedding 模型用的架构：**
```
query → Tower A → query 向量 [0.2, 0.5, ...]
chunk → Tower B → chunk 向量 [0.1, 0.4, ...]（入库时提前算好存 ChromaDB）
                                    → 算余弦相似度
```
- query 和 chunk **各自独立编码**
- chunk 向量**提前算好存着**，检索时只需要编 query 一次
- 所以**快**，适合全库召回

**Cross-Encoder —— BGE Reranker 用的架构：**
```
[query + chunk 拼在一起] → 一个模型同时读两者 → 直接输出相关性分数
```
- **不能缓存**，每次都得对每对 query+chunk 重新算
- 但模型能同时理解 query 和 chunk 的语义交互，**更准**
- 所以**慢**，只适合对少量候选精排

**面试话术：** 双塔快是因为 chunk 向量能提前算好存着，检索时只编 query。Cross-Encoder 每次都得把 query 和每个 chunk 拼一起过模型。所以 RAG 经典设计就是双塔召回 → Cross-Encoder 精排，速度和效果都兼顾。

**面试话术：** BGE Reranker 项目里已经实现了，依赖 `FlagEmbedding` 包，安装后设 `RERANK_MODE=bge` 就能切过去。检索用双塔快，精排用 Cross-Encoder 准，互相不冲突。

---

## 5. 拒答机制（简历亮点③）

### Q13：为什么 RAG 需要拒答？

A：检索不到可靠证据时，大模型仍然可能生成流畅但无依据的答案。拒答是在生成前**主动截断**，明确告诉用户"无法可靠回答"。

### Q14：拒答规则有哪些？

A：三级递进+一路由提前拦截：

```
关卡 0：路由识别越界问题 → 直接拒答（pre_refuse）
关卡 1：citations 为空 → no_evidence
关卡 2：top1 score < 0.12 → low_top_score  
关卡 3：top3 avg_score < 0.08 → low_avg_score
关卡 4：关键词支撑率 < 0.05 → low_query_support
```

**面试话术：** 我把拒答逻辑放在生成之前，不是靠 prompt 让模型自觉拒答。规则拒答更可控，能记录具体拒答原因。当前评测集上 refusal F1 = 1.0（无漏拒、无误拒）。

### Q14.5：拒答误拒了怎么办？怎么保证拒得合理？

A：拒答本质上是一个 **precision-recall 的 trade-off**。阈值调高，误拒多但漏拒少；阈值调低，漏拒多但误拒少。

**当前做法：**
1. 阈值放在配置文件（`RETRIEVAL_SCORE_THRESHOLD`、`REFUSAL_MIN_AVG_SCORE`），不是硬编码，随时可调
2. 通过评测集调优——收集 bad case，看被拒和被放的分数分布，找最佳分割点
3. 三条规则互相补充：top1 分数防单一强证据误导，平均分防多条弱证据叠加，关键词支撑防语义相似但不相关
4. 当前 refusal F1=1.0，在小评测集上无漏拒无误拒

**后续优化方向：**
1. **动态阈值**：根据问题类型、文档类型动态调节（比如定义类问题阈值高一点，闲聊类低一点）
2. **LLM 二次判断**：规则拒了之后，让 LLM 再判断一次是否真的该拒——作为兜底放行
3. **更细的拒答原因**：记录被拒的分数分布，分析误拒 pattern

**面试话术：** 没有绝对完美的拒答。我的设计是三层规则+配置驱动+评测验证。阈值从经验出发，通过 bad case 迭代调优。如果要进一步降低误拒率，可以加 LLM 二次判断作为兜底。

---

## 6. 评测体系（简历亮点④）

### Q14.5：评测的原始数据集怎么构建的？

A：在 `eval/dataset.v1.jsonl` 里，每条数据包含四个字段：

```json
{
  "question": "伟大抗战精神的内涵包括什么",  // 用户问题
  "expected_pages": [3],                    // 答案所在的期望页码
  "expected_keywords": ["爱国情怀", "民族气节", "英雄气概", "必胜信念"],  // 答案应含的关键词
  "should_refuse": false                    // 是否应该拒答
}
```

**构建方式：** 基于上传的文档，人工标注问题 + 定位答案页 + 提炼关键词。标注样本覆盖 normal（应回答）、out_of_scope（越界问题）、no_evidence（文档不存在的内容）三类场景。

**如何计算指标：**
```
retrieval_hit → 候选 chunk 中有没有覆盖 expected_pages 中的页码
rerank_hit    → 最终 top-k chunk 中有没有覆盖 expected_pages
refusal F1    → 系统拒答判断和 should_refuse 是否一致
generation    → 生成的答案是否包含 expected_keywords
```

### Q15：怎么评测这个项目的效果？

A：两种互补的离线评测：

| | 自定义评测 | RAGAS 评测 |
|--|-----------|-----------|
| 关注点 | 链路内部指标 | 标准化外部指标 |
| 核心指标 | retrieval_hit / rerank_hit / refusal F1 | Faithfulness / Context Recall |
| 用途 | 定位检索/拒答问题 | 评估答案质量和忠实度 |

**自定义指标含义：**

| 指标 | 中文 | 含义 |
|------|------|------|
| **retrieval_hit** | 检索命中率 | candidate_k 个候选里是否包含答案所在的期望页。越高说明检索没漏 |
| **rerank_hit** | 重排命中率 | top_k 个最终结果里是否包含期望页。越低说明重排把正确结果排丢了 |
| **refusal F1** | 拒答 F1 值 | 拒答的精确率和召回率的调和平均。1.0 说明该拒的都拒了，不该拒的都没拒 |

**refusal F1 具体怎么算：**

每条数据标注了 `should_refuse`（是否应该拒答），系统会返回 `refused`（是否实际拒答）。两者对比得到：

```
                 系统拒了（refused=True）     系统没拒（refused=False）
应该拒（should_refuse=True）     TP（正确拒答）              FN（漏拒）
不该拒（should_refuse=False）    FP（误拒）                  TN（正确放行）
```

```
precision = TP / (TP + FP)   → 拒了的里面，有多少是真的该拒的（误拒多不多）
recall    = TP / (TP + FN)   → 该拒的里面，有多少真的被拒了（漏拒多不多）
F1        = 2×P×R / (P+R)   → 精确率和召回率的调和平均
```

**当前结果 refusal F1 = 1.0，说明 precision=1、recall=1，也就是没有误拒也没有漏拒。**

**RAGAS 指标含义：**

| 指标 | 中文 | 含义 |
|------|------|------|
| **Faithfulness** | 忠实度 | 答案是否严格基于给出的证据，没有编造。越高说明幻觉越少 |
| **Context Recall** | 上下文召回率 | 答案应该覆盖的证据是否都被覆盖到了。越高说明回答越全面 |
| **Context Precision** | 上下文精确率 | 引用的证据里有多少是真正相关的。越高说明引用越精准 |

**RAGAS 具体怎么算：** RAGAS 是第三方评测库（`ragas` 包），项目通过 `scripts/run_ragas_eval.py` 调用。它用 LLM 做 judge——把 question、answer、contexts 喂给评判用的 LLM，让 LLM 给每个指标打分。

**流程：**
```
每条评测数据跑一遍问答
  → 得到 question / answer / contexts（检索到的证据文本）
  → 喂给 ragas 库的 evaluate()
  → ragas 内部用 LLM 对每个指标打分

Faithfulness  → LLM 把答案拆成多个 claims，逐个判断是否被 contexts 支持
Context Recall → LLM 判断 contexts 是否包含回答该问题的所有必要信息
Context Precision → LLM 判断 contexts 里的每条证据和问题相关程度
```

**注意：** RAGAS 本身需要调用 LLM 来做评估，所以评分结果也受评估用的 LLM 能力影响。项目里评估 LLM 和问答 LLM 都是 qwen3-max，保持一致。

**最新评测结果（qwen3-max，30条测试集）：**

```
自定义：retrieval_hit 0.93 / rerank_hit 0.93 / refusal F1 1.0
RAGAS：  Faithfulness 0.92 / Context Recall 0.93
```

**面试话术：** 两种评测定位不同。自定义指标帮我判断"检索有没有召回、重排有没有命中、拒答有没有漏"，RAGAS 指标帮我判断"生成的答案是否忠实于上下文"。结合起来才能全面评估 RAG 效果，不只看最终回答好不好听。

---

## 6.5 Redis 缓存与 MySQL（当前实现 + RAG 场景优化方向）

### Q15.5：项目里 Redis 用了吗？怎么用的？

A：用了，但只用在**混合检索结果缓存**，不是缓存 LLM 回答。

```python
# hybrid_retriever.py 实际逻辑
# 同一 doc_id + 同一 query + 同一参数 → 5 分钟内直接返回上次检索结果
cache_key = f"retrieve:{doc_id}:{md5(query)}"
cache.get_or_compute(cache_key, ttl=300, compute_fn=do_search)
```

**关键设计：**
- **可选**：配了 `REDIS_URL` 就启用，没配或连不上时**自动降级**，不走缓存，系统不报错
- **TTL=300s**：文档更新后最多 5 分钟缓存过期，新检索自动生效
- **文档重新入库时主动失效**：`invalidate_doc(doc_id)` 删除该文档所有缓存

**为什么 Redis 是可选的、需要配置 URL：** Redis 是一个**独立服务**（不是代码库），需要部署在本地或服务器上。`redis://localhost:6379` 就是告诉项目去这个地址连接 Redis。

### Q15.6：对于 RAG 场景，Redis 还能怎么用？

A：当前只缓存了检索结果，RAG 场景下 Redis 还有几个有价值的用途：

```
① 缓存 LLM 回答（省 token 费 + 降延迟）
   高频常见问题直接返回缓存答案，跳过整个问答链路
   难点：文档更新时缓存失效，否则用户拿到过时答案

② 缓存 Embedding 向量（省 API 调用）
   同一段文本重复 embedding 时直接返回缓存向量
   特别适合文档入库场景（逐 chunk 调用 embedding API）

③ 任务队列（配合 Celery）
   大文档上传解析做成异步任务，Redis 做消息队列
   用户上传后拿到 task_id，前端轮询进度
```

**面试话术：** 项目当前用 Redis 做了检索缓存。如果继续深化，下一步可以缓存 LLM 回答来降成本和延迟，以及缓存 embedding 结果来省 API 调用。但缓存 LLM 回答需要处理文档更新后的缓存失效问题，不能简单粗暴地缓存。

### Q15.7：项目用 MySQL 了吗？RAG 场景 MySQL 能做什么？

A：项目当前用 **SQLite**（本地文件型数据库），没有用 MySQL。原因：项目是单机演示 + 面试展示，SQLite 零配置够用。

**如果用 MySQL 替换 SQLite，在 RAG 场景下的价值：**

```
① 文档元数据管理 → 支持更复杂的条件查询（标签、分类、日期范围）
② 用户权限隔离 → 多用户各自只能看到自己的文档
③ 并发写入 → 多用户同时上传文档时 MySQL 比 SQLite 稳定
④ 数据备份与迁移 → MySQL 有成熟的主从备份和迁移工具
⑤ 与业务系统集成 → 公司已有 MySQL 的话，RAG 系统可以直接对接
```

**面试话术：** 当前 SQLite 对单机演示足够了。如果要上生产环境，第一步就是把 SQLite 换成 MySQL，因为 SQLite 不支持并发写，多用户场景会出问题。考虑到当前项目是展示 RAG 链路能力，SQLite 够用，所以没有强上 MySQL。

> ⚠️ 面试如果被问到，诚实地说是了解阶段，但要说清楚基本概念。

### Q16：LangChain 是什么？

A：LangChain 是一个**大模型应用开发框架**，把 LLM 调用、Prompt 管理、Chain（链）、检索、Agent 等能力封装成可组合的模块。

**核心概念：**
- **Chain**：把多个步骤串起来，比如"检索→生成"就是一个 Chain
- **Prompt Template**：模板化 prompt，动态插入变量
- **Document Loaders / Text Splitters**：文档加载和切分（类似我的 PDFParser + Chunker）
- **Vector Stores / Retrievers**：向量库和检索器（类似我的 ChromaStore + HybridRetriever）

### Q17：LangGraph 是什么？和 LangChain 什么关系？

A：LangGraph 是 LangChain 的**升级版**，专门做**有状态的 Agent 工作流**。

**区别：**
- LangChain：**线性 Chain**，A→B→C，流程固定
- LangGraph：**图结构**，可以有分支、循环、条件跳转，适合复杂 Agent 场景

**类比：** LangChain 是 if-else，LangGraph 是状态机。

### Q18：Agent 是什么？

A：Agent 是**能自主使用工具的 LLM**。传统 Chain 是固定流程，Agent 是：

```
LLM 收到任务
→ 决定用什么工具（搜索/计算/查数据库等）
→ 执行工具得到结果
→ 决定下一步做什么
→ 直到任务完成
```

**我的理解：** 我的 RAGX 本质是一个"手动实现的单步 Agent"——检索是"工具"，LLM 基于检索结果生成。LangChain/LangGraph 的 Agent 能把这个过程泛化：让 LLM 自己决定是否要查更多文档、是否要改写问题、是否要拒答。

### Q19：你项目里的实现和 LangChain 有什么区别？

A：我是**手写实现**的，没有依赖 LangChain。好处是：
1. 每个模块的细节完全可控（比如 RRF 融合、Small-to-Big 扩展、多级拒答）
2. 没有框架依赖，代码更轻量
3. 面试时能讲清楚每一层在做什么

但如果要快速搭建原型或对接多种 LLM/向量库，LangChain 会更方便。

---

## 7.5 OpenClaw 与 Agent 工具协议（补充了解）

> ⚠️ 简历上没写但面试可能被问"平时关注哪些 AI 开源项目"。OpenClaw 是 GitHub 180K+ stars 的热门项目，了解概念即可。

### Q19.5：OpenClaw 是什么？

A：OpenClaw 是一个**自托管（self-hosted）的 AI Agent 网关**，可以理解成"AI 助手操作系统"。它把 LLM 连接到各种聊天软件（WhatsApp、Telegram、Discord、iMessage 等）和工具（命令行、文件系统、浏览器等），让你通过聊天就能控制设备和执行任务。

**核心架构（Gateway-Node 模型）：**

| 组件 | 作用 |
|------|------|
| **Gateway** | 中央控制器，管理会话、路由消息、权限控制 |
| **Pi Agent** | AI 执行引擎，LLM 决策核心 |
| **Nodes** | 手机/电脑设备，通过 WebSocket 连接，提供摄像头、定位等能力 |
| **Channels** | 适配器层，连接 WhatsApp、Telegram、Discord 等 50+ 聊天平台 |

**一句话：** OpenClaw 不是 AI 模型，是 LLM 连接真实世界工具的**基础设施层**。

### Q19.6：OpenClaw 和 MCP（Model Context Protocol）什么关系？

A：**两者定位不同，可以协同使用：**

| | OpenClaw | MCP |
|--|---------|-----|
| 本质 | 完整的 Agent 网关系统 | 工具调用的标准化协议 |
| 范围 | 网关 + 节点 + 频道 + 权限 + 沙箱 | 只定义工具接口规范 |
| 部署 | 自托管，跑在你服务器上 | 协议标准，由框架实现 |
| 侧重点 | 多平台接入、设备控制 | 统一工具接入格式 |

**类比：** MCP 是 USB 接口规范，OpenClaw 是集成了 USB 接口的完整路由器。

### Q19.7：Agent、MCP、OpenClaw 三者对比总览

| | Agent（架构模式） | MCP（协议标准） | OpenClaw（具体系统） |
|--|-----------------|---------------|--------------------|
| 是什么 | LLM 自主决策的思想 | 工具调用的接口规范 | 开箱即用的 Agent 网关 |
| 做决策 | ✅ LLM 自己决定 | ❌ 不涉及 | ✅ Gateway 路由 |
| 调工具 | ✅ 调用工具 | ✅ 定义接口 | ✅ 内置执行引擎 |
| 连聊天 | ❌ 不涉及 | ❌ 不涉及 | ✅ 50+ 平台适配 |
| 安全控制 | ❌ 取决于实现 | ❌ 取决于实现 | ✅ Docker 沙箱 + A2H 审批 |

**A2H 协议（Agent-to-Human）：** OpenClaw 的亮点之一。高危险操作（如 `rm -rf`、`git push`）会暂停，发送审批请求到手机，需要 Face ID 确认后才能执行，并生成加密审计日志。

**面试话术：** Agent 是让 LLM 自主决策的架构思想，MCP 是工具调用的标准化协议，OpenClaw 是把 Agent 落地的具体开源系统。我的 RAGX 本质上也是一个"单步 Agent"——检索是工具，LLM 基于证据生成答案。这些工具/协议我目前在概念了解阶段，项目里没有实际集成。

## 8. 高频面试题（按 RAG 流程）

### Q20：上传一个大文档，系统会阻塞吗？

A：当前是同步处理，大文档确实会阻塞接口响应。后续可以改成异步任务——上传后返回任务 ID，前端轮询状态。

### Q21：Chunk 大小怎么确定的？

A：经验值 + 可配置。chunk_size=500 适合中文文档（约 500 字），overlap=80 保证边界不丢信息。minichunk=200 / parent=800 是 Small-to-Big 模式的经验值。理论上应该用评测集对比不同 chunk_size 的 retrieval_hit 来调。

### Q22：Embedding 用什么模型？为什么选它？

A：阿里云百炼 `text-embedding-v4`，1024 维。选它因为：
1. 中文效果主流水平
2. 兼容 OpenAI 接口格式
3. 1024 维在效果和存储之间较平衡
没 API Key 时用本地 hash embedding fallback（BoW+MD5 哈希，仅兜底，不是真语义向量）。

### Q22.5：Embedding 模型怎么选型？主流有哪些？

A：选型不能只看榜单，要结合语言、输入长度、维度、部署成本和评测集来选。

**主流 Embedding 模型对比：**

| 模型 | 维度 | 最大输入 | 特点 |
|------|------|---------|------|
| **text-embedding-v4**（阿里） | 1024 | 8192 tokens | 中文强，兼容 OpenAI 格式 |
| **text-embedding-3-large**（OpenAI） | 3072 | 8191 tokens | 英文/多语言最强，不可用 |
| **bge-large-zh-v1.5**（BAAI） | 1024 | 512 tokens | 中文开源首选，可本地部署 |
| **gte-Qwen2**（阿里） | 多种 | 8192 tokens | 基于 Qwen2 的国产开源 |
| **m3e-large**（Moka） | 1024 | 512 tokens | 轻量中文开源 |
| **local hash**（本项目 fallback） | 768 | 不限 | 仅兜底，不是真语义向量 |

**选型核心维度：**

```
语言能力     → 中文文档优先中文或多语言模型
输入长度     → chunk 多长，模型就得支持多长（长chunk选 text-embedding-v4）
向量维度     → 维度越高精度上限越高，但存储和检索成本也越高
部署方式     → API 调用方便但有成本和限流，本地部署可控但需要 GPU
实际效果     → 用评测集对比 retrieval_hit，不被榜单迷惑
```

**面试话术：** 我项目用阿里百炼 text-embedding-v4，够用且方便。但选型一般逻辑是：开源能本地部署的选 bge-large-zh-v1.5（512 tokens），输入需要更长的选 text-embedding-v4 或 gte-Qwen2。最终以自己评测集上的 retrieval_hit 为准。

### Q23：BM25 具体怎么算的？

A：纯手写实现，没用 Elasticsearch 或第三方库。核心三步：

**第一步：建索引（预处理统计）**

```python
# 每个文档/块做完分词后，预计算三个统计量
tokenized_docs = [["K-Means", "聚类", "算法"], ...]    # 分词结果
doc_lengths    = [128, 95, ...]                         # 每篇词数
doc_freq       = {"K-Means": 5, "聚类": 12, ...}        # 包含该词的文档数
avg_doc_len    = 110                                    # 所有文档的平均长度
```

**第二步：对 query 的每个词算 score，累加**

```python
score = 0
for term in query_terms:          # query 分词后的每个词
    tf = 当前 chunk 中这个词出现了几次       # 词频
    df = 有多少个 chunk 包含了这个词          # 文档频率
    idf = log(1 + (总chunk数 - df + 0.5) / (df + 0.5))  # 稀有词权重更高
    numerator = tf × (k1 + 1)
    denominator = tf + k1 × (1 - b + b × doc_len / avg_doc_len)
    score += idf × numerator / denominator
```

**第三步：按分数排序取 top_k**

**公式拆解（面试版）：**

| 部分 | 作用 |
|------|------|
| **tf（词频）** | 这个词在 chunk 里出现越多次，分数越高 |
| **idf** | 这个词越稀有（如专有名词），权重越高；越常见（如"的"），权重越低 |
| **k1=1.5** | 词频饱和——词出现 10 次不是出现 1 次的 10 倍分数，会饱和 |
| **b=0.75** | 长度归一化——长 chunk 天然词多，不打折的话长 chunk 永远占优 |

**缓存优化：** 预计算的统计量缓存在内存里，同一个文档多次检索不用重新分词建索引。文档重新入库时调用 `invalidate(doc_id)` 清除缓存。

**面试话术：** BM25 是手写的，核心就是算每个 query 词在 chunk 里的 tf-idf 加权和，加上 k1 控制词频饱和、b 控制长度归一化。不引入 ES 是因为项目轻量，手写成本低且可控。

### Q24：BGE Reranker 和 Embedding 模型有什么区别？

A：Embedding 是**双塔**——query 和 chunk 各自编码成向量，算相似度，速度快，适合全库召回。
Reranker 是**Cross-Encoder**——把 query 和 chunk 拼在一起输入模型，让模型同时理解两者，判断更准但慢。

所以典型 RAG 流程是：Embedding 召回候选 → Reranker 精排 top-k。

### Q25：Query Rewrite 改了什么问题？

A：支持启发式改写（去礼貌词、去语气词）和 LLM 改写（更强语义改写）。当前主要用启发式，因为 LLM 改写有 API 成本和改写偏移风险。

### Q26：拒答 F1=1.0 说明什么？

A：说明在评测集上，该拒的都拒了（recall=1），不该拒的都没拒（precision=1）。但数据量只有 30 条，不能说明系统在真实场景下也完美。

### Q27：如果 retrieval_hit 低，怎么优化？

A：按顺序排查：
1. **Embedding 模型**是否适合当前文档语言/领域
2. **Chunk 策略**是否合理（太小缺语义，太大有噪声）
3. **Chunk overlap** 是否足够覆盖边界
4. **Query Rewrite** 是否改偏了
5. **候选数 candidate_k** 是否太少
6. **融合权重**是否需要调（向量 vs BM25）

### Q28：如果 refusal F1 低（漏拒或误拒），怎么调？

A：
- **漏拒**（该拒没拒）→ 提高 `RETRIEVAL_SCORE_THRESHOLD` 或 `REFUSAL_MIN_AVG_SCORE`
- **误拒**（不该拒却拒了）→ 降低上述阈值
- 更系统的方法：收集 bad case，分析被拒和被放的分数分布，找到最佳分割点

### Q29：你的项目有没有做 RAGAS 以外的评估？

A：有。自定义评测关注**链路内部质量**（检索有没有命中、重排有没有选对、拒答是否准确），RAGAS 关注**答案外部质量**（忠实度、上下文召回率）。两者互补。

### Q30：你这个项目是算法项目还是工程项目？

A：更偏 **AI 应用/工程化** 项目。没有训练模型，但把 OCR、文档解析、Chunking、向量检索、BM25、Rerank、拒答、评测完整串起来了，并且是**可演示、可调用、可评测**的状态。

---

## 9. 面试背诵版

### 30 秒版本

> RAGX 是一个 OCR+RAG 文档问答系统，支持 PDF、TXT、MD、DOCX 上传。文档入库时支持三种 Chunking 策略，其中 Small-to-Big 用 minichunk 检索提升精度，命中后展开为 parent chunk 提供完整上下文。用户提问时走 Query Rewrite → Query Router（7 类问题动态调参）→ 混合检索（向量+BM25）→ Rerank → Refusal Guard → 生成。评测方面有自定义链路指标和 RAGAS 双体系，retrieval_hit 0.93，refusal F1 1.0，Faithfulness 0.92。

### 1 分钟版本

> RAGX 是一个手写分层的 OCR+RAG 系统。文档入库时，PDF 优先文本抽取，扫描件回退 PaddleOCR。切分支持三种模式：固定窗口、结构化分块、句子级 Small-to-Big。Small-to-Big 是我们的亮点——用 200 字的 minichunk 检索（精度高），命中后通过 parent_chunk_id 展开为 800 字的 parent chunk 给 LLM（上下文完整），解决了 chunk 大小两难问题。
>
> 问答时经过 Query Rewrite 改写问题 → Query Router 根据 7 类问题动态调整检索参数 → ChromaDB 向量 + BM25 双路混合召回（RRF 融合）→ 规则/BGE 双模式重排 → 三级拒答规则判断 → 最终生成答案。拒答在生成前拦截，而不是靠模型自觉。日志记录了改写、检索、重排、拒答各阶段中间结果。
>
> 评测方面，自定义指标从 retrieval、rerank、refusal 分层分析，RAGAS 从 faithfulness、context recall 评估答案质量。当前 retrieval_hit 0.93，refusal F1 1.0，Faithfulness 0.92。

---

## 10. 知识图谱 RAG 与 RAG 类型（新增热点）

### Q31：面试官问了知识图谱 RAG（KG-RAG），怎么答？

A：知识图谱 RAG 是在传统向量 RAG 基础上引入**知识图谱**，把文档中的实体（人、事、物）和关系（属于、位于、导致）结构化存起来，检索时既搜向量也查图谱。

```
传统 RAG：文档 → 切 chunk → 向量化 → 语义检索 → 送 LLM
KG-RAG：  文档 → 切 chunk → 向量化 → 语义检索  ┐
                    ↓                          → 融合 → 送 LLM
              抽实体关系 → 构建图谱 → 图检索 ──┘
```

### Q32：KG-RAG 有哪些具体模式？

A：三种主流模式：

**模式一：Graph + Vector 混合检索（最实用）**

检索时走两路——向量路搜语义相似的 chunk，图路从问题抽实体在图里查关联。两路合并去重后送 LLM。

```
问："K-Means 和 DBSCAN 有什么区别？"
  → 向量路：搜到讲 K-Means 的 chunk、讲 DBSCAN 的 chunk
  → 图路：从图谱中查到 K-Means → 属于 → 聚类算法
                           DBSCAN → 属于 → 聚类算法
          → 推理出"两者都是聚类算法，属于同一类别"
  → 融合后送 LLM → 回答更全面
```

**模式二：多跳推理**

实体之间的关联路径本身就是答案。

```
问："谁负责审批张三的请假？"
  → 图谱路径：张三 → 所属部门 → 技术部
                技术部 → 部门主管 → 李四
  → LLM 得到结构化路径证据，回答："李四（技术部主管）"
```

**模式三：Graph-guided Retrieval**

先在图谱中缩小检索范围（如找到"技术部"关联的文档列表），再只在这批文档里做向量检索。

### Q33：Neo4j 和 LangGraph4j 一样吗？

A：完全不一样。

| | **Neo4j** | **LangGraph4j** |
|---|---|---|
| 是什么 | **图数据库**，存节点（实体）和边（关系） | **Agent 编排框架**，LangGraph 的 Java 移植版 |
| 用途 | 存数据，如"张三→属于→技术部" | 管流程，如"检索→判断→再检索→生成" |
| 类比 | MySQL 但存的是图结构 | Java 版的 LangGraph，做工作流状态机 |

**面试话术：** Neo4j 是存数据的数据库，LangGraph4j 是管流程的框架。如果项目中用知识图谱，Neo4j 负责存实体关系，LangGraph/LangGraph4j 负责编排"抽实体→查图谱→合并向量检索结果→生成"这一流程。

### Q34：RAG 有哪些类型？各自什么特点？

A：按演进阶段分类：

**① Naive RAG（最基础）**
```
问 → 检索 → 拼 prompt → 生成
```
一次检索就不管了，没有优化环节。

**② Advanced RAG（本项目的定位）**
在检索前后加策略：
- **检索前**：Query Rewrite、Query Expansion、HyDE（先生成假设答案再检索）
- **检索后**：Rerank、Small-to-Big 扩展、信息压缩

本项目：Query Router + 混合检索 + Rerank + Small-to-Big + 拒答，属于这个范畴。

**③ Graph RAG（面试官提到的）**
用知识图谱增强，细分子类型：
- **Graph + Vector 混合**（最常见）
- **微软 GraphRAG**：先建实体摘要图，再基于图谱社区摘要回答，适合全局性问题
- **LightRAG**：轻量级图 RAG，省掉复杂图数据库

**④ Agentic RAG**
Agent 自主决定：要不要检索、用什么工具检索、是否需要多轮。
```
问 → Agent 判断 → 要不要检索？ → 是 → 选工具 → 读结果 → 再判断...
                          → 否 → 直接回答
```
Claude Code 的工作方式就属于 Agentic RAG。

**⑤ Self-RAG / Corrective RAG (CRAG)**
- **Self-RAG**：LLM 自己反思——这段检索结果够不够用？不够就再检一轮
- **CRAG**：检测检索结果质量，好的用，差的走网页搜索 fallback

**⑥ Adaptive RAG**
动态调整策略，如简单问题直接 LLM 回答、事实型走向量检索、多跳问题走 Agent 多轮。本项目的 Query Router（7 类问题调不同参数）已有 Adaptive 的雏形。

**⑦ Multi-modal RAG**
不只搜文本，还搜图片、表格、代码。

**⑧ RAPTOR（树状摘要 RAG）**
文档建一棵摘要树——底层是 chunk，上一层是 chunk 摘要，再上一层是摘要的摘要。检索时从顶层往下找，适合长文档全局理解。

### Q35：面试被问到 KG-RAG 怎么答？

A：建议三段式：

> **"我了解知识图谱 RAG 这个概念。它的核心思路是在向量检索之外引入实体关系结构，解决向量检索对实体关系不敏感的问题。比如问'K-Means 和 DBSCAN 有什么区别'，向量 RAG 能找到各自相关的 chunk，但不知道两者都是聚类算法——知识图谱能显式编码这种'属于同一类别'的关系。
>
> 具体到我这个项目，如果引入知识图谱，可以在 Query Router 里加实体识别，让路由更精准；或者在 Small-to-Big 的 parent chunk 上关联实体节点，实现图+向量双路检索互补。
>
> 当然引入图谱也有成本——实体抽取的准确性、图数据库的运维、图谱更新和文档更新的同步，都是工程挑战。当前阶段向量 RAG 够用，图谱是明确的扩展方向。"**

**面试话术：** RAG 从 Naive → Advanced → Agentic 在快速演进。Advanced RAG 的核心是**检索质量**（混合检索、重排、Small-to-Big），往上走是 **Agentic RAG**（让模型自主决策），以及 **Graph RAG**（引入实体关系处理多跳问题）。本项目的定位在 Advanced RAG 层，但 Query Router 的 Adaptive 思想和拒答判断已经为向 Agentic/Adaptive 演进做了铺垫。

---

## 11. 面试注意事项

### 简历上写了但不太会的（LangChain/LangGraph）

**被问到怎么办：** "LangChain 和 LangGraph 我目前正在了解阶段。LangChain 是 Chain 式的大模型应用框架，LangGraph 是它的升级版，支持图结构的 Agent 工作流。我项目里是手写实现的，没有依赖 LangChain，因为我想对每个环节有完全控制。不过我也在学怎么用这些框架来快速构建 Agent 应用。"

这样可以：① 诚实 ② 不暴露短板 ③ 转回自己项目的优势（手写=理解深）

### 面试官可能追问的方向

1. **Chunk 大小怎么调？** → 靠评测，对比不同 size 的 retrieval_hit
2. **为什么 BM25 不直接用 elasticsearch？** → 项目轻量，手写 BM25 成本低，理解深
3. **Query Router 的正则覆盖不了所有问题怎么办？** → 对，这是规则天花板，后续可以 LLM 分类或小模型分类
4. **评测集 30 条够吗？** → 不够，当前是 sanity check 和 bad case 定位用，大规模评测需要更多标注
5. **Small-to-Big 有没有 benchmark 对比？** → 当前还没做三种模式在统一评测集下的 A/B 对比，这是后续计划

---

## 12. 智能体（Agent）架构设计（最新面试重点）

### Q36：LangGraph 是什么？你项目中怎么用的？

A：LangGraph 是 LangChain 推出的**有状态 Agent 编排框架**，用图结构定义 Agent 工作流。

**核心概念：**

| 概念 | 说明 | 类比 |
|------|------|------|
| **StateGraph** | 带状态的图，节点间共享 state | 一个有全局变量的流程图 |
| **Node** | 一个执行步骤，接收 state、修改 state | 函数/任务 |
| **Edge** | 控制流，连接节点 | 线 |
| **Conditional Edge** | 根据 state 决定走哪条分支 | if-else |
| **State** | 跨节点共享的上下文（TypedDict 定义） | 全局变量 |

**一个简单的 LangGraph 例子：**

```python
from langgraph.graph import StateGraph, State

class AgentState(State):
    messages: list
    next_step: str

# 定义节点
def route_intent(state: AgentState):
    intent = classify(state.messages[-1])
    state["next_step"] = intent  # 修改状态
    return state

def call_tool(state: AgentState):
    result = execute_tool(state["next_step"])
    state["messages"].append(result)
    return state

# 构建图
graph = StateGraph(AgentState)
graph.add_node("router", route_intent)
graph.add_node("tool", call_tool)
graph.add_conditional_edges("router", lambda s: s["next_step"])
```

**面试话术：** LangGraph 和传统 LangChain Chain 的区别在于——Chain 是固定的 A→B→C，LangGraph 可以有**分支、循环、条件跳转**，适合复杂 Agent 场景。我的 RAGX 项目是手写实现的，但如果要扩展到多 Agent 协同，LangGraph 是自然的选择，因为它的 StateGraph 天然支持多轮对话中的状态持久化。

### Q37：LangChain vs LangGraph vs LangGraph4j 有什么区别？

A：三者定位不同：

| | LangChain | LangGraph | LangGraph4j |
|---|---|---|---|
| 定位 | 大模型应用框架 | Agent 编排框架 | LangGraph 的 Java 移植 |
| 核心 | Chain（线性链） | Graph（图/状态机） | 同上，Java 生态 |
| 状态管理 | 无显式状态 | StateGraph 自带 | 同上 |
| 适用 | 简单 RAG / Chain | 复杂多 Agent | Java 技术栈团队 |
| 是否本项目使用 | 否（手写） | 否（但概念一致） | 否 |

**面试话术：** LangChain 是基础框架，LangGraph 是它的升级版做复杂工作流。我的项目虽然是手写的，但架构思想和 LangGraph 一致——我的 Query Router → 混合检索 → Rerank → 拒答 → 生成，本质上就是一个 StateGraph：state 是中间结果（改写后的问题、检索结果、重排结果、拒答判断），每个节点消费并修改 state，传递到下个节点。

### Q38：FastAPI 在 Agent 产品中怎么用？和普通后端有什么区别？

A：FastAPI 作为 Agent 产品的 API 层，核心差异在以下几点：

| 关注点 | 普通后端 | Agent 后端 |
|--------|---------|-----------|
| 响应时间 | 通常 ms 级 | 秒级（LLM 推理慢），需流式 |
| 状态管理 | 无状态为主 | 需要维护对话状态 |
| 请求格式 | JSON CRUD | 多轮对话、工具调用结果 |
| 错误处理 | 4xx/5xx | LLM 幻觉、工具调用失败、超时 |

**关键实现：**

```python
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

app = FastAPI()

class ChatRequest(BaseModel):
    message: str
    session_id: str  # 用于恢复对话状态

@app.post("/chat")
async def chat(req: ChatRequest):
    # ① 从 Redis/SQLite 恢复 session 状态
    state = await load_session(req.session_id)

    # ② Agent 推理（异步，避免阻塞）
    result = await agent.arun(req.message, state)

    # ③ 持久化新状态
    await save_session(req.session_id, state)

    return {"response": result}

@app.post("/chat/stream")
async def chat_stream(req: ChatRequest):
    # 流式返回，用户体验更好
    async def generate():
        async for token in agent.astream(req.message):
            yield f"data: {token}\n\n"
    return StreamingResponse(generate(), media_type="text/event-stream")
```

**面试话术：** Agent 后端和普通后端的本质区别在于——**状态管理和响应方式**。普通后端通常无状态、ms 级响应；Agent 后端需要维护多轮对话状态，响应慢但需要流式输出提升体验。FastAPI 的异步支持和 StreamingResponse 天然适合这个场景。

### Q39：智能体的记忆管理怎么做？短中长期分别存什么？

A：这是 Agent 产品的核心难点。按记忆周期分三层：

**① 短期记忆（Short-term）—— 当前会话上下文**

| 维度 | 说明 |
|------|------|
| 存什么 | 当前对话的消息列表、本轮工具调用结果、临时代码/计算 |
| 存在哪 | LLM 的 **context window**（prompt 里）|
| 容量 | 受模型上下文限制（如 128K tokens）|
| 怎么存 | 直接在 prompt 中拼接历史消息，或 LangGraph State 的 messages 列表 |
| 什么没了 | 会话结束就没了 |

**② 中期记忆（Medium-term）—— 最近会话摘要**

| 维度 | 说明 |
|------|------|
| 存什么 | 上一轮/上几轮的摘要、用户最近的偏好（如"用户喜欢简洁回答"）|
| 存在哪 | **Redis**（TTL 缓存）或 SQLite |
| 容量 | 几百 KB ~ 几 MB |
| 怎么存 | 每次对话结束后，LLM 把本轮对话压缩成摘要，存 Redis key-value |
| 过期 | 通常设置 TTL（如 24h~7d），过期自动清理 |

```python
# 对话结束后的记忆压缩
MEMORY_SYSTEM_PROMPT = """你是记忆管理 agent。
根据以下对话，提取需要记住的关键信息：
1. 用户偏好的回答风格
2. 用户提到的重要事实
3. 未完成的任务/待办事项
保持简洁，100 字以内。"""

def summarize_memory(conversation: list) -> str:
    summary = llm.chat(MEMORY_SYSTEM_PROMPT + str(conversation))
    redis.set(f"session:{session_id}:summary", summary, ex=86400)  # 24h 过期
```

**③ 长期记忆（Long-term）—— 用户知识库**

| 维度 | 说明 |
|------|------|
| 存什么 | 用户画像（姓名、职业、偏好）、历史事实、学习到的知识、行为模式 |
| 存在哪 | **PostgreSQL / 向量数据库** |
| 容量 | GB 级 |
| 怎么存 | 结构化字段（姓名、年龄）+ 向量化的事实描述 |
| 怎么查 | SQL 查询结构化字段 + 向量检索非结构化记忆 |
| 永久 | 不主动删除，持续累积 |

```python
# 长期记忆存储示例
class LongTermMemory:
    # 结构化字段（直接 SQL 查询）
    user_profile = {
        "user_id": "u_123",
        "name": "张三",
        "preferred_language": "中文",
        "answer_style": "简洁",  # 从历史推测
        "frequent_topics": ["旅游", "科技"],
    }

    # 非结构化记忆（向量检索）
    memory_facts = [
        {"text": "用户去年去了日本旅行，喜欢温泉", "embedding": [...], "timestamp": "2025-12-01"},
        {"text": "用户对海鲜过敏", "embedding": [...], "timestamp": "2025-11-15"},
    ]
```

**面试话术：** 记忆管理是 Agent 从"玩具"变成"产品"的关键。短期记忆靠 context window，中期记忆靠压缩摘要+Redis 缓存，长期记忆靠结构化 DB+向量检索。三层层层递进：短期最快但容量最小，长期最慢但容量最大。实际产品中要在"记住多少"和"花多少成本"之间做 trade-off。

### Q40：智能体产品的架构设计怎么考虑？画一下分层架构？

A：一个生产级 Agent 产品通常分五层：

```
┌────────────────────────────────────────────┐
│  ① 接入层（FastAPI / WebSocket）            │
│  REST API / WS / Webhook / SDK              │
├────────────────────────────────────────────┤
│  ② 路由层（Intent Router）                  │
│  意图识别 → 分发到对应 Agent / Chain        │
├────────────────────────────────────────────┤
│  ③ Agent 层                                 │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐    │
│  │ 问答Agent│ │ 工具Agent│ │ 记忆Agent│    │
│  └──────────┘ └──────────┘ └──────────┘    │
├────────────────────────────────────────────┤
│  ④ 工具/服务层                              │
│  检索RAG / 外部API / 数据库 / 计算引擎      │
├────────────────────────────────────────────┤
│  ⑤ 存储层                                   │
│  向量库(Chromadb) / 关系库(SQLite/MySQL)    │
│  缓存(Redis) / 图库(Neo4j)                  │
└────────────────────────────────────────────┘
```

**每一层的职责：**

| 层 | 职责 | 关键问题 |
|----|------|---------|
| ① 接入层 | 统一 API 入口，鉴权，流式输出 | 如何支持 SSE/WS？鉴权怎么做？ |
| ② 路由层 | 意图分类，负载均衡，降级 | 路由错了怎么办？未识别意图怎么兜底？ |
| ③ Agent 层 | 执行具体业务逻辑 | Agent 间怎么通信？状态怎么同步？ |
| ④ 工具层 | 封装外部依赖 | 工具调用失败怎么重试？超时怎么处理？ |
| ⑤ 存储层 | 持久化所有数据 | 向量库和关系库怎么保持数据一致？ |

**面试话术：** 五层架构的核心思想是**关注点分离**。最忌讳的是把所有逻辑写在一个大函数里——路由、Agent、工具调用混在一起，改一个地方影响全局。分层之后，路由层只管分发、Agent 层只管推理、工具层只管执行，每层可独立测试和迭代。

### Q41：多智能体协同有哪些模式？怎么选？

A：四种主流模式：

**① 编排器模式（Orchestrator）—— 一个 Agent 管所有**
```
用户 → Orchestrator Agent（主控）
         ├→ 调用 Agent A
         ├→ 调用 Agent B
         └→ 汇总结果 → 返回
```
优点：流程清晰，全局可控。缺点：主控是单点瓶颈。
**适用：** 流程固定、步骤明确的场景。

**② 监管者模式（Supervisor）—— Supervisor 分配任务**
```
用户 → Supervisor Agent（分配任务）
         ├→ Worker Agent A（专业领域1）
         ├→ Worker Agent B（专业领域2）
         └→ Worker Agent C（专业领域3）
         Supervisor 汇总 → 返回
```
优点：Worker 专注各自领域，可独立扩展。缺点：需要设计好任务分配协议。
**适用：** 需要多个专业 Agent 协作的场景。
**推荐：** 大多数多 Agent 产品从这里起步。

**③ 对等模式（Peer-to-Peer）—— Agent 间直接通信**
```
Agent A ↔ Agent B
Agent B ↔ Agent C
Agent A ↔ Agent C
```
优点：灵活、去中心化。缺点：状态一致性难保证、调试困难。
**适用：** 探索性任务，每个 Agent 都有全局视角。

**④ 流水线模式（Pipeline）—— 链式传递**
```
Agent A（意图识别）→ Agent B（工具调用）→ Agent C（答案生成）
```
优点：简单、确定性强。缺点：前一个错误会向后传播。
**适用：** 流程固定的场景，如客服机器人。

### Q42：这四种模式怎么选？给个决策标准？

A：一个简单的决策树：

```
流程是否固定？
  ├→ 是 → 只需要一个 Agent？
  │       ├→ 是 → 单 Agent
  │       └→ 否 → Pipeline 模式
  └→ 否 → 是否需要多个专业 Agent？
          ├→ 是 → 需要中央控制？
          │    ├→ 是 → Supervisor 模式
          │    └→ 否 → Orchestrator 模式
          └→ 否 → Peer-to-Peer（灵活但复杂）
```

**面试话术：** 没有银弹。多 Agent 不是越多越好——每多一个 Agent 就多一层延迟和出错概率。我推荐从**Supervisor 模式**起步，因为它平衡了可扩展性和可控性。如果 Worker Agent 之间需要频繁通信，再考虑往 Peer-to-Peer 演进。

### Q43：旅游产业的智能助手——四个 Agent 的具体架构怎么设计？

A：面试官给了四个 Agent：意图识别 → 工具调用 → 记忆管理 → 评测。这是典型的 **Pipeline + Supervisor 混合架构**，按这个流程走：

```
用户输入："帮我订一张明天从北京到上海的机票"
  │
  ▼
┌──────────────────────────────────────────┐
│ Agent 1：意图识别 Agent                    │
│  → 识别出意图：booking（订票）              │
│  → 提取实体：出发地=北京，目的地=上海，时间=明天 │
│  → 输出结构化意图+参数                      │
└────────────────┬─────────────────────────┘
                 ▼
┌──────────────────────────────────────────┐
│ Agent 2：工具调用 Agent                    │
│  → 判断需要什么工具：航班查询API            │
│  → 构造参数：from=北京，to=上海，date=明天   │
│  → 调用外部API，拿到航班列表                │
│  → 输出：原始结果 + 结构化结果               │
└────────────────┬─────────────────────────┘
                 ▼
┌──────────────────────────────────────────┐
│ Agent 3：记忆管理 Agent                    │
│  → 短期记忆：本轮对话历史，刚查到的航班      │
│  → 中期记忆：用户偏好（"用户上次选了早班机"）│
│  → 长期记忆：用户画像（"用户是商务旅客"）    │
│  → 输出：增强后的上下文（含历史偏好）        │
└────────────────┬─────────────────────────┘
                 ▼
┌──────────────────────────────────────────┐
│ Agent 4：评测 Agent                       │
│  → 检查结果质量：答案是否完整、准确          │
│  → 检查工具调用：API 调用是否成功           │
│  → 安全检测：有没有泄露用户隐私             │
│  → 输出：通过/不通过 + 修改建议             │
└────────────────┬─────────────────────────┘
                 ▼
          返回给用户（或触发重试/修正流程）
```

**状态传递数据结构：**

```python
# 四个 Agent 共享的 State
class TourismAgentState:
    # 原始输入
    user_input: str
    session_id: str

    # Agent 1 输出：意图识别
    intent: str                 # "booking" / "inquiry" / "complaint"
    entities: dict              # {"from": "北京", "to": "上海", "date": "2026-05-10"}
    intent_confidence: float

    # Agent 2 输出：工具调用
    tool_name: str              # "flight_search"
    tool_params: dict           # {"from": "北京", "to": "上海", "date": "2026-05-10"}
    tool_result: dict           # 原始 API 返回
    tool_success: bool

    # Agent 3 输出：记忆增强
    short_term: list            # 本轮对话历史
    medium_term: dict           # 近期偏好摘要
    long_term: dict             # 用户画像
    memory_enhanced_prompt: str  # 融合记忆后的 prompt

    # Agent 4 输出：评测结果
    evaluation: dict            # {"passed": bool, "issues": [...]}
    final_response: str         # 最终返回给用户的答案
```

**面试话术（完整回答）：**

> "这个旅游助手的四 Agent 架构是典型的 **Pipeline 模式**——每个 Agent 只做一件事，输出传递给下一个。这种设计的好处是每条链路清晰，出问题能快速定位是哪个 Agent 的锅。
>
> 但也有几个关键设计点要考虑：
>
> 1. **Agent 1 意图识别错了怎么办？** → 可以让 Agent 4 评测时检测到意图置信度低，触发重新识别或反问用户确认
> 2. **Agent 2 工具调用失败了怎么办？** → 需要重试机制 + fallback 方案（如"查询失败，您可以稍后再试"）
> 3. **Agent 3 记忆管理怎么避免记忆冲突？** → 长期记忆以事实为准（如"用户对海鲜过敏"），超过一定时间未验证的标记为"待确认"
> 4. **Agent 4 评测不通过怎么办？** → 回退到上一步修正，而不是直接返回错误给用户。比如评测发现航班价格没显示，通知工具调用 Agent 补充
>
> 如果是我设计，我会先拿 **Supervisor + Pipeline 混合架构**——用 Supervisor 管理整体流程，但四个 Agent 内部走 Pipeline。这样后期要加新的 Agent（如支付 Agent、推荐 Agent），只需要在 Supervisor 层加路由，不需要改现有流程。"

### Q44：多 Agent 协同中，Agent 之间怎么通信？状态怎么同步？

A：三种通信方式：

**① 共享 State（推荐——LangGraph 方式）**
```python
# 所有 Agent 读写同一个 State 对象
class SharedState:
    user_input: str
    intent: str
    tool_result: dict
    memory: dict
    final_answer: str

# Agent A 写 intent，Agent B 读 intent
agent_a = IntentAgent()
state.intent = agent_a.run(state.user_input)

agent_b = ToolAgent()
state.tool_result = agent_b.run(state.intent, state.entities)
```
**优点：** 简单、一致性强、调试容易。**缺点：** state 可能膨胀。

**② 消息队列（适合异步/分布式）**
```
Agent A → Producer → [Redis Queue / Kafka] → Consumer → Agent B
```
**优点：** 解耦、可异步、可重试。**缺点：** 延迟高、调试难。
**适用：** 跨服务、跨团队的多 Agent 系统。

**③ HTTP/gRPC 调用（适合异构系统）**
```
Agent A → POST /agent-b/run → Agent B
```
**优点：** 语言无关、容易鉴权。**缺点：** 网络开销、同步阻塞。

**面试话术：** 单进程多 Agent 推荐**共享 State**，和 LangGraph 的 StateGraph 思路一致。跨服务多 Agent 推荐**消息队列**，方便解耦和重试。共享 State 时需要特别注意——每个 Agent 只应该读写自己负责的字段，不能乱改别的 Agent 的数据。实践中可以用 **TypedDict + Pydantic 校验** 来约束 state 的读写边界。

### Q45：Function Calling 是什么？怎么定义？

A：Function Calling 是 LLM 的一项能力——**模型在生成回复时，不是直接输出文本，而是输出"我要调用某个函数"的结构化请求**。模型决定*是否调用、调哪个、传什么参数*，但**不执行函数**，执行由开发者完成。

**核心流程：**

```
用户问："北京明天天气怎么样？"
  │
  ▼
① 开发者预先注册函数描述给 LLM：
   {
     "name": "get_weather",
     "description": "查询某城市的天气",
     "parameters": {"city": "string", "date": "string"}
   }
  │
  ▼
② LLM 判断需要调用函数，返回结构化请求：
   → 不是回复"好的我来查"
   → 而是返回：{
       "function_call": "get_weather",
       "arguments": {"city": "北京", "date": "2026-05-10"}
     }
  │
  ▼
③ 开发者收到 LLM 返回的函数调用请求，自己执行函数：
   weather_result = get_weather(city="北京", date="2026-05-10")
  │
  ▼
④ 把执行结果返回给 LLM，LLM 基于结果生成自然语言回复：
   "北京明天晴，20~28°C，适合出行。"
```

**关键理解：LLM 不执行函数，只决定要不要调。**

| 谁做什么 | 说明 |
|---------|------|
| **开发者** | ① 写函数（Python 代码）② 把函数描述注册给 LLM ③ 执行真正的函数调用 |
| **LLM** | ① 看用户问题 ② 判断是否需要函数 ③ 如果需要，返回函数名+参数（JSON） |

**怎么定义 Function Calling：**

不同模型有不同的定义格式，但思路一致——给 LLM 一个工具描述列表。

**① OpenAI 格式（最通用，也是行业标准）：**

```python
import json
from openai import OpenAI

client = OpenAI()

# 第一步：定义工具
tools = [
    {
        "type": "function",
        "function": {
            "name": "get_weather",
            "description": "获取指定城市的天气信息",
            "parameters": {
                "type": "object",
                "properties": {
                    "city": {
                        "type": "string",
                        "description": "城市名，如北京、上海",
                    },
                    "date": {
                        "type": "string",
                        "description": "日期，格式 YYYY-MM-DD",
                    }
                },
                "required": ["city", "date"],
            },
        }
    },
    {
        "type": "function",
        "function": {
            "name": "search_flight",
            "description": "查询航班信息",
            "parameters": {
                "type": "object",
                "properties": {
                    "from": {"type": "string"},
                    "to": {"type": "string"},
                    "date": {"type": "string"},
                },
                "required": ["from", "to", "date"],
            },
        }
    }
]

# 第二步：调用模型，传入工具定义
response = client.chat.completions.create(
    model="gpt-4o",
    messages=[{"role": "user", "content": "北京明天天气怎么样？"}],
    tools=tools,         # ← 传入工具定义
    tool_choice="auto",  # ← auto=模型自主决定；required=强制调用；none=禁止调用
)

# 第三步：解析模型的函数调用请求
message = response.choices[0].message
if message.tool_calls:
    for tool_call in message.tool_calls:
        func_name = tool_call.function.name
        func_args = json.loads(tool_call.function.arguments)
        print(f"模型想调用：{func_name}，参数：{func_args}")
        # 开发者手动执行真正的函数
        result = execute_function(func_name, func_args)
```

**② LangChain 的 @tool 装饰器方式：**

```python
from langchain_core.tools import tool

@tool
def get_weather(city: str, date: str) -> str:
    """获取指定城市的天气信息。"""
    # 这里写真实的天气查询逻辑
    return f"{city}在{date}的天气是晴天，20~28°C"

# 直接传入 LLM
llm_with_tools = llm.bind_tools([get_weather])
response = llm_with_tools.invoke("北京明天天气怎么样？")
# LangChain 自动处理了解析，response.tool_calls 里就是结构化结果
```

**什么时候 LLM 会决定调用函数：**

不是每个问题都调函数，LLM 会根据用户意图自主判断：

| 用户输入 | LLM 是否调函数 | 原因 |
|---------|--------------|------|
| "北京明天天气怎么样？" | ✅ 调 get_weather | 需要实时数据 |
| "你好" | ❌ 不调 | 闲聊，不需要工具 |
| "故宫在哪？" | ❌ 不调 | 模型自身知识足够 |
| "帮我订一张北京到上海的机票" | ✅ 调 search_flight | 需要查实时航班 |
| "什么是 RAG？" | ❌ 不调 | 知识型问题，模型能回答 |

**Function Calling vs RAG 的区别：**

这两个概念经常被搞混，面试可能会追问：

| | Function Calling | RAG |
|--|----------------|-----|
| 本质 | LLM **调用外部工具**的能力 | LLM **检索外部知识**的能力 |
| 输入 | 工具描述（函数名+参数 schema） | 文档库 |
| 输出 | 结构化函数调用请求 | 相关文本片段 |
| 典型场景 | 查天气、下单、发邮件、计算 | 问答、摘要、分析文档 |
| 能合并吗 | 可以——RAG 检索可以封装成一个 function call，让 LLM 决定何时检索 |

**面试话术（完整回答）：**

> "Function Calling 的核心不是让 LLM 执行代码，而是让 LLM **决定什么时候需要调用外部工具**，并输出结构化的调用请求，由开发者去执行。它是一个'决策层'的能力，不是'执行层'的能力。
>
> 定义方式就是给 LLM 注册一个工具描述列表——每个工具包含三个要素：**函数名**（唯一标识）、**描述**（告诉 LLM 这个函数有什么用）、**参数 schema**（每个参数的类型和约束）。模型收到用户问题后自主判断要不要调。
>
> 在我的项目里，虽然没有直接用 Function Calling API（项目走的是固定 RAG pipeline），但本质思路是一致的——Query Router 相当于一个手写的'函数路由'：用户问什么是定义类问题，就路由到向量检索重权重；问编号类问题，就路由到 BM25 重权重。如果引入真正的 Function Calling，可以让 LLM 自己决定要不要改写问题、要不要检索、要不要拒答，这就是从固定 pipeline 向 Agentic RAG 演进的路径。"
