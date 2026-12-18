"""Utilidades DSP mínimas: niveles, filtros con estado y remuestreo."""

from __future__ import annotations

from typing import Iterable

import numpy as np
from scipy.signal import butter, sosfilt, sosfilt_zi, resample_poly


def rms(x: np.ndarray) -> float:
    if x.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.asarray(x, dtype=np.float64) ** 2)))


def peak(x: np.ndarray) -> float:
    if x.size == 0:
        return 0.0
    return float(np.max(np.abs(x)))


def rms_to_db(value: float) -> float:
    return 20.0 * np.log10(max(float(value), 1e-12))


def db_to_rms(db: float) -> float:
    return float(10.0 ** (float(db) / 20.0))


def _as_sos_zi(sos: np.ndarray, first_sample: float) -> np.ndarray:
    zi = sosfilt_zi(sos)
    return np.asarray(zi, dtype=np.float64) * float(first_sample)


class SOSFilter:
    """Filtro SOS de segundo orden con estado entre bloques."""

    def __init__(self, sos: np.ndarray):
        self.sos = np.asarray(sos, dtype=np.float64)
        self.zi: np.ndarray | None = None

    def reset(self) -> None:
        self.zi = None

    def process(self, x: np.ndarray) -> np.ndarray:
        x = np.asarray(x, dtype=np.float64)
        if x.size == 0:
            return x.copy()
        if self.zi is None:
            self.zi = _as_sos_zi(self.sos, x[0])
        y, self.zi = sosfilt(self.sos, x, zi=self.zi)
        return y


class HighPass(SOSFilter):
    def __init__(self, samplerate: int, cutoff_hz: float, order: int = 2):
        if cutoff_hz <= 0:
            # Filtro pasa-banda trivial: no filtrar.
            super().__init__(np.array([[1.0, 0.0, 0.0, 1.0, 0.0, 0.0]]))
            self.enabled = False
            return
        sos = butter(
            order,
            cutoff_hz,
            btype="highpass",
            fs=int(samplerate),
            output="sos",
        )
        super().__init__(sos)
        self.enabled = True


class BandStop(SOSFilter):
    def __init__(self, samplerate: int, frequency_hz: float, span_ratio: float = 0.10, order: int = 2):
        if frequency_hz <= 0:
            super().__init__(np.array([[1.0, 0.0, 0.0, 1.0, 0.0, 0.0]]))
            self.enabled = False
            return
        lo = max(1.0, frequency_hz * (1.0 - span_ratio))
        hi = frequency_hz * (1.0 + span_ratio)
        sos = butter(
            order,
            [lo, hi],
            btype="bandstop",
            fs=int(samplerate),
            output="sos",
        )
        super().__init__(sos)
        self.enabled = True


def resample(x: np.ndarray, sr_from: int, sr_to: int) -> np.ndarray:
    """Re-muestreo lineal por polinomios (suficiente para replay/’análisis)."""
    x = np.asarray(x, dtype=np.float64)
    if sr_from == sr_to or x.size == 0:
        return x.copy()
    from math import gcd

    g = gcd(int(sr_from), int(sr_to))
    up = int(sr_to) // g
    down = int(sr_from) // g
    return resample_poly(x, up, down)


def take_last(frame: np.ndarray, size: int) -> np.ndarray:
    if frame.size < size:
        return np.pad(frame, (size - frame.size, 0), mode="constant")
    return frame[-size:]