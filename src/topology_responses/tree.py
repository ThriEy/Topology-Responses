"""Tree validation, DFS readout, byte spans, and a lossless default Treeizer."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Iterable, Mapping

from .errors import TreeValidationError


def validate_tree(tree: Mapping[str, Any], *, output: bool = False,
                  items: Mapping[str, Any] | None = None) -> None:
    """Validate node order, identity, reachability, and optional output spans.

    A tree uses the wire dictionaries defined by the protocol. Raises
    :class:`TreeValidationError` with the first discovered violation.
    """
    if not isinstance(tree, Mapping) or not isinstance(tree.get("nodes"), list):
        raise TreeValidationError("tree.nodes must be an array")
    nodes = tree["nodes"]
    if not nodes:
        raise TreeValidationError("a tree must contain exactly one root")
    ids: dict[str, int] = {}
    for i, node in enumerate(nodes):
        if not isinstance(node, Mapping) or not isinstance(node.get("id"), str):
            raise TreeValidationError(f"nodes[{i}].id must be a string")
        node_id = node["id"]
        if node_id in ids:
            raise TreeValidationError(f"duplicate node id: {node_id}")
        if i == 0:
            if "parent_id" not in node or node["parent_id"] is not None:
                raise TreeValidationError("the first node must be the root")
        else:
            parent = node.get("parent_id")
            if not isinstance(parent, str) or parent not in ids:
                raise TreeValidationError(f"parent {parent!r} must precede node {node_id!r}")
        ids[node_id] = i
    if sum(node.get("parent_id") is None for node in nodes) != 1:
        raise TreeValidationError("a tree must contain exactly one root")
    if output:
        if items is None:
            raise TreeValidationError("output validation requires item text mapping")
        for node in nodes:
            item_id = node.get("item_id")
            span = node.get("text_span")
            if item_id not in items:
                raise TreeValidationError(f"unknown output item: {item_id!r}")
            if (not isinstance(span, list) or len(span) != 2 or
                    any(type(x) is not int or x < 0 for x in span) or span[0] > span[1]):
                raise TreeValidationError(f"invalid text_span on node {node['id']!r}")
            text = _item_text(items[item_id])
            raw = text.encode("utf-8")
            if span[1] > len(raw):
                raise TreeValidationError(f"text_span exceeds item text on node {node['id']!r}")
            try:
                raw[:span[0]].decode("utf-8")
                raw[:span[1]].decode("utf-8")
            except UnicodeDecodeError as exc:
                raise TreeValidationError("text_span endpoint is not a UTF-8 boundary") from exc


def dfs_order(tree: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """Return nodes in preorder DFS, preserving node-array sibling order."""
    validate_tree(tree)
    children: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    root = tree["nodes"][0]
    for node in tree["nodes"][1:]:
        children[node["parent_id"]].append(node)
    ordered: list[Mapping[str, Any]] = []
    stack = [root]
    while stack:
        node = stack.pop()
        ordered.append(node)
        stack.extend(reversed(children.get(node["id"], [])))
    return ordered


def project(tree: Mapping[str, Any], node_text: Mapping[str, str],
            item_ids: Iterable[str] | None = None) -> tuple[dict[str, str], dict[str, list[int]]]:
    """Build filtered DFS item projections and UTF-8 byte spans."""
    ordered = dfs_order(tree)
    ids = list(item_ids) if item_ids is not None else list(dict.fromkeys(
        n["item_id"] for n in ordered
    ))
    buffers = {item_id: bytearray() for item_id in ids}
    spans: dict[str, list[int]] = {}
    for node in ordered:
        item_id = node.get("item_id")
        if item_id not in buffers:
            raise TreeValidationError(f"unknown output item: {item_id!r}")
        content = node_text.get(node["id"])
        if not isinstance(content, str):
            raise TreeValidationError(f"missing text for node {node['id']!r}")
        data = content.encode("utf-8")
        start = len(buffers[item_id])
        buffers[item_id].extend(data)
        spans[node["id"]] = [start, len(buffers[item_id])]
    return {key: bytes(value).decode("utf-8") for key, value in buffers.items()}, spans


def finalize_tree(tree: Mapping[str, Any], node_text: Mapping[str, str],
                  items: Mapping[str, Any]) -> tuple[dict[str, str], dict[str, list[int]]]:
    """Return final item projections and spans without mutating the input tree."""
    texts, spans = project(tree, node_text, items.keys())
    result = dict(tree)
    result["nodes"] = [dict(node, text_span=spans[node["id"]]) for node in tree["nodes"]]
    validate_tree(result, output=True, items=texts)
    return texts, spans


def validate_context_tree(tree: Mapping[str, Any],
                          source_contents: Mapping[int, str]) -> None:
    """Validate Context Tree source ranges and exact per-content DFS coverage."""
    validate_tree(tree)
    for node in tree["nodes"]:
        source = node.get("source")
        if not isinstance(source, Mapping):
            raise TreeValidationError(f"context node {node['id']!r} requires source")
        index, span = source.get("content_index"), source.get("span")
        if type(index) is not int or index not in source_contents:
            raise TreeValidationError(f"unknown source content index: {index!r}")
        raw = source_contents[index].encode("utf-8")
        if (not isinstance(span, list) or len(span) != 2 or
                any(type(x) is not int or x < 0 for x in span) or
                span[0] > span[1] or span[1] > len(raw)):
            raise TreeValidationError(f"invalid source span on node {node['id']!r}")
        try:
            raw[:span[0]].decode("utf-8")
            raw[:span[1]].decode("utf-8")
        except UnicodeDecodeError as exc:
            raise TreeValidationError("source span endpoint is not a UTF-8 boundary") from exc
    ordered = dfs_order(tree)
    for index, content in source_contents.items():
        parts = [node["source"]["span"] for node in ordered
                 if node["source"]["content_index"] == index]
        cursor = 0
        for start, end in parts:
            if start != cursor:
                raise TreeValidationError(f"source spans for content {index} have a gap or overlap")
            cursor = end
        if cursor != len(content.encode("utf-8")):
            raise TreeValidationError(f"source spans do not cover content {index} exactly")
        raw = content.encode("utf-8")
        if b"".join(raw[start:end] for start, end in parts) != raw:
            raise TreeValidationError(f"DFS does not reconstruct source content {index}")


def validate_output_tree(tree: Mapping[str, Any], items: Mapping[str, Any]) -> None:
    """Validate Output Tree item kinds, content shapes, and exact DFS spans."""
    validate_tree(tree)
    used = {node["item_id"] for node in tree["nodes"]}
    if not used.issubset(items):
        raise TreeValidationError(f"unknown output item(s): {sorted(used - set(items))!r}")
    item_texts = {key: _item_text(items[key]) for key in used}
    validate_tree(tree, output=True, items=item_texts)
    types: dict[str, str] = {}
    for item_id in used:
        item = items[item_id]
        if not isinstance(item, Mapping) or item.get("type") not in ("message", "reasoning"):
            raise TreeValidationError(f"unsupported topology Output Item: {item_id!r}")
        item_type = item["type"]
        if item_type in types.values():
            raise TreeValidationError(f"tree has more than one {item_type} Output Item")
        types[item_id] = item_type
        content = item.get("content")
        expected_part = "output_text" if item_type == "message" else "reasoning_text"
        if (not isinstance(content, list) or len(content) != 1 or
                not isinstance(content[0], Mapping) or content[0].get("type") != expected_part):
            raise TreeValidationError(f"{item_type} item must contain exactly one {expected_part} part")
        if item_type == "message" and item.get("role") != "assistant":
            raise TreeValidationError("topology message item role must be assistant")
    offsets = {item_id: 0 for item_id in used}
    for node in dfs_order(tree):
        item_id = node["item_id"]
        start, end = node["text_span"]
        # Exact filtered DFS partition: each range begins where the prior one ended.
        if start != offsets[item_id]:
            raise TreeValidationError(f"text spans do not partition item {item_id!r} in DFS order")
        offsets[item_id] = end
    for item_id, text in item_texts.items():
        if offsets[item_id] != len(text.encode("utf-8")):
            raise TreeValidationError(f"text spans do not cover item {item_id!r} exactly")


def validate_response_topology(response: Mapping[str, Any]) -> None:
    """Validate response-level tree/item references and cross-tree isolation."""
    topology = response.get("topology")
    if not isinstance(topology, Mapping) or not isinstance(topology.get("trees"), list):
        raise TreeValidationError("response.topology.trees must be an array")
    output = response.get("output")
    if not isinstance(output, list):
        raise TreeValidationError("response.output must be an array")
    items: dict[str, Any] = {}
    for item in output:
        if isinstance(item, Mapping) and isinstance(item.get("id"), str):
            if item["id"] in items:
                raise TreeValidationError(f"duplicate Output Item id: {item['id']!r}")
            items[item["id"]] = item
    associated: set[str] = set()
    tree_ids: set[str] = set()
    for tree in topology["trees"]:
        tree_id = tree.get("id") if isinstance(tree, Mapping) else None
        if not isinstance(tree_id, str) or tree_id in tree_ids:
            raise TreeValidationError("output tree ids must be unique strings")
        tree_ids.add(tree_id)
        validate_tree(tree)
        used = {node.get("item_id") for node in tree["nodes"]}
        overlap = used & associated
        if overlap:
            raise TreeValidationError(f"Output Items cannot be shared across trees: {sorted(overlap)!r}")
        validate_output_tree(tree, items)
        associated.update(used)


def treeize(source: str, *, input_index: int = 0, content_index: int = 0,
            chunk_bytes: int = 1024) -> dict[str, Any]:
    """Create a lossless input Context Tree.

    Markdown heading lines become hierarchy markers. Other source is grouped
    into ordered chunks no larger than ``chunk_bytes`` where UTF-8 boundaries
    permit. This heuristic is replaceable; every source byte remains present.
    """
    if not isinstance(source, str):
        raise TypeError("source must be str")
    if chunk_bytes < 1:
        raise ValueError("chunk_bytes must be positive")
    raw = source.encode("utf-8")
    nodes: list[dict[str, Any]] = [{"id": "c0", "parent_id": None,
                                    "source": {"content_index": content_index, "span": [0, 0]}}]
    spans: list[tuple[int, int, str | None]] = []
    offset = 0
    for line in source.splitlines(keepends=True):
        b = line.encode("utf-8")
        heading = re.match(r"^(#{1,6})\s+", line)
        spans.append((offset, offset + len(b), str(len(heading.group(1))) if heading else None))
        offset += len(b)
    if offset < len(raw):
        spans.append((offset, len(raw), None))
    stack: list[tuple[int, str]] = [(0, "c0")]
    i = 0
    while i < len(spans):
        start, end, level = spans[i]
        if end - start > chunk_bytes and level is None:
            # Split only at Unicode character boundaries.
            piece_start = start
            while piece_start < end:
                piece_end = min(piece_start + chunk_bytes, end)
                while piece_end < end and (raw[piece_end] & 0xC0) == 0x80:
                    piece_end -= 1
                if piece_end == piece_start:
                    piece_end = min(piece_start + 4, end)
                    while piece_end < end and (raw[piece_end] & 0xC0) == 0x80:
                        piece_end += 1
                _append_source_node(nodes, piece_start, piece_end, stack[-1][1], content_index)
                piece_start = piece_end
            i += 1
            continue
        if level is not None:
            depth = int(level)
            while len(stack) > 1 and stack[-1][0] >= depth:
                stack.pop()
            parent = stack[-1][1]
            node_id = f"c{len(nodes)}"
            nodes.append({"id": node_id, "parent_id": parent,
                          "source": {"content_index": content_index, "span": [start, end]}})
            stack.append((depth, node_id))
        else:
            _append_source_node(nodes, start, end, stack[-1][1], content_index)
        i += 1
    tree = {"input_index": input_index, "nodes": nodes}
    validate_tree(tree)
    readout = b"".join(raw[n["source"]["span"][0]:n["source"]["span"][1]] for n in dfs_order(tree))
    if readout != raw:
        raise TreeValidationError("Treeizer did not reconstruct source exactly")
    return tree


def _append_source_node(nodes: list[dict[str, Any]], start: int, end: int,
                        parent_id: str, content_index: int) -> None:
    node_id = f"c{len(nodes)}"
    nodes.append({"id": node_id, "parent_id": parent_id,
                  "source": {"content_index": content_index, "span": [start, end]}})


def _item_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, Mapping):
        if "text" in value:
            return value["text"]
        return value["content"][0]["text"]
    raise TreeValidationError("item text must be a string or Responses item")
