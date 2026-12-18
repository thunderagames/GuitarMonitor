"""Notas musicales, nombres y conversiones de frecuencia.

Notación científica estándar: La4 = 440 Hz = MIDI 69.
Nombres en español: Do, Re, Mi, Fa, Sol, La, Si (con sostenidos/bebeles).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

NAMES_ES = ("Do", "Do#", "Re", "Re#", "Mi", "Fa", "Fa#", "Sol", "Sol#", "La", "La#", "Si")
NAMES_EN = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")

_SPANISH_BASE = {
    "do": 0, "re": 2, "mi": 4, "fa": 5, "sol": 7, "la": 9, "si": 11,
}
_ENGLISH_BASE = {
    "c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11,
}
_BASE_STEPS = {**_SPANISH_BASE, **_ENGLISH_BASE}
_BASE_NAMES = sorted(_BASE_STEPS, key=len, reverse=True)

_NOTE_RE = re.compile(r"^([a-z#b]+)(-?\d+)$")


@dataclass(frozen=True)
class Note:
    midi: int
    name: str          # p. ej. "La2"
    name_short: str    # p. ej. "La"
    octave: int
    freq: float        # frecuencia igual a la nota exacta
    step: int          # 0..11
    english: str       # p. ej. "A2"

    def as_dict(self) -> dict:
        return {
            "midi": self.midi,
            "name": self.name,
            "name_short": self.name_short,
            "english": self.english,
            "octave": self.octave,
            "step": self.step,
            "freq": self.freq,
        }


def midi_to_hz(midi: float, a4: float = 440.0) -> float:
    """Frecuencia (Hz) de un número MIDI (puede ser decimal)."""
    return float(a4) * (2.0 ** ((float(midi) - 69.0) / 12.0))


def hz_to_midi(freq: float, a4: float = 440.0) -> float:
    """Número MIDI decimal de una frecuencia en Hz."""
    if freq <= 0:
        return float("-inf")
    return 69.0 + 12.0 * math.log2(float(freq) / float(a4))


def note_from_midi(midi: int, a4: float = 440.0) -> Note:
    midi = int(round(midi))
    step = midi % 12
    octave = midi // 12 - 1
    name = NAMES_ES[step]
    return Note(
        midi=midi,
        name=f"{name}{octave}",
        name_short=name,
        octave=octave,
        freq=midi_to_hz(midi, a4),
        step=step,
        english=f"{NAMES_EN[step]}{octave}",
    )


def _parse_name(name: str) -> int:
    """Devuelve el número de semitonos (0 = Do/C)."""
    key = name.strip().lower().replace("♯", "#").replace("♭", "b").replace("𝄪", "##")
    key = "".join(key.split())
    if not key:
        raise ValueError("Nombre de nota vacío")

    if key in _BASE_STEPS:
        return _BASE_STEPS[key]

    # Separa la base conocida de las alteraciones (ej. "bb" -> "b" + "b").
    for base in _BASE_NAMES:
        if key.startswith(base):
            alterations = key[len(base):]
            if all(ch in "#b" for ch in alterations):
                step = _BASE_STEPS[base]
                for ch in alterations:
                    step += 1 if ch == "#" else -1
                return step
    raise ValueError(f"Nombre de nota no reconocido: {name!r}")


def parse_note(text: str, a4: float = 440.0) -> Note:
    """Parsea notas tipo 'La2', 'A2', 'F#4', 'Sol3', 'Do#5', 'Bb3'."""
    s = (text or "").strip()
    if not s:
        raise ValueError("Nota vacía")
    s = s.replace("♯", "#").replace("♭", "b").replace("𝄪", "##")
    match = _NOTE_RE.match(s.lower())
    if not match:
        raise ValueError(
            f"Nota no válida: {text!r}. Usa formato como La2, A2, F#4 o Sol3."
        )
    name_part, octave_text = match.groups()
    step = _parse_name(name_part)
    octave = int(octave_text)
    midi = (octave + 1) * 12 + step
    if not 0 <= midi <= 127:
        raise ValueError(f"Nota fuera de rango: {text!r}")
    return note_from_midi(midi, a4)


def cents_between(freq: float, midi: int, a4: float = 440.0) -> float:
    """Céntimos entre una frecuencia y el MIDI indicado (positivo = alto)."""
    target = midi_to_hz(midi, a4)
    if target <= 0:
        return 0.0
    return 1200.0 * math.log2(float(freq) / target)