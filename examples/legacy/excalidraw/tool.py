# The methods the model sees for the chat's drawing. plugin.yaml has `sandbox: true`: Open-WebUI
# installs a stub of this file, which loads in its tool sandbox, and the function runs these
# methods in the server process. The stub copies each docstring and annotation from this source,
# so they are written in full here and use only names from typing.

from typing import Any

from shared import (
    Scene,
    delete_call,
    read_call,
    replace_call,
    show_call,
    upsert_call,
)


class Tools:
    async def show_excalidraw(
        self,
        elements: list[dict[str, Any]] | None = None,
        __chat_id__: str | None = None,
        __model__: dict[str, Any] | None = None,
    ) -> str:
        """
        Show this chat's Excalidraw drawing to the user as a live editor they can
        draw in. Creates it on first use. Call this whenever the user asks for a
        diagram, sketch, whiteboard or drawing, passing the initial elements in
        the same call. The editor opens in the side panel on its own; do not
        paste a link for it, unless the result gives you a block for your reply. Call it once per chat: the panel keeps the
        editor open across later replies, so later changes go through
        upsert_excalidraw_elements and appear in the same editor within about
        two seconds. Call it again only if the user asks to see the drawing.

        Elements use Excalidraw's skeleton format. Every element, arrows included, needs
        a finite numeric "x" and "y"; without them the editor canvas goes blank:
          {"type":"rectangle","id":"a","x":0,"y":0,"width":160,"height":80,"label":{"text":"API"}}
          {"type":"ellipse"|"diamond", ... same fields}
          {"type":"text","x":0,"y":0,"text":"Hello","fontSize":20}
          {"type":"arrow"|"line","x":0,"y":0,"points":[[0,0],[200,0]]}
          Give shapes an "id" so arrows can connect to them; arrow points are relative
          to the arrow's x/y, so put that x/y where the arrow starts:
          {"type":"arrow","x":160,"y":40,"points":[[0,0],[120,0]],"start":{"id":"a"},"end":{"id":"b"},"label":{"text":"calls"}}
        Optional: strokeColor, backgroundColor, fillStyle ("solid"|"hachure"|"cross-hatch"),
        strokeStyle ("solid"|"dashed"|"dotted"), roughness (0 clean, 1 sketchy).
        Layout: ~200px between box columns, ~120px between rows; y grows downward.

        :param elements: Optional elements to add before showing. See the element format above.
        """
        # Open-WebUI runs no filter for an agent's reply, so no outlet adds the editor.
        paste = __chat_id__ if (__model__ or {}).get("agent") else None
        return await Scene.call(__chat_id__, show_call, {"elements": elements, "paste": paste})

    async def read_excalidraw(self, __chat_id__: str | None = None) -> str:
        """
        Read the drawing as the user currently sees it, including their edits.
        Bound text is folded into each shape's `label`; arrows list `start` and
        `end` shape ids. Call this before changing a drawing the user has been
        editing.
        """
        return await Scene.call(__chat_id__, read_call, {})

    async def upsert_excalidraw_elements(
        self, elements: list[dict[str, Any]], __chat_id__: str | None = None
    ) -> str:
        """
        Add elements to the drawing, or update existing ones by id. Elements not
        mentioned are untouched, so the user's work is preserved. Prefer this
        over replace_excalidraw_elements. The open editor updates by itself.

        Elements use Excalidraw's skeleton format. Every element, arrows included, needs
        a finite numeric "x" and "y"; without them the editor canvas goes blank:
          {"type":"rectangle","id":"a","x":0,"y":0,"width":160,"height":80,"label":{"text":"API"}}
          {"type":"ellipse"|"diamond", ... same fields}
          {"type":"text","x":0,"y":0,"text":"Hello","fontSize":20}
          {"type":"arrow"|"line","x":0,"y":0,"points":[[0,0],[200,0]]}
          Give shapes an "id" so arrows can connect to them; arrow points are relative
          to the arrow's x/y, so put that x/y where the arrow starts:
          {"type":"arrow","x":160,"y":40,"points":[[0,0],[120,0]],"start":{"id":"a"},"end":{"id":"b"},"label":{"text":"calls"}}
        Optional: strokeColor, backgroundColor, fillStyle ("solid"|"hachure"|"cross-hatch"),
        strokeStyle ("solid"|"dashed"|"dotted"), roughness (0 clean, 1 sketchy).
        Layout: ~200px between box columns, ~120px between rows; y grows downward.

        :param elements: Elements to add or update. See the element format above.
        """
        return await Scene.call(__chat_id__, upsert_call, {"elements": elements})

    async def replace_excalidraw_elements(
        self, elements: list[dict[str, Any]], __chat_id__: str | None = None
    ) -> str:
        """
        Replace everything in the drawing. This discards the user's edits, so use
        it only to start over.

        Elements use Excalidraw's skeleton format. Every element, arrows included, needs
        a finite numeric "x" and "y"; without them the editor canvas goes blank:
          {"type":"rectangle","id":"a","x":0,"y":0,"width":160,"height":80,"label":{"text":"API"}}
          {"type":"ellipse"|"diamond", ... same fields}
          {"type":"text","x":0,"y":0,"text":"Hello","fontSize":20}
          {"type":"arrow"|"line","x":0,"y":0,"points":[[0,0],[200,0]]}
          Give shapes an "id" so arrows can connect to them; arrow points are relative
          to the arrow's x/y, so put that x/y where the arrow starts:
          {"type":"arrow","x":160,"y":40,"points":[[0,0],[120,0]],"start":{"id":"a"},"end":{"id":"b"},"label":{"text":"calls"}}
        Optional: strokeColor, backgroundColor, fillStyle ("solid"|"hachure"|"cross-hatch"),
        strokeStyle ("solid"|"dashed"|"dotted"), roughness (0 clean, 1 sketchy).
        Layout: ~200px between box columns, ~120px between rows; y grows downward.

        :param elements: The complete new set of elements. See the element format above.
        """
        return await Scene.call(__chat_id__, replace_call, {"elements": elements})

    async def delete_excalidraw_elements(
        self, ids: list[str], __chat_id__: str | None = None
    ) -> str:
        """
        Remove elements from the drawing by id (get ids from read_excalidraw).

        :param ids: Ids of the elements to remove.
        """
        return await Scene.call(__chat_id__, delete_call, {"ids": ids})
