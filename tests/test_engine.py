import unittest

import numpy as np

from guitar_core.config import default_config
from guitar_core.engine import GuitarEngine
from guitar_core.sources import SyntheticSource

try:
    from .helpers import note_offs, note_ons, run_sequence
except ImportError:  # descubrimiento directo de la carpeta tests
    from helpers import note_offs, note_ons, run_sequence


class EngineTests(unittest.TestCase):
    def test_sequence_notes(self):
        notes = [
            (0.0, 40, 0.5, 0.8),
            (0.95, 45, 0.5, 0.8),
            (1.9, 50, 0.5, 0.8),
            (2.85, 55, 0.5, 0.8),
            (3.8, 59, 0.5, 0.8),
            (4.75, 64, 0.5, 0.8),
        ]
        engine, events = run_sequence(notes)
        ons = note_ons(events)
        offs = note_offs(events)

        self.assertEqual([e["midi"] for e in ons], [40, 45, 50, 55, 59, 64])
        self.assertEqual([e["name"] for e in ons], ["Mi2", "La2", "Re3", "Sol3", "Si3", "Mi4"])
        self.assertEqual(len(offs), 6)
        self.assertTrue(all(e["reason"] == "gate" for e in offs))
        self.assertTrue(all(e["duration_ms"] > 0 for e in offs))
        self.assertTrue(all(e["confidence"] > 0.35 for e in ons))

    def test_silence_has_no_events(self):
        engine = GuitarEngine(default_config("manual"))
        engine.start(source_name="test")
        events = []
        for _ in range(500):
            events.extend(engine.feed(np.zeros(512, dtype=np.float32)))
        self.assertEqual(events, [])

    def test_retrigger_same_note(self):
        notes = [
            (0.0, 45, 1.0, 0.8),
            (0.5, 45, 0.5, 0.8),
        ]
        engine, events = run_sequence(notes)
        ons = note_ons(events)
        offs = note_offs(events)

        self.assertEqual([e["midi"] for e in ons], [45, 45])
        self.assertNotEqual(ons[0]["note_id"], ons[1]["note_id"])
        self.assertTrue(any(e["reason"] == "retrigger" for e in offs))
        # El reataque debe cerrar la nota anterior y abrir una nueva.
        self.assertEqual(offs[0]["note_id"], ons[0]["note_id"])

    def test_change_note_without_false_retrigger(self):
        notes = [
            (0.0, 45, 1.0, 0.8),
            (0.5, 50, 0.5, 0.8),
        ]
        engine, events = run_sequence(notes)
        ons = note_ons(events)
        offs = note_offs(events)

        self.assertEqual([e["midi"] for e in ons], [45, 50])
        self.assertTrue(any(e["reason"] == "change" for e in offs))
        self.assertFalse(any(e["reason"] == "retrigger" for e in offs))

    def test_hold_time(self):
        notes = [(0.0, 45, 0.4, 0.8)]
        engine, events = run_sequence(notes)
        offs = note_offs(events)
        self.assertEqual(len(offs), 1)
        # La nota dura 0.4 s; el hold añade ~0.12 s. El detectador tarda un
        # poco en el ataque, así que deja margen.
        self.assertGreaterEqual(offs[0]["duration_ms"], 350)
        self.assertLessEqual(offs[0]["duration_ms"], 750)

    def test_stop_emits_note_off(self):
        config = default_config("manual")
        engine = GuitarEngine(config)
        engine.start(source_name="test")
        source = SyntheticSource([(1.0, 45, 2.0, 0.8)], samplerate=48000)
        block = config.input.blocksize
        for _ in range(int(1.5 * 48000 / block)):
            engine.feed(source.read(block))
        events = engine.stop()
        self.assertTrue(any(e["type"] == "note_off" and e["reason"] == "stop" for e in events))

    def test_configure_changes_frame(self):
        from dataclasses import replace

        from guitar_core.config import AppConfig

        base = default_config("manual")
        new = replace(base, input=replace(base.input, frame_ms=40.0))
        engine = GuitarEngine(base)
        engine.configure(new)
        self.assertEqual(engine.config.input.frame_ms, 40.0)
        self.assertEqual(engine._frame_size, 40.0 / 1000.0 * 48000)  # noqa: SLF001


if __name__ == "__main__":
    unittest.main()