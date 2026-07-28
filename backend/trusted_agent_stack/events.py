from __future__ import annotations

from collections.abc import Callable
from time import perf_counter
from typing import Any

from trusted_agent_stack.models import RunEvent

type EventSink = Callable[[RunEvent], None]


class EventEmitter:
    def __init__(self, sink: EventSink | None = None) -> None:
        self._sink = sink
        self._sequence = 0
        self._started = perf_counter()
        self.events: list[RunEvent] = []

    def emit(
        self,
        stage: str,
        status: str,
        summary: str,
        details: dict[str, Any] | None = None,
    ) -> RunEvent:
        self._sequence += 1
        event = RunEvent(
            sequence=self._sequence,
            stage=stage,
            status=status,
            elapsed_ms=int((perf_counter() - self._started) * 1000),
            summary=summary,
            details=details or {},
        )
        self.events.append(event)
        if self._sink is not None:
            self._sink(event)
        return event
