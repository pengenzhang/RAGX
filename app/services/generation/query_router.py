from __future__ import annotations
import re
from dataclasses import dataclass
from typing import Literal

from app.models.schemas import QueryRouteTrace

RouteType = Literal[
    "definition",
    "procedure",
    "time_location",
    "department",
    "permission",
    "comparison",
    "out_of_scope",
    "general",
]


@dataclass
class QueryRouteResult:
    route_type: RouteType
    trace: QueryRouteTrace


class QueryRouter:
    """Query Router: 根据问题类型动态调整检索策略。

    当前使用基于关键词和问句模式的启发式路由，不依赖外部模型。
    支持的 route_type 及语义：
        definition     定义/解释类 -> 标准检索，侧重语义覆盖
        procedure      流程/办理类 -> 增强 top_k，覆盖多步骤
        time_location  时间/地点类 -> 增强 BM25 权重，关键词优先
        department     责任部门类 -> 增强 BM25 权重，术语匹配优先
        permission     是否允许类 -> 缩小 top_k，更高精度
        comparison     对比类     -> 增强向量检索，语义差异化
        out_of_scope   越界问题   -> 提前拒答
        general        通用       -> 默认参数
    """

    # 各类模式的关键词信号
    _PATTERNS: dict[RouteType, list[re.Pattern[str]]] = {
        "definition": [
            re.compile(r"(什么|是什么|指的是|定义为|的含义|是指|意思是|怎么理解|如何理解|什么叫|什么是)"),
            re.compile(r"^(请解释|解释一下|说明|阐述|简述|概述)"),
            re.compile(r"(的内涵|的外延|的特征|的特点|的定义|的概念)"),
            re.compile(r"^(什么是|什么是|什么叫)"),
        ],
        "procedure": [
            re.compile(r"(如何|怎么|怎样|如何办理|怎么申请|如何操作|办理流程|申请流程|操作步骤|流程是|步骤)"),
            re.compile(r"^(怎么申请|怎么办理|如何申请|如何办理|怎样申请|怎样办理)"),
            re.compile(r"(需要什么材料|需要哪些材料|需要什么条件|需要哪些条件)"),
            re.compile(r"(审批|审核|申报|备案|登记|注册)流程"),
        ],
        "time_location": [
            re.compile(r"(什么时候|什么时间|何时|截止|截止日期|有效期|期限|时间)"),
            re.compile(r"(在哪里|什么地方|哪里|何处|地址|地点|位置)"),
        ],
        "department": [
            re.compile(r"(什么部门|哪个部门|什么单位|哪个单位|什么机构|哪个机构|负责部门|主管部门|牵头部门|责任部门|归属部门)"),
            re.compile(r"(由谁负责|归谁管|由哪个|谁负责)"),
        ],
        "permission": [
            re.compile(r"^(能不能|能否|可以|是否允许|是否可以|是否能够|允许吗|可以吗|行吗)"),
            re.compile(r"(能不能|是否允许|是否可行|合法吗)"),
            re.compile(r"(可以不可以|可不可以|行不行)"),
        ],
        "comparison": [
            re.compile(r"(和.*区别|与.*不同|和.*对比|与.*相比|有什么不同|哪个更好|哪个更适合|差异|区别|差别|优劣)"),
            re.compile(r"(对比|比较|vs|VS|versus)"),
        ],
        "out_of_scope": [
            re.compile(r"(天气|股票|汇率|今天|新闻|娱乐|体育|明星|八卦|电影|音乐)"),
            re.compile(r"(你是谁|谁创造了你|你的功能|你能做什么)"),
            re.compile(r"^(你好|嗨|Hi|Hello|早上好|下午好|晚上好)"),
            re.compile(r"(总统|选举|外交|国际局势|战争|军事冲突)"),
            re.compile(r"^(给我|帮我|讲个|讲一个|讲个笑话|唱首歌)"),
        ],
    }

    # 各 route 对应的检索参数调整
    _ROUTE_PARAMS: dict[RouteType, dict] = {
        "definition": {"candidate_k": 10, "top_k": 3, "vector_weight": 0.7, "bm25_weight": 0.3, "enhance_keyword": False},
        "procedure": {"candidate_k": 12, "top_k": 4, "vector_weight": 0.5, "bm25_weight": 0.5, "enhance_keyword": True},
        "time_location": {"candidate_k": 10, "top_k": 3, "vector_weight": 0.4, "bm25_weight": 0.6, "enhance_keyword": True},
        "department": {"candidate_k": 10, "top_k": 3, "vector_weight": 0.3, "bm25_weight": 0.7, "enhance_keyword": True},
        "permission": {"candidate_k": 8, "top_k": 2, "vector_weight": 0.7, "bm25_weight": 0.3, "enhance_keyword": False},
        "comparison": {"candidate_k": 10, "top_k": 3, "vector_weight": 0.8, "bm25_weight": 0.2, "enhance_keyword": False},
        "out_of_scope": {"candidate_k": 4, "top_k": 1, "vector_weight": 0.5, "bm25_weight": 0.5, "enhance_keyword": False},
        "general": {"candidate_k": 8, "top_k": 3, "vector_weight": 0.7, "bm25_weight": 0.3, "enhance_keyword": False},
    }

    def route(self, question: str) -> QueryRouteResult:
        if not question or not question.strip():
            return QueryRouteResult(
                route_type="general",
                trace=QueryRouteTrace(
                    route_type="general", candidate_k=8, top_k=3,
                    vector_weight=0.7, bm25_weight=0.3, pre_refuse=False, enhance_keyword=False,
                ),
            )

        for route_type in self._PATTERNS:
            for pattern in self._PATTERNS[route_type]:
                if pattern.search(question):
                    params = self._ROUTE_PARAMS[route_type]
                    pre_refuse = route_type == "out_of_scope"
                    return QueryRouteResult(
                        route_type=route_type,
                        trace=QueryRouteTrace(
                            route_type=route_type,
                            candidate_k=params["candidate_k"],
                            top_k=params["top_k"],
                            vector_weight=params["vector_weight"],
                            bm25_weight=params["bm25_weight"],
                            pre_refuse=pre_refuse,
                            enhance_keyword=params["enhance_keyword"],
                        ),
                    )

        # 默认走 general
        default_params = self._ROUTE_PARAMS["general"]
        return QueryRouteResult(
            route_type="general",
            trace=QueryRouteTrace(
                route_type="general",
                candidate_k=default_params["candidate_k"],
                top_k=default_params["top_k"],
                vector_weight=default_params["vector_weight"],
                bm25_weight=default_params["bm25_weight"],
                pre_refuse=False,
                enhance_keyword=default_params["enhance_keyword"],
            ),
        )
