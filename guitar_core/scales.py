"""Escalas y cálculo del grado dentro de la escala.

El detector es monofónico, así que esto se aplica nota a nota. Las
combinaciones en el juego son secuencias de notas, no acordes.

La API recibe:

- ``scale``: identificador de escala (``"major"``, ``"chromatic"``, ...).
- ``root``: nota MIDI de la raíz (0-127).
- ``midi``: nota MIDI detectada (0-127).

Devuelve el grado continuo dentro de la escala (por ejemplo, Do5 sobre Do4
es el grado 7 en una escala mayor y el 12 en cromática), además del
intervalo en semitonos respecto a la raíz y si la nota pertenece a la escala.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .notes import note_from_midi

SCALES: dict[str, dict[str, Any]] = {
    "chromatic": {"name": "Cromática", "semitones": tuple(range(12))},
    "major": {"name": "Mayor", "semitones": (0, 2, 4, 5, 7, 9, 11)},
    "minor": {"name": "Menor natural", "semitones": (0, 2, 3, 5, 7, 8, 10)},
    "pentatonic_major": {"name": "Pentatónica mayor", "semitones": (0, 2, 4, 7, 9)},
    "blues": {"name": "Blues", "semitones": (0, 3, 5, 6, 7, 10)},
    "mixolydian": {"name": "Mixoído", "semitones": (0, 2, 4, 5, 7, 9, 10)},
}


@dataclass(frozen=True)
class IntervalResult:
    scale: str
    scale_name: str
    root: int
    midi: int
    note: str
    pitch_class: int
    semitones: int
    octave_offset: int
    degree: int | None
    in_scale: bool
    nearest_degree: int | None
    nearest_note: str | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "scale": self.scale,
            "scale_name": self.scale_name,
            "root": self.root,
            "midi": self.midi,
            "note": self.note,
            "pitch_class": self.pitch_class,
            "semitones": self.semitones,
            "octave_offset": self.octave_offset,
            "degree": self.degree,
            "in_scale": self.in_scale,
            "nearest_degree": self.nearest_degree,
            "nearest_note": self.nearest_note,
        }


def _nearest(semitones: int, scale_semitones: tuple[int, ...]) -> tuple[int, int]:
    """Devuelve (semitono más cercano, distancia cíclica en semitonos)."""
    best = scale_semitones[0]
    best_distance = min(
        (semitones - best) % 12,
        (best - semitones) % 12,
    )
    for candidate in scale_semitones[1:]:
        distance = min((semitones - candidate) % 12, (candidate - semitones) % 12)
        if distance < best_distance:
            best = candidate
            best_distance = distance
    return best, best_distance


def interval_for_note(scale: str, root: int, midi: int) -> dict[str, Any]:
    """Calcula dónde cae ``midi`` dentro de ``scale`` con la ``root`` dada."""
    if not isinstance(scale, str) or scale not in SCALES:
        raise ValueError(
            "Escala desconocida. Usa: " + ", ".join(SCALES.keys())
        )
    try:
        root_i = int(root)
        midi_i = int(midi)
    except (TypeError, ValueError) as exc:
        raise ValueError("root y midi deben ser números enteros") from exc
    if not 0 <= root_i <= 127:
        raise ValueError("La raíz debe estar entre 0 y 127")
    if not 0 <= midi_i <= 127:
        raise ValueError("La nota debe estar entre 0 y 127")

    definition = SCALES[scale]
    scale_semitones = tuple(int(value) for value in definition["semitones"])
    pitch_class = midi_i % 12
    semitones = (midi_i - root_i) % 12
    octave_offset = (midi_i - root_i) // 12
    note = note_from_midi(midi_i)

    if semitones in scale_semitones:
        degree: int | None = octave_offset * len(scale_semitones) + scale_semitones.index(semitones)
        nearest_degree = degree
        nearest_note = note.name
        in_scale = True
    else:
        nearest_semitone, _ = _nearest(semitones, scale_semitones)
        nearest_index = scale_semitones.index(nearest_semitone)
        nearest_degree = octave_offset * len(scale_semitones) + nearest_index
        nearest_midi = root_i + 12 * octave_offset + nearest_semitone
        nearest_note = note_from_midi(nearest_midi).name
        degree = None
        in_scale = False

    return IntervalResult(
        scale=scale,
        scale_name=str(definition["name"]),
        root=root_i,
        midi=midi_i,
        note=note.name,
        pitch_class=pitch_class,
        semitones=semitones,
        octave_offset=octave_offset,
        degree=degree,
        in_scale=in_scale,
        nearest_degree=nearest_degree,
        nearest_note=nearest_note,
    ).as_dict()