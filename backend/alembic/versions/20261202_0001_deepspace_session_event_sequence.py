"""Make session-event sequence numbers unique within each conversation.

Revision ID: 20261202_0001
Revises: 20261116_0001
Create Date: 2026-12-02 00:00:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "20261202_0001"
down_revision = "20261116_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Repair colliding sequences only in affected conversations, then enforce uniqueness."""
    op.execute(sa.text("""
            WITH ranked_events AS (
                SELECT id,
                       ROW_NUMBER() OVER (
                           PARTITION BY conversation_id
                           ORDER BY seq, created_at, id
                       ) AS repaired_seq
                FROM deepspace_session_events
                WHERE conversation_id IN (
                    SELECT conversation_id
                    FROM deepspace_session_events
                    GROUP BY conversation_id, seq
                    HAVING COUNT(*) > 1
                )
            )
            UPDATE deepspace_session_events
            SET seq = ranked_events.repaired_seq
            FROM ranked_events
            WHERE deepspace_session_events.id = ranked_events.id
            """))
    with op.batch_alter_table("deepspace_session_events") as batch_op:
        batch_op.drop_index("ix_deepspace_session_events_seq")
        batch_op.create_unique_constraint(
            "uq_deepspace_session_events_conversation_seq", ["conversation_id", "seq"]
        )


def downgrade() -> None:
    """Remove the per-conversation sequence uniqueness constraint."""
    with op.batch_alter_table("deepspace_session_events") as batch_op:
        batch_op.drop_constraint("uq_deepspace_session_events_conversation_seq", type_="unique")
        batch_op.create_index("ix_deepspace_session_events_seq", ["seq"])
