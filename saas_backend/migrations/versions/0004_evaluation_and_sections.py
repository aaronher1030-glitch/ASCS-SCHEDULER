"""Evaluation runs, sections, schedule versions, and scheduling attributes

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-27
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("grade_level", sa.String(20), nullable=False, server_default="Grade 7"),
        sa.Column("program", sa.String(40), nullable=False, server_default="Regular"),
        sa.Column("specialization", sa.String(100), nullable=True),
        sa.Column("adviser", sa.String(150), nullable=True),
        sa.Column("room_id", sa.Integer(), sa.ForeignKey("rooms.id", ondelete="SET NULL"), nullable=True),
        sa.Column("enrollment", sa.Integer(), nullable=False, server_default="40"),
        sa.Column("tenant_id", sa.String(120), nullable=False, server_default="default-tenant"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_sections_name", "sections", ["name"])
    op.create_index("ix_sections_grade_level", "sections", ["grade_level"])
    op.create_index("ix_sections_program", "sections", ["program"])
    op.create_index("ix_sections_tenant_id", "sections", ["tenant_id"])

    with op.batch_alter_table("subjects") as batch_op:
        batch_op.add_column(
            sa.Column("subject_type", sa.String(30), nullable=False, server_default="core")
        )
        batch_op.add_column(sa.Column("program", sa.String(30), nullable=True))

    with op.batch_alter_table("faculty") as batch_op:
        batch_op.add_column(
            sa.Column("subject_specializations", sa.JSON(), nullable=False, server_default="[]")
        )
        batch_op.add_column(
            sa.Column("max_weekly_periods", sa.Integer(), nullable=False, server_default="30")
        )

    op.create_table(
        "schedule_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("job_id", sa.String(64), nullable=True),
        sa.Column("tenant_id", sa.String(120), nullable=False, server_default="default-tenant"),
        sa.Column("school_id", sa.String(120), nullable=True),
        sa.Column("version_no", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(20), nullable=False, server_default="published"),
        sa.Column("snapshot", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_schedule_versions_job_id", "schedule_versions", ["job_id"])
    op.create_index("ix_schedule_versions_tenant_id", "schedule_versions", ["tenant_id"])

    op.create_table(
        "evaluation_runs",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.String(120), nullable=False, server_default="default-tenant"),
        sa.Column("status", sa.String(30), nullable=False, server_default="queued"),
        sa.Column("config", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("report", sa.JSON(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_evaluation_runs_tenant_id", "evaluation_runs", ["tenant_id"])
    op.create_index("ix_evaluation_runs_status", "evaluation_runs", ["status"])


def downgrade() -> None:
    op.drop_index("ix_evaluation_runs_status", table_name="evaluation_runs")
    op.drop_index("ix_evaluation_runs_tenant_id", table_name="evaluation_runs")
    op.drop_table("evaluation_runs")

    op.drop_index("ix_schedule_versions_tenant_id", table_name="schedule_versions")
    op.drop_index("ix_schedule_versions_job_id", table_name="schedule_versions")
    op.drop_table("schedule_versions")

    with op.batch_alter_table("faculty") as batch_op:
        batch_op.drop_column("subject_specializations")
        batch_op.drop_column("max_weekly_periods")

    with op.batch_alter_table("subjects") as batch_op:
        batch_op.drop_column("program")
        batch_op.drop_column("subject_type")

    op.drop_index("ix_sections_tenant_id", table_name="sections")
    op.drop_index("ix_sections_program", table_name="sections")
    op.drop_index("ix_sections_grade_level", table_name="sections")
    op.drop_index("ix_sections_name", table_name="sections")
    op.drop_table("sections")
