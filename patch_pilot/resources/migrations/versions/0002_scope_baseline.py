"""add baseline status and interrupted-task lineage

Revision ID: 0002_scope_baseline
Revises: 0001_initial
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_scope_baseline"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("cases", sa.Column("baseline_status", sa.Text(), nullable=False, server_default="red"))
    op.execute(
        "UPDATE cases SET baseline_status = CASE "
        "WHEN initial_log LIKE '%passed%' AND initial_log NOT LIKE '%failed%' "
        "AND initial_log NOT LIKE '%error%' THEN 'verified' ELSE 'red' END"
    )
    op.add_column("assistant_tasks", sa.Column("continued_from", sa.Text()))


def downgrade() -> None:
    op.drop_column("assistant_tasks", "continued_from")
    op.drop_column("cases", "baseline_status")
