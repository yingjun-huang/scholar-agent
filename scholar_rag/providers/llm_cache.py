"""SQLite WAL LLM response cache, ContextVar per-request token/cost ledger, and latency tracking."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

_ACTIVE_LEDGER: ContextVar[dict[str, Any] | None] = ContextVar("scholar_rag_run_ledger", default=None)


def _new_ledger() -> dict[str, Any]:
    return {
        "calls": 0,
        "cache_hits": 0,
        "cache_misses": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "cache_hit_tokens": 0,
        "cache_miss_tokens": 0,
        "latencies_ms": {},
    }


@contextmanager
def track_run_usage() -> Iterator[dict[str, Any]]:
    """Isolated per-coroutine accumulator for LLM calls, tokens, cache hits, and stage latencies."""
    bucket = _new_ledger()
    tok = _ACTIVE_LEDGER.set(bucket)
    try:
        yield bucket
    finally:
        _ACTIVE_LEDGER.reset(tok)


def record_llm_usage(
    *,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    cache_hit_tokens: int = 0,
    cache_miss_tokens: int = 0,
    local_cache_hit: bool = False,
) -> None:
    bucket = _ACTIVE_LEDGER.get()
    if bucket is None:
        return
    bucket["calls"] += 1
    if local_cache_hit:
        bucket["cache_hits"] += 1
    else:
        bucket["cache_misses"] += 1
    bucket["prompt_tokens"] += int(prompt_tokens or 0)
    bucket["completion_tokens"] += int(completion_tokens or 0)
    bucket["cache_hit_tokens"] += int(cache_hit_tokens or 0)
    bucket["cache_miss_tokens"] += int(cache_miss_tokens or 0)


def record_stage_latency(stage: str, elapsed_ms: float) -> None:
    bucket = _ACTIVE_LEDGER.get()
    if bucket is None:
        return
    lat = bucket["latencies_ms"]
    lat[stage] = round(float(lat.get(stage, 0.0)) + float(elapsed_ms), 2)


def estimate_deepseek_cost_cny(bucket: dict[str, Any]) -> float:
    """DeepSeek-chat approximate CNY pricing: cache_hit 0.2/1M, cache_miss 2.0/1M, output 3.0/1M."""
    hit_tok = float(bucket.get("cache_hit_tokens") or 0)
    miss_tok = float(bucket.get("cache_miss_tokens") or max(0, int(bucket.get("prompt_tokens") or 0) - hit_tok))
    comp_tok = float(bucket.get("completion_tokens") or 0)
    cost = (hit_tok * 0.2 + miss_tok * 2.0 + comp_tok * 3.0) / 1_000_000.0
    return round(cost, 6)


class SqliteLLMCache:
    """Optional deterministic SHA-256 SQLite WAL cache for reproducible benchmarks & offline replay."""

    def __init__(self, db_path: str | Path, *, enabled: bool = False) -> None:
        self.db_path = Path(db_path)
        self.enabled = enabled
        if self.enabled:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            with self._connect() as conn:
                conn.execute("PRAGMA journal_mode=WAL;")
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS llm_cache (
                        cache_key TEXT PRIMARY KEY,
                        model TEXT NOT NULL,
                        response_text TEXT NOT NULL,
                        prompt_tokens INTEGER NOT NULL DEFAULT 0,
                        completion_tokens INTEGER NOT NULL DEFAULT 0,
                        cache_hit_tokens INTEGER NOT NULL DEFAULT 0,
                        created_at TEXT NOT NULL
                    );
                    """
                )
                conn.commit()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(str(self.db_path), timeout=10.0)

    @staticmethod
    def make_key(model: str, messages: list[dict[str, Any]], *, temperature: float, max_tokens: int, tools: Any = None) -> str:
        payload = {
            "model": model,
            "messages": messages,
            "temperature": round(float(temperature), 4),
            "max_tokens": int(max_tokens),
            "tools": tools,
        }
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def get(self, key: str) -> dict[str, Any] | None:
        if not self.enabled:
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT response_text, prompt_tokens, completion_tokens, cache_hit_tokens FROM llm_cache WHERE cache_key = ?;",
                (key,),
            ).fetchone()
        if not row:
            return None
        return {
            "text": row[0],
            "prompt_tokens": int(row[1]),
            "completion_tokens": int(row[2]),
            "cache_hit_tokens": int(row[3]),
        }

    def put(
        self,
        key: str,
        *,
        model: str,
        text: str,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        cache_hit_tokens: int = 0,
    ) -> None:
        if not self.enabled:
            return
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO llm_cache
                (cache_key, model, response_text, prompt_tokens, completion_tokens, cache_hit_tokens, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                (key, model, text, int(prompt_tokens), int(completion_tokens), int(cache_hit_tokens), now),
            )
            conn.commit()
