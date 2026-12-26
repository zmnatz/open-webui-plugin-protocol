---
name: svelte-flow
description: Draw clear diagrams on an Open-WebUI canvas with manage_canvas, and turn a canvas into Svelte Flow (@xyflow/svelte) code. Use for flowcharts, architecture maps, sequence diagrams, mind maps, tidying a canvas, or any question about Svelte Flow nodes, edges, handles and layout.
access: public
---

# Svelte Flow and Open-WebUI canvases

Open-WebUI draws its canvases with [Svelte Flow](https://svelteflow.dev/). There are two jobs here, and they use different formats:

| Job | Format |
| --- | --- |
| Draw or change a canvas in Open-WebUI | `manage_canvas` operations (this file) |
| Write a Svelte component that shows a flow | Svelte Flow code: read `references/code.md` |

Never put Svelte Flow fields (`position`, `data`, `source`, `target`) in a `manage_canvas` operation. It refuses unknown fields, and then applies none of the operations.

## Work with the user

- **Draw early.** When the request is clear enough to sketch, make a first version and then ask what to change.
- **Look before you change.** `view` a canvas before you edit it or answer about it. People move things between messages. "This" means what they have selected.
- **Edit, don't replace.** Change the elements that need it. Never use `clear`, or delete a canvas, unless the user asks for that.
- **Check your work.** After a large change, take a screenshot and fix what overlaps or can't be read.
- **Say little in the chat.** Write one or two sentences about what you drew and what you assumed. Do not repeat the diagram as text.

If you have no `manage_canvas` tool, say that an admin can turn on Canvas in Admin Settings > Features. Offer a Mermaid diagram in the chat instead.

## Choose the operation

- **A flowchart or a sequence diagram:** one `mermaid` operation. It becomes editable boxes and arrows, already laid out.
- **An architecture map, a mind map or a mix of shapes:** `add_node` and `add_edge`, without `x` and `y`. Open-WebUI places them.
- **A small change:** `update` or `remove` the ids that `view` shows.
- **A messy board:** `layout`, with `direction` `TB` or `LR`. Do not move boxes one at a time.

```json
{"method": "create", "title": "Checkout", "operations": [
  {"action": "add_node", "node": {"id": "web", "text": "Web app", "color": "5"}},
  {"action": "add_node", "node": {"id": "api", "text": "Checkout API"}},
  {"action": "add_node", "node": {"id": "db", "text": "Orders", "shape": "cylinder", "color": "4"}},
  {"action": "add_edge", "edge": {"fromNode": "web", "toNode": "api", "label": "HTTPS"}},
  {"action": "add_edge", "edge": {"fromNode": "api", "toNode": "db"}}
]}
```

Add the nodes before the edges that join them. Give each node a short id of your own, so that you can refer to it later.

## Make it readable

- **One idea per canvas.** Past about 20 boxes, offer a second canvas for the detail.
- **Short text.** A box holds a name, or a few words. A longer explanation goes in the chat or on a `sticky`.
- **Let shapes carry meaning:** `diamond` a decision, `cylinder` a data store, `person` a user, `cloud` something outside the system, `pill` a start or an end, `sticky` a remark.
- **Use color for one thing,** such as who owns a part, and say what it means. Two or three colors are enough. Colors are "1" red, "2" orange, "3" yellow, "4" green, "5" cyan, "6" purple, or a hex color.
- **Label the arrows** that are not obvious, and both ways out of a decision. `dashed: true` suits something asynchronous or optional.
- **Pick one direction.** `TB` for steps and hierarchies, `LR` for pipelines and timelines.
- **Leave out sizes and places.** Boxes fit their text.

To show a group, write a Mermaid `subgraph`: it becomes a group that wraps its boxes.

## Patterns

| The user wants | Draw |
| --- | --- |
| A process | A Mermaid flowchart, `TB`, with a pill at each end |
| Who calls whom, in order | A Mermaid `sequenceDiagram` |
| An architecture | A Mermaid flowchart, `LR`, with a `subgraph` for each zone; then `update` the shapes and colors |
| A mind map | A center node, an edge to each theme with `toEnd: "none"`, then `layout` `LR` |
| A decision | A diamond for each question, with "yes" and "no" on its arrows |
| A review of a board | `view`, then `draw` with `around` to circle what you mean |

## The two vocabularies

What a canvas element is in Svelte Flow, for when you write code from a canvas or explain one:

| Canvas | Svelte Flow |
| --- | --- |
| node `id`, `x`, `y` | `id`, `position: {x, y}` |
| node `text`, `shape`, `color` | your own fields in `data`, drawn by a custom node |
| node `type: "group"` | a node drawn under the others. A canvas group only surrounds its boxes; it is not their `parentId` |
| edge `fromNode`, `toNode` | `source`, `target` |
| edge `fromSide`, `toSide` | `sourceHandle`, `targetHandle`: the ids of handles on that side |
| edge `label` | `label` |
| edge `toEnd: "arrow"` (the default) | `markerEnd: {type: MarkerType.ArrowClosed}` |
| edge `dashed` | `style: "stroke-dasharray: 5 5"` |
| drawings, images, free arrow ends | nothing built in; each needs a custom node |

**Next to a canvas,** people can export the board as a PNG, or as a [JSON Canvas](https://jsoncanvas.org/) file, which uses the canvas names above.
