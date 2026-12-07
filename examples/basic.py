"""Lossless context tree construction and an output DFS projection."""

from topology_responses import project, treeize

text = "# Heading\n\nFirst paragraph.\nSecond paragraph.\n"
context_tree = treeize(text, input_index=0)
print(context_tree)

output_tree = {"id": "tree_0", "nodes": [
    {"id": "n0", "parent_id": None, "item_id": "msg_0"},
    {"id": "n1", "parent_id": "n0", "item_id": "msg_0"},
    {"id": "n2", "parent_id": "n0", "item_id": "msg_0"},
]}
texts, spans = project(output_tree, {"n0": "Answer:\n", "n1": "First.\n", "n2": "Second.\n"})
print(texts["msg_0"])
print(spans)
