"""Entrada de audio en vivo con PortAudio/sounddevice.

Este módulo se importa perezosamente para que el núcleo siga siendo utilizable
sin sounddevice (por ejemplo, en un juego que ya tiene su propio acceso a audio).
"""

from __future__ import annotations

from typing import Any

import numpy as np


class LiveInputError(RuntimeError):
    pass


def device_default_samplerate(device: int | None) -> int | None:
    """Frecuencia por defecto de una entrada, o None si no se puede consultar."""
    try:
        import sounddevice as sd

        if device is None:
            device = sd.default.device[0]
        info = sd.query_devices(device, "input")
        return int(info["default_samplerate"])
    except Exception:
        return None


def list_input_devices() -> dict[str, Any]:
    """Lista entradas y su frecuencia de muestreo por defecto.

    No se prueban combinaciones de sample rate aquí: en algunas APIs de audio
    esa consulta puede bloquearse mientras otro stream está abierto. La
    apertura real valida el dispositivo/frecuencia y el arranque informa de
    la frecuencia por defecto que se va a usar.
    """
    try:
        import sounddevice as sd
    except Exception as exc:  # pragma: no cover - depende del entorno
        raise LiveInputError(f"sounddevice no está disponible: {exc}") from exc

    try:
        default_in = sd.default.device[0]
    except Exception:
        default_in = None

    devices: list[dict[str, Any]] = []
    for index, device in enumerate(sd.query_devices()):
        if int(device.get("max_input_channels", 0)) <= 0:
            continue
        try:
            hostapi = sd.query_hostapis(int(device["hostapi"]))["name"]
        except Exception:
            hostapi = "?"
        devices.append(
            {
                "index": int(index),
                "name": str(device["name"]),
                "hostapi": str(hostapi),
                "max_input_channels": int(device["max_input_channels"]),
                "default_samplerate": int(device["default_samplerate"]),
                "is_default": int(index) == int(default_in) if default_in is not None else False,
            }
        )
    return {"default_input": int(default_in) if default_in is not None else None, "devices": devices}


class SoundDeviceSource:
    """Fuente mono/estéreo basada en sounddevice. Se lee en bloques."""

    device: int | None
    samplerate: int
    blocksize: int
    channel: int = 0
    mix_channels: bool = False

    def __init__(
        self,
        device: int | None,
        samplerate: int,
        blocksize: int,
        *,
        channel: int = 0,
        mix_channels: bool = False,
    ):
        self.device = device
        self.samplerate = int(samplerate)
        self.blocksize = int(blocksize)
        self.channel = int(channel)
        self.mix_channels = bool(mix_channels)
        self._stream = None
        self.name = ""
        self.hostapi = ""
        self.device_index = device
        self.input_channels = 1
        self._open()

    def _open(self) -> None:
        try:
            import sounddevice as sd
        except Exception as exc:  # pragma: no cover
            raise LiveInputError(f"sounddevice no está disponible: {exc}") from exc

        channels = 2 if (self.mix_channels or self.channel > 0) else 1
        if self.device is not None:
            try:
                info = sd.query_devices(self.device, "input")
                max_in = int(info["max_input_channels"])
                if channels > max_in:
                    channels = max_in
                if self.channel >= max_in:
                    self.channel = 0
            except Exception as exc:
                raise LiveInputError(f"No se pudo consultar el dispositivo {self.device}: {exc}") from exc
        else:
            # El dispositivo por defecto: consultamos solo para saber cuántos canales tiene.
            try:
                max_in = int(sd.query_devices(sd.default.device[0], "input")["max_input_channels"])
                if channels > max_in:
                    channels = max_in
            except Exception:
                channels = 1

        self.input_channels = channels
        kwargs: dict[str, Any] = dict(
            device=self.device,
            samplerate=self.samplerate,
            channels=channels,
            dtype="float32",
            blocksize=self.blocksize,
        )
        try:
            self._stream = sd.InputStream(latency="low", **kwargs)
        except Exception as low_exc:
            try:
                self._stream = sd.InputStream(**kwargs)
            except Exception as exc:
                hint = ""
                try:
                    default_rate = device_default_samplerate(self.device)
                except Exception:
                    default_rate = None
                if default_rate and default_rate != self.samplerate:
                    hint = (
                        f" El dispositivo usa {default_rate} Hz por defecto; "
                        f"prueba --samplerate {default_rate}."
                    )
                raise LiveInputError(
                    "No se pudo abrir la entrada. "
                    f"Dispositivo={self.device} sr={self.samplerate} canales={channels}. "
                    f"Prueba otro dispositivo o sample rate.{hint} Detalle: {exc}"
                ) from exc
        self._stream.start()
        self._refresh_info(sd)

    def _refresh_info(self, sd: Any) -> None:
        try:
            info = sd.query_devices(self.device if self.device is not None else sd.default.device[0], "input")
            self.name = str(info["name"])
            self.hostapi = str(sd.query_hostapis(int(info["hostapi"]))["name"])
            self.device_index = self.device
        except Exception:
            self.name = self.name or f"entrada {self.device}"
            self.hostapi = ""

    def read(self, blocksize: int) -> np.ndarray:
        if self._stream is None:
            raise LiveInputError("La fuente de audio está cerrada")
        result = self._stream.read(int(blocksize))
        if isinstance(result, tuple):
            data, _overflowed = result
        else:
            data = result
        data = np.asarray(data)
        if data.ndim > 1:
            if self.mix_channels:
                data = np.mean(data, axis=1)
            else:
                data = data[:, self.channel % data.shape[1]]
        return np.ascontiguousarray(data, dtype=np.float32)

    def close(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
            except Exception:
                pass
            try:
                self._stream.close()
            except Exception:
                pass
            self._stream = None

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "hostapi": self.hostapi,
            "device_index": self.device_index,
            "samplerate": self.samplerate,
            "blocksize": self.blocksize,
            "channels": self.input_channels,
            "selected_channel": self.channel,
            "mix_channels": self.mix_channels,
            "kind": "audio",
        }

    def __enter__(self) -> "SoundDeviceSource":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()