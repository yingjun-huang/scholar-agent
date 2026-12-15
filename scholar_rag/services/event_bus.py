"""Thread-safe EventBus with 500-event ring buffer and non-blocking SSE subscriber queues."""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections import deque
from typing import Any, Callable

logger = logging.getLogger(__name__)
LEVELS = ("info", "warning", "error")


class EventBus:
    """Pub/sub event bus for background ingestion jobs and live UI progress streams."""

    def __init__(self, max_buffer: int = 500, max_sub_queues: int = 16) -> None:
        self._buffer: deque[dict[str, Any]] = deque(maxlen=max_buffer)
        self._subs: list[queue.Queue[dict[str, Any]]] = []
        self._listeners: dict[str, list[Callable[[dict[str, Any]], None]]] = {}
        self._lock = threading.Lock()
        self._max_sub_queues = max_sub_queues

    def publish(
        self,
        level: str,
        source: str,
        category: str,
        message: str,
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if level not in LEVELS:
            level = "info"
        event = {
            "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
            "level": level,
            "source": source,
            "category": category,
            "message": str(message),
            "data": data or {},
        }
        with self._lock:
            self._buffer.append(event)
            for q in list(self._subs):
                try:
                    q.put_nowait(event)
                except queue.Full:
                    pass
            listeners = list(self._listeners.get(category, ()))
        for cb in listeners:
            try:
                cb(event)
            except Exception:
                logger.exception("EventBus listener error category=%s", category)
        return event

    def on(self, category: str, callback: Callable[[dict[str, Any]], None]) -> None:
        with self._lock:
            self._listeners.setdefault(category, []).append(callback)

    def subscribe(self) -> queue.Queue[dict[str, Any]]:
        with self._lock:
            if len(self._subs) >= self._max_sub_queues:
                # Evict oldest dead subscriber queue gracefully instead of rejecting UI reconnects
                self._subs.pop(0)
            q: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=500)
            self._subs.append(q)
            return q

    def unsubscribe(self, q: queue.Queue[dict[str, Any]]) -> None:
        with self._lock:
            if q in self._subs:
                self._subs.remove(q)

    def history(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._buffer)[-limit:]
