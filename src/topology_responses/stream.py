"""SSE wire helpers, topology stream accumulator, and live DFS renderer."""

from __future__ import annotations

import json
from typing import Any, Iterable, Mapping

from .errors import ProtocolError
from .tree import dfs_order, finalize_tree, validate_tree


def encode_sse(event: Mapping[str, Any]) -> str:
    """Serialize one JSON SSE event (data contains the complete event object)."""
    return "data: " + json.dumps(dict(event), ensure_ascii=False, separators=(",", ":")) + "\n\n"


def parse_sse(chunks: Iterable[str]) -> list[dict[str, Any]]:
    """Parse SSE frames from arbitrary text chunks and decode JSON data payloads."""
    buffer = ""
    frames: list[dict[str, Any]] = []
    for chunk in chunks:
        buffer += chunk
        while "\n\n" in buffer or "\r\n\r\n" in buffer:
            pos = buffer.find("\n\n")
            sep = 2
            crlf = buffer.find("\r\n\r\n")
            if crlf >= 0 and (pos < 0 or crlf < pos):
                pos, sep = crlf, 4
            frame, buffer = buffer[:pos], buffer[pos + sep:]
            data_lines = []
            for line in frame.replace("\r\n", "\n").split("\n"):
                if line.startswith("data:"):
                    data_lines.append(line[5:].lstrip(" "))
            if data_lines:
                frames.append(json.loads("\n".join(data_lines)))
    if buffer.strip():
        raise ProtocolError("unterminated SSE frame")
    return frames


class StreamAccumulator:
    """Accumulate native tree events into immutable topology and item text."""

    def __init__(self) -> None:
        self.trees: dict[str, dict[str, Any]] = {}
        self.node_text: dict[str, dict[str, str]] = {}
        self.items: dict[str, dict[str, Any]] = {}
        self.node_items: dict[str, dict[str, str]] = {}
        self.closed: set[str] = set()
        self.item_owners: dict[str, str] = {}
        self.sequence_number = -1

    def apply(self, event: Mapping[str, Any]) -> None:
        kind = event.get("type")
        seq = event.get("sequence_number")
        if type(seq) is not int or seq <= self.sequence_number:
            raise ProtocolError("sequence_number must increase monotonically")
        # Commit sequence numbers only after the event is accepted.
        self._apply(event, kind)
        self.sequence_number = seq

    def _apply(self, event: Mapping[str, Any], kind: Any) -> None:
        if kind == "response.output_item.added":
            item = event.get("item")
            if not isinstance(item, Mapping) or not isinstance(item.get("id"), str):
                raise ProtocolError("output_item.added requires item.id")
            if item["id"] in self.items:
                raise ProtocolError("Output Item ids must be unique in a response")
            self.items[item["id"]] = dict(item)
            return
        if kind == "response.topology.tree.added":
            tree_id = event.get("tree_id")
            if not isinstance(tree_id, str) or tree_id in self.trees:
                raise ProtocolError("tree_id must be a unique string")
            self.trees[tree_id] = {"id": tree_id, "nodes": []}
            self.node_text[tree_id] = {}
            self.node_items[tree_id] = {}
            return
        if not isinstance(kind, str) or not kind.startswith("response.topology."):
            # Standard Responses events are validated by their own schema and
            # pass through without mutating topology state.
            return
        tree_id = event.get("tree_id")
        if tree_id not in self.trees:
            raise ProtocolError("tree event references an unknown tree")
        if tree_id in self.closed:
            raise ProtocolError("tree is already complete")
        tree = self.trees[tree_id]
        if kind == "response.topology.node.added":
            node = event.get("node")
            if not isinstance(node, Mapping):
                raise ProtocolError("node.added requires node")
            node_id, parent_id, item_id = node.get("id"), node.get("parent_id"), node.get("item_id")
            if not isinstance(node_id, str) or any(n["id"] == node_id for n in tree["nodes"]):
                raise ProtocolError("node id must be a unique string within the tree")
            known = {n["id"] for n in tree["nodes"]}
            if (not tree["nodes"] and parent_id is not None) or (tree["nodes"] and parent_id not in known):
                raise ProtocolError("node parent must already exist; first node is root")
            if item_id not in self.items:
                raise ProtocolError("output item must be added before its node")
            item_type = self.items[item_id].get("type")
            if item_type not in ("message", "reasoning"):
                raise ProtocolError("topology nodes require message or reasoning items")
            if item_id in self.item_owners and self.item_owners[item_id] != tree_id:
                raise ProtocolError("Output Items cannot be shared across trees")
            if any(self.items[n["item_id"]].get("type") == item_type and n["item_id"] != item_id
                   for n in tree["nodes"]):
                raise ProtocolError("each tree has at most one item of each type")
            self.item_owners[item_id] = tree_id
            tree["nodes"].append({"id": node_id, "parent_id": parent_id, "item_id": item_id})
            self.node_text[tree_id][node_id] = ""
            self.node_items[tree_id][node_id] = item_id
        elif kind == "response.topology.node.delta":
            node_id, delta = event.get("node_id"), event.get("delta")
            if node_id not in self.node_text[tree_id] or not isinstance(delta, str):
                raise ProtocolError("node.delta requires an open node and string delta")
            if node_id in self._completed_nodes(tree_id):
                raise ProtocolError("node content is immutable after node.done")
            self.node_text[tree_id][node_id] += delta
        elif kind == "response.topology.node.done":
            node_id = event.get("node_id")
            if node_id not in self.node_text[tree_id] or node_id in self._completed_nodes(tree_id):
                raise ProtocolError("node.done requires an incomplete node")
            self._completed_nodes(tree_id).add(node_id)
        elif kind == "response.topology.tree.done":
            if self._completed_nodes(tree_id) != set(self.node_text[tree_id]):
                raise ProtocolError("all nodes must be complete before tree.done")
            final_tree = event.get("tree")
            if not isinstance(final_tree, Mapping):
                raise ProtocolError("tree.done requires final tree")
            if final_tree.get("id") != tree_id:
                raise ProtocolError("tree.done tree id must match tree_id")
            texts = {item_id: "" for item_id in dict.fromkeys(self.node_items[tree_id].values())}
            projections, spans = finalize_tree(tree, self.node_text[tree_id], texts)
            if final_tree.get("nodes") != [dict(n, text_span=spans[n["id"]]) for n in tree["nodes"]]:
                raise ProtocolError("tree.done tree does not match accumulated nodes and final spans")
            validate_tree(final_tree, output=True, items=projections)
            self.trees[tree_id] = dict(final_tree)
            self.closed.add(tree_id)
        else:
            # Standard Responses events are intentionally pass-through here.
            return

    def _completed_nodes(self, tree_id: str) -> set[str]:
        if not hasattr(self, "_done"):
            self._done: dict[str, set[str]] = {}
        return self._done.setdefault(tree_id, set())


class TopologyRenderer:
    """Render the current DFS projection for one Output Item type."""

    def __init__(self, item_type: str) -> None:
        self.item_type = item_type

    def render(self, tree: Mapping[str, Any], node_text: Mapping[str, str],
               item_types: Mapping[str, str]) -> str:
        return "".join(node_text.get(node["id"], "") for node in dfs_order(tree)
                       if item_types.get(node.get("item_id")) == self.item_type)
