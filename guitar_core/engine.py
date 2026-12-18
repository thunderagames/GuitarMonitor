"""Motor principal: captura -> DSP -> detección -> tracker -> eventos."""

from __future__ import annotations

import time
from collections import deque
from typing import Any

import numpy as np

from .bus import EventBus
from .config import AppConfig, default_config, validated
from .dsp import BandStop, HighPass, db_to_rms, peak, rms, rms_to_db
from .pitch import detect_pitch
from .tracker import NoteTracker

SCHEMA = 1


class GuitarEngine:
    def __init__(
        self,
        config: AppConfig | None = None,
        *,
        bus: EventBus | None = None,
        clock=time.monotonic,
    ):
        self.config = validated(config or default_config())
        self.bus = bus
        self._clock = clock
        self._running = False
        self.source_name = "none"
        self.metadata: dict[str, Any] = {}
        self._seq = 0
        self._audio_time = 0.0
        self._last_proc_ms = 0.0
        self._dropped = 0
        self._started_t = 0.0
        self._last_rms = 0.0
        self._last_peak = 0.0
        self._last_gate = db_to_rms(self.config.input.min_gate_db)
        self._noise_floor = 0.0
        self._last_noise_update = 0.0
        self._rms_history: deque[tuple[float, float]] = deque()
        self._prev_block_rms = 0.0
        self._unpublished: list[dict[str, Any]] = []
        self._last_publish = 0.0
        self._frame_size = self.config.input.resolved_frame_size()
        self._buffer = np.zeros(self._frame_size + self.config.input.blocksize)
        self._highpass: HighPass | None = None
        self._notch: BandStop | None = None
        self.tracker = NoteTracker(self.config, clock=self._clock)
        self._rebuild_filters()

    # ------------------------------------------------------------------ setup
    def _rebuild_filters(self) -> None:
        inp = self.config.input
        self._highpass = HighPass(inp.samplerate, inp.highpass_hz) if inp.highpass_hz > 0 else None
        self._notch = BandStop(inp.samplerate, inp.notch_hz) if inp.notch_hz > 0 else None

    def _reset_state(self) -> None:
        inp = self.config.input
        self._audio_time = 0.0
        self._frame_size = inp.resolved_frame_size()
        self._buffer = np.zeros(self._frame_size + inp.blocksize, dtype=np.float64)
        self._rebuild_filters()
        self.tracker = NoteTracker(self.config, clock=lambda: self._audio_time)
        self._rms_history = deque(maxlen=max(10, int(inp.samplerate * 10.0 / max(1, inp.blocksize))))
        self._noise_floor = 0.0
        self._last_noise_update = 0.0
        self._prev_block_rms = 0.0
        self._last_rms = 0.0
        self._last_peak = 0.0
        self._last_gate = db_to_rms(inp.min_gate_db)
        self._last_proc_ms = 0.0
        self._unpublished = []
        self._last_publish = 0.0

    def reset(self) -> None:
        self._reset_state()
        self._running = False
        self._seq = 0
        self._last_publish = 0.0

    def start(
        self,
        source_name: str = "audio",
        *,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._reset_state()
        self.source_name = source_name
        if metadata:
            self.metadata.update(metadata)
        self._running = True
        return self.snapshot()

    def stop(self) -> list[dict[str, Any]]:
        self._running = False
        now = self._audio_time
        events = self._envelope(self.tracker.release("stop"), now)
        self._publish_snapshot(now, events, force=True)
        return events

    def configure(self, config: AppConfig) -> None:
        self.config = validated(config)
        self._reset_state()

    def set_metadata(self, metadata: dict[str, Any]) -> None:
        self.metadata.update(metadata)

    # ------------------------------------------------------------------ process
    def feed(self, block: np.ndarray) -> list[dict[str, Any]]:
        block = np.asarray(block, dtype=np.float64)
        if block.ndim > 1:
            block = np.mean(block, axis=1)
        if block.ndim != 1 or block.size == 0:
            return []

        blocksize = self.config.input.blocksize
        if block.size != blocksize:
            if block.size > blocksize:
                block = block[:blocksize]
                self._dropped += 1
            else:
                block = np.pad(block, (0, blocksize - block.size))

        # El tiempo del motor avanza con la muestra, no con el reloj de
        # procesamiento: así el replay/sintesis y el audio en vivo son
        # consistentes para hold, ruido y eventos.
        self._audio_time += block.size / float(self.config.input.samplerate)
        now = self._audio_time

        gain = 10.0 ** (self.config.input.gain_db / 20.0)
        if gain != 1.0:
            block = block * gain
        if self._highpass is not None:
            block = self._highpass.process(block)
        if self._notch is not None:
            block = self._notch.process(block)

        n = block.size
        if self._buffer.size != self._frame_size + n:
            self._buffer = np.zeros(self._frame_size + n, dtype=np.float64)
        else:
            self._buffer[:-n] = self._buffer[n:]
        self._buffer[-n:] = block

        block_rms = rms(block)
        block_peak = peak(block)
        self._last_rms = block_rms
        self._last_peak = block_peak
        self._rms_history.append((now, block_rms))

        # Estimación periódica del ruido de fondo (percentil de la ventana).
        if self._noise_floor <= 0 or now - self._last_noise_update >= 0.5:
            recent = [
                value
                for stamp, value in self._rms_history
                if now - stamp <= self.config.input.noise_window_s
            ]
            if recent:
                self._noise_floor = float(
                    np.percentile(recent, self.config.input.noise_percentile)
                )
            self._last_noise_update = now

        gate = max(
            db_to_rms(self.config.input.min_gate_db),
            self._noise_floor * (10.0 ** (self.config.input.gate_margin_db / 20.0)),
        )
        self._last_gate = gate

        tracker_cfg = self.config.tracker
        onset = (
            block_rms > self._prev_block_rms * tracker_cfg.retrigger_rise
            and (block_rms - self._prev_block_rms) > tracker_cfg.retrigger_min_increase
            and block_rms > gate
        )

        events: list[dict[str, Any]] = []
        if self._buffer.size >= self._frame_size:
            frame = self._buffer[-self._frame_size :]
            detector_cfg = self.config.detector
            t0 = time.perf_counter()
            estimate = detect_pitch(
                frame,
                self.config.input.samplerate,
                fmin=detector_cfg.fmin,
                fmax=detector_cfg.fmax,
                threshold=detector_cfg.yin_threshold,
                a4=self.config.a4,
            )
            self._last_proc_ms = (time.perf_counter() - t0) * 1000.0
            raw_events = self.tracker.update(
                estimate,
                rms=block_rms,
                peak=block_peak,
                gate=gate,
                now=now,
                onset=onset,
            )
            events = self._envelope(raw_events, now, time.time())

        self._prev_block_rms = block_rms
        self._publish_snapshot(now, events, force=False)
        return events

    # ------------------------------------------------------------------ events
    def _envelope(
        self,
        raw: list[dict[str, Any]],
        now: float,
        wall: float | None = None,
    ) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for item in raw:
            event = dict(item)
            event["schema"] = SCHEMA
            self._seq += 1
            event["seq"] = self._seq
            event["t"] = time.time() if wall is None else wall
            event["mono_t"] = now
            event["source"] = self.source_name
            out.append(event)
        return out

    def _publish_snapshot(
        self,
        now: float,
        events: list[dict[str, Any]],
        *,
        force: bool,
    ) -> None:
        if self.bus is None:
            return
        interval = 1.0 / max(1.0, self.config.publish_hz)
        due = (now - self._last_publish) >= interval
        # Los eventos de nota tienen prioridad: no los atrás hasta el snapshot.
        if events and (now - self._last_publish) >= min(0.01, interval):
            due = True
        if not due and not force:
            return
        self._unpublished.extend(events)
        message = self._snapshot(now, self._last_rms, self._last_peak, self._last_gate)
        message["events"] = list(self._unpublished)
        self._unpublished = []
        self._last_publish = now
        self.bus.publish(message)

    # ------------------------------------------------------------------ state
    def _audio_features(self, wave_size: int = 256, spectrum_size: int = 128) -> tuple[list[float], list[float]]:
        buf = self._buffer
        if buf.size == 0:
            return [], []
        # Osciloscopio: últimos ~43 ms, subdivididos en wave_size puntos.
        n = min(buf.size, 2048)
        chunk = buf[-n:]
        if chunk.size >= wave_size:
            step = chunk.size / float(wave_size)
            wave = [float(chunk[int(i * step)]) for i in range(wave_size)]
        else:
            wave = [float(x) for x in chunk] + [0.0] * (wave_size - chunk.size)

        # Espectro: ventana de 4096 muestras, 0–2000 Hz, normalizado a 0–1.
        nfft = 4096
        if buf.size >= nfft:
            frame = buf[-nfft:]
        else:
            frame = np.pad(buf, (nfft - buf.size, 0))[-nfft:]
        window = np.hanning(nfft)
        spec = np.abs(np.fft.rfft(frame * window, n=nfft))
        freqs = np.fft.rfftfreq(nfft, 1.0 / self.config.input.samplerate)
        spec = spec[freqs <= 2000.0]
        if spec.size == 0:
            return wave, []
        if spec.size > spectrum_size:
            edges = np.linspace(0, spec.size, spectrum_size + 1).astype(int)
            spec = np.array(
                [
                    spec[edges[i] : edges[i + 1]].max()
                    if edges[i + 1] > edges[i]
                    else 0.0
                    for i in range(spectrum_size)
                ],
                dtype=np.float64,
            )
        max_value = float(np.max(spec)) or 1.0
        db = 20.0 * np.log10(np.maximum(spec, max_value * 1e-4) / max_value)
        spectrum = [float(np.clip((db + 80.0) / 80.0, 0.0, 1.0)) for db in db]
        return wave, spectrum

    def _snapshot(
        self,
        now: float,
        rms_value: float,
        peak_value: float,
        gate: float,
    ) -> dict[str, Any]:
        tracker_state = self.tracker.snapshot(now)
        active = tracker_state["active"]
        candidate = tracker_state["candidate"]
        note = active
        midi = active["midi"] if active else (candidate["midi"] if candidate else None)
        wave, spectrum = self._audio_features()
        return {
            "type": "state",
            "schema": SCHEMA,
            "seq": self._seq,
            "t": time.time(),
            "mono_t": now,
            "running": self._running,
            "source": self.source_name,
            "device": self.metadata.get("device"),
            "device_index": self.metadata.get("device_index"),
            "samplerate": self.config.input.samplerate,
            "blocksize": self.config.input.blocksize,
            "frame_size": self._frame_size,
            "rms": rms_value,
            "rms_db": rms_to_db(rms_value),
            "peak": peak_value,
            "peak_db": rms_to_db(peak_value),
            "noise_floor": self._noise_floor,
            "noise_db": rms_to_db(self._noise_floor),
            "gate": gate,
            "gate_db": rms_to_db(gate),
            "is_active": active is not None,
            "note": active,
            "candidate": candidate,
            "midi": midi,
            "name": active["name"] if active else (candidate["name"] if candidate else None),
            "freq": active["freq"] if active else (candidate["freq"] if candidate else None),
            "cents": active["cents"] if active else (candidate["cents"] if candidate else None),
            "velocity": active["velocity"] if active else (candidate["confidence"] * 0.0 if candidate else 0.0),
            "confidence": active["confidence"] if active else (candidate["confidence"] if candidate else 0.0),
            "calibrated": bool(self._noise_floor > 0 and now > 0.5),
            "proc_ms": self._last_proc_ms,
            "dropped": self._dropped,
            "wave": wave,
            "spectrum": spectrum,
            "spectrum_hz": 2000.0,
            "config": self.config.to_dict(),
        }

    def snapshot(self, now: float | None = None) -> dict[str, Any]:
        now = self._audio_time if now is None else now
        return self._snapshot(now, self._last_rms, self._last_peak, self._last_gate)

    def calibrate(self) -> dict[str, Any]:
        now = self._audio_time
        recent = [
            value
            for stamp, value in self._rms_history
            if now - stamp <= self.config.input.noise_window_s
        ]
        if recent:
            self._noise_floor = float(
                np.percentile(recent, self.config.input.noise_percentile)
            )
        self._last_noise_update = now
        gate = max(
            db_to_rms(self.config.input.min_gate_db),
            self._noise_floor * (10.0 ** (self.config.input.gate_margin_db / 20.0)),
        )
        self._last_gate = gate
        return {
            "noise_floor": self._noise_floor,
            "gate": gate,
            "rms": self._last_rms,
        }


def process_blocks(
    engine: GuitarEngine,
    blocks: list[np.ndarray] | Any,
) -> list[dict[str, Any]]:
    """Ayuda para tests/replay: alimenta bloques y devuelve todos los eventos."""
    events: list[dict[str, Any]] = []
    for block in blocks:
        events.extend(engine.feed(block))
    return events