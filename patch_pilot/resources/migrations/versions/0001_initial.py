"""create the local case, attempt, setting, config, and task tables"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "cases",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("source_kind", sa.Text(), nullable=False),
        sa.Column("source_ref", sa.Text(), nullable=False),
        sa.Column("workspace", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("initial_log", sa.Text(), nullable=False, server_default=""),
        sa.Column("last_log", sa.Text(), nullable=False, server_default=""),
        sa.Column("patch_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
    )
    op.create_index("ix_cases_updated_at", "cases", ["updated_at"])

    op.create_table(
        "attempts",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("case_id", sa.Text(), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("patch_text", sa.Text(), nullable=False),
        sa.Column("log", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("applied_at", sa.Text()),
    )
    op.create_index("ix_attempts_case_created", "attempts", ["case_id", "created_at"])

    op.create_table(
        "settings",
        sa.Column("key", sa.Text(), primary_key=True),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
    )

    op.create_table(
        "ai_config",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("base_url", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("key_ciphertext", sa.Text(), nullable=False),
        sa.Column("key_last4", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
        sa.CheckConstraint("id = 1", name="ck_ai_config_singleton"),
    )

    op.create_table(
        "assistant_tasks",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("case_id", sa.Text(), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("config_version", sa.Integer(), nullable=False),
        sa.Column("config_fingerprint", sa.Text(), nullable=False),
        sa.Column("scope_json", sa.Text(), nullable=False),
        sa.Column("result_json", sa.Text()),
        sa.Column("checkpoint_json", sa.Text()),
        sa.Column("budget_calls", sa.Integer(), nullable=False, server_default="4"),
        sa.Column("calls_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("lease_owner", sa.Text()),
        sa.Column("lease_expires", sa.Text()),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("error", sa.Text()),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False),
    )
    op.create_index("ix_tasks_case_created", "assistant_tasks", ["case_id", "created_at"])
    op.create_index("ix_tasks_status", "assistant_tasks", ["status"])


def downgrade() -> None:
    op.drop_index("ix_tasks_status", table_name="assistant_tasks")
    op.drop_index("ix_tasks_case_created", table_name="assistant_tasks")
    op.drop_table("assistant_tasks")
    op.drop_table("ai_config")
    op.drop_table("settings")
    op.drop_index("ix_attempts_case_created", table_name="attempts")
    op.drop_table("attempts")
    op.drop_index("ix_cases_updated_at", table_name="cases")
    op.drop_table("cases")
