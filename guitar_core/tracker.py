"""Máquina de estados de nota monofónica.

Convierte estimaciones de frecuencia periódicas en eventos note_on/note_off
estables, con confirmación, retención, histérico y retriggers.
"""

from __future__ import annotations

import time
from typing import Any

from .config import AppConfig
from .notes import note_from_midi
from .pitch import PitchEstimate


class NoteTracker:
    def __init__(self, config: AppConfig, *, clock=time.monotonic):
        self.config = config
        self._clock = clock
        self._next_note_id = 1
        self._active: dict[str, Any] | None = None
        self._candidate_midi: int | None = None
        self._candidate_count = 0
        self._candidate: PitchEstimate | None = None
        self._last_sound_t = 0.0
        self._last_onset_t = 0.0
        self._prev_rms = 0.0
        self._onset_pending = False
        self._onset_count = 0
        self._pending_since = 0.0
        self._pending_since = 0.0

    @property
    def active(self) -> dict[str, Any] | None:
        return self._active

    @property
    def candidate(self) -> dict[str, Any] | None:
        if self._candidate is None or self._candidate_midi is None:
            return None
        return {
            "midi": self._candidate_midi,
            "confirmed": self._is_confirmed(),
            "name": note_from_midi(self._candidate_midi, self.config.a4).name,
            "freq": self._candidate.freq,
            "cents": self._candidate.cents,
            "confidence": self._candidate.confidence,
        }

    def _is_confirmed(self) -> bool:
        return self._candidate_count >= max(1, self.config.tracker.confirm_frames)

    def _emit_on(self, estimate: PitchEstimate, now: float, reason: str = "onset") -> dict[str, Any]:
        midi = int(estimate.midi)
        note = note_from_midi(midi, self.config.a4)
        velocity = self._velocity(estimate.rms, self._gate)
        self._next_note_id += 1
        self._active = {
            "note_id": self._next_note_id,
            "midi": midi,
            "name": note.name,
            "freq": float(estimate.freq),
            "cents": float(estimate.cents),
            "velocity": velocity,
            "confidence": float(estimate.confidence),
            "start_t": now,
            "last_freq": float(estimate.freq),
            "last_cents": float(estimate.cents),
        }
        self._last_onset_t = now
        self._candidate_midi = midi
        self._candidate_count = 0
        self._candidate = estimate
        self._onset_pending = False
        self._onset_count = 0
        self._pending_since = 0.0
        return {
            "type": "note_on",
            "note_id": self._next_note_id,
            "midi": midi,
            "name": note.name,
            "freq": float(estimate.freq),
            "cents": float(estimate.cents),
            "velocity": velocity,
            "confidence": float(estimate.confidence),
            "reason": reason,
        }

    def _emit_off(self, now: float, reason: str) -> dict[str, Any] | None:
        active = self._active
        if active is None:
            return None
        duration_ms = int(round(max(0.0, now - float(active["start_t"])) * 1000.0))
        self._active = None
        self._onset_pending = False
        self._onset_count = 0
        self._pending_since = 0.0
        return {
            "type": "note_off",
            "note_id": int(active["note_id"]),
            "midi": int(active["midi"]),
            "name": str(active["name"]),
            "freq": float(active["last_freq"]),
            "cents": float(active["last_cents"]),
            "duration_ms": duration_ms,
            "reason": reason,
        }

    def _velocity(self, rms: float, gate: float) -> float:
        ceiling = max(self.config.tracker.velocity_ceiling, gate + 1e-6)
        value = (rms - gate) / (ceiling - gate)
        return float(max(0.0, min(1.0, value)))

    def update(
        self,
        estimate: PitchEstimate | None,
        *,
        rms: float,
        peak: float,
        gate: float,
        now: float,
        onset: bool = False,
    ) -> list[dict[str, Any]]:
        del peak  # reservado para futuras métricas
        self._gate = gate
        events: list[dict[str, Any]] = []

        # Un ataque se registra aunque el pitch no sea fiable en ese frame:
        # el transitorio de ataque suele ser justo lo más difícil para el
        # detector. Se completaría cuando el pitch se estabilice.
        if self._onset_pending and (now - self._pending_since) > 0.30:
            self._onset_pending = False
            self._onset_count = 0
        if (
            onset
            and self._active is not None
            and (now - float(self._active["start_t"])) >= self.config.tracker.retrigger_ignore_ms / 1000.0
        ):
            if not self._onset_pending:
                self._onset_pending = True
                self._onset_count = 1
            else:
                self._onset_count = 1
            self._pending_since = now

        sound = (
            estimate is not None
            and not estimate.silent
            and estimate.midi is not None
            and rms >= gate
            and estimate.confidence >= self.config.detector.min_confidence
        )

        if not sound:
            if self._active is not None and (now - self._last_sound_t) >= self.config.tracker.hold_ms / 1000.0:
                off = self._emit_off(now, "gate")
                if off is not None:
                    events.append(off)
            self._candidate_midi = None
            self._prev_rms = rms
            return events

        self._last_sound_t = now
        midi = int(estimate.midi)
        if midi == self._candidate_midi:
            self._candidate_count += 1
        else:
            self._candidate_midi = midi
            self._candidate_count = 1
        self._candidate = estimate

        if self._active is not None and midi == int(self._active["midi"]):
            self._active["last_freq"] = float(estimate.freq)
            self._active["last_cents"] = float(estimate.cents)
            self._active["velocity"] = self._velocity(rms, gate)
            self._active["confidence"] = float(estimate.confidence)

        confirmed = self._candidate_count >= max(1, self.config.tracker.confirm_frames)
        # Un ataque fuerte puede confirmarse en el primer frame para reducir
        # latencia, siempre que la confianza sea buena.
        if onset and self._candidate_count >= 1:
            confirmed = confirmed or (
                estimate.confidence >= self.config.detector.min_confidence + 0.10
            )

        if self._active is None:
            if confirmed:
                events.append(self._emit_on(estimate, now, "onset"))
        elif midi != int(self._active["midi"]):
            # Si el pitch ya se ha ido a otra nota, cancelamos cualquier
            # retrigger pendiente de la nota anterior.
            self._onset_pending = False
            self._onset_count = 0
            if confirmed:
                off = self._emit_off(now, "change")
                if off is not None:
                    events.append(off)
                events.append(self._emit_on(estimate, now, "change"))
        else:
            # Misma nota: un reataque requiere un ataque y que el pitch se
            # mantenga estable un par de frames. Así evitamos falsos
            # retriggers cuando se está atacando otra nota.
            if not onset and self._onset_pending:
                self._onset_count += 1

            gap_s = self.config.tracker.retrigger_min_gap_ms / 1000.0
            if (
                self._onset_pending
                and self._onset_count >= 2
                and (now - self._last_onset_t) >= gap_s
                and (now - float(self._active["start_t"])) >= gap_s
            ):
                off = self._emit_off(now, "retrigger")
                if off is not None:
                    events.append(off)
                events.append(self._emit_on(estimate, now, "retrigger"))

        self._prev_rms = rms
        return events

    def release(self, reason: str = "stop") -> list[dict[str, Any]]:
        if self._active is None:
            return []
        off = self._emit_off(self._clock(), reason)
        self._candidate_midi = None
        self._candidate_count = 0
        self._candidate = None
        return [off] if off is not None else []

    def snapshot(self, now: float | None = None) -> dict[str, Any]:
        now = self._clock() if now is None else now
        active = None
        if self._active is not None:
            active = {
                "note_id": int(self._active["note_id"]),
                "midi": int(self._active["midi"]),
                "name": str(self._active["name"]),
                "freq": float(self._active["last_freq"]),
                "cents": float(self._active["last_cents"]),
                "velocity": float(self._active["velocity"]),
                "confidence": float(self._active["confidence"]),
                "start_t": float(self._active["start_t"]),
                "duration_s": max(0.0, now - float(self._active["start_t"])),
            }
        return {"active": active, "candidate": self.candidate}