"""Thread-safe in-process pub/sub event bus with bounded replay for SSE clients."""

from __future__ import annotations

import copy
import queue
import threading
from collections import deque
from collections.abc import Mapping
from typing import Any

from .protocol import utc_now


class EventBus:
    """Thread-safe pub/sub with bounded history replay and non-blocking subscriber delivery."""

    def __init__(self, *, history_size: int = 128) -> None:
        self._lock = threading.RLock()
        self._seq = 0
        self._history: deque[dict[str, Any]] = deque(maxlen=history_size)
        self._subscribers: set[queue.Queue[dict[str, Any]]] = set()

    def publish(self, event_type: str, data: Mapping[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._seq += 1
            event = {
                "id": self._seq,
                "event": str(event_type),
                "timestamp": utc_now(),
                "data": copy.deepcopy(dict(data)),
            }
            self._history.append(event)
            dead: list[queue.Queue[dict[str, Any]]] = []
            for subscriber in list(self._subscribers):
                try:
                    subscriber.put_nowait(event)
                except queue.Full:
                    try:
                        subscriber.get_nowait()
                        subscriber.put_nowait(event)
                    except Exception:
                        dead.append(subscriber)
            for subscriber in dead:
                self._subscribers.discard(subscriber)
            return copy.deepcopy(event)

    def subscribe(self, *, last_event_id: int | None = None) -> queue.Queue[dict[str, Any]]:
        sub: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=256)
        with self._lock:
            if last_event_id is not None:
                for event in self._history:
                    if int(event["id"]) > last_event_id:
                        try:
                            sub.put_nowait(copy.deepcopy(event))
                        except queue.Full:
                            break
            self._subscribers.add(sub)
        return sub

    def unsubscribe(self, subscriber: queue.Queue[dict[str, Any]]) -> None:
        with self._lock:
            self._subscribers.discard(subscriber)

    def recent(self, limit: int = 32) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._history)[-max(1, limit) :]
            return copy.deepcopy(items)
