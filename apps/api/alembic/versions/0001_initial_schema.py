"""initial VidyaQuest schema — all 14 tables (spec §8.1)

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-10
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UUID = postgresql.UUID(as_uuid=True)
JSONB = postgresql.JSONB(astext_type=sa.Text())
NOW = sa.text("now()")

def ts(name: str = "created_at", *, onupdate: bool = False) -> sa.Column:
    if onupdate:
        return sa.Column(
            name,
            sa.DateTime(timezone=True),
            server_default=NOW,
            onupdate=NOW,
            nullable=False,
        )
    return sa.Column(name, sa.DateTime(timezone=True), server_default=NOW, nullable=False)


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("display_name", sa.String(255)),
        sa.Column("native_lang", sa.String(16), nullable=False, server_default="ta"),
        sa.Column("target_lang", sa.String(16), nullable=False, server_default="en"),
        sa.Column("code_mix_native_pct", sa.Integer, nullable=False, server_default="70"),
        sa.Column("preferred_modality", sa.String(32), nullable=False, server_default="TEXT"),
        sa.Column("chunk_level", sa.String(16), nullable=False, server_default="STANDARD"),
        sa.Column("baseline_wpm", sa.Integer, nullable=False, server_default="140"),
        sa.Column("accessibility_prefs", JSONB, nullable=False, server_default="{}"),
        sa.Column("xp_total", sa.Integer, nullable=False, server_default="0"),
        sa.Column("streak_days", sa.Integer, nullable=False, server_default="0"),
        sa.Column("level", sa.Integer, nullable=False, server_default="1"),
        ts("created_at"),
        ts("updated_at", onupdate=True),
    )

    op.create_table(
        "documents",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column("subject", sa.String(255)),
        sa.Column("chapter", sa.String(255)),
        sa.Column("source_type", sa.String(32), nullable=False, server_default="USER_PDF"),
        sa.Column("file_path", sa.Text),
        sa.Column("page_count", sa.Integer),
        sa.Column("parse_status", sa.String(16), nullable=False, server_default="QUEUED"),
        sa.Column("parse_stats", JSONB, nullable=False, server_default="{}"),
        ts(),
    )

    op.create_table(
        "document_chunks",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "doc_id", UUID,
            sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "parent_id", UUID,
            sa.ForeignKey("document_chunks.id", ondelete="CASCADE"),
        ),
        sa.Column("chunk_role", sa.String(16), nullable=False),
        sa.Column("section_path", sa.Text),
        sa.Column("page_number", sa.Integer),
        sa.Column("bbox", JSONB),
        sa.Column("element_type", sa.String(16), nullable=False, server_default="text"),
        sa.Column("raw_text", sa.Text, nullable=False),
        sa.Column("contextual_header", sa.Text),
        sa.Column("concept_id", UUID),
        sa.Column("token_count", sa.Integer),
        sa.Column("qdrant_point_id", sa.String(64)),
        ts(),
    )
    op.create_index("ix_document_chunks_doc", "document_chunks", ["doc_id"])
    op.create_index("ix_document_chunks_parent", "document_chunks", ["parent_id"])
    op.create_index("ix_document_chunks_concept", "document_chunks", ["concept_id"])

    op.create_table(
        "diagrams",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "doc_id", UUID,
            sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("page_number", sa.Integer),
        sa.Column("bbox", JSONB),
        sa.Column("image_path", sa.Text),
        sa.Column("diagram_type", sa.String(32), nullable=False),
        sa.Column("technical_caption", sa.Text),
        sa.Column("spatial_graph", JSONB, nullable=False, server_default="{}"),
        ts(),
    )

    op.create_table(
        "campaigns",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "user_id", UUID,
            sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column("goal_text", sa.Text, nullable=False),
        sa.Column(
            "doc_id", UUID,
            sa.ForeignKey("documents.id", ondelete="SET NULL"),
        ),
        sa.Column("target_days", sa.Integer, nullable=False, server_default="14"),
        sa.Column("native_lang", sa.String(16), nullable=False, server_default="ta"),
        sa.Column("status", sa.String(16), nullable=False, server_default="ACTIVE"),
        ts("created_at"),
        ts("updated_at", onupdate=True),
    )
    op.create_index("ix_campaigns_user", "campaigns", ["user_id"])

    op.create_table(
        "concept_nodes",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "campaign_id", UUID,
            sa.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("slug", sa.String(255), nullable=False),
        sa.Column("title_en", sa.String(512), nullable=False),
        sa.Column("title_native", sa.String(512)),
        sa.Column("description_simple", sa.Text),
        sa.Column("node_type", sa.String(16), nullable=False, server_default="CORE"),
        sa.Column("tier_level", sa.Integer, nullable=False, server_default="0"),
        sa.Column("position_x", sa.Float, nullable=False, server_default="0"),
        sa.Column("position_y", sa.Float, nullable=False, server_default="0"),
        sa.Column("bloom_level", sa.String(32), nullable=False, server_default="Understand"),
        sa.Column("estimated_minutes", sa.Integer, nullable=False, server_default="3"),
        sa.Column("source_refs", JSONB, nullable=False, server_default="[]"),
        sa.Column("diagram_id", UUID, sa.ForeignKey("diagrams.id", ondelete="SET NULL")),
        sa.Column("spawned_by_log_id", UUID),
        ts(),
    )
    op.create_index("ix_concept_nodes_campaign", "concept_nodes", ["campaign_id"])

    op.create_table(
        "concept_edges",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "campaign_id", UUID,
            sa.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "source_node_id", UUID,
            sa.ForeignKey("concept_nodes.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "target_node_id", UUID,
            sa.ForeignKey("concept_nodes.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("edge_type", sa.String(24), nullable=False, server_default="PREREQ"),
        ts(),
    )
    op.create_index("ix_concept_edges_source", "concept_edges", ["source_node_id"])
    op.create_index("ix_concept_edges_target", "concept_edges", ["target_node_id"])

    op.create_table(
        "learner_node_states",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "user_id", UUID,
            sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "node_id", UUID,
            sa.ForeignKey("concept_nodes.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("status", sa.String(16), nullable=False, server_default="UNLOCKED"),
        sa.Column("bkt_mastery", sa.Float, nullable=False, server_default="0.25"),
        sa.Column("bkt_slip_eff", sa.Float, nullable=False, server_default="0.10"),
        sa.Column("fsrs_state", JSONB),
        sa.Column("fsrs_due_at", sa.DateTime(timezone=True)),
        sa.Column("fsrs_shield_hp", sa.Integer, nullable=False, server_default="100"),
        sa.Column("attempts_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("consecutive_correct", sa.Integer, nullable=False, server_default="0"),
        sa.Column("consecutive_wrong", sa.Integer, nullable=False, server_default="0"),
        sa.Column("current_modality", sa.String(32), nullable=False, server_default="TEXT"),
        sa.Column("current_code_mix_pct", sa.Integer, nullable=False, server_default="70"),
        ts(onupdate=True),
    )
    op.create_index("ix_lns_user_node", "learner_node_states", ["user_id", "node_id"])

    op.create_table(
        "quests",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "user_id", UUID,
            sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "node_id", UUID,
            sa.ForeignKey("concept_nodes.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("payload", JSONB, nullable=False),
        sa.Column("audio_path", sa.Text),
        sa.Column("crag_verdict", sa.String(16), nullable=False),
        sa.Column("grounding_score", sa.Float, nullable=False, server_default="0"),
        sa.Column("sympy_verified", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("sympy_script", sa.Text),
        sa.Column("generation_latency_ms", sa.Integer, nullable=False, server_default="0"),
        sa.Column("llm_cost_usd", sa.Float, nullable=False, server_default="0"),
        ts(),
    )
    op.create_index("ix_quests_node", "quests", ["node_id"])

    op.create_table(
        "telemetry_events",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "user_id", UUID,
            sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "campaign_id", UUID,
            sa.ForeignKey("campaigns.id", ondelete="SET NULL"),
        ),
        sa.Column(
            "node_id", UUID,
            sa.ForeignKey("concept_nodes.id", ondelete="SET NULL"),
        ),
        sa.Column(
            "quest_id", UUID,
            sa.ForeignKey("quests.id", ondelete="SET NULL"),
        ),
        sa.Column("is_correct", sa.Boolean, nullable=False),
        sa.Column("selected_option_id", sa.String(8)),
        sa.Column("misconception_tag", sa.String(64)),
        sa.Column("response_time_ms", sa.Integer, nullable=False, server_default="0"),
        sa.Column("dwell_time_ms", sa.Integer, nullable=False, server_default="0"),
        sa.Column("expected_time_ms", sa.Integer, nullable=False, server_default="0"),
        sa.Column("translate_tap_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("translated_terms", JSONB, nullable=False, server_default="[]"),
        sa.Column("audio_replay_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("hint_level_used", sa.Integer, nullable=False, server_default="0"),
        sa.Column("modality_shown", sa.String(32), nullable=False, server_default="TEXT"),
        sa.Column("code_mix_native_pct", sa.Integer, nullable=False, server_default="70"),
        ts(),
    )
    op.create_index("ix_telemetry_user_node", "telemetry_events", ["user_id", "node_id"])

    op.create_table(
        "adaptation_logs",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "user_id", UUID,
            sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "campaign_id", UUID,
            sa.ForeignKey("campaigns.id", ondelete="SET NULL"),
        ),
        sa.Column(
            "node_id", UUID,
            sa.ForeignKey("concept_nodes.id", ondelete="SET NULL"),
        ),
        sa.Column(
            "telemetry_event_id", UUID,
            sa.ForeignKey("telemetry_events.id", ondelete="SET NULL"),
        ),
        sa.Column("diagnosis_tags", JSONB, nullable=False, server_default="[]"),
        sa.Column("bkt_before", sa.Float),
        sa.Column("bkt_after", sa.Float),
        sa.Column("slip_before", sa.Float),
        sa.Column("slip_after", sa.Float),
        sa.Column("fsrs_next_review_hours", sa.Float),
        sa.Column("actions_taken", JSONB, nullable=False, server_default="[]"),
        ts(),
    )
    op.create_index("ix_adaptation_logs_user", "adaptation_logs", ["user_id"])

    op.create_table(
        "user_vocab_loot",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "user_id", UUID,
            sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("term_en", sa.String(255), nullable=False),
        sa.Column("term_native", sa.String(255)),
        sa.Column("simple_meaning", sa.Text),
        sa.Column("tap_count", sa.Integer, nullable=False, server_default="1"),
        sa.Column("mastered", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column(
            "source_node_id", UUID,
            sa.ForeignKey("concept_nodes.id", ondelete="SET NULL"),
        ),
        ts(onupdate=True),
    )

    op.create_table(
        "boss_sessions",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "user_id", UUID,
            sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "node_id", UUID,
            sa.ForeignKey("concept_nodes.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("boss_hp", sa.Integer, nullable=False, server_default="100"),
        sa.Column("round_num", sa.Integer, nullable=False, server_default="1"),
        sa.Column("checklist", JSONB, nullable=False, server_default="[]"),
        sa.Column("turns", JSONB, nullable=False, server_default="[]"),
        sa.Column("status", sa.String(16), nullable=False, server_default="IN_PROGRESS"),
        ts("created_at"),
        ts("updated_at", onupdate=True),
    )

    op.create_table(
        "verification_metrics",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "quest_id", UUID,
            sa.ForeignKey("quests.id", ondelete="SET NULL"),
        ),
        sa.Column("gate_name", sa.String(16), nullable=False),
        sa.Column("initial_passed", sa.Boolean, nullable=False),
        sa.Column("retries_used", sa.Integer, nullable=False, server_default="0"),
        sa.Column("final_passed", sa.Boolean, nullable=False),
        sa.Column("error_summary", sa.Text),
        ts(),
    )


def downgrade() -> None:
    for table in (
        "verification_metrics",
        "boss_sessions",
        "user_vocab_loot",
        "adaptation_logs",
        "telemetry_events",
        "quests",
        "learner_node_states",
        "concept_edges",
        "concept_nodes",
        "campaigns",
        "diagrams",
        "document_chunks",
        "documents",
        "users",
    ):
        op.drop_table(table)
