"""Arranque del visor y de la API local."""

from __future__ import annotations

import argparse
import time
import webbrowser
from dataclasses import replace
from typing import Any

from guitar_core.config import PRESETS, default_config, validated
from guitar_core.live import LiveInputError, device_default_samplerate, list_input_devices
from guitar_server.server import MonitorServer


def resolve_samplerate(args: argparse.Namespace, source: str) -> int:
    """Resuelve la frecuencia de muestreo a usar.

    Si no se indica --samplerate, se usa la frecuencia por defecto del
    dispositivo de entrada (mejor compatibilidad que forzar 48 kHz). En
    simulación se mantiene 48 kHz porque no hay hardware.
    """
    if args.samplerate is not None:
        return int(args.samplerate)
    if source == "simulate":
        return 48000
    rate = device_default_samplerate(args.device)
    return int(rate) if rate else 48000


def _build_config(args: argparse.Namespace, samplerate: int) -> Any:
    preset = args.preset if args.preset in PRESETS else "line_in"
    config = default_config(preset)
    config = replace(
        config,
        input=replace(
            config.input,
            samplerate=int(samplerate),
            device=args.device,
        ),
    )
    if args.gain_db is not None:
        config = replace(config, input=replace(config.input, gain_db=float(args.gain_db)))
    if args.frame_ms is not None:
        config = replace(config, input=replace(config.input, frame_ms=float(args.frame_ms)))
    if args.hold_ms is not None:
        config = replace(config, tracker=replace(config.tracker, hold_ms=int(args.hold_ms)))
    if args.confirm_frames is not None:
        config = replace(
            config,
            tracker=replace(config.tracker, confirm_frames=int(args.confirm_frames)),
        )
    if args.min_confidence is not None:
        config = replace(
            config,
            detector=replace(config.detector, min_confidence=float(args.min_confidence)),
        )
    return validated(config)


def _print_devices() -> int:
    try:
        data = list_input_devices()
    except LiveInputError as exc:
        print(f"No se pudo listar las entradas: {exc}")
        return 2
    print(f"Entrada por defecto: {data['default_input']}")
    if not data["devices"]:
        print("No se encontraron entradas de audio.")
        return 0
    for device in data["devices"]:
        flags = []
        if device["is_default"]:
            flags.append("default")
        print(
            f"{device['index']:3d}  {device['name']}  "
            f"[{device['hostapi']}]  in={device['max_input_channels']}  "
            f"sr={device['default_samplerate']} (por defecto)"
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="guitar_server",
        description="Visor y API local de detección de notas para guitarra",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Dirección de escucha (por defecto solo local)")
    parser.add_argument("--port", type=int, default=8765, help="Puerto HTTP/SSE (por defecto 8765)")
    parser.add_argument("--tcp-port", type=int, default=8766, help="Puerto TCP JSON Lines (por defecto 8766; 0=desactivado)")
    parser.add_argument("--no-tcp", action="store_true", help="Desactivar la API TCP")
    parser.add_argument("--device", type=int, default=None, help="Índice de entrada (ver --list-devices); omite = predeterminado")
    parser.add_argument("--samplerate", type=int, default=None, help="Frecuencia de muestreo; por defecto la del dispositivo (simulación: 48 kHz)")
    parser.add_argument("--preset", choices=sorted(PRESETS), default="line_in", help="Perfil de entrada")
    parser.add_argument("--gain-db", type=float, default=None)
    parser.add_argument("--frame-ms", type=float, default=None)
    parser.add_argument("--hold-ms", type=int, default=None)
    parser.add_argument("--confirm-frames", type=int, default=None)
    parser.add_argument("--min-confidence", type=float, default=None)
    parser.add_argument("--source", choices=("audio", "simulate"), default="audio")
    parser.add_argument("--simulate", action="store_true", help="Iniciar directamente en modo simulación")
    parser.add_argument("--no-start", action="store_true", help="Arrancar el servidor parado")
    parser.add_argument("--no-browser", action="store_true", help="No abrir el navegador")
    parser.add_argument("--list-devices", action="store_true", help="Listar entradas de audio y salir")
    parser.add_argument("--version", action="version", version="GuitarScope 0.1.0")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.list_devices:
        return _print_devices()

    source = "simulate" if (args.simulate or args.source == "simulate") else "audio"
    samplerate = resolve_samplerate(args, source)
    config = _build_config(args, samplerate)
    server = MonitorServer(
        config,
        host=args.host,
        port=args.port,
        tcp_port=0 if args.no_tcp else args.tcp_port,
        source=source,
        start=not args.no_start,
    )
    try:
        server.start()
    except OSError as exc:
        print(f"No se pudo iniciar el servidor: {exc}")
        print("Prueba con otro --port o cierra el programa que lo esté usando.")
        return 1

    host_for_url = "127.0.0.1" if args.host in ("0.0.0.0", "::", "") else args.host
    url = f"http://{host_for_url}:{server.actual_port}/"
    print("=" * 68)
    print("GuitarScope en ejecución")
    print(f"  Visor:      {url}")
    if server.actual_tcp_port:
        print(f"  TCP/JSONL:  127.0.0.1:{server.actual_tcp_port}  (eventos y estado)")
    else:
        print("  TCP/JSONL:  desactivado")
    print(f"  Entrada:    {server.source}" + ("" if server.source == "audio" else " (simulador)"))
    print(f"  Sample rate:{server.engine.config.input.samplerate} Hz")
    print("  API:        /api/health  /api/config  /api/stream  /api/simulate")
    print("  Detén con Ctrl+C.")
    print("=" * 68)

    runtime = server.runtime()
    if not runtime["running"]:
        print(f"Advertencia: el motor no está corriendo: {runtime.get('error') or 'parado'}")
        if source == "audio":
            print("Revisa el dispositivo con --list-devices o prueba --simulate.")
    elif runtime.get("error"):
        print(f"Advertencia: {runtime['error']}")

    if not args.no_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nCerrando...")
    finally:
        server.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())