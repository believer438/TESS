"""Connaissance locale TESS — Goma Knowledge Graph (stub)."""

from core.knowledge.local_graph import (
    GomaLocalGraph,
    GraphEdge,
    GraphNode,
    NodeType,
    get_local_graph,
)
from core.knowledge.runtime import build_runtime_knowledge

__all__ = [
    "GomaLocalGraph",
    "GraphEdge",
    "GraphNode",
    "NodeType",
    "get_local_graph",
    "build_runtime_knowledge",
]
