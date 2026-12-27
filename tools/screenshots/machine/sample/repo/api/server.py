"""The web API."""

from api import sightings

ROUTES = {("GET", "/sightings"): sightings.all, ("POST", "/sightings"): sightings.add}
