"""Stage A tests — parsing, chunking, contextual headers, indexing (spec §5)."""
from __future__ import annotations

from app.rag.ingestion import (
    add_contextual_headers,
    build_chunks,
    estimate_tokens,
    index_chunks,
    ingest_pdf,
    parse_pdf,
)


class TestParsing:
    def test_pages_and_bboxes(self, electricity_pdf):
        elements = parse_pdf(electricity_pdf, title="NCERT Class 10 Science",
                             chapter="Ch. 12 Electricity")
        assert len(elements) > 5
        pages = {e.page_number for e in elements}
        assert pages == {1, 2, 3, 4}  # 1-indexed pages present
        text_elements = [e for e in elements if e.element_type != "figure"]
        for el in text_elements:
            assert len(el.bbox) == 4
            assert all(0.0 <= v <= 1.0 for v in el.bbox), el.bbox
            assert el.bbox[0] <= el.bbox[2] and el.bbox[1] <= el.bbox[3]
            assert el.raw_text.strip()
        assert all(e.doc_id == elements[0].doc_id for e in elements)

    def test_headings_update_section_path(self, electricity_pdf):
        elements = parse_pdf(electricity_pdf, title="T")
        sections = [e.section_path for e in elements if e.section_path]
        assert any("Ohm" in s for s in sections)
        parallel = [e for e in elements if "parallel" in e.section_path.lower()]
        assert parallel, "12.6 Resistors in parallel section must be tracked"

    def test_example_and_equation_classification(self, electricity_pdf):
        elements = parse_pdf(electricity_pdf, title="T")
        types = {e.element_type for e in elements}
        assert "example" in types or "equation" in types

    def test_figure_detected_on_page3(self, electricity_pdf):
        elements = parse_pdf(electricity_pdf, title="T")
        figures = [e for e in elements if e.element_type == "figure"]
        assert figures, "vector V-I graph drawing must be detected as a figure"
        assert all(f.page_number == 3 for f in figures)
        for f in figures:
            assert all(0.0 <= v <= 1.0 for v in f.bbox)


class TestChunking:
    def test_parent_child_structure(self, electricity_pdf):
        elements = parse_pdf(electricity_pdf, title="T")
        parents, children = build_chunks(elements)
        assert len(parents) >= 2, "sections must split into multiple parents"
        assert len(children) >= len(parents)
        assert all(c.chunk_role == "CHILD" for c in children)
        assert all(p.chunk_role == "PARENT" for p in parents)
        parent_ids = {p.chunk_id for p in parents}
        assert all(c.parent_ref in parent_ids for c in children)

    def test_child_token_range(self, electricity_pdf):
        elements = parse_pdf(electricity_pdf, title="T")
        _, children = build_chunks(elements)
        for c in children:
            assert 1 <= c.token_count <= 400, c.token_count

    def test_equations_never_sliced(self, electricity_pdf):
        elements = parse_pdf(electricity_pdf, title="T")
        parents, _ = build_chunks(elements)
        joined = "\n".join(p.raw_text for p in parents)
        assert "1/Rp = 1/R1 + 1/R2" in joined
        # formula must appear whole somewhere (never cut mid-expression)
        assert "V = I R" in joined

    def test_multi_child_section_has_overlap(self, electricity_pdf):
        elements = parse_pdf(electricity_pdf, title="T")
        parents, children = build_chunks(elements)
        big = max(parents, key=lambda p: p.token_count)
        sibs = [c for c in children if c.parent_ref == big.chunk_id]
        if len(sibs) >= 2:
            first, second = sibs[0], sibs[1]
            # overlap: some tail sentence of child1 appears in child2
            tail = first.raw_text[-120:]
            assert any(
                sent.strip() and sent.strip() in second.raw_text
                for sent in tail.split(".")
                if len(sent.strip()) > 20
            )

    def test_token_estimate(self):
        assert estimate_tokens("a" * 400) == 100


class TestContextualHeaders:
    async def test_deterministic_header_without_llm(self, electricity_pdf):
        elements = parse_pdf(electricity_pdf, title="NCERT Class 10 Science",
                             chapter="Ch. 12 Electricity")
        _, children = build_chunks(elements)
        await add_contextual_headers(
            children, title="NCERT Class 10 Science",
            subject="Science", chapter="Ch. 12 Electricity", llm=None,
        )
        for c in children:
            assert c.contextual_header.startswith("[Context: ")
            assert "NCERT Class 10 Science" in c.contextual_header
        # embedded text = header + raw
        assert children[0].embedded_text.startswith("[Context:")

    async def test_llm_header_used_when_available(self, electricity_pdf):
        from app.tests.fake_llm import ScriptedLLM

        elements = parse_pdf(electricity_pdf, title="T")
        _, children = build_chunks(elements)
        llm = ScriptedLLM([{"header": "NCERT Ch12 | parallel resistance example"}])
        await add_contextual_headers(
            children[:2], title="T", subject="Science", chapter="Ch12", llm=llm
        )
        assert children[0].contextual_header == "[Context: NCERT Ch12 | parallel resistance example]"
        assert llm.calls >= 1


class TestIndexing:
    async def test_index_into_store(self, electricity_pdf, in_memory_store, hash_embedder):
        result = await ingest_pdf(
            electricity_pdf,
            embedder=hash_embedder,
            store=in_memory_store,
            title="NCERT Class 10 Science",
            subject="Science",
            chapter="Ch. 12 Electricity",
        )
        assert result.stats["indexed"] == len(result.children)
        assert len(in_memory_store) == len(result.children)

        # payload contract (spec §8.2)
        hits = await in_memory_store.search_dense(
            (await hash_embedder.embed_query("parallel resistance")).dense, top_k=1
        )
        payload = hits[0].payload
        for key in ("doc_id", "parent_id", "page_number", "bbox",
                    "element_type", "text", "section_path"):
            assert key in payload, key
        assert isinstance(payload["page_number"], int)
