"""Step A5 tests — prerequisite DAG extraction & validation (spec §5)."""
from __future__ import annotations

import networkx as nx

from app.rag.graph_builder import (
    ConceptEdge,
    ConceptNode,
    build_dag_from_llm,
    build_dag_from_sections,
    validate_and_break_cycles,
)


def _sections():
    return [
        {"path": "12. Electricity", "chunk_ids": ["c1"]},
        {"path": "12. Electricity > 12.5 Ohm's law", "chunk_ids": ["c2", "c3"]},
        {"path": "12. Electricity > 12.6 Resistors in parallel", "chunk_ids": ["c4"]},
        {"path": "12. Electricity > 12.6 Resistors in parallel > 12.6.1 Worked example",
         "chunk_ids": ["c5"]},
    ]


class TestSectionDag:
    def test_dag_is_acyclic(self):
        graph = build_dag_from_sections(_sections(), chapter_title="Ch12")
        g = graph.to_networkx()
        assert nx.is_directed_acyclic_graph(g)

    def test_tiers_assigned_by_depth(self):
        graph = build_dag_from_sections(_sections(), chapter_title="Ch12")
        root = next(n for n in graph.nodes.values() if n.tier_level == 0)
        assert root.title_en == "12. Electricity"
        boss = next(n for n in graph.nodes.values() if n.node_type == "BOSS")
        assert boss.tier_level == max(n.tier_level for n in graph.nodes.values())

    def test_boss_links_top_tier(self):
        graph = build_dag_from_sections(_sections(), chapter_title="Ch12")
        boss = next(n for n in graph.nodes.values() if n.node_type == "BOSS")
        incoming = [e for e in graph.edges if e.target == boss.id]
        assert incoming
        assert all(e.edge_type == "BOSS_GATE" for e in incoming)

    def test_parent_child_edges(self):
        graph = build_dag_from_sections(_sections(), chapter_title="Ch12")
        by_title = {n.title_en: n.id for n in graph.nodes.values()}
        root = by_title["12. Electricity"]
        law = by_title["12.5 Ohm's law"]
        assert any(e.source == root and e.target == law for e in graph.edges)

    def test_chunk_source_refs(self):
        graph = build_dag_from_sections(_sections(), chapter_title="Ch12")
        all_refs = {r for n in graph.nodes.values() for r in n.source_refs}
        assert {"c1", "c2", "c3", "c4", "c5"} <= all_refs

    def test_one_hop_predecessors(self):
        graph = build_dag_from_sections(_sections(), chapter_title="Ch12")
        example = next(
            n for n in graph.nodes.values() if "Worked example" in n.title_en
        )
        preds = graph.one_hop_predecessors(example.id)
        assert len(preds) == 1
        assert "12.6 Resistors in parallel" in [
            graph.nodes[p].title_en for p in preds
        ]


class TestLlmDag:
    def test_build_from_llm_json(self):
        payload = {
            "concepts": [
                {"id": "voltage", "title": "Voltage", "prereqs": [], "bloom": "Remember"},
                {"id": "current", "title": "Current", "prereqs": ["voltage"]},
                {"id": "resistance", "title": "Resistance", "prereqs": ["current"]},
            ],
            "chunk_map": {"resistance": ["c9"]},
        }
        graph = build_dag_from_llm(payload, chapter_title="Ch12")
        assert len(graph.nodes) == 4  # 3 concepts + auto BOSS
        prereq_edges = [e for e in graph.edges if e.edge_type == "PREREQ"]
        boss_edges = [e for e in graph.edges if e.edge_type == "BOSS_GATE"]
        assert len(prereq_edges) == 2
        assert len(boss_edges) == 1
        res = next(n for n in graph.nodes.values() if n.title_en == "Resistance")
        assert res.source_refs == ["c9"]
        assert nx.is_directed_acyclic_graph(graph.to_networkx())


class TestCycleBreaking:
    def test_cycle_broken_deterministically(self):
        from app.rag.graph_builder import ConceptGraph

        graph = ConceptGraph()
        for i in range(3):
            graph.nodes[f"n{i}"] = ConceptNode(
                id=f"n{i}", slug=f"n{i}", title_en=f"N{i}"
            )
        # cycle n0 -> n1 -> n2 -> n0 with one weak edge
        graph.edges = [
            ConceptEdge("n0", "n1", confidence=0.9),
            ConceptEdge("n1", "n2", confidence=0.9),
            ConceptEdge("n2", "n0", confidence=0.2),
        ]
        was_acyclic = validate_and_break_cycles(graph)
        assert was_acyclic is False
        assert nx.is_directed_acyclic_graph(graph.to_networkx())
        # lowest-confidence edge (n2 -> n0) removed
        assert not any(e.source == "n2" and e.target == "n0" for e in graph.edges)

    def test_acyclic_untouched(self):
        graph = build_dag_from_sections(_sections(), chapter_title="Ch12")
        before = len(graph.edges)
        assert validate_and_break_cycles(graph) is True
        assert len(graph.edges) == before
