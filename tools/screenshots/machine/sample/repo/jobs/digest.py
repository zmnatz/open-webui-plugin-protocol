"""The mail of the week."""


def digest(sightings):
    return "\n".join(f"{s['owl']}: {s['place']}" for s in sightings)
