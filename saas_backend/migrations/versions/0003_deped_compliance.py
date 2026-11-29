"""DepEd compliance columns: room_type, is_pinned, is_overload, faculty SF-7 fields

Revision ID: 0003
Revises: 0002_scheduling_domain
Create Date: 2026-11-17
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002_scheduling_domain"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Room: add room_type
    with op.batch_alter_table("rooms") as batch_op:
        batch_op.add_column(
            sa.Column("room_type", sa.String(30), nullable=False, server_default="home_room")
        )

    # ScheduleEntry: add is_pinned, is_overload
    with op.batch_alter_table("schedule_entries") as batch_op:
        batch_op.add_column(
            sa.Column("is_pinned", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch_op.add_column(
            sa.Column("is_overload", sa.Boolean(), nullable=False, server_default=sa.false())
        )

    # Faculty: add SF-7 required fields
    with op.batch_alter_table("faculty") as batch_op:
        batch_op.add_column(
            sa.Column("plantilla_position", sa.String(100), nullable=True)
        )
        batch_op.add_column(
            sa.Column("degree_major", sa.String(100), nullable=True)
        )
        batch_op.add_column(
            sa.Column("advisory_section", sa.String(50), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table("rooms") as batch_op:
        batch_op.drop_column("room_type")

    with op.batch_alter_table("schedule_entries") as batch_op:
        batch_op.drop_column("is_pinned")
        batch_op.drop_column("is_overload")

    with op.batch_alter_table("faculty") as batch_op:
        batch_op.drop_column("plantilla_position")
        batch_op.drop_column("degree_major")
        batch_op.drop_column("advisory_section")
