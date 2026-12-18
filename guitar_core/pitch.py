"""Detección de pitch monofónica con un esquema tipo YIN.

No es la única implementación posible, pero es rápida, sin dependencias
fuera de numpy y razonablemente robusta para guitarra en notas individuales.
El uso de autocorrelación vía FFT y la diferencia normalizada acumulativa
(CMND) reducen errores de octave respecto a una correlación simple.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .notes import hz_to_midi, midi_to_hz


@dataclass(frozen=True)
class PitchEstimate:
    freq: float = 0.0
    midi: int | None = None
    cents: float = 0.0
    confidence: float = 0.0
    clarity: float = 1.0
    rms: float = 0.0
    peak: float = 0.0
    period: float = 0.0
    silent: bool = True
    fallback: bool = False


def _next_pow2(n: int) -> int:
    return 1 << (max(1, n) - 1).bit_length()


def detect_pitch(
    frame: np.ndarray,
    samplerate: int,
    fmin: float = 70.0,
    fmax: float = 1800.0,
    threshold: float = 0.15,
    a4: float = 440.0,
) -> PitchEstimate:
    x = np.asarray(frame, dtype=np.float64)
    if x.ndim > 1:
        x = np.mean(x, axis=1)
    x = x - np.mean(x) if x.size else x
    rms_value = float(np.sqrt(np.mean(x * x))) if x.size else 0.0
    peak_value = float(np.max(np.abs(x))) if x.size else 0.0
    if x.size < 256 or not np.all(np.isfinite(x)) or rms_value < 1e-6:
        return PitchEstimate(rms=rms_value, peak=peak_value)

    n = x.size
    min_lag = max(1, int(math.ceil(samplerate / max(fmax, 1.0))))
    max_lag = min(n - 2, int(math.floor(samplerate / max(fmin, 1.0))))
    if max_lag <= min_lag:
        return PitchEstimate(rms=rms_value, peak=peak_value)

    # Autocorrelación lineal mediante FFT.
    nfft = _next_pow2(2 * n - 1)
    spectrum = np.fft.rfft(x, nfft)
    ac = np.fft.irfft(spectrum * np.conj(spectrum), nfft)[:n]

    # d[k] = sum (x[i] - x[i+k])^2 para i=0..n-k-1.
    cs = np.concatenate(([0.0], np.cumsum(x * x)))
    ks = np.arange(max_lag + 1)
    d = cs[n - ks] + (cs[n] - cs[ks]) - 2.0 * ac[: max_lag + 1]
    np.maximum(d, 0.0, out=d)

    # CMND: diferencia normalizada acumulativamente.
    nd = np.ones(max_lag + 1, dtype=np.float64)
    if max_lag >= 1:
        run = np.cumsum(d[1:])
        denom = run.astype(np.float64)
        np.divide(
            d[1:] * np.arange(1, max_lag + 1, dtype=np.float64),
            denom,
            out=nd[1:],
            where=denom > 1e-20,
        )

    window = nd[min_lag : max_lag + 1]
    local_minima: list[int] = []
    for i, value in enumerate(window):
        left = window[i - 1] if i > 0 else float("inf")
        right = window[i + 1] if i + 1 < len(window) else float("inf")
        if value <= left and value <= right and value < threshold:
            local_minima.append(i)
    if local_minima:
        k0 = min_lag + local_minima[0]
        fallback = False
    else:
        k0 = min_lag + int(np.argmin(window))
        fallback = True

    delta = 0.0
    if min_lag < k0 < max_lag:
        y0, y1, y2 = nd[k0 - 1], nd[k0], nd[k0 + 1]
        denom = y0 - 2.0 * y1 + y2
        if abs(denom) > 1e-12:
            delta = 0.5 * (y0 - y2) / denom
            delta = max(-0.5, min(0.5, delta))
    tau = float(k0 + delta)
    if tau <= 0:
        return PitchEstimate(rms=rms_value, peak=peak_value, fallback=True)

    freq = samplerate / tau
    clarity = float(nd[k0])
    confidence = float(np.clip(1.0 - clarity / 0.6, 0.0, 1.0))
    if fallback:
        confidence *= 0.65

    midi = int(round(hz_to_midi(freq, a4=a4)))
    cents = 1200.0 * math.log2(freq / midi_to_hz(midi, a4=a4))

    # Corrección de octava: si el subarmónico es claramente más periódico
    # y tiene energía, es más probable que la candidata fuera una octava alta.
    if freq / 2.0 >= fmin and 2 * k0 <= max_lag:
        nd_sub = float(nd[2 * k0])
        # Comparar con la candidata actual; solo bajar una octava si el
        # periodo doble es notablemente mejor y el subarmónico tiene energía.
        if nd_sub < clarity * 0.85:
            # Comprobación espectral sencilla: energía en f/2 vs f.
            nfft2 = _next_pow2(4 * n)
            spec = np.abs(np.fft.rfft(x * np.hanning(n), nfft2))
            freqs = np.fft.rfftfreq(nfft2, 1.0 / samplerate)
            def band_energy(f0: float, width: float = 0.03) -> float:
                if f0 <= 0:
                    return 0.0
                mask = (freqs >= f0 * (1 - width)) & (freqs <= f0 * (1 + width))
                return float(np.sum(spec[mask] ** 2)) if np.any(mask) else 0.0

            e_sub = band_energy(freq / 2.0)
            e_f = band_energy(freq)
            if e_sub > 0.10 * e_f and nd_sub < clarity * 0.9:
                # Re-evaluar con el periodo doble (sin recalcular todo).
                freq = freq / 2.0
                k0 = min(max_lag, 2 * k0)
                clarity = float(nd[k0])
                confidence = float(np.clip(1.0 - clarity / 0.6, 0.0, 1.0))
                midi = int(round(hz_to_midi(freq, a4=a4)))
                cents = 1200.0 * math.log2(freq / midi_to_hz(midi, a4=a4))

    return PitchEstimate(
        freq=float(freq),
        midi=midi,
        cents=float(cents),
        confidence=confidence,
        clarity=clarity,
        rms=rms_value,
        peak=peak_value,
        period=tau,
        silent=False,
        fallback=fallback,
    )