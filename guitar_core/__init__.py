"""Núcleo reusable de detección de notas para guitarra.

No contiene interfaz ni dependencias de red. Puedes usarlo como librería,
procesar un WAV o alimentarlo por bloques desde tu propio hilo de audio.
"""

from .config import AppConfig, DetectorConfig, InputConfig, TrackerConfig, default_config
from .engine import GuitarEngine
from .notes import Note, cents_between, midi_to_hz, note_from_midi, parse_note
from .pitch import PitchEstimate, detect_pitch
from .scales import SCALES, interval_for_note

__version__ = "0.1.0"

__all__ = [
    "AppConfig",
    "DetectorConfig",
    "InputConfig",
    "TrackerConfig",
    "GuitarEngine",
    "PitchEstimate",
    "Note",
    "cents_between",
    "default_config",
    "detect_pitch",
    "midi_to_hz",
    "note_from_midi",
    "parse_note",
    "SCALES",
    "interval_for_note",
    "__version__",
]