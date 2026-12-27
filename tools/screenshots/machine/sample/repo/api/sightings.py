"""The sightings that people reported."""

SEEN = []


def add(owl, place):
    SEEN.append({"owl": owl, "place": place})


def all():
    return SEEN
