# Tab Middle Close: an Event function that does nothing on the server.
#
# The page-side code is assets/loader.js, published into the Shared Assets Protocol by
# `class Event(PluginAssets)` (the assets library). There are no valves and no handlers: this class
# exists so the plugin has a function to install, and so its script is served and withdrawn with it.

from owpp.lib import PluginAssets


class Event(PluginAssets):
    """Does nothing itself: this function publishes the plugin's assets/ files."""
