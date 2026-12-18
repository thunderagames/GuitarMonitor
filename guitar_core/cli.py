"""CLI mínima para validar el núcleo sin interfaz.

Ejemplos:
  python -m guitar_core.cli replay notas.wav --preset manual
  python -m guitar_core.cli synth --notes 40,45,50,55,59,64
  python -m guitar_core.cli list-devices
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

from .config import PRESETS, default_config, validated
from .engine import GuitarEngine
from .sources import SyntheticSource, WavSource


def _print_event(event: dict) -> None:
    print(json.dumps(event, ensure_ascii=False, separators=(",", ":")), flush=True)


def _build_config(args: argparse.Namespace) -> "object":
    preset = args.preset if args.preset in PRESETS else "manual"
    config = default_config(preset)
    config = replace(config, input=replace(config.input, samplerate=int(args.samplerate)))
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


def _run_replay(args: argparse.Namespace) -> int:
    path = Path(args.wav)
    if not path.exists():
        print(f"No existe el archivo: {path}", file=sys.stderr)
        return 2
    config = _build_config(args)
    source = WavSource(
        path,
        target_samplerate=config.input.samplerate,
        channel=args.channel,
        mix_channels=args.mix,
    )
    engine = GuitarEngine(config)
    engine.start(source_name="wav", metadata={"device": path.name})
    events: list[dict] = []
    while True:
        block = source.read(config.input.blocksize)
        if block is None:
            break
        events.extend(engine.feed(block))
    for event in events:
        _print_event(event)
    ons = sum(1 for e in events if e["type"] == "note_on")
    offs = sum(1 for e in events if e["type"] == "note_off")
    print(
        f"resumen: {ons} note_on, {offs} note_off, {source.describe()['frames']} muestras",
        file=sys.stderr,
    )
    return 0


def _run_synth(args: argparse.Namespace) -> int:
    try:
        notes = [int(n.strip()) for n in args.notes.split(",") if n.strip()]
    except ValueError:
        print(" --notes debe ser una lista de MIDI, p. ej. 40,45,50", file=sys.stderr)
        return 2
    if not notes:
        print("La secuencia de notas está vacía", file=sys.stderr)
        return 2
    gap = max(0.0, args.gap)
    lead = max(0.0, args.lead)
    events_in = [
        (lead + i * (args.duration + gap), midi, args.duration, args.velocity)
        for i, midi in enumerate(notes)
    ]
    config = _build_config(args)
    # Para síntesis no aplicamos ganancia de entrada: el generador ya tiene nivel.
    config = replace(
        config,
        input=replace(config.input, gain_db=0.0, preset="manual"),
    )
    source = SyntheticSource(events_in, samplerate=config.input.samplerate, velocity=args.velocity)
    engine = GuitarEngine(config)
    engine.start(source_name="synthetic", metadata={"device": "synthetic"})
    events: list[dict] = []
    while True:
        block = source.read(config.input.blocksize)
        if block is None:
            break
        events.extend(engine.feed(block))
    for event in events:
        _print_event(event)
    ons = sum(1 for e in events if e["type"] == "note_on")
    offs = sum(1 for e in events if e["type"] == "note_off")
    print(
        f"resumen: {ons} note_on, {offs} note_off, {len(events)} eventos",
        file=sys.stderr,
    )
    return 0


def _run_list_devices(_: argparse.Namespace) -> int:
    try:
        import sounddevice as sd
    except Exception as exc:  # pragma: no cover - depende del entorno
        print(f"sounddevice no está disponible: {exc}", file=sys.stderr)
        return 2
    for index, device in enumerate(sd.query_devices()):
        if device["max_input_channels"] > 0:
            print(
                f"{index:3d}  {device['name']}  "
                f"in={device['max_input_channels']} "
                f"sr={int(device['default_samplerate'])}"
            )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="guitar_core", description="Detector de guitarra en tiempo real")
    sub = parser.add_subparsers(dest="command", required=True)

    replay = sub.add_parser("replay", help="Procesa un WAV y emite eventos JSONL")
    replay.add_argument("wav")
    replay.add_argument("--samplerate", type=int, default=48000)
    replay.add_argument("--preset", choices=sorted(PRESETS), default="manual")
    replay.add_argument("--gain-db", type=float, default=None)
    replay.add_argument("--frame-ms", type=float, default=None)
    replay.add_argument("--hold-ms", type=int, default=None)
    replay.add_argument("--confirm-frames", type=int, default=None)
    replay.add_argument("--min-confidence", type=float, default=None)
    replay.add_argument("--channel", type=int, default=0)
    replay.add_argument("--mix", action="store_true", help="Mezclar canales en vez de usar uno")
    replay.set_defaults(func=_run_replay)

    synth = sub.add_parser("synth", help="Sintetiza una secuencia y emite eventos JSONL")
    synth.add_argument("--notes", default="40,45,50,55,59,62,64,67,71,76", help="Notas MIDI separadas por comas")
    synth.add_argument("--samplerate", type=int, default=48000)
    synth.add_argument("--duration", type=float, default=0.7)
    synth.add_argument("--gap", type=float, default=0.25)
    synth.add_argument("--velocity", type=float, default=0.8)
    synth.add_argument("--lead", type=float, default=0.5, help="Silencio inicial para calibrar el ruido")
    synth.add_argument("--preset", choices=sorted(PRESETS), default="manual")
    synth.add_argument("--gain-db", type=float, default=None)
    synth.add_argument("--frame-ms", type=float, default=None)
    synth.add_argument("--hold-ms", type=int, default=None)
    synth.add_argument("--confirm-frames", type=int, default=None)
    synth.add_argument("--min-confidence", type=float, default=None)
    synth.set_defaults(func=_run_synth)

    devices = sub.add_parser("list-devices", help="Lista entradas de audio (requiere sounddevice)")
    devices.set_defaults(func=_run_list_devices)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())