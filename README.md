# Topology Responses

Topology Responses is an open, model-independent tree representation and stream extension for the OpenAI Responses API wire format. It defines trees, node-to-item associations, UTF-8 byte spans, DFS projections, and topology SSE events. It does not define or depend on a model runtime.

The normative source included in this repository is the supplied **Topology Responses 1.0 Draft** at [`protocol/Topology-Responses-1.0-Draft.md`](protocol/Topology-Responses-1.0-Draft.md). Implementation choices for underspecified areas are listed in [`docs/ambiguities.md`](docs/ambiguities.md) and do not change wire semantics.

For integration steps and the boundaries of the reference helpers, see the [integration guide](docs/integration.md).

## Repository layout

- `protocol/` — normative protocol source.
- `schemas/` — JSON Schema 2020-12 shapes for the extension; semantic constraints require additional validation.
- `openapi.json` — informative OpenAPI 3.1 integration sketch.
- `src/topology_responses/` — optional, dependency-free Python reference primitives and wire type annotations.
- `tests/` — protocol conformance tests.
- `examples/` — minimal lossless Treeizer and projection example.

## Install

Python 3.10 or newer; runtime has no third-party dependencies.

```sh
python -m pip install .
```

## Quick start

```python
from topology_responses import project, treeize

source = "# Title\n\nA paragraph.\n"
context = treeize(source)
assert context["nodes"][0]["parent_id"] is None

tree = {"id": "tree_1", "nodes": [
    {"id": "n0", "parent_id": None, "item_id": "msg_1"},
    {"id": "n1", "parent_id": "n0", "item_id": "msg_1"},
]}
texts, spans = project(tree, {"n0": "Hello ", "n1": "world"})
assert texts == {"msg_1": "Hello world"}
assert spans == {"n0": [0, 6], "n1": [6, 11]}
```

`project` returns item text in DFS order and spans in UTF-8 bytes. Pass all expected `item_ids` as its third argument to include empty projections.

## Conformance

```sh
python -m pip install -e ".[test]"
python -m unittest discover -s tests -v
```

Tests cover structural invariants, UTF-8 span partitioning, source reconstruction, Item projection, late-child rendering, SSE accumulation, and standard text compatibility events. Schemas validate extension shapes only, not the standard Responses envelope or cross-object constraints. Resolve their relative references locally and use a Draft 2020-12 validator; separately validate the inherited Responses fields and semantic constraints.

## Normative and informative material

The supplied protocol document is the normative source. Its requirements for tree structure, UTF-8 spans, DFS projections and native stream ordering apply to implementations. Standard Responses behavior is inherited from its applicable specification. Schema and type definitions are tools for expressing the draft's wire shapes; on a conflict the source document takes precedence. See [ambiguities](docs/ambiguities.md) for unresolved interpretation questions.

Python algorithms, Treeizer heuristics, buffering, exception classes, examples, and the OpenAPI sketch are informative and optional. A conforming implementation may use any language or algorithm that satisfies the protocol. Treeizer and training data processing are not runtime dependencies of the extension. The draft's preservation and training-record constraints still apply when those facilities are provided.

## Compatibility

The standard Responses envelope, Items, tools, usage, errors, and lifecycle retain their ordinary meanings. The extension adds only the `topology` request/response field and the topology event types described by the source specification. A standard Responses client receives final text projections through the usual text events; live structural insertion requires a topology-aware consumer. Official references: [Responses API](https://developers.openai.com/api/reference/resources/responses/methods/create), [streaming events](https://developers.openai.com/api/reference/resources/responses/streaming-events), [Python SDK Responses resource](https://github.com/openai/openai-python/tree/main/src/openai/resources/responses), and [Node SDK Responses resource](https://github.com/openai/openai-node/tree/main/src/resources/responses).

## Scope

This repository specifies representation and transport behavior. It does not prescribe model architecture, inference, training losses beyond the source specification, authentication, hosting, or a server implementation.

The reference implementation and schemas are a draft. The adapter generates completion events for one completed tree and does not process a complete Responses stream or response envelope. Interruptions and standard lifecycle behavior remain governed by the standard interface and the source draft. Passing the included tests alone does not establish complete protocol conformance.

## License

MIT. See [`LICENSE`](LICENSE).
