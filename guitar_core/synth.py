"""Síntesis aproximada de guitarra para pruebas y demostración.

No es un modelador físico, pero produce armónicos, decaimiento, inarmonía
y un ataque suficiente para validar el detector sin un instrumento.
"""

from __future__ import annotations

import numpy as np

from .notes import midi_to_hz


def guitar_note(
    midi: int,
    samplerate: int,
    duration: float = 1.2,
    *,
    velocity: float = 0.8,
    seed: int | None = None,
    pluck_position: float = 0.22,
    t60: float = 1.4,
    inharmonicity: float = 0.00008,
    vibrato_hz: float = 5.0,
    vibrato_depth: float = 0.0025,
) -> np.ndarray:
    """Genera una nota tipo guitarra, normalizada a una punta de ~0.3*velocity."""
    rng = np.random.default_rng(seed)
    n = max(1, int(samplerate * duration))
    t = np.arange(n, dtype=np.float64) / samplerate
    f0 = midi_to_hz(midi)

    # Vibrato gradual, como una guitarra afinada/vibrating.
    vibrato = 1.0 + vibrato_depth * np.sin(2 * np.pi * vibrato_hz * t + 0.7) * np.clip(
        (t - 0.18) / 0.35, 0.0, 1.0
    )
    phase_vibrato = 2 * np.pi * np.cumsum(f0 * vibrato) / samplerate

    audio = np.zeros(n, dtype=np.float64)
    for harmonic in range(1, 15):
        # Comb de plucking: algunas cuerdas/no posiciones suprimen armónicos.
        comb = np.sin(np.pi * harmonic * pluck_position) ** 2
        if comb < 0.04:
            comb = 0.04
        amplitude = (1.0 / harmonic) ** 1.12 * np.exp(-harmonic * 0.055) * comb
        if amplitude < 1e-5:
            continue
        # Inarmonía leve de la cuerda.
        f_h = harmonic * f0 * np.sqrt(1.0 + inharmonicity * harmonic * harmonic)
        # El vibrato se aplica sobre la fundamental; para armónicos, usar una
        # fase proporcional para no complicar demasiado.
        phase = phase_vibrato * harmonic
        decay_t60 = t60 / (1.0 + 0.10 * (harmonic - 1))
        envelope = np.exp(-t * 6.907755 / decay_t60)
        attack = 1.0 - np.exp(-t / 0.0025)
        audio += amplitude * envelope * attack * np.sin(phase + harmonic * 0.3)

    # Un aire mínimo en el ataque y normalización.
    audio += 0.0008 * rng.standard_normal(n) * (1.0 - np.exp(-t / 0.004))
    peak = float(np.max(np.abs(audio))) or 1.0
    target = 0.32 * max(0.0, min(1.0, velocity))
    audio = audio / peak * target
    return audio.astype(np.float32)