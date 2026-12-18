"""Add daily minimum PM2.5 and PM10 values.

Revision ID: 5c1e8a2f7d40
Revises: 0b7d2c4e9a13
Create Date: 2026-12-18 15:10:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "5c1e8a2f7d40"
down_revision: Union[str, Sequence[str], None] = "0b7d2c4e9a13"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "daily_pollution_summaries",
        sa.Column("min_pm2_5", sa.Numeric(precision=6, scale=2), nullable=True),
    )
    op.add_column(
        "daily_pollution_summaries",
        sa.Column("min_pm10", sa.Numeric(precision=6, scale=2), nullable=True),
    )

    # Recalculate minimums for existing summaries where the hourly
    # measurements are still stored. Calendar days are Kyiv days, the same
    # rule as app/timeutils.py. Days without measurements stay NULL.
    op.execute("""
        UPDATE daily_pollution_summaries AS s
        SET min_pm2_5 = a.min_pm2_5,
            min_pm10 = a.min_pm10
        FROM (
            SELECT
                station_id,
                date(timezone('Europe/Kyiv', recorded_at)) AS day,
                MIN(pm2_5) AS min_pm2_5,
                MIN(pm10) AS min_pm10
            FROM air_quality_records
            GROUP BY station_id, date(timezone('Europe/Kyiv', recorded_at))
        ) AS a
        WHERE a.station_id = s.station_id
          AND a.day = s.summary_date
    """)


def downgrade() -> None:
    op.drop_column("daily_pollution_summaries", "min_pm10")
    op.drop_column("daily_pollution_summaries", "min_pm2_5")
