# Plugin identity library (docs/libraries.md). Every bundle gets it, and it derives the
# module's identity once when the bundle loads. Open-WebUI names a function module
# "function_<id>" and a tool module "tool_<id>"; newer versions add "_<32 hex>".

import re as _re

# Keep in step with the vendored protocol files' ASSET_KEY and RELOAD_FUNCTION_ID.
_IDENTITY = _re.fullmatch(r"(function|tool)_(.+?)(?:_[0-9a-f]{32})?", __name__)

# "function", "tool", or None outside Open-WebUI (such as in owpp's own process).
PLUGIN_KIND = _IDENTITY.group(1) if _IDENTITY else None
# The function or tool id, or None when the module is not a bundle of either.
PLUGIN_ID = _IDENTITY.group(2) if _IDENTITY else None
# The function id when this bundle is a function, else None.
PLUGIN_FUNCTION_ID = PLUGIN_ID if PLUGIN_KIND == "function" else None
# The tool id when this bundle is a tool, else None.
PLUGIN_TOOL_ID = PLUGIN_ID if PLUGIN_KIND == "tool" else None

# end plugin identity library
