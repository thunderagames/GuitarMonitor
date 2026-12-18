import argparse
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from scipy.io import wavfile

from guitar_core.synth import guitar_note
from guitar_server.cli import resolve_samplerate

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "guitar_core.cli", *args],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )


class SamplerateResolutionTests(unittest.TestCase):
    def test_uses_device_default_when_not_specified(self):
        args = argparse.Namespace(samplerate=None, device=0)
        with mock.patch("guitar_server.cli.device_default_samplerate", return_value=44100):
            self.assertEqual(resolve_samplerate(args, "audio"), 44100)

    def test_explicit_samplerate_wins(self):
        args = argparse.Namespace(samplerate=48000, device=0)
        with mock.patch("guitar_server.cli.device_default_samplerate", return_value=44100):
            self.assertEqual(resolve_samplerate(args, "audio"), 48000)

    def test_simulate_uses_48000(self):
        args = argparse.Namespace(samplerate=None, device=0)
        with mock.patch("guitar_server.cli.device_default_samplerate", return_value=44100):
            self.assertEqual(resolve_samplerate(args, "simulate"), 48000)

    def test_falls_back_to_48000(self):
        args = argparse.Namespace(samplerate=None, device=99)
        with mock.patch("guitar_server.cli.device_default_samplerate", return_value=None):
            self.assertEqual(resolve_samplerate(args, "audio"), 48000)


class CliTests(unittest.TestCase):
    def test_synth_cli_events(self):
        result = _run_cli(
            "synth",
            "--notes", "40,45,50,55,59,64",
            "--duration", "0.5",
            "--gap", "0.25",
            "--lead", "0.5",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        events = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
        ons = [e for e in events if e.get("type") == "note_on"]
        offs = [e for e in events if e.get("type") == "note_off"]
        self.assertEqual([e["midi"] for e in ons], [40, 45, 50, 55, 59, 64])
        self.assertEqual(len(offs), 6)

    def test_replay_wav_and_resampling(self):
        sr = 44100
        notes = [
            (0.5, 40, 0.6, 0.8),
            (1.45, 45, 0.6, 0.8),
            (2.4, 50, 0.6, 0.8),
            (3.35, 55, 0.6, 0.8),
        ]
        total = max(start + duration for start, _, duration, _ in notes) + 0.4
        audio = np.zeros(int(total * sr), dtype=np.float64)
        for start, midi, duration, velocity in notes:
            note = guitar_note(midi, sr, duration=duration, velocity=velocity, seed=midi)
            offset = int(start * sr)
            audio[offset : offset + note.size] += note
        audio = audio / (np.max(np.abs(audio)) or 1.0) * 0.5
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notas.wav"
            wavfile.write(path, sr, (audio * 32767).astype(np.int16))
            result = _run_cli(
                "replay",
                str(path),
                "--samplerate", "48000",
                "--preset", "manual",
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        events = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
        ons = [e for e in events if e.get("type") == "note_on"]
        self.assertEqual([e["midi"] for e in ons], [40, 45, 50, 55])


if __name__ == "__main__":
    unittest.main()