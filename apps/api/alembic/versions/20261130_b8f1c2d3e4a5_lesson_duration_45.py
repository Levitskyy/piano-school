"""Единая длительность индивидуальных занятий — 45 минут.

Revision ID: b8f1c2d3e4a5
Revises: a7c3e9b1d4f2
Create Date: 2026-11-30
"""

from __future__ import annotations

from alembic import op

revision = "b8f1c2d3e4a5"
down_revision = "a7c3e9b1d4f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE individual_lesson_offers SET duration_minutes = 45")
    op.execute(
        """
        UPDATE individual_lesson_offers
        SET description = replace(description, '60 минут', '45 минут')
        WHERE description LIKE '%60 минут%'
        """
    )
    op.execute(
        """
        UPDATE lesson_slots
        SET duration_minutes = 45,
            ends_at = starts_at + interval '45 minutes'
        WHERE starts_at > now()
          AND duration_minutes = 60
        """
    )
    op.execute(
        """
        UPDATE purchase_orders
        SET duration_minutes = 45
        WHERE status = 'pending'
          AND duration_minutes = 60
        """
    )


def downgrade() -> None:
    # Длительность занятий — конфигурация продукта, а не схема.
    # Откат данных мог бы изменить уже согласованное расписание.
    pass
