import unittest

from api import sightings


class Sightings(unittest.TestCase):
    def test_a_sighting_is_kept(self):
        sightings.add("Barn owl", "The old mill")
        self.assertIn({"owl": "Barn owl", "place": "The old mill"}, sightings.all())
