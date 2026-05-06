from __future__ import annotations
from dataclasses import dataclass
import re
from textwrap import shorten

import httpx
from openai import APIConnectionError, APIError, APITimeoutError, OpenAI

from app.core.config import settings
from app.models.schemas import QueryRewriteTrace


@dataclass
class QueryRewriteResult:
    rewritten_question: str
    trace: QueryRewriteTrace


class QueryRewriter:
    def __init__(self) -> None:
        self._http_client = httpx.Client(
            timeout=settings.llm_timeout,
            trust_env=settings.llm_trust_env_proxy,
        )
        self._client = (
            OpenAI(
                api_key=settings.dashscope_api_key,
                base_url=settings.llm_base_url,
                timeout=settings.llm_timeout,
                http_client=self._http_client,
            )
            if settings.dashscope_api_key and settings.query_rewrite_mode == "llm"
            else None
        )

    def rewrite(self, question: str) -> QueryRewriteResult:
        original = question.strip()
        if not settings.query_rewrite_enabled:
            return QueryRewriteResult(
                rewritten_question=original,
                trace=QueryRewriteTrace(
                    original_question=original,
                    rewritten_question=original,
                    applied=False,
                    strategy="identity",
                    reason="query_rewrite_disabled",
                ),
            )

        heuristic = self._heuristic_rewrite(original)
        if self._client:
            try:
                rewritten = self._rewrite_with_llm(original)
                if rewritten and rewritten != original:
                    return QueryRewriteResult(
                        rewritten_question=rewritten,
                        trace=QueryRewriteTrace(
                            original_question=original,
                            rewritten_question=rewritten,
                            applied=True,
                            strategy="llm",
                            reason="llm_rewrite_for_retrieval",
                        ),
                    )
            except (APIConnectionError, APITimeoutError, APIError):
                pass

        if heuristic != original:
            return QueryRewriteResult(
                rewritten_question=heuristic,
                trace=QueryRewriteTrace(
                    original_question=original,
                    rewritten_question=heuristic,
                    applied=True,
                    strategy="heuristic",
                    reason="removed_polite_words_and_normalized_text",
                ),
            )

        return QueryRewriteResult(
            rewritten_question=original,
            trace=QueryRewriteTrace(
                original_question=original,
                rewritten_question=original,
                applied=False,
                strategy="identity",
                reason="question_already_compact",
            ),
        )

    def _heuristic_rewrite(self, question: str) -> str:
        text = question.strip()
        text = re.sub(r"^[\s，。！？,.!?]*(请问|请帮我|帮我|麻烦你|麻烦帮我|我想知道|请告诉我|请解释|想问一下|请说明)", "", text)
        text = re.sub(r"(可以吗|行吗|好吗|呢|呀|啊)+[\s？?！!。,.]*$", "", text)
        text = re.sub(r"^[\s，。！？,.!?]+|[\s，。！？,.!?]+$", "", text)
        text = re.sub(r"\s+", " ", text)
        return text or question.strip()

    def _rewrite_with_llm(self, question: str) -> str:
        system_prompt = (
            "你是一个检索查询改写助手。"
            "你的任务是把用户问题改写成更适合文档检索的中文查询。"
            "要求保留原意，不要扩展事实，不要回答问题，只输出改写后的查询。"
        )
        user_prompt = (
            f"原始问题：{question}\n"
            "请输出一条更适合检索的简洁查询。"
        )
        response = self._client.chat.completions.create(
            model=settings.llm_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0,
        )
        content = response.choices[0].message.content or ""
        cleaned = shorten(content.strip().replace("\n", " "), width=120, placeholder="")
        return cleaned.strip(" \n：:：")
