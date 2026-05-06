from __future__ import annotations
import hashlib
import json
import logging
from typing import Any, Callable

logger = logging.getLogger(__name__)


class RedisCache:
    """Optional cache layer: accelerates retrieval when Redis is available, transparently degrades otherwise."""

    def __init__(self, redis_url: str = "") -> None:
        self._client: Any = None
        self._enabled = False
        if redis_url:
            try:
                import redis
                self._client = redis.from_url(redis_url, decode_responses=True)
                self._client.ping()
                self._enabled = True
            except Exception as e:
                logger.warning("Redis unavailable, cache disabled: %s", e)
                self._enabled = False

    @property
    def enabled(self) -> bool:
        return self._enabled

    def get_or_compute(self, doc_id: str, key_suffix: str, ttl: int, compute_fn: Callable[[], Any]) -> Any:
        """Cache-aside: key = retrieve:{doc_id}:{md5(key_suffix)}."""
        if not self._enabled:
            return compute_fn()
        cache_key = f"retrieve:{doc_id}:{hashlib.md5(key_suffix.encode()).hexdigest()}"
        cached = self._client.get(cache_key)
        if cached is not None:
            try:
                return json.loads(cached)
            except (json.JSONDecodeError, TypeError):
                pass
        result = compute_fn()
        try:
            self._client.setex(cache_key, ttl, json.dumps(result, ensure_ascii=False, default=str))
        except Exception as e:
            logger.warning("Redis cache write failed: %s", e)
        return result

    def invalidate_doc(self, doc_id: str) -> None:
        """Delete all cache entries for a given doc_id (pattern: retrieve:{doc_id}:*)."""
        if not self._enabled:
            return
        try:
            for key in self._client.scan_iter(f"retrieve:{doc_id}:*"):
                self._client.delete(key)
        except Exception as e:
            logger.warning("Redis cache invalidation failed for doc %s: %s", doc_id, e)
