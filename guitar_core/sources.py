"""Fuentes de audio para el motor: WAV y señales sintéticas."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

import numpy as np
from scipy.io import wavfile

from .dsp import resample
from .synth import guitar_note


class WavSource:
    """Lee un WAV y entrega bloques mono float32.

    Soporta WAV PCM de 8/16/24/32 bits y float, mono o estéreo. Si la
    frecuencia del archivo no coincide con la del motor, se remuestrea.
    """

    def __init__(
        self,
        path: str | Path,
        *,
        target_samplerate: int = 48000,
        channel: int = 0,
        mix_channels: bool = False,
    ):
        path = Path(path)
        sr, data = wavfile.read(path)
        if data.ndim > 1:
            if mix_channels:
                data = np.mean(data, axis=1)
            else:
                channel = int(max(0, min(channel, data.shape[1] - 1)))
                data = data[:, channel]
        data = np.asarray(data).squeeze()

        if data.dtype == np.int16:
            data = data.astype(np.float32) / 32768.0
        elif data.dtype == np.int32:
            data = data.astype(np.float32) / 2147483648.0
        elif data.dtype == np.uint8:
            data = (data.astype(np.float32) - 128.0) / 128.0
        elif data.dtype == np.float64:
            data = data.astype(np.float32)
        elif data.dtype != np.float32:
            data = data.astype(np.float32)

        if int(sr) != int(target_samplerate):
            data = resample(data.astype(np.float64), int(sr), int(target_samplerate))
            data = data.astype(np.float32)

        self._data = np.ascontiguousarray(data, dtype=np.float32)
        self._pos = 0
        self.samplerate = int(target_samplerate)
        self.channels = 1
        self.name = str(path)

    def read(self, blocksize: int) -> np.ndarray | None:
        if self._pos >= self._data.size:
            return None
        block = self._data[self._pos : self._pos + blocksize]
        self._pos += block.size
        return block

    def describe(self) -> dict:
        return {
            "name": self.name,
            "kind": "wav",
            "samplerate": self.samplerate,
            "channels": 1,
            "frames": int(self._data.size),
        }


class SyntheticSource:
    """Secuencia de notas sintetizadas, útil para demostración y pruebas."""

    def __init__(
        self,
        notes: Iterable[tuple[float, int, float, float]],
        samplerate: int = 48000,
        *,
        velocity: float = 0.8,
    ):
        events = list(notes)
        if not events:
            raise ValueError("La secuencia de notas está vacía")
        total = max(start + duration for start, _, duration, _ in events) + 0.2
        audio = np.zeros(int(total * samplerate), dtype=np.float64)
        for start, midi, duration, vel in events:
            note = guitar_note(
                int(midi),
                samplerate,
                duration=duration,
                velocity=float(vel or velocity),
                seed=int(midi) + int(start * 1000),
            )
            offset = int(start * samplerate)
            end = min(audio.size, offset + note.size)
            if end > offset:
                audio[offset:end] += note[: end - offset]
        peak = float(np.max(np.abs(audio))) or 1.0
        audio = audio / peak * 0.35
        self._data = audio.astype(np.float32)
        self._pos = 0
        self.samplerate = int(samplerate)
        self.channels = 1
        self.name = "synthetic"

    def read(self, blocksize: int) -> np.ndarray | None:
        if self._pos >= self._data.size:
            return None
        block = self._data[self._pos : self._pos + blocksize]
        self._pos += block.size
        return block

    def describe(self) -> dict:
        return {
            "name": self.name,
            "kind": "synthetic",
            "samplerate": self.samplerate,
            "channels": 1,
            "frames": int(self._data.size),
        }


class SilenceSource:
    def __init__(self, samplerate: int = 48000, frames: int = 4800, blocksize: int = 512):
        self._data = np.zeros(frames, dtype=np.float32)
        self._blocksize = blocksize
        self._pos = 0
        self.samplerate = int(samplerate)
        self.channels = 1
        self.name = "silence"

    def read(self, blocksize: int) -> np.ndarray | None:
        if self._pos >= self._data.size:
            return None
        block = self._data[self._pos : self._pos + blocksize]
        self._pos += block.size
        return block

    def describe(self) -> dict:
        return {"name": self.name, "kind": "silence", "samplerate": self.samplerate, "channels": 1}