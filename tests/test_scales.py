import unittest

from guitar_core.scales import interval_for_note


class ScaleTests(unittest.TestCase):
    def test_chromatic_degree_counts_octaves(self):
        data = interval_for_note("chromatic", 60, 72)
        self.assertTrue(data["in_scale"])
        self.assertEqual(data["degree"], 12)
        self.assertEqual(data["semitones"], 0)
        self.assertEqual(data["octave_offset"], 1)
        self.assertEqual(data["note"], "Do5")

    def test_major_degree_and_out_of_scale(self):
        data = interval_for_note("major", 60, 64)
        self.assertTrue(data["in_scale"])
        self.assertEqual(data["degree"], 2)
        self.assertEqual(data["semitones"], 4)

        outside = interval_for_note("major", 60, 66)
        self.assertFalse(outside["in_scale"])
        self.assertIsNone(outside["degree"])
        self.assertEqual(outside["nearest_note"], "Fa4")

    def test_invalid_scale(self):
        with self.assertRaises(ValueError):
            interval_for_note("nope", 60, 64)


if __name__ == "__main__":
    unittest.main()