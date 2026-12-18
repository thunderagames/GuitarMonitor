"""Bus simple de eventos para conectar el núcleo con CLI/API/UI."""

from __future__ import annotations

import threading
from typing import Callable, Protocol


class MessageSink(Protocol):
    def __call__(self, message: dict) -> None: ...


class EventBus:
    """Fan-out con llamadas en el hilo del productor.

    Para transferencias bloqueantes (red) el servidor debe encolar y responder
    en otro hilo; el bus solo distribuye referencias a diccionarios ya serializables.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sinks: list[MessageSink] = []

    def subscribe(self, sink: MessageSink) -> MessageSink:
        with self._lock:
            self._sinks.append(sink)
        return sink

    def unsubscribe(self, sink: MessageSink) -> None:
        with self._lock:
            try:
                self._sinks.remove(sink)
            except ValueError:
                pass

    def publish(self, message: dict) -> None:
        with self._lock:
            sinks = list(self._sinks)
        for sink in sinks:
            try:
                sink(message)
            except Exception:
                # Un cliente lento/no debe cerrar el motor.
                pass