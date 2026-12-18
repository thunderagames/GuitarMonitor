import unittest

import numpy as np

from guitar_core.pitch import detect_pitch
from guitar_core.synth import guitar_note

SR = 48000
FRAME = 2880


def _sine(freq: float, seconds: float = 1.0) -> np.ndarray:
    t = np.arange(int(SR * seconds), dtype=np.float64) / SR
    return 0.5 * np.sin(2 * np.pi * freq * t)


class PitchTests(unittest.TestCase):
    def test_pure_sines(self):
        for freq in (82.41, 110.0, 146.83, 220.0, 440.0, 880.0, 1046.5):
            with self.subTest(freq=freq):
                estimate = detect_pitch(
                    _sine(freq)[SR // 4 : SR // 4 + FRAME],
                    SR,
                    fmin=70,
                    fmax=1800,
                    threshold=0.15,
                )
                self.assertFalse(estimate.silent)
                self.assertAlmostEqual(estimate.freq, freq, delta=max(1.0, freq * 0.01))
                self.assertLess(abs(estimate.cents), 5.0)
                self.assertGreater(estimate.confidence, 0.8)

    def test_guitar_range(self):
        for midi in range(40, 85):
            with self.subTest(midi=midi):
                note = guitar_note(midi, SR, duration=1.2, velocity=0.8, seed=midi)
                # Frame estable, después del ataque.
                frame = note[int(0.12 * SR) : int(0.12 * SR) + FRAME]
                estimate = detect_pitch(frame, SR, fmin=70, fmax=1800, threshold=0.15)
                self.assertFalse(estimate.silent)
                self.assertEqual(estimate.midi, midi)
                self.assertLess(abs(estimate.cents), 20.0)
                self.assertGreater(estimate.confidence, 0.5)

    def test_custom_a4(self):
        # La=442 Hz sigue siendo el mismo MIDI, pero los céntimos se
        # calculan respecto a esa referencia.
        estimate = detect_pitch(
            _sine(442.0)[SR // 4 : SR // 4 + FRAME],
            SR,
            fmin=70,
            fmax=1800,
            threshold=0.15,
            a4=442.0,
        )
        self.assertEqual(estimate.midi, 69)
        self.assertLess(abs(estimate.cents), 5.0)

    def test_silence(self):
        estimate = detect_pitch(np.zeros(FRAME, dtype=np.float64), SR, 70, 1800, 0.15)
        self.assertTrue(estimate.silent)
        self.assertIsNone(estimate.midi)


if __name__ == "__main__":
    unittest.main()