"""Merge partitioning and notification/export queue branches.

Міграція партиціювання (d9474e9ffe00) і міграція черг сповіщень та
експорту (f3a8c91d4b20) обидві походять від e9f61a177730, через що в
проєкті було дві голови і `alembic upgrade head` завершувався помилкою.
Ця порожня міграція зводить обидві гілки в одну голову. Вона безпечна
і для чистої бази, і для бази, де вже виконано `alembic upgrade heads`.

Revision ID: 0b7d2c4e9a13
Revises: d9474e9ffe00, f3a8c91d4b20
Create Date: 2026-12-18 12:30:00.000000
"""
from typing import Sequence, Union


revision: str = "0b7d2c4e9a13"
down_revision: Union[str, Sequence[str], None] = ("d9474e9ffe00", "f3a8c91d4b20")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
