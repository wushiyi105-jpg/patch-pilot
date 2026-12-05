"""retain raw model responses for local audit

Revision ID: 0003_raw_responses
Revises: 0002_scope_baseline
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003_raw_responses"
down_revision = "0002_scope_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "raw_model_responses",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("task_id", sa.Text(), nullable=False),
        sa.Column("step", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.Text(), nullable=False),
    )
    op.create_index(
        "ix_raw_model_responses_task_step",
        "raw_model_responses",
        ["task_id", "step"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_raw_model_responses_task_step", table_name="raw_model_responses")
    op.drop_table("raw_model_responses")
