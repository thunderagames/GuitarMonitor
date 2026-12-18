from __future__ import annotations

from typing import Iterable, Sequence

from guitar_core.config import AppConfig, default_config
from guitar_core.engine import GuitarEngine
from guitar_core.sources import SyntheticSource


def run_sequence(
    notes: Sequence[tuple[float, int, float, float]],
    *,
    config: AppConfig | None = None,
    samplerate: int = 48000,
    lead: float = 0.5,
):
    """Ejecuta una secuencia (start, midi, duration, velocity) y devuelve (engine, events)."""
    config = config or default_config("manual")
    shifted = [(lead + start, midi, duration, velocity) for start, midi, duration, velocity in notes]
    source = SyntheticSource(shifted, samplerate=samplerate)
    engine = GuitarEngine(config)
    events: list[dict] = []
    while True:
        block = source.read(config.input.blocksize)
        if block is None:
            break
        events.extend(engine.feed(block))
    return engine, events


def note_ons(events: Iterable[dict]) -> list[dict]:
    return [e for e in events if e["type"] == "note_on"]


def note_offs(events: Iterable[dict]) -> list[dict]:
    return [e for e in events if e["type"] == "note_off"]