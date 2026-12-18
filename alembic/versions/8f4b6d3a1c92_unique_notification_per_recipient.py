"""Unique notification per incident and recipient.

Revision ID: 8f4b6d3a1c92
Revises: 5c1e8a2f7d40
Create Date: 2026-12-18 15:20:00.000000
"""
from typing import Sequence, Union

from alembic import op


revision: str = "8f4b6d3a1c92"
down_revision: Union[str, Sequence[str], None] = "5c1e8a2f7d40"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Keep the oldest row if a database already has duplicates.
    op.execute("""
        DELETE FROM notification_queue AS newer
        USING notification_queue AS older
        WHERE newer.incident_id = older.incident_id
          AND newer.recipient_email = older.recipient_email
          AND newer.id > older.id
    """)
    op.create_unique_constraint(
        "uq_notification_incident_recipient",
        "notification_queue",
        ["incident_id", "recipient_email"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_notification_incident_recipient",
        "notification_queue",
        type_="unique",
    )
