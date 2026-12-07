# Topology Responses

**Version:** 1.0 Draft  
**Protocol Type:** OpenAI Responses-compatible Tree-native Response Protocol

## 1. Design Principles

Topology Responses represents autoregressively generated content as an ordered tree. The additional structural degree of freedom is selecting the parent of each newly created content node.

The protocol defines the representation and transmission of this structure.

1. Node content follows ordinary autoregressive generation.
2. Each node has exactly one parent, except the root.
3. The model selects the parent, not the sibling position.
4. Node identity, parent and output-item association are immutable after creation; content is append-only until completion.
5. Sibling order follows node creation order.
6. Generation order and DFS readout order are independent.
7. Each Input Message has an independent Context Root.
8. Each Assistant Output Tree has a new Root.
9. Parent references are restricted to the current tree.
10. Final rendering always follows DFS.

## 2. Tree Data Model

### 2.1 Formal Definition

A tree is defined as:

\[
T=(V,P)
\]

where:

- \(V=(v_0,v_1,\ldots,v_{N-1})\) is an ordered node sequence.
- \(P(v_i)\) is the parent of node \(v_i\).

Root:

\[
P(v_0)=\varnothing
\]

Parent constraint:

\[
P(v_i)\in\{v_0,\ldots,v_{i-1}\},
\quad i>0
\]

The relative order of nodes sharing the same parent determines their sibling order.

### 2.2 Node

```json
{
  "id": "n2",
  "parent_id": "n0"
}
```

| Field | Type | Description |
|---|---|---|
| `id` | string | Unique node identifier within the tree |
| `parent_id` | string/null | Parent identifier; null for root |

Node IDs are assigned by the runtime. They are not ordinary generated content.

Input nodes reference source text; output nodes reference an Output Item and its text span (§5.2). Node semantics are inherited from the associated item, not a separate node type.

### 2.3 Tree

```json
{
  "id": "tree_001",
  "nodes": [
    {"id": "n0", "parent_id": null},
    {"id": "n1", "parent_id": "n0"},
    {"id": "n2", "parent_id": "n0"},
    {"id": "n3", "parent_id": "n1"}
  ]
}
```

`nodes` is an ordered array.

- Input Tree: source-preserving DFS preorder.
- Output Tree: actual node creation order.
- Sibling order: relative array order among nodes with the same parent.

### 2.4 Tree Invariants

A valid tree MUST satisfy:

1. Exactly one root exists.
2. The root is the first node.
3. Node IDs are unique.
4. Every non-root parent exists before its child.
5. Every node is reachable from the root.
6. The structure is acyclic.
7. Parent references remain immutable.
8. All parent references belong to the current tree.

### 2.5 DFS Readout

Children are traversed in their relative node-array order.

\[
DFS(v)=Content(v)\Vert
\big\Vert_{c\in Children(v)}DFS(c)
\]

The final text is:

\[
\boxed{Y=DFS(T)}
\]

DFS defines the complete structural readout. Output Item projections preserve the relative DFS order of their own nodes (§5.3).

## 3. Request Protocol

Topology Responses follows the OpenAI Responses API request structure.

### 3.1 Standard Request

The following fields retain their Responses semantics:

| Field | Description |
|---|---|
| `model` | Model identifier |
| `input` | Input messages or text |
| `instructions` | System/developer instructions |
| `tools` | Available tools |
| `tool_choice` | Tool selection policy |
| `parallel_tool_calls` | Parallel tool-call permission |
| `max_output_tokens` | Output token budget |
| `temperature` | Sampling temperature |
| `top_p` | Nucleus sampling |
| `text.format` | Text output format |
| `stream` | Enable SSE |
| `previous_response_id` | Previous response reference |
| `metadata` | Custom request metadata |

### 3.2 Topology Extension

```json
{
  "topology": {
    "version": "1.0",
    "context": {
      "mode": "auto"
    }
  }
}
```

`context.mode`:

- `auto`: automatically construct Context Trees.
- `provided`: use caller-supplied Context Trees.

Each Input Message has an independent Context Root.

## 4. Input Context Tree

### 4.1 Representation

Each Context Tree references its source Input Message.

```json
{
  "topology": {
    "context": {
      "mode": "provided",
      "trees": [
        {
          "input_index": 0,
          "nodes": [
            {
              "id": "c0",
              "parent_id": null,
              "source": {
                "content_index": 0,
                "span": [0, 20]
              }
            },
            {
              "id": "c1",
              "parent_id": "c0",
              "source": {
                "content_index": 0,
                "span": [20, 120]
              }
            }
          ]
        }
      ]
    }
  }
}
```

`source.span` is a half-open UTF-8 byte range:

\[
[start,end)
\]

### 4.2 Treeizer Contract

For each input text content block, its source bytes MUST be partitioned among the corresponding nodes.

- No overlapping source spans.
- No missing source bytes.
- DFS concatenation reconstructs the original text.
- Source order is preserved.
- Every Input Message has its own Context Root.

Formally:

\[
\boxed{
DFSReadout(C_i)=X_i
}
\]

Treeizer:

```python
def treeize(source):
    tree = parse_document_structure(source)

    if not tree.has_useful_hierarchy():
        tree = ordered_chunk_fallback(source)

    assert validate_tree(tree)
    assert dfs_readout(tree) == source

    return tree
```

Treeizer MUST preserve the original text without rewriting, summarizing, or inventing content.

## 5. Response Protocol

### 5.1 Response Envelope

The standard Responses envelope is retained. The following examples show protocol-relevant fields; omitted standard fields retain their Responses schema requirements.

```json
{
  "id": "resp_001",
  "object": "response",
  "status": "in_progress",
  "model": "example-model",
  "output": [],
  "usage": null,
  "topology": {
    "version": "1.0",
    "trees": []
  }
}
```

Standard fields:

- `id`
- `object`
- `created_at`
- `completed_at`
- `status`
- `error`
- `incomplete_details`
- `model`
- `output`
- `usage`
- `metadata`

Response status follows the Responses lifecycle:

```text
queued
in_progress
completed
incomplete
failed
cancelled
```

### 5.2 Output Tree

Each tree-structured assistant output has one Output Tree. Its nodes share one topology and reference standard Output Items:

| Model action | Output Item `type` | Content part `type` |
|---|---|---|
| `<THINK>` | `reasoning` | `reasoning_text` |
| `<OUTPUT>` / `<RAW>` | `message` | `output_text` |

Each tree owns at most one item of each type, and exactly one for each represented category. Items are not shared across trees. A non-thinking tree has only a `message` item. A reasoning-only tree has only a `reasoning` item. Action markers are runtime syntax, not serialized node text.

Each topology-associated item contains exactly one text content part, at `content[0]`. Reasoning text belongs to `content`, not `summary`; `summary` is a standard, independent field.

```json
{
  "output": [
    {
      "id": "rs_001",
      "type": "reasoning",
      "status": "completed",
      "summary": [],
      "content": [
        {
          "type": "reasoning_text",
          "text": "Plan\nCheck A\n"
        }
      ]
    },
    {
      "id": "msg_001",
      "type": "message",
      "role": "assistant",
      "status": "completed",
      "content": [
        {
          "type": "output_text",
          "text": "Section A\nParagraph A1\nSection B\n",
          "annotations": []
        }
      ]
    }
  ],
  "topology": {
    "version": "1.0",
    "trees": [
      {
        "id": "tree_001",
        "nodes": [
          {
            "id": "n0",
            "parent_id": null,
            "item_id": "rs_001",
            "text_span": [
              0,
              5
            ]
          },
          {
            "id": "nA",
            "parent_id": "n0",
            "item_id": "msg_001",
            "text_span": [
              0,
              10
            ]
          },
          {
            "id": "nB",
            "parent_id": "n0",
            "item_id": "msg_001",
            "text_span": [
              23,
              33
            ]
          },
          {
            "id": "nA1",
            "parent_id": "nA",
            "item_id": "rs_001",
            "text_span": [
              5,
              13
            ]
          },
          {
            "id": "nA2",
            "parent_id": "nA1",
            "item_id": "msg_001",
            "text_span": [
              10,
              23
            ]
          }
        ]
      }
    ]
  }
}
```

| Node field | Type | Description |
|---|---|---|
| `item_id` | string | ID of the associated item in `response.output` |
| `text_span` | [integer, integer] | Half-open UTF-8 byte interval in `item.content[0].text` |

- Every output node, including the root, references exactly one associated item.
- Parent references are independent of item membership; cross-item parent-child edges are valid within the same tree.
- `nodes` remains in generation order. Output Items are allocated in first-use order with stable IDs and indices.
- Empty node content is represented by a zero-length span.
- Spans are computed from final per-item DFS projections; they are not generation-time offsets.

### 5.3 DFS Projections

Let \(D(T)=(d_0,\ldots,d_{N-1})\) be the DFS preorder, \(I(v)\) the associated item ID, and \(c(v)\) the node text.

\[
Y_j=\big\Vert_{v\in D(T):\ I(v)=j}c(v)
\]

\[
a(v)=\sum_{u\prec_D v,\ I(u)=I(v)}|c(u)|_{\mathrm{UTF8}},
\qquad b(v)=a(v)+|c(v)|_{\mathrm{UTF8}}
\]

\[
\boxed{\operatorname{text\_span}(v)=[a(v),b(v))}
\]

For each item \(j\), the spans in filtered DFS order MUST partition \(Y_j\) exactly, without gaps or overlaps (empty spans permitted). Both endpoints MUST be UTF-8 character boundaries.

The complete structural readout is:

\[
Y_T=\big\Vert_{v\in D(T)}c(v)
\]

The user-visible readout is the message projection; the reasoning projection contains only reasoning nodes. Neither projection changes the original tree.

```python
def project(tree, items):
    buffers = {item_id: bytearray() for item_id in items}
    spans = {}
    for node in dfs(tree):
        buf = buffers[node.item_id]
        start = len(buf)
        buf.extend(node.content.encode("utf-8"))
        spans[node.id] = [start, len(buf)]
    return {k: v.decode("utf-8") for k, v in buffers.items()}, spans
```

The example generation order is \(n_0,n_A,n_B,n_{A1},n_{A2}\); its DFS order is \(n_0,n_A,n_{A1},n_{A2},n_B\). The message projection is \(n_A,n_{A2},n_B\); the reasoning projection is \(n_0,n_{A1}\).

## 6. Streaming Protocol

Transport uses Server-Sent Events (SSE).

### 6.1 Standard Events

Retain standard Responses event schemas and lifecycle:

```text
response.created
response.in_progress
response.output_item.added
response.content_part.added
response.reasoning_text.delta
response.reasoning_text.done
response.output_text.delta
response.output_text.done
response.content_part.done
response.output_item.done
response.completed
response.failed
response.incomplete
```

Standard text events are append-only and address their item by `item_id`, `output_index` and `content_index` (0 for topology-associated items). Standard content and item completion events carry the final projection.

### 6.2 Tree Events

| Event | Description |
|---|---|
| `response.topology.tree.added` | Output Tree created; identifies `tree_id` |
| `response.topology.node.added` | Node created with immutable parent and item association |
| `response.topology.node.delta` | Node content appended |
| `response.topology.node.done` | Node content completed |
| `response.topology.tree.done` | Tree generation completed; carries final `tree` with spans |

Every event contains a monotonically increasing `sequence_number` across the response stream. Each tree event identifies `tree_id`.

### 6.3 Node Creation

```json
{
  "type": "response.topology.node.added",
  "sequence_number": 10,
  "tree_id": "tree_001",
  "node": {
    "id": "nA1",
    "parent_id": "nA",
    "item_id": "rs_001"
  }
}
```

### 6.4 Token Delta

```json
{
  "type": "response.topology.node.delta",
  "sequence_number": 11,
  "tree_id": "tree_001",
  "node_id": "nA1",
  "delta": "Check A\n"
}
```

### 6.5 Node Completion

```json
{
  "type": "response.topology.node.done",
  "sequence_number": 12,
  "tree_id": "tree_001",
  "node_id": "nA1"
}
```

The node's item association is resolved from `node.added`. Final spans are provided by `tree.done` and the completed response, not by `node.done`.

### 6.6 Streaming Constraints

1. A tree and associated Output Item MUST exist before node creation; emit `tree.added` and the relevant `output_item.added` first.
2. A node and its parent MUST exist before dependent events; root creation has no parent.
3. Delta events append only to an open node; node content is immutable after `node.done`.
4. Parent and item references are immutable; completed nodes may still receive children.
5. Node creation order is the tree's generation order; node events preserve actual generation order.
6. `tree.done` closes node creation and content generation. All nodes MUST be complete on successful tree completion.
7. Standard text events MUST NOT emit generation-order text unless it is also an irrevocable prefix of that item's final DFS projection.
8. Emit standard text/content/item completion only after the corresponding projection is final. All items MUST be finalized before `response.completed`.

### 6.7 Streaming Renderer

```python
def on_node_added(event):
    tree = trees[event.tree_id]
    node = event.node
    assert node.parent_id is None or node.parent_id in tree
    assert node.item_id in output_items
    tree.add(node, content="")
    renderer.update(tree)

def on_node_delta(event):
    tree = trees[event.tree_id]
    tree[event.node_id].content += event.delta
    renderer.update(tree)

def render_dfs(node, item_type):
    if output_items[node.item_id].type == item_type:
        emit(node.content)
    for child in ordered_children(node):
        render_dfs(child, item_type)
```

A topology-aware renderer applies each node event immediately and traverses the same tree in DFS order for either view. Filtering affects emitted content, not traversal. New descendants may insert text before already rendered siblings. Standard text events MUST NOT be applied a second time to the native tree state.

### 6.8 Standard Streaming Projection

Standard Responses text deltas cannot express insertion into existing text. A compatibility adapter MUST buffer uncommitted projection text until its order is final. The minimal implementation buffers all per-item text until `tree.done`; an implementation may emit provably stable prefixes earlier.

```python
def on_tree_done(tree):
    texts, spans = project(tree, tree.items)
    for item_id, text in texts.items():
        prefix = committed_text[item_id]
        assert text.startswith(prefix)
        emit_standard_text_delta(item_id, text[len(prefix):])
        emit_standard_text_done(item_id, text)
        emit_standard_content_part_done(item_id, text)
        emit_standard_output_item_done(item_id, text)
    return spans
```

`emit_standard_*` selects the standard event and payload for the item's type. Emit `content_part.added` before the first standard text event. `tree.done` carries the finalized topology. The compatibility adapter emits only standard events and removes topology extensions when serving a strict standard client.

At completion, the native tree, all final spans, and accumulated standard text projections MUST agree. Interrupted streams may retain a partial tree; incomplete items use the standard incomplete lifecycle and only valid available text spans.

## 7. Tool Calling

Tool calling retains standard Responses semantics.

### 7.1 Function Call

```json
{
  "id": "fc_001",
  "type": "function_call",
  "call_id": "call_001",
  "name": "search",
  "arguments": "{\"query\":\"topology\"}"
}
```

### 7.2 Function Output

```json
{
  "type": "function_call_output",
  "call_id": "call_001",
  "output": "Search results..."
}
```

Tool calls remain independent Output Items.

The standard `call_id` establishes the relationship between a function call and its result.

## 8. Multi-turn Isolation

Each new Assistant Output Tree starts from a new root.

Historical context may be supplied through standard conversation history or separate Context Trees.

For an output tree \(T_k\):

\[
P(v_i)\in T_k
\]

No parent reference may cross:

- Response boundaries.
- Tree boundaries.
- Conversation turns.

The standard `previous_response_id` mechanism retains its ordinary Responses semantics.

## 9. Training Data Contract

The same tree constraints apply to training records.

### 9.1 Training Record

The canonical record uses the same item references and text spans as the response protocol. Node text is recovered from its item before training.

```json
{
  "version": "1.0",
  "input": "Source document...",
  "context_tree": {
    "nodes": [
      {
        "id": "c0",
        "parent_id": null,
        "source": {
          "content_index": 0,
          "span": [
            0,
            18
          ]
        }
      }
    ]
  },
  "output": [
    {
      "id": "msg_001",
      "type": "message",
      "role": "assistant",
      "status": "completed",
      "content": [
        {
          "type": "output_text",
          "text": "Title\nSection A\nParagraph A1\nSection B\n",
          "annotations": []
        }
      ]
    }
  ],
  "target_tree": {
    "id": "tree_001",
    "nodes": [
      {
        "id": "n0",
        "parent_id": null,
        "item_id": "msg_001",
        "text_span": [
          0,
          6
        ]
      },
      {
        "id": "nA",
        "parent_id": "n0",
        "item_id": "msg_001",
        "text_span": [
          6,
          16
        ]
      },
      {
        "id": "nB",
        "parent_id": "n0",
        "item_id": "msg_001",
        "text_span": [
          29,
          39
        ]
      },
      {
        "id": "nA1",
        "parent_id": "nA",
        "item_id": "msg_001",
        "text_span": [
          16,
          29
        ]
      }
    ]
  }
}
```

`target_tree.nodes` is ordered by generation. The training serializer resolves each node's text and ordinary generation action from its associated item. Item IDs and byte offsets are serialization metadata, not prediction targets. Non-thinking data uses only message items; the protocol does not prescribe a reasoning-tree construction strategy.

### 9.2 Supervision

Each newly generated non-root node has two associated targets:

1. Parent selection.
2. Ordinary autoregressive content generation.

For node \(v_i\):

\[
\hat p_i=P(p_i\mid T_{<i},C)
\]

\[
\hat y_{i,t}=P(y_{i,t}\mid y_{i,<t},T_{<i},C,p_i)
\]

The corresponding training objectives are:

\[
\mathcal L_{\mathrm{parent}}
=-\sum_{i>0}\log P(p_i\mid T_{<i},C)
\]

\[
\mathcal L_{\mathrm{content}}
=-\sum_i\sum_t
\log P(y_{i,t}\mid y_{i,<t},T_{<i},C,p_i)
\]

The root has a fixed null parent; its content is supervised normally. Any ordinary reasoning/output action supervision belongs to the base AR generation mechanism. The protocol defines the supervision targets, not the loss weights or model implementation.

Node IDs are runtime/serializer identifiers. The model predicts the parent reference, not arbitrary string IDs.

### 9.3 Training Constraints

- Parent must exist before child creation.
- Each tree has exactly one root.
- Parent selection is the only tree-position decision.
- Sibling order follows creation order.
- Node content is ordinary AR content.
- Filtered DFS reconstructs each target item exactly; full DFS preserves the complete target structure.
- Input Treeizer preserves source content exactly.

## 10. Usage and Errors

### 10.1 Usage

Standard Token Usage fields are retained.

Additional structural statistics may be returned:

```json
{
  "topology": {
    "usage": {
      "input_node_count": 12,
      "output_tree_count": 1,
      "output_node_count": 6,
      "parent_decisions": 5,
      "max_depth": 2
    }
  }
}
```

Structural statistics are independent of Token Usage.

### 10.2 Errors

Use the standard Responses error envelope:

```json
{
  "error": {
    "code": "invalid_parent",
    "message": "Parent node does not exist.",
    "param": "topology.trees.nodes"
  }
}
```

Tree validation errors, request errors, execution failures, cancellation, and incomplete generation MUST be distinguishable.

A failed or interrupted stream SHOULD preserve the last valid accumulated tree state.

## 11. Compatibility

| Capability | Topology Responses |
|---|---|
| Request Envelope | Responses-compatible |
| Response Envelope | Responses-compatible |
| Message / Reasoning Items | Standard semantics |
| Content Parts | Standard semantics |
| Function Calling | Standard semantics |
| Usage / Errors | Standard semantics |
| Tree Metadata | Native extension |
| Node Streaming | Native extension |
| DFS Text Projection | Standard `output_text` / `reasoning_text` |
| Live Tree Rendering | topology-aware client |

A standard Responses client can consume the final message projection and, where supported, the reasoning text. A strict standard client receives the standard-only projection via the compatibility adapter. Native insertion streaming and cross-item topology require a topology-aware client. Compatibility refers to the wire schemas and projections, not universal client support for raw reasoning or custom events.

Standard schema references: [Responses API](https://developers.openai.com/api/reference/resources/responses/methods/create) · [Streaming events](https://developers.openai.com/api/reference/resources/responses/streaming-events).

## 12. Conformance Tests

An implementation MUST verify:

1. Unique node IDs.
2. Exactly one root per tree.
3. Parent-before-child ordering.
4. No cross-tree parent references.
5. Immutable parent relationships.
6. Correct sibling order.
7. Exact Treeizer source reconstruction.
8. Valid item associations; cross-item parent references within a tree remain connected.
9. Exact UTF-8 span partition and DFS projection for each item, including empty spans.
10. Native streaming accumulation equals the final tree and item projections.
11. Live rendering equals filtered DFS readout, including late descendant insertion.
12. Standard text deltas reconstruct each final item without insertion or duplication.
13. Non-thinking trees omit reasoning items; standard Response and Tool Items remain valid.

## 13. Implementation Order

1. JSON Schema and OpenAPI definitions.
2. Tree validation and DFS readout.
3. Treeizer and source reconstruction.
4. SSE event definitions and accumulator.
5. Incremental DFS renderer.
6. OpenAI Responses compatibility adapter.
7. Model runtime integration.
8. Training data validation and export.

**Protocol invariant:**

\[
\boxed{
\text{AR Content Generation}
+
\text{Parent Selection}
\rightarrow
\text{Tree}
\rightarrow
\text{DFS Item Projections}
}
\]

The protocol standardizes the tree structure and its interaction with the Responses ecosystem. Model internals remain implementation-independent.