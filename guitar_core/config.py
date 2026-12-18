"""Configuración y perfiles de entrada.

La idea importante: el detector no depende de si la entrada es line-in o una
interfaz USB. Esos perfiles solo ajustan valores iniciales (ganancia, filtros,
gate, tamaño de frame...) para compensar las diferencias de la señal.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Any


@dataclass(frozen=True)
class InputConfig:
    preset: str = "line_in"          # line_in | instrument_usb | manual
    device: int | None = None        # None = dispositivo por defecto
    samplerate: int = 48000
    channel: int = 0
    mix_channels: bool = False
    gain_db: float = 24.0
    highpass_hz: float = 65.0
    notch_hz: float = 0.0            # 50, 60 o 0 (desactivado)
    blocksize: int = 512
    frame_ms: float = 50.0
    gate_margin_db: float = 14.0
    min_gate_db: float = -60.0
    noise_window_s: float = 10.0
    noise_percentile: float = 10.0

    def resolved_frame_size(self) -> int:
        return max(512, int(round(self.samplerate * self.frame_ms / 1000.0)))


@dataclass(frozen=True)
class DetectorConfig:
    fmin: float = 70.0
    fmax: float = 1800.0
    yin_threshold: float = 0.15
    min_confidence: float = 0.35
    octave_correction: bool = True


@dataclass(frozen=True)
class TrackerConfig:
    confirm_frames: int = 2
    hold_ms: int = 120
    retrigger_min_gap_ms: int = 80
    retrigger_ignore_ms: int = 120
    retrigger_rise: float = 1.45
    retrigger_min_increase: float = 0.008
    velocity_ceiling: float = 0.25


@dataclass(frozen=True)
class AppConfig:
    input: InputConfig = field(default_factory=InputConfig)
    detector: DetectorConfig = field(default_factory=DetectorConfig)
    tracker: TrackerConfig = field(default_factory=TrackerConfig)
    a4: float = 440.0
    publish_hz: float = 30.0

    def with_input(self, **kwargs: Any) -> "AppConfig":
        return replace(self, input=replace(self.input, **kwargs))

    def with_detector(self, **kwargs: Any) -> "AppConfig":
        return replace(self, detector=replace(self.detector, **kwargs))

    def with_tracker(self, **kwargs: Any) -> "AppConfig":
        return replace(self, tracker=replace(self.tracker, **kwargs))

    def to_dict(self) -> dict[str, Any]:
        return {
            "input": {
                "preset": self.input.preset,
                "device": self.input.device,
                "samplerate": self.input.samplerate,
                "channel": self.input.channel,
                "mix_channels": self.input.mix_channels,
                "gain_db": self.input.gain_db,
                "highpass_hz": self.input.highpass_hz,
                "notch_hz": self.input.notch_hz,
                "blocksize": self.input.blocksize,
                "frame_ms": self.input.frame_ms,
                "gate_margin_db": self.input.gate_margin_db,
                "min_gate_db": self.input.min_gate_db,
            },
            "detector": {
                "fmin": self.detector.fmin,
                "fmax": self.detector.fmax,
                "yin_threshold": self.detector.yin_threshold,
                "min_confidence": self.detector.min_confidence,
                "octave_correction": self.detector.octave_correction,
            },
            "tracker": {
                "confirm_frames": self.tracker.confirm_frames,
                "hold_ms": self.tracker.hold_ms,
                "retrigger_min_gap_ms": self.tracker.retrigger_min_gap_ms,
                "retrigger_ignore_ms": self.tracker.retrigger_ignore_ms,
                "retrigger_rise": self.tracker.retrigger_rise,
                "retrigger_min_increase": self.tracker.retrigger_min_increase,
            },
            "a4": self.a4,
            "publish_hz": self.publish_hz,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AppConfig":
        inp = data.get("input", {})
        det = data.get("detector", {})
        tra = data.get("tracker", {})
        return cls(
            input=InputConfig(
                preset=inp.get("preset", "line_in"),
                device=inp.get("device"),
                samplerate=int(inp.get("samplerate", 48000)),
                channel=int(inp.get("channel", 0)),
                mix_channels=bool(inp.get("mix_channels", False)),
                gain_db=float(inp.get("gain_db", 24.0)),
                highpass_hz=float(inp.get("highpass_hz", 65.0)),
                notch_hz=float(inp.get("notch_hz", 0.0)),
                blocksize=int(inp.get("blocksize", 512)),
                frame_ms=float(inp.get("frame_ms", 50.0)),
                gate_margin_db=float(inp.get("gate_margin_db", 14.0)),
                min_gate_db=float(inp.get("min_gate_db", -60.0)),
            ),
            detector=DetectorConfig(
                fmin=float(det.get("fmin", 70.0)),
                fmax=float(det.get("fmax", 1800.0)),
                yin_threshold=float(det.get("yin_threshold", 0.15)),
                min_confidence=float(det.get("min_confidence", 0.35)),
                octave_correction=bool(det.get("octave_correction", True)),
            ),
            tracker=TrackerConfig(
                confirm_frames=int(tra.get("confirm_frames", 2)),
                hold_ms=int(tra.get("hold_ms", 120)),
                retrigger_min_gap_ms=int(tra.get("retrigger_min_gap_ms", 80)),
                retrigger_ignore_ms=int(tra.get("retrigger_ignore_ms", 120)),
                retrigger_rise=float(tra.get("retrigger_rise", 1.45)),
                retrigger_min_increase=float(tra.get("retrigger_min_increase", 0.008)),
            ),
            a4=float(data.get("a4", 440.0)),
            publish_hz=float(data.get("publish_hz", 30.0)),
        )


PRESETS: dict[str, dict[str, Any]] = {
    "line_in": {
        "gain_db": 18.0,
        "highpass_hz": 65.0,
        "notch_hz": 0.0,
        "blocksize": 512,
        "frame_ms": 50.0,
        "gate_margin_db": 10.0,
        "min_gate_db": -60.0,
    },
    "instrument_usb": {
        "gain_db": 6.0,
        "highpass_hz": 45.0,
        "notch_hz": 0.0,
        "blocksize": 512,
        "frame_ms": 45.0,
        "gate_margin_db": 10.0,
        "min_gate_db": -60.0,
    },
    "manual": {
        "gain_db": 0.0,
        "highpass_hz": 50.0,
        "notch_hz": 0.0,
        "blocksize": 512,
        "frame_ms": 50.0,
        "gate_margin_db": 12.0,
        "min_gate_db": -60.0,
    },
}


def apply_preset(config: AppConfig, preset: str) -> AppConfig:
    """Aplica los valores de un perfil, conservando los ajustes no definidos."""
    if preset not in PRESETS:
        raise ValueError(f"Perfil desconocido: {preset!r}")
    values = PRESETS[preset]
    return replace(
        config,
        input=replace(
            config.input,
            preset=preset,
            gain_db=float(values["gain_db"]),
            highpass_hz=float(values["highpass_hz"]),
            notch_hz=float(values["notch_hz"]),
            blocksize=int(values["blocksize"]),
            frame_ms=float(values["frame_ms"]),
            gate_margin_db=float(values["gate_margin_db"]),
            min_gate_db=float(values["min_gate_db"]),
        ),
    )


def default_config(preset: str = "line_in") -> AppConfig:
    return apply_preset(AppConfig(), preset)


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def validated(config: AppConfig) -> AppConfig:
    """Limita los parámetros a rangos seguros para uso en tiempo real."""
    inp = config.input
    inp = replace(
        inp,
        samplerate=int(clamp(inp.samplerate, 8000, 192000)),
        blocksize=int(clamp(inp.blocksize, 128, 4096)),
        frame_ms=float(clamp(inp.frame_ms, 20.0, 200.0)),
        gain_db=float(clamp(inp.gain_db, -24.0, 48.0)),
        highpass_hz=float(clamp(inp.highpass_hz, 0.0, 500.0)),
        notch_hz=float(clamp(inp.notch_hz, 0.0, 1000.0)),
        gate_margin_db=float(clamp(inp.gate_margin_db, 0.0, 40.0)),
        min_gate_db=float(clamp(inp.min_gate_db, -90.0, -20.0)),
    )
    det = replace(
        config.detector,
        fmin=float(clamp(config.detector.fmin, 30.0, 400.0)),
        fmax=float(clamp(config.detector.fmax, 500.0, 8000.0)),
        yin_threshold=float(clamp(config.detector.yin_threshold, 0.05, 0.5)),
        min_confidence=float(clamp(config.detector.min_confidence, 0.0, 1.0)),
    )
    tra = replace(
        config.tracker,
        confirm_frames=int(clamp(config.tracker.confirm_frames, 1, 10)),
        hold_ms=int(clamp(config.tracker.hold_ms, 0, 2000)),
        retrigger_min_gap_ms=int(clamp(config.tracker.retrigger_min_gap_ms, 0, 1000)),
        retrigger_ignore_ms=int(clamp(config.tracker.retrigger_ignore_ms, 0, 2000)),
        retrigger_rise=float(clamp(config.tracker.retrigger_rise, 1.0, 4.0)),
        retrigger_min_increase=float(clamp(config.tracker.retrigger_min_increase, 0.0, 1.0)),
    )
    if det.fmax <= det.fmin:
        det = replace(det, fmax=det.fmin * 4.0)
    return replace(config, input=inp, detector=det, tracker=tra)