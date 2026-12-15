"""Step A5 — prerequisite knowledge graph extraction (spec §5).

Heading tree + parent-chunk summaries → atomic ConceptNodes + directed
prerequisite edges (prereq → target). DAG is validated with NetworkX; any
cycle has its lowest-confidence edge broken deterministically. Topological
sort assigns campaign tiers; each chapter gets a trailing BOSS node.
"""
from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass, field
from typing import Any

import networkx as nx

from app.rag.llm_client import LLMClient

logger = logging.getLogger(__name__)


@dataclass
class ConceptNode:
    id: str
    slug: str
    title_en: str
    title_native: str = ""
    description_simple: str = ""
    node_type: str = "CORE"  # CORE | SIDE_QUEST | BOSS
    tier_level: int = 0
    position_x: float = 0.0
    position_y: float = 0.0
    bloom_level: str = "Understand"
    estimated_minutes: int = 3
    source_refs: list[str] = field(default_factory=list)
    diagram_id: str | None = None
    confidence: float = 1.0


@dataclass
class ConceptEdge:
    source: str
    target: str
    edge_type: str = "PREREQ"  # PREREQ | REMEDIAL_INJECT | BOSS_GATE
    confidence: float = 0.8


@dataclass
class ConceptGraph:
    nodes: dict[str, ConceptNode] = field(default_factory=dict)
    edges: list[ConceptEdge] = field(default_factory=list)

    def to_networkx(self) -> nx.DiGraph:
        g = nx.DiGraph()
        for nid, node in self.nodes.items():
            g.add_node(nid, **node.__dict__)
        for e in self.edges:
            g.add_edge(e.source, e.target, edge_type=e.edge_type, confidence=e.confidence)
        return g

    def one_hop_predecessors(self, concept_id: str) -> list[str]:
        """1-hop prerequisite concept ids (spec §5 Stage B boost)."""
        g = self.to_networkx()
        if concept_id not in g:
            return []
        return list(g.predecessors(concept_id))


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:80] or "concept"


def build_dag_from_sections(
    sections: list[dict[str, Any]],
    *,
    chapter_title: str = "Chapter",
) -> ConceptGraph:
    """Deterministic fallback builder from the heading tree.

    `sections`: [{"path": "12.6 Resistors in Parallel", "chunk_ids": [...]}]
    ordered by document flow. Parent-section → child-section edges form a DAG
    by construction; tier_level = topological depth.
    """
    graph = ConceptGraph()
    nodes_by_path: dict[str, str] = {}

    for idx, section in enumerate(sections):
        path = section.get("path") or f"section-{idx}"
        depth = path.count(" > ") + 1
        nid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"vidyaquest:{chapter_title}:{path}"))
        leaf_title = path.split(" > ")[-1]
        node = ConceptNode(
            id=nid,
            slug=_slugify(leaf_title),
            title_en=leaf_title,
            node_type="CORE",
            bloom_level="Understand",
            source_refs=list(section.get("chunk_ids", [])),
            position_x=float(idx),
            position_y=float(depth),
        )
        graph.nodes[nid] = node
        nodes_by_path[path] = nid

        # edge from nearest ancestor section
        if " > " in path:
            parent_path = path.rsplit(" > ", 1)[0]
            parent_id = nodes_by_path.get(parent_path)
            if parent_id and parent_id != nid:
                graph.edges.append(
                    ConceptEdge(source=parent_id, target=nid, confidence=1.0)
                )

    _finalize(graph, chapter_title)
    return graph


def build_dag_from_llm(concepts_json: dict[str, Any], *, chapter_title: str) -> ConceptGraph:
    """Build a graph from structured LLM output (TIER_HEAVY, Phase 2 online).

    Expected shape:
      {"concepts": [{"id","title","prereqs": [...], "description", "bloom"}],
       "chunk_map": {"concept_id": [chunk_ids]}}
    """
    graph = ConceptGraph()
    chunk_map = concepts_json.get("chunk_map", {}) or {}
    id_map: dict[str, str] = {}

    for c in concepts_json.get("concepts", []):
        raw_id = str(c.get("id") or c.get("title"))
        nid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"vidyaquest:{chapter_title}:{raw_id}"))
        id_map[raw_id] = nid
        graph.nodes[nid] = ConceptNode(
            id=nid,
            slug=_slugify(str(c.get("title", raw_id))),
            title_en=str(c.get("title", raw_id)),
            description_simple=str(c.get("description", "")),
            bloom_level=str(c.get("bloom", "Understand")),
            source_refs=list(chunk_map.get(raw_id, c.get("chunk_ids", []))),
            confidence=float(c.get("confidence", 0.8)),
        )

    for c in concepts_json.get("concepts", []):
        raw_id = str(c.get("id") or c.get("title"))
        target = id_map.get(raw_id)
        for prereq in c.get("prereqs", []):
            source = id_map.get(str(prereq))
            if source and target and source != target:
                graph.edges.append(
                    ConceptEdge(
                        source=source,
                        target=target,
                        confidence=float(c.get("confidence", 0.8)),
                    )
                )

    _finalize(graph, chapter_title)
    return graph


def validate_and_break_cycles(graph: ConceptGraph) -> bool:
    """Return True if the graph was acyclic; otherwise break the lowest-
    confidence edge until it is (spec §5 A5)."""
    g = graph.to_networkx()
    if nx.is_directed_acyclic_graph(g):
        return True
    while not nx.is_directed_acyclic_graph(g):
        try:
            cycle = nx.find_cycle(g)
        except nx.NetworkXNoCycle:
            break
        # cycle: list of (u, v); pick lowest-confidence edge (then last)
        cycle_edges = [(u, v) for u, v in cycle]
        conf = {
            (u, v): float(g.edges[u, v].get("confidence", 0.5)) for u, v in cycle_edges
        }
        victim = min(cycle_edges, key=lambda e: conf[e])
        graph.edges = [
            e for e in graph.edges if not (e.source == victim[0] and e.target == victim[1])
        ]
        g.remove_edge(*victim)
        logger.warning("cycle detected — broke lowest-confidence edge %s", victim)
    return False


def _finalize(graph: ConceptGraph, chapter_title: str) -> None:
    """Validate DAG, assign tiers, append BOSS node (spec §5 A5)."""
    validate_and_break_cycles(graph)

    g = graph.to_networkx()
    try:
        order = list(nx.topological_sort(g))
    except nx.NetworkXUnfeasible:  # pragma: no cover — cycles already broken
        order = list(g.nodes)

    depth: dict[str, int] = {}
    for nid in order:
        preds = list(g.predecessors(nid))
        depth[nid] = 0 if not preds else max(depth[p] for p in preds if p in depth) + 1
        graph.nodes[nid].tier_level = depth[nid]

    # auto-append BOSS node linking the top-tier concepts
    top_tier = max(depth.values(), default=-1)
    top_nodes = [nid for nid, d in depth.items() if d == top_tier]
    if top_nodes:
        boss_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"vidyaquest:{chapter_title}:BOSS"))
        boss = ConceptNode(
            id=boss_id,
            slug="boss",
            title_en=f"{chapter_title} — Feynman Voice Boss Fight",
            node_type="BOSS",
            tier_level=top_tier + 1,
            bloom_level="Create",
            estimated_minutes=5,
        )
        graph.nodes[boss_id] = boss
        for nid in top_nodes:
            graph.edges.append(
                ConceptEdge(source=nid, target=boss_id, edge_type="BOSS_GATE", confidence=1.0)
            )
