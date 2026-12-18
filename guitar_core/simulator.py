"""Simulador de guitarra para probar el visor y la API sin hardware.

Genera notas tipo guitarra y las alimenta al motor en tiempo real. No sustituye
a una guitarra real, pero permite validar la UI, la API y la lógica de eventos.
"""

from __future__ import annotations

import queue
import threading
import time
from typing import Any

import numpy as np

from .engine import GuitarEngine
from .synth import guitar_note


class Simulator:
    def __init__(
        self,
        engine: GuitarEngine,
        samplerate: int,
        blocksize: int,
        *,
        lead_silence: float = 0.5,
    ):
        self.engine = engine
        self.samplerate = int(samplerate)
        self.blocksize = int(blocksize)
        self.lead_silence = max(0.0, float(lead_silence))
        self._queue: queue.Queue[tuple[int, float, float] | None] = queue.Queue()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="guitar-simulator", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def note(self, midi: int, velocity: float = 0.8, duration: float = 0.9) -> None:
        self._queue.put((int(midi), float(velocity), max(0.05, float(duration))))

    def stop(self, timeout: float = 2.0) -> None:
        self._stop.set()
        self._queue.put(None)
        self._thread.join(timeout=timeout)

    def _run(self) -> None:
        step = max(1, self.blocksize)
        silence = np.zeros(step, dtype=np.float32)
        while not self._stop.is_set():
            try:
                # No dormir la espera de la cola: el bloque de silencio ya
                # duerme el tiempo real. Un timeout de 10 ms aquí alargaba
                # artificialmente el hold entre notas.
                item = self._queue.get_nowait()
            except queue.Empty:
                self._feed_block(silence)
                continue
            if item is None:
                break
            midi, velocity, duration = item
            try:
                audio = guitar_note(
                    midi,
                    self.samplerate,
                    duration=duration,
                    velocity=velocity,
                    seed=midi,
                )
            except Exception:
                # Un fallo del simulador no debe dejar el motor sin estado.
                if self._stop.is_set():
                    break
                time.sleep(0.02)
                continue
            self._feed_audio(audio)

    def _feed_block(self, block: np.ndarray) -> None:
        self.engine.feed(block)
        time.sleep(block.size / float(self.samplerate))

    def _feed_audio(self, audio: np.ndarray) -> None:
        position = 0
        step = max(1, self.blocksize)
        while position < audio.size and not self._stop.is_set():
            block = audio[position : position + step]
            position += block.size
            if block.size < step:
                block = np.pad(block, (0, step - block.size))
            self._feed_block(block)