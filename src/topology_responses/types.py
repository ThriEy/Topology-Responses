"""Wire shape annotations for the 1.0 draft; validation remains separate."""

from typing import Dict, List, Literal, Optional, TypedDict, Union


class Source(TypedDict):
    content_index: int
    span: List[int]


class ContextNode(TypedDict):
    id: str
    parent_id: Optional[str]
    source: Source


class ContextTree(TypedDict):
    input_index: int
    nodes: List[ContextNode]


class OutputNode(TypedDict):
    id: str
    parent_id: Optional[str]
    item_id: str
    text_span: List[int]


class OutputTree(TypedDict):
    id: str
    nodes: List[OutputNode]


class AddedNode(TypedDict):
    id: str
    parent_id: Optional[str]
    item_id: str


class TreeAdded(TypedDict):
    type: Literal["response.topology.tree.added"]
    sequence_number: int
    tree_id: str


class NodeAdded(TypedDict):
    type: Literal["response.topology.node.added"]
    sequence_number: int
    tree_id: str
    node: AddedNode


class NodeDelta(TypedDict):
    type: Literal["response.topology.node.delta"]
    sequence_number: int
    tree_id: str
    node_id: str
    delta: str


class NodeDone(TypedDict):
    type: Literal["response.topology.node.done"]
    sequence_number: int
    tree_id: str
    node_id: str


class TreeDone(TypedDict):
    type: Literal["response.topology.tree.done"]
    sequence_number: int
    tree_id: str
    tree: OutputTree


TopologyEvent = Union[TreeAdded, NodeAdded, NodeDelta, NodeDone, TreeDone]


class _ContextRequired(TypedDict):
    mode: Literal["auto", "provided"]


class ContextOptions(_ContextRequired, total=False):
    trees: List[ContextTree]


class RequestTopology(TypedDict):
    version: Literal["1.0"]
    context: ContextOptions


class _ResponseRequired(TypedDict):
    version: Literal["1.0"]


class ResponseTopology(_ResponseRequired, total=False):
    trees: List[OutputTree]
    usage: Dict[str, int]
