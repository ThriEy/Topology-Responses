import json
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from topology_responses import (
    CompatibilityAdapter, ProtocolError, StreamAccumulator, TopologyRenderer,
    TreeValidationError, dfs_order, encode_sse, map_output_items, parse_sse,
    project, treeize, validate_context_tree, validate_output_tree, validate_tree,
    validate_response_topology,
)
from topology_responses.tree import finalize_tree


class TreeConformanceTests(unittest.TestCase):
    def test_unique_ids_single_root_and_parent_before_child(self):
        valid = {"id": "t", "nodes": [
            {"id": "r", "parent_id": None}, {"id": "a", "parent_id": "r"},
        ]}
        validate_tree(valid)
        invalid = [
            {"id": "t", "nodes": [{"id": "r", "parent_id": None}, {"id": "r", "parent_id": "r"}]},
            {"id": "t", "nodes": [{"id": "r", "parent_id": "x"}]},
            {"id": "t", "nodes": [{"id": "r", "parent_id": None}, {"id": "x", "parent_id": None}]},
            {"id": "t", "nodes": [{"id": "r", "parent_id": None}, {"id": "x", "parent_id": "x"}]},
            {"id": "t", "nodes": [{"id": "r"}]},
            {"id": "t", "nodes": [{"id": "r", "parent_id": "x"}, {"id": "x", "parent_id": "r"}]},
        ]
        for tree in invalid:
            with self.subTest(tree=tree), self.assertRaises(TreeValidationError):
                validate_tree(tree)

    def test_dfs_sibling_order_follows_creation_order(self):
        tree = {"id": "t", "nodes": [
            {"id": "r", "parent_id": None}, {"id": "a", "parent_id": "r"},
            {"id": "b", "parent_id": "r"}, {"id": "x", "parent_id": "a"},
            {"id": "c", "parent_id": "r"},
        ]}
        self.assertEqual([n["id"] for n in dfs_order(tree)], ["r", "a", "x", "b", "c"])

    def test_projection_is_filtered_dfs_with_exact_utf8_partition(self):
        tree = {"id": "t", "nodes": [
            {"id": "r", "parent_id": None, "item_id": "reason"},
            {"id": "a", "parent_id": "r", "item_id": "msg"},
            {"id": "b", "parent_id": "r", "item_id": "msg"},
            {"id": "x", "parent_id": "a", "item_id": "reason"},
            {"id": "y", "parent_id": "x", "item_id": "msg"},
        ]}
        text, spans = project(tree, {"r": "思", "a": "A", "b": "C", "x": "考", "y": "B"}, ["reason", "msg", "empty"])
        self.assertEqual(text, {"reason": "思考", "msg": "ABC", "empty": ""})
        self.assertEqual(spans, {"r": [0, 3], "a": [0, 1], "x": [3, 6], "y": [1, 2], "b": [2, 3]})
        validate_tree({"id": "t", "nodes": [dict(n, text_span=spans[n["id"]]) for n in tree["nodes"]]},
                      output=True, items=text)

    def test_zero_length_spans_are_valid_and_contiguous(self):
        tree = {"id": "t", "nodes": [
            {"id": "r", "parent_id": None, "item_id": "m"},
            {"id": "a", "parent_id": "r", "item_id": "m"},
        ]}
        texts, spans = project(tree, {"r": "", "a": "x"})
        self.assertEqual(texts["m"], "x")
        self.assertEqual(spans, {"r": [0, 0], "a": [0, 1]})

    def test_rejects_byte_endpoint_inside_utf8_character(self):
        tree = {"id": "t", "nodes": [{"id": "r", "parent_id": None,
                                        "item_id": "m", "text_span": [0, 1]}]}
        with self.assertRaisesRegex(TreeValidationError, "UTF-8"):
            validate_tree(tree, output=True, items={"m": "é"})

    def test_treeizer_round_trips_unicode_and_markdown_hierarchy(self):
        source = "prefix\n# A\ntext 🌳\n## B\nlast\n"
        tree = treeize(source, chunk_bytes=5)
        raw = source.encode("utf-8")
        rebuilt = b"".join(raw[n["source"]["span"][0]:n["source"]["span"][1]]
                          for n in dfs_order(tree))
        self.assertEqual(rebuilt.decode("utf-8"), source)
        self.assertEqual(tree["nodes"][0]["parent_id"], None)
        heading_nodes = {}
        for node in tree["nodes"]:
            start, end = node["source"]["span"]
            snippet = raw[start:end].decode("utf-8")
            if snippet.startswith("# ") or snippet.startswith("## "):
                heading_nodes[snippet.splitlines()[0]] = node
        self.assertEqual(heading_nodes["## B"]["parent_id"], heading_nodes["# A"]["id"])
        validate_context_tree(tree, {0: source})

    def test_context_tree_rejects_missing_source_bytes(self):
        tree = {"input_index": 0, "nodes": [
            {"id": "r", "parent_id": None, "source": {"content_index": 0, "span": [0, 1]}}
        ]}
        with self.assertRaisesRegex(TreeValidationError, "cover"):
            validate_context_tree(tree, {0: "ab"})

    def test_output_item_mapping_and_filtered_spans_are_strict(self):
        tree = {"id": "t", "nodes": [
            {"id": "r", "parent_id": None, "item_id": "m", "text_span": [0, 1]},
            {"id": "x", "parent_id": "r", "item_id": "m", "text_span": [1, 2]},
        ]}
        items = {"m": {"id": "m", "type": "message", "role": "assistant",
                        "content": [{"type": "output_text", "text": "ab", "annotations": []}]}}
        validate_output_tree(tree, items)
        bad = {"id": "t", "nodes": [dict(tree["nodes"][0], text_span=[0, 0]), tree["nodes"][1]]}
        with self.assertRaises(TreeValidationError):
            validate_output_tree(bad, items)

    def test_response_item_ids_are_unique_per_tree_and_not_shared(self):
        msg = {"id": "m", "type": "message", "role": "assistant",
               "content": [{"type": "output_text", "text": "x", "annotations": []}]}
        tree = {"id": "t", "nodes": [{"id": "r", "parent_id": None,
                                        "item_id": "m", "text_span": [0, 1]}]}
        response = {"output": [msg], "topology": {"version": "1.0", "trees": [tree]}}
        validate_response_topology(response)
        response["topology"]["trees"].append({"id": "t2", "nodes": [
            {"id": "r2", "parent_id": None, "item_id": "m", "text_span": [0, 1]}
        ]})
        with self.assertRaisesRegex(TreeValidationError, "shared"):
            validate_response_topology(response)

    def test_empty_input_has_one_empty_root(self):
        tree = treeize("")
        self.assertEqual(tree["nodes"], [{"id": "c0", "parent_id": None,
                                          "source": {"content_index": 0, "span": [0, 0]}}])


class StreamingConformanceTests(unittest.TestCase):
    def test_live_renderer_handles_late_descendant_insertion(self):
        tree = {"id": "t", "nodes": [
            {"id": "r", "parent_id": None, "item_id": "m"},
            {"id": "a", "parent_id": "r", "item_id": "m"},
            {"id": "b", "parent_id": "r", "item_id": "m"},
            {"id": "x", "parent_id": "a", "item_id": "m"},
        ]}
        renderer = TopologyRenderer("message")
        self.assertEqual(renderer.render({"id": "t", "nodes": tree["nodes"][:3]},
                                         {"r": "R", "a": "A", "b": "B"}, {"m": "message"}), "RAB")
        self.assertEqual(renderer.render(tree, {"r": "R", "a": "A", "b": "B", "x": "X"},
                                         {"m": "message"}), "RAXB")

    def test_accumulator_and_compatibility_projection_agree(self):
        events = [
            {"type": "response.output_item.added", "sequence_number": 0,
             "item": {"id": "msg", "type": "message"}},
            {"type": "response.topology.tree.added", "sequence_number": 1, "tree_id": "t"},
            {"type": "response.topology.node.added", "sequence_number": 2, "tree_id": "t",
             "node": {"id": "r", "parent_id": None, "item_id": "msg"}},
            {"type": "response.topology.node.delta", "sequence_number": 3, "tree_id": "t", "node_id": "r", "delta": "R"},
            {"type": "response.topology.node.added", "sequence_number": 4, "tree_id": "t",
             "node": {"id": "a", "parent_id": "r", "item_id": "msg"}},
            {"type": "response.topology.node.delta", "sequence_number": 5, "tree_id": "t", "node_id": "a", "delta": "A"},
            {"type": "response.topology.node.done", "sequence_number": 6, "tree_id": "t", "node_id": "r"},
            {"type": "response.topology.node.added", "sequence_number": 7, "tree_id": "t",
             "node": {"id": "b", "parent_id": "r", "item_id": "msg"}},
            {"type": "response.topology.node.delta", "sequence_number": 8, "tree_id": "t", "node_id": "b", "delta": "B"},
            {"type": "response.topology.node.done", "sequence_number": 9, "tree_id": "t", "node_id": "a"},
            {"type": "response.topology.node.added", "sequence_number": 10, "tree_id": "t",
             "node": {"id": "x", "parent_id": "a", "item_id": "msg"}},
            {"type": "response.topology.node.delta", "sequence_number": 11, "tree_id": "t", "node_id": "x", "delta": "X"},
            {"type": "response.topology.node.done", "sequence_number": 12, "tree_id": "t", "node_id": "b"},
            {"type": "response.topology.node.done", "sequence_number": 13, "tree_id": "t", "node_id": "x"},
        ]
        tree = {"id": "t", "nodes": [
            {"id": "r", "parent_id": None, "item_id": "msg"},
            {"id": "a", "parent_id": "r", "item_id": "msg"},
            {"id": "b", "parent_id": "r", "item_id": "msg"},
            {"id": "x", "parent_id": "a", "item_id": "msg"},
        ]}
        item = {"id": "msg", "type": "message", "content": [{"type": "output_text", "text": ""}]}
        node_text = {"r": "R", "a": "A", "b": "B", "x": "X"}
        final_text, spans = finalize_tree(tree, node_text, {"msg": item})
        final_tree = {"id": "t", "nodes": [dict(n, text_span=spans[n["id"]]) for n in tree["nodes"]]}
        events.append({"type": "response.topology.tree.done", "sequence_number": 14,
                       "tree_id": "t", "tree": final_tree})
        acc = StreamAccumulator()
        for event in events:
            acc.apply(event)
        self.assertEqual(acc.node_text["t"], node_text)
        self.assertEqual(acc.trees["t"], final_tree)
        adapter_events = CompatibilityAdapter().finalize(tree, node_text, {"msg": item},
                                                           output_indices={"msg": 0}, sequence_start=15)
        deltas = [event["delta"] for event in adapter_events if event["type"] == "response.output_text.delta"]
        self.assertEqual("".join(deltas), final_text["msg"])
        self.assertEqual(final_text["msg"], "RAXB")
        self.assertFalse(any("topology" in e["type"] for e in adapter_events))
        self.assertEqual(adapter_events[0]["part"]["annotations"], [])
        self.assertEqual(next(e for e in adapter_events if e["type"] == "response.output_text.delta")["logprobs"], [])
        self.assertEqual(next(e for e in adapter_events if e["type"] == "response.output_text.done")["logprobs"], [])

    def test_stream_rejects_item_shared_across_trees(self):
        acc = StreamAccumulator()
        events = [
            {"type": "response.output_item.added", "sequence_number": 0, "item": {"id": "m", "type": "message"}},
            {"type": "response.topology.tree.added", "sequence_number": 1, "tree_id": "t1"},
            {"type": "response.topology.tree.added", "sequence_number": 2, "tree_id": "t2"},
            {"type": "response.topology.node.added", "sequence_number": 3, "tree_id": "t1", "node": {"id": "r", "parent_id": None, "item_id": "m"}},
        ]
        for event in events:
            acc.apply(event)
        with self.assertRaisesRegex(ProtocolError, "shared"):
            acc.apply({"type": "response.topology.node.added", "sequence_number": 4, "tree_id": "t2", "node": {"id": "r", "parent_id": None, "item_id": "m"}})

    def test_item_mapping_uses_first_use_order_without_new_wire_fields(self):
        ev = [
            {"type": "response.topology.node.added", "tree_id": "t", "node": {"id": "r", "item_id": "m"}},
            {"type": "response.topology.node.added", "tree_id": "t", "node": {"id": "x", "item_id": "r"}},
            {"type": "response.topology.node.added", "tree_id": "t2", "node": {"id": "y", "item_id": "m2"}},
        ]
        self.assertEqual(map_output_items(ev, {"m": "message", "r": "reasoning", "m2": "message"}),
                         [{"id": "m", "type": "message"}, {"id": "r", "type": "reasoning"},
                          {"id": "m2", "type": "message"}])

    def test_sequence_parent_item_and_lifecycle_checks(self):
        acc = StreamAccumulator()
        acc.apply({"type": "response.created", "sequence_number": 2})
        with self.assertRaises(ProtocolError):
            acc.apply({"type": "response.topology.tree.added", "tree_id": "t", "sequence_number": 1})
        acc.apply({"type": "response.output_item.added", "sequence_number": 3, "item": {"id": "m", "type": "message"}})
        acc.apply({"type": "response.topology.tree.added", "sequence_number": 4, "tree_id": "t"})
        with self.assertRaises(ProtocolError):
            acc.apply({"type": "response.topology.node.added", "sequence_number": 5, "tree_id": "t",
                       "node": {"id": "r", "parent_id": "missing", "item_id": "m"}})

    def test_sse_round_trip_across_chunk_boundaries(self):
        event = {"type": "response.topology.node.delta", "sequence_number": 7,
                 "tree_id": "t", "node_id": "n", "delta": "🌳\n"}
        encoded = encode_sse(event)
        chunks = [encoded[:4], encoded[4:21], encoded[21:]]
        self.assertEqual(parse_sse(chunks), [event])


class ArtifactTests(unittest.TestCase):
    def test_json_artifacts_parse_and_openapi_refs_exist(self):
        root = Path(__file__).parents[1]
        for path in list((root / "schemas").glob("*.json")) + [root / "openapi.json"]:
            json.loads(path.read_text(encoding="utf-8"))
        topology = json.loads((root / "schemas" / "topology.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(topology["$defs"]["extension"]["properties"]["version"]["const"], "1.0")

    def test_json_schemas_are_valid_and_enforce_topology_fields(self):
        from jsonschema import Draft202012Validator
        from referencing import Registry, Resource

        root = Path(__file__).parents[1]
        resources = []
        loaded = {}
        for path in (root / "schemas").glob("*.schema.json"):
            schema = json.loads(path.read_text(encoding="utf-8"))
            Draft202012Validator.check_schema(schema)
            loaded[path.name] = schema
            resources.append((schema["$id"], Resource.from_contents(schema)))
        registry = Registry().with_resources(resources)
        request_validator = Draft202012Validator(loaded["request.schema.json"], registry=registry)
        request_validator.validate({"model": "example", "input": "hi", "topology": {
            "version": "1.0", "context": {"mode": "auto"}}})
        request_validator.validate({"model": None, "topology": {
            "version": "1.0", "context": {"mode": "auto", "trees": []}}})
        request_validator.validate({"topology": {"version": "1.0", "context": {
            "mode": "provided", "trees": [treeize("文本", input_index=0)]}}})
        event_validator = Draft202012Validator(loaded["events.schema.json"], registry=registry)
        event_validator.validate({"type": "response.topology.node.delta", "sequence_number": 1,
                                  "tree_id": "t", "node_id": "n", "delta": "x"})
        with self.assertRaises(Exception):
            event_validator.validate({"type": "response.topology.node.delta", "sequence_number": 1,
                                      "tree_id": "t", "node_id": "n", "delta": "x", "extra": True})


if __name__ == "__main__":
    unittest.main()
