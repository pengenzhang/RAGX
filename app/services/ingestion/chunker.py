from __future__ import annotations
import re
from dataclasses import dataclass, field
from typing import Optional

from app.core.config import settings


@dataclass
class StructuredChunk:
    text: str
    section_title: str = ""
    heading_path: list[str] = field(default_factory=list)


class Chunker:
    """固定长度窗口切分器（兼容原有逻辑）。"""

    def split(self, text: str) -> list[str]:
        chunk_size = settings.chunk_size
        overlap = min(settings.chunk_overlap, max(chunk_size - 50, 0))

        if len(text) <= chunk_size:
            return [text]

        chunks: list[str] = []
        start = 0
        while start < len(text):
            end = min(start + chunk_size, len(text))
            chunk = text[start:end].strip()
            if chunk:
                chunks.append(chunk)
            if end == len(text):
                break
            start = max(end - overlap, start + 1)
        return chunks


class StructuredChunker:
    """结构化分块：按标题、段落、编号条款优先切分，尽量保持语义完整性。

    流程：
        1. 识别 Markdown 标题、中文编号章节、条款标题
        2. 按标题分割文本，保留 heading_path（标题层级路径）
        3. section_title 取最近的有效标题
        4. 过长 section 再按固定窗口二次切分
    """

    # Markdown 标题
    _MD_HEADING = re.compile(r"^(#{1,6})\s+(.+)$", re.MULTILINE)

    # 中文文章标题：第X章、第X条、第X节、第X部分（含中文数字）
    _CN_ARTICLE_HEADING = re.compile(
        r"^第[一二三四五六七八九十百千万零\d]+[章条节部篇编](?:[ 　]*.*)$",
    )

    # 中文编号：一、二、三、 （一）（二）（三） 1. 2. 3. (1) (2) (3)
    _CN_NUM_HEADING = re.compile(
        r"^[ 　]*[（(]?[一二三四五六七八九十百千\d]+[）)\)、.．][ 　]*.*",
    )

    def split_structured(self, text: str) -> list[StructuredChunk]:
        if not text.strip():
            return [StructuredChunk(text="")]

        headings = self._parse_headings(text)
        if not headings:
            # 没有检测到标题，回退到固定窗口切分，但保留空 section_title
            return self._fallback_fixed(text, "", [])

        return self._split_by_headings(text, headings)

    def _parse_headings(self, text: str) -> list[dict]:
        """探测文本中的所有标题，返回 [{line, level, title, end_line}]。"""
        lines = text.split("\n")
        detected: list[dict] = []

        for i, line in enumerate(lines):
            stripped = line.strip()
            if not stripped:
                continue

            # 检测 Markdown 标题（优先级最高）
            md_match = self._MD_HEADING.match(stripped)
            if md_match:
                level = len(md_match.group(1))
                title = md_match.group(2).strip()
                detected.append({"line": i, "level": level, "title": title, "end_line": i})
                continue

            # 检测中文文章标题（如第X章、第X条）
            if self._CN_ARTICLE_HEADING.match(stripped):
                # 文章级标题视为 level 1
                title = stripped
                detected.append({"line": i, "level": 1, "title": title, "end_line": i})
                continue

            # 检测中文编号标题
            if self._CN_NUM_HEADING.match(stripped):
                title = stripped
                detected.append({"line": i, "level": 2, "title": title, "end_line": i})
                continue

        # 设置每个标题的结束行（下一个标题的前一行，或文本末尾）
        for idx in range(len(detected)):
            if idx + 1 < len(detected):
                detected[idx]["end_line"] = detected[idx + 1]["line"]
            else:
                detected[idx]["end_line"] = len(lines)

        return detected

    def _split_by_headings(self, text: str, headings: list[dict]) -> list[StructuredChunk]:
        lines = text.split("\n")
        result: list[StructuredChunk] = []
        heading_stack: list[str] = []

        for i, h in enumerate(headings):
            title = h["title"]
            # 根据 heading level 维护栈：低 level 覆盖高 level
            if h["level"] == 1:
                # 文章级标题：替换或清空 stack
                heading_stack = [title]
            elif h["level"] >= 2 and len(heading_stack) >= 2:
                heading_stack[-1] = title
            elif h["level"] >= 2:
                heading_stack.append(title)
            else:
                heading_stack = []

            start_line = h["line"] + 1
            end_line = h["end_line"]
            section_lines = lines[start_line:end_line]
            section_text = "\n".join(line for line in section_lines if line.strip()).strip()

            if not section_text:
                continue

            # 如果 section 太长，再二次切分
            if len(section_text) > settings.chunk_size * 1.5:
                sub_chunks = self._split_section(section_text)
                for sc in sub_chunks:
                    result.append(
                        StructuredChunk(
                            text=sc,
                            section_title=title,
                            heading_path=list(heading_stack),
                        )
                    )
            else:
                result.append(
                    StructuredChunk(
                        text=section_text,
                        section_title=title,
                        heading_path=list(heading_stack),
                    )
                )

        if not result:
            return self._fallback_fixed(text, "", [])

        return result

    def _split_section(self, text: str) -> list[str]:
        """过长 section 按固定窗口二次切分。"""
        chunk_size = settings.chunk_size
        overlap = min(settings.chunk_overlap, max(chunk_size - 50, 0))

        if len(text) <= chunk_size:
            return [text]

        chunks: list[str] = []
        start = 0
        while start < len(text):
            end = min(start + chunk_size, len(text))
            chunk = text[start:end].strip()
            if chunk:
                chunks.append(chunk)
            if end == len(text):
                break
            start = max(end - overlap, start + 1)
        return chunks

    def _fallback_fixed(self, text: str, section_title: str, heading_path: list[str]) -> list[StructuredChunk]:
        """未检测到标题时，退回固定窗口切分。"""
        raw_chunks = Chunker().split(text)
        return [StructuredChunk(text=c, section_title=section_title, heading_path=list(heading_path)) for c in raw_chunks]


_SENTENCE_BOUNDARY = re.compile(r"(?<=[。！？.!?])\s*")


@dataclass
class SentenceChunkResult:
    """句子级分块结果：minichunk 用于检索，parent_chunk 用于生成上下文。"""
    minichunks: list[StructuredChunk]
    parent_chunks: list[StructuredChunk]


class SentenceChunker:
    """句子级感知分块 + Small-to-Big 配对。

    流程：
        1. 按句子边界（。！？.!? + 段落）分割文本
        2. 聚合句子到 minichunk（~mini_chunk_size 字符）→ 用于向量检索
        3. 合并相邻 minichunk 到 parent chunk（~parent_chunk_size 字符）→ 用于 LLM 上下文
        4. 每个 minichunk 记录其 parent_chunk_id
    """

    def __init__(self, mini_chunk_size: int = 200, parent_chunk_size: int = 800) -> None:
        self.mini_chunk_size = mini_chunk_size
        self.parent_chunk_size = parent_chunk_size

    def split(
        self,
        text: str,
        doc_id: str,
        file_name: str,
        page: int,
    ) -> SentenceChunkResult:
        sentences = self._split_sentences(text)
        if not sentences:
            return SentenceChunkResult(minichunks=[], parent_chunks=[])

        mini_texts = self._aggregate_mini(sentences)
        mini_records: list[StructuredChunk] = []
        for i, t in enumerate(mini_texts):
            mini_records.append(StructuredChunk(text=t, section_title="", heading_path=[]))

        parent_groups = self._group_parents(mini_texts)
        parent_records: list[StructuredChunk] = []
        for group_idx, (start, end) in enumerate(parent_groups):
            parent_text = "".join(mini_texts[start:end])
            parent_records.append(StructuredChunk(text=parent_text, section_title="", heading_path=[]))

        return SentenceChunkResult(minichunks=mini_records, parent_chunks=parent_records)

    def _split_sentences(self, text: str) -> list[str]:
        """按句子边界分割，保留句子内容。"""
        parts = _SENTENCE_BOUNDARY.split(text)
        # 进一步按双换行分割（段落边界）
        expanded: list[str] = []
        for part in parts:
            for sub in part.split("\n\n"):
                stripped = sub.strip()
                if stripped:
                    expanded.append(stripped)
        return expanded

    def _aggregate_mini(self, sentences: list[str]) -> list[str]:
        """聚合句子至 mini_chunk_size，每个句子不断开。"""
        chunks: list[str] = []
        current = ""
        for sent in sentences:
            if len(current) + len(sent) <= self.mini_chunk_size:
                current += sent
            else:
                if current:
                    chunks.append(current)
                if len(sent) > self.mini_chunk_size:
                    # 单句超长，强制切分（按字符数硬切，避免信息丢失）
                    for i in range(0, len(sent), self.mini_chunk_size):
                        chunks.append(sent[i:i + self.mini_chunk_size])
                    current = ""
                else:
                    current = sent
        if current:
            chunks.append(current)
        return chunks

    def _group_parents(self, mini_texts: list[str]) -> list[tuple[int, int]]:
        """将 minichunk 分组到 parent chunk，返回每组 (start, end) 索引。"""
        groups: list[tuple[int, int]] = []
        start = 0
        while start < len(mini_texts):
            end = start
            total = 0
            while end < len(mini_texts) and total < self.parent_chunk_size:
                total += len(mini_texts[end])
                end += 1
            # 确保至少包含 1 个 minichunk
            if end == start:
                end = start + 1
            groups.append((start, end))
            start = end
        return groups
