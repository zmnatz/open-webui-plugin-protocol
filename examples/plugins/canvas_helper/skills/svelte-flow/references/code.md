# Writing Svelte Flow code

This is for **Svelte Flow 2** (`@xyflow/svelte` 2.x, which needs Svelte 5.25 or newer). Open-WebUI itself has an old version, 0.1.x, with a different API. For code that goes into Open-WebUI's own frontend, follow the code that is there, not this page.

Check anything that is not here in the docs: <https://svelteflow.dev/llms.txt> lists every page. Do not guess a prop from React Flow. The names differ: events are lowercase (`onnodeclick`), and state is bound (`bind:nodes`).

## A flow

```svelte
<script lang="ts">
  import {
    SvelteFlow, Background, Controls, MarkerType, type Edge, type Node
  } from '@xyflow/svelte';
  import '@xyflow/svelte/style.css';
  import BoxNode from './BoxNode.svelte';

  const nodeTypes = { box: BoxNode };

  let nodes = $state.raw<Node[]>([
    { id: 'web', type: 'box', position: { x: 0, y: 0 }, data: { text: 'Web app' } },
    { id: 'db', type: 'box', position: { x: 260, y: 0 }, data: { text: 'Orders', shape: 'cylinder' } }
  ]);
  let edges = $state.raw<Edge[]>([
    {
      id: 'web-db', source: 'web', sourceHandle: 'right', target: 'db', targetHandle: 'left',
      label: 'writes', markerEnd: { type: MarkerType.ArrowClosed }
    }
  ]);
</script>

<div style="height: 600px">
  <SvelteFlow bind:nodes bind:edges {nodeTypes} fitView>
    <Background />
    <Controls />
  </SvelteFlow>
</div>
```

- The element around `<SvelteFlow>` needs a height, or nothing shows.
- Import the stylesheet once.
- Create `nodeTypes` and `edgeTypes` once. Their keys must equal the `type` of the nodes and edges exactly.

## A custom node

```svelte
<!-- BoxNode.svelte -->
<script lang="ts">
  import { Handle, Position, type NodeProps } from '@xyflow/svelte';

  let { data }: NodeProps = $props();
</script>

<div class="box {data.shape ?? 'rectangle'}">{data.text}</div>
<Handle type="target" position={Position.Left} id="left" />
<Handle type="source" position={Position.Right} id="right" />

<style>
  .box { padding: 10px 16px; border: 1px solid currentColor; border-radius: 6px; }
</style>
```

- With more than one handle of a kind, give each its own `id`, and name it in the edge.
- To let one handle both start and end an edge, set `connectionMode={ConnectionMode.Loose}` on `<SvelteFlow>`. Open-WebUI's canvas does this.
- Hide a handle with `opacity: 0`. With `display: none`, Svelte Flow cannot measure it.
- Put the class `nodrag` on an input or a button inside a node.

## Changing it

`$state.raw` sees only assignments. Make new objects:

```ts
nodes = nodes.map((n) => (n.id === 'db' ? { ...n, data: { ...n.data, text: 'Orders v2' } } : n));
nodes = [...nodes, { id: 'q', type: 'box', position: { x: 0, y: 120 }, data: { text: 'Queue' } }];
```

In a component inside `<SvelteFlow>` or `<SvelteFlowProvider>`, use the helpers:

```ts
const { updateNodeData, addNodes, deleteElements, fitView } = useSvelteFlow();
updateNodeData('db', { text: 'Orders v2' });
```

The component that renders `<SvelteFlow>` itself is outside that context. There, `useSvelteFlow()` fails with "Could not find a Svelte Flow context".

## Groups

A child has `parentId`, and its `position` is relative to the parent's top left corner. `extent: 'parent'` keeps it inside a parent that has a size. When you convert a canvas, subtract the group's `x` and `y` from those of each box inside it, and list the parent before its children.

## Layout

Svelte Flow does not lay out a graph. For a tree or a flowchart, use `@dagrejs/dagre`. Dagre gives the center of each node, and Svelte Flow wants the top left corner:

```ts
import dagre from '@dagrejs/dagre';

function layout(nodes: Node[], edges: Edge[], rankdir = 'TB') {
  const graph = new dagre.graphlib.Graph().setDefaultEdgeLabel(() => ({}));
  graph.setGraph({ rankdir });
  const size = (n: Node) => ({ width: n.measured?.width ?? 160, height: n.measured?.height ?? 48 });
  nodes.forEach((n) => graph.setNode(n.id, size(n)));
  edges.forEach((e) => graph.setEdge(e.source, e.target));
  dagre.layout(graph);
  return nodes.map((n) => {
    const { x, y } = graph.node(n.id);
    const { width, height } = size(n);
    return { ...n, position: { x: x - width / 2, y: y - height / 2 } };
  });
}
```

## From a canvas

1. `view` the canvas, and keep its ids.
2. Map each element with the table in SKILL.md. A box without a place is still being laid out: run `layout`, or use the function above.
3. Write one custom node that draws `shape` and `color` from `data`.
4. Say what you left out, such as freehand drawings and comments.
