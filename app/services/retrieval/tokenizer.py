from __future__ import annotations
import re


def tokenize_text(text: str) -> list[str]:
    if not text:
        return []

    lowered = text.lower()
    tokens: list[str] = []
    tokens.extend(re.findall(r"[a-z0-9_]+", lowered))

    for block in re.findall(r"[\u4e00-\u9fff]+", lowered):
        if len(block) == 1:
            tokens.append(block)
            continue
        tokens.append(block)
        tokens.extend(_char_ngrams(block, 2))
        tokens.extend(_char_ngrams(block, 3))

    return tokens


def _char_ngrams(text: str, n: int) -> list[str]:
    if len(text) < n:
        return []
    return [text[index : index + n] for index in range(len(text) - n + 1)]
