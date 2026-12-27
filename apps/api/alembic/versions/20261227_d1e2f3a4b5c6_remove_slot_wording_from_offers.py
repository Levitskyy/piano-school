"""Заменить слово «слот» в описаниях тарифов на понятные формулировки.

Revision ID: d1e2f3a4b5c6
Revises: c1d2e3f4a5b6
Create Date: 2026-12-27
"""

from __future__ import annotations

from alembic import op

revision = "d1e2f3a4b5c6"
down_revision = "c1d2e3f4a5b6"
branch_labels = None
depends_on = None

REPLACEMENTS = (
    (
        "Удобный слот выбирается при покупке",
        "Удобное время выбирается при покупке",
    ),
    (
        "Первый слот выбирается при покупке",
        "Первое занятие выбирается при покупке",
    ),
    (
        "Записывайтесь на слоты по мере использования пакета.",
        "Записывайтесь на занятия по мере использования пакета.",
    ),
)


def _replace(old: str, new: str) -> None:
    op.execute(
        "UPDATE individual_lesson_offers "
        f"SET description = replace(description, '{old}', '{new}') "
        f"WHERE description LIKE '%{old}%'"
    )


def upgrade() -> None:
    for old, new in REPLACEMENTS:
        _replace(old, new)


def downgrade() -> None:
    for old, new in REPLACEMENTS:
        _replace(new, old)
