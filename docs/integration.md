# Integration guide (informative)

The normative requirements are in [Topology Responses 1.0 Draft](../protocol/Topology-Responses-1.0-Draft.md). This guide illustrates one integration and does not define new protocol requirements.

## Validate an extension

1. Validate ordinary Responses fields using the applicable Responses API definitions. Apply `schemas/request.schema.json` or `schemas/response.schema.json` to validate the `topology` field when present. Resolve the relative schema references using a local schema registry or equivalent mechanism.
2. Validate relationships that JSON Schema cannot express: node IDs, parent-before-child order, local parents, per-tree item ownership, DFS ordering and UTF-8 byte spans. The optional Python functions `validate_tree`, `validate_context_tree`, `validate_output_tree`, and `validate_response_topology` provide reference checks.
3. For a provided context, compare each supplied text block with its DFS source ranges. For an output tree, associate node item IDs with the existing Responses Output Items and validate each item's filtered DFS span partition.

The reference validators check the data passed to them. They cannot decide whether a caller omitted an entire input message or whether external Responses fields meet the standard schema. Consult [ambiguities](ambiguities.md) for open questions.

## Process a native stream

Parse SSE according to the transport specification. Dispatch the standard events according to Responses semantics and dispatch the five topology event types using `schemas/events.schema.json`. Keep sequence numbers in response order. The reference `StreamAccumulator` shows one successful-tree accumulation strategy, and `TopologyRenderer` computes a filtered live DFS view. A late descendant may insert text before a previously visible sibling; replace or update the displayed view accordingly. Do not apply standard text deltas to the same native node content a second time.

For standard clients, the draft permits buffering until a projection is final. `CompatibilityAdapter.finalize` demonstrates generating text and completion events for one finalized tree; the caller is responsible for the surrounding standard event lifecycle and stripping topology extensions. No failure or interruption policy is defined by this helper.

## Optional Treeizer

`treeize(source, input_index=0, content_index=0)` returns a provided-context tree for one text block, including its input index. It uses Markdown headings and a chunk fallback as a replaceable reference heuristic. For multiple blocks or messages, construct a context tree per input message and validate all referenced source ranges. A different implementation may use any hierarchy satisfying source preservation and the draft's tree constraints.
