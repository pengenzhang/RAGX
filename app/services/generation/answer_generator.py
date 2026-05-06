from __future__ import annotations
from dataclasses import dataclass
from textwrap import shorten

import httpx
from openai import APIConnectionError, APIError, APITimeoutError, OpenAI

from app.core.config import settings
from app.models.schemas import Citation


@dataclass
class AnswerGenerationResult:
    answer: str
    mode: str
    note: str


class AnswerGenerator:
    def __init__(self) -> None:
        # 这里使用 OpenAI-Compatible 客户端，当前配置指向阿里云百炼兼容接口。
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
            if settings.dashscope_api_key
            else None
        )

    def generate(self, question: str, citations: list[Citation]) -> AnswerGenerationResult:
        # 正常情况下，拒答已经在 QAService 中发生；这里再兜底处理没有证据的情况。
        if not citations:
            return AnswerGenerationResult(
                answer="当前检索到的文档证据不足，无法可靠回答该问题。",
                mode="refused",
                note="系统未找到足够证据，因此没有进入生成阶段。",
            )

        if self._client:
            try:
                # 有 API Key 时走真实 LLM 生成。
                return self._generate_with_llm(question, citations)
            except (APIConnectionError, APITimeoutError, APIError):
                # 外部模型不可用时退回本地 fallback，保证演示链路不中断。
                return self._fallback_answer(citations, model_unavailable=True)

        # 没有配置 API Key 时也能返回基于证据的简短答案，方便本地演示。
        return self._fallback_answer(citations, model_unavailable=False)

    def _fallback_answer(self, citations: list[Citation], model_unavailable: bool) -> AnswerGenerationResult:
        # fallback 不做复杂生成，只展示 top1 证据摘要，避免没有模型时完全不可用。
        best = citations[0]
        preview = shorten(best.text, width=180, placeholder="...")
        suffix = (
            "当前阿里云百炼接口暂时不可用，系统已自动退回到基于检索证据的本地回答模式。"
            if model_unavailable
            else "由于当前未配置阿里云百炼 API Key，系统使用了基于检索证据的本地回答模式。"
        )
        pages = _format_pages(citations)
        note = f"当前回答基于 {len(citations)} 条证据生成，证据页码：{pages}。{suffix}"
        return AnswerGenerationResult(
            answer=f"根据第 {best.page} 页内容，当前最相关的证据是：{preview}",
            mode="fallback",
            note=note,
        )

    def _generate_with_llm(self, question: str, citations: list[Citation]) -> AnswerGenerationResult:
        # 把 citations 拼成受控上下文，要求模型严格基于证据回答。
        context = "\n\n".join(
            f"[Page {citation.page}] {citation.text}" for citation in citations
        )
        system_prompt = (
            "你是一个企业文档问答助手。"
            "请严格基于给定证据回答问题，不要编造文档中不存在的信息。"
            "回答尽量简洁，并优先引用证据中的关键事实。"
            "如果证据不足，请明确说明无法可靠作答。"
        )
        user_prompt = (
            f"问题：{question}\n\n"
            f"证据：\n{context}\n\n"
            "请直接输出最终回答，不要额外解释推理过程。"
        )
        response = self._client.chat.completions.create(
            model=settings.llm_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
        )
        answer = response.choices[0].message.content or "当前无法生成回答。"
        pages = _format_pages(citations)
        note = f"回答基于 {len(citations)} 条证据生成，主要证据页码：{pages}。"
        return AnswerGenerationResult(answer=answer, mode="grounded", note=note)


def _format_pages(citations: list[Citation]) -> str:
    # 页码去重后展示，避免多个 chunk 来自同一页时重复显示。
    pages = sorted({citation.page for citation in citations})
    return "、".join(f"第 {page} 页" for page in pages)
