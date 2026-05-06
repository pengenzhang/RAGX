from __future__ import annotations
import hashlib
import math
from collections import Counter

import httpx
from openai import APIConnectionError, APIError, APITimeoutError, OpenAI

from app.core.config import settings
from app.services.retrieval.tokenizer import tokenize_text


class EmbeddingService:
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
            if settings.dashscope_api_key
            else None
        )

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        if self._client:
            try:
                response = self._client.embeddings.create(
                    model=settings.embedding_model,
                    input=texts,
                    dimensions=settings.embedding_dimensions,
                )
                return [item.embedding for item in response.data]
            except (APIConnectionError, APITimeoutError, APIError):
                pass

        return [self._local_embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        embeddings = self.embed_texts([text])
        return embeddings[0] if embeddings else self._local_embed(text)

    def _local_embed(self, text: str) -> list[float]:
        dimensions = settings.embedding_dimensions
        vector = [0.0] * dimensions
        tokens = tokenize_text(text)
        if not tokens:
            return vector

        counts = Counter(tokens)
        for token, count in counts.items():
            digest = hashlib.md5(token.encode("utf-8")).hexdigest()
            index = int(digest, 16) % dimensions
            vector[index] += float(count)

        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0:
            return vector
        return [value / norm for value in vector]
