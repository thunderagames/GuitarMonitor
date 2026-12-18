import unittest

from guitar_core.notes import cents_between, midi_to_hz, note_from_midi, parse_note


class NoteTests(unittest.TestCase):
    def test_midi_to_hz_and_note_names(self):
        note = note_from_midi(69)
        self.assertEqual(note.midi, 69)
        self.assertEqual(note.name, "La4")
        self.assertEqual(note.english, "A4")
        self.assertAlmostEqual(note.freq, 440.0, places=6)

        self.assertAlmostEqual(midi_to_hz(45), 110.0, places=6)
        self.assertAlmostEqual(midi_to_hz(69), 440.0, places=6)

    def test_parse_spanish_english_and_accidentals(self):
        cases = {
            "La2": 45,
            "A2": 45,
            "Sol3": 55,
            "G3": 55,
            "Do#5": 73,
            "C#5": 73,
            "Bb3": 58,
            "A#3": 58,
            "Mi4": 64,
            "E4": 64,
            "Fa#4": 66,
            "F#4": 66,
        }
        for text, midi in cases.items():
            with self.subTest(text=text):
                note = parse_note(text)
                self.assertEqual(note.midi, midi)
                self.assertAlmostEqual(note.freq, midi_to_hz(midi), places=6)

    def test_parse_round_trip(self):
        for midi in (0, 12, 33, 45, 60, 69, 84, 127):
            note = note_from_midi(midi)
            self.assertEqual(parse_note(note.name).midi, midi)
            self.assertEqual(parse_note(note.english).midi, midi)

    def test_cents(self):
        self.assertAlmostEqual(cents_between(midi_to_hz(45), 45), 0.0, places=9)
        sharp = midi_to_hz(45) * (2 ** (10 / 1200))
        self.assertAlmostEqual(cents_between(sharp, 45), 10.0, places=6)
        flat = midi_to_hz(45) * (2 ** (-25 / 1200))
        self.assertAlmostEqual(cents_between(flat, 45), -25.0, places=6)

    def test_invalid_notes(self):
        for text in ("", "La", "X2", "La99", "123"):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    parse_note(text)


if __name__ == "__main__":
    unittest.main()