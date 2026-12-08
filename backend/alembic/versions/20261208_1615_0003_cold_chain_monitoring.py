"""cold chain monitoring

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-08 16:15:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

BASE_EVENT_TYPES = [
    "ENTER_PORT", "EXIT_CUSTOMS", "LONG_STOP_ANOMALY", "ROUTE_DEVIATION", "TAMPER_ALERT",
    "ENTER_GEOFENCE", "EXIT_GEOFENCE", "ARRIVED_DESTINATION",
]
COLD_CHAIN_EVENT_TYPES = ["TEMPERATURE_EXCURSION", "HUMIDITY_EXCURSION"]


def _event_type_check(values: list[str]) -> None:
    op.drop_constraint(op.f("ck_alert_events_alert_event_type"), "alert_events", type_="check")
    quoted = ", ".join(f"'{v}'" for v in values)
    op.create_check_constraint("alert_event_type", "alert_events", f"event_type IN ({quoted})")


def upgrade() -> None:
    op.add_column("shipments", sa.Column("cold_chain_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    op.add_column("shipments", sa.Column("temp_min_c", sa.Float(), nullable=True))
    op.add_column("shipments", sa.Column("temp_max_c", sa.Float(), nullable=True))
    op.add_column("shipments", sa.Column("humidity_max_pct", sa.Float(), nullable=True))
    op.create_check_constraint(
        "cold_chain_temp_range", "shipments", "temp_min_c IS NULL OR temp_max_c IS NULL OR temp_min_c < temp_max_c"
    )
    op.add_column("telemetry_logs", sa.Column("temperature_c", sa.Float(), nullable=True))
    op.add_column("telemetry_logs", sa.Column("humidity_pct", sa.Float(), nullable=True))
    _event_type_check(BASE_EVENT_TYPES + COLD_CHAIN_EVENT_TYPES)


def downgrade() -> None:
    op.execute(
        "DELETE FROM alert_events WHERE event_type IN ("
        + ", ".join(f"'{v}'" for v in COLD_CHAIN_EVENT_TYPES)
        + ")"
    )
    _event_type_check(BASE_EVENT_TYPES)
    op.drop_column("telemetry_logs", "humidity_pct")
    op.drop_column("telemetry_logs", "temperature_c")
    op.drop_constraint(op.f("ck_shipments_cold_chain_temp_range"), "shipments", type_="check")
    op.drop_column("shipments", "humidity_max_pct")
    op.drop_column("shipments", "temp_max_c")
    op.drop_column("shipments", "temp_min_c")
    op.drop_column("shipments", "cold_chain_enabled")
