import unittest

from ai.plate.normalize import is_valid_plate, make_plate_key
from ai.plate.ocr import join_lines
from ai.plate.voter import PlateVoter


def box(x, y):
    return [[x, y], [x + 50, y], [x + 50, y + 20], [x, y + 20]]


class PlateTests(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(make_plate_key("30a-123.45"), "30A12345")
        self.assertEqual(make_plate_key("29-H1 123.45"), "29H112345")
        self.assertEqual(make_plate_key("3OA-I23.4S"), "30A12345")
        self.assertTrue(is_valid_plate("30LD1234"))
        self.assertFalse(is_valid_plate("ABC"))

    def test_two_lines(self):
        results = [(box(5, 40), "123.45", 0.8), (box(60, 2), "H1", 0.9), (box(0, 0), "29", 1.0)]
        self.assertEqual(join_lines(results)[0], "29H1123.45")

    def test_voter(self):
        voter = PlateVoter(min_votes=3, cooldown=30)
        out = [voter.add("30A12345", now=i) for i in range(6)]
        self.assertEqual(out, [None, None, "30A12345", None, None, None])


if __name__ == "__main__":
    unittest.main()
