"""Other disaster types, road closures, public messages, supply forecasts and changed plans"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

MOMENT = sa.DateTime(timezone=True)
COLUMNS = (("disasters", "magnitude", sa.Float, "0"), ("sos_requests", "official_choices", sa.Text, "{}"),
           ("hospitals", "kits_per_day", sa.Float, "2"), ("hospitals", "fuel_l", sa.Float, "600"),
           ("hospitals", "fuel_per_day", sa.Float, "120"), ("hospitals", "counted_at", MOMENT, None),
           ("shelters", "water_l", sa.Float, "2000"), ("shelters", "counted_at", MOMENT, None),
           ("simulation_runs", "scenario", sa.String(20), "FLOOD"))


def upgrade():
    for table, name, kind, default in COLUMNS:
        op.add_column(table, sa.Column(name, kind, nullable=default is None, server_default=default))
    op.create_table(
        "road_closures",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("lat", sa.Double, nullable=False),
        sa.Column("lon", sa.Double, nullable=False),
        sa.Column("radius_km", sa.Float, nullable=False),
        sa.Column("reason", sa.String(200), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", MOMENT, nullable=False),
        sa.Column("simulated", sa.Boolean, nullable=False),
        sa.CheckConstraint("status IN ('CLOSED', 'REOPENED')"))
    op.create_table(
        "public_messages",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("draft", sa.Text, nullable=False),
        sa.Column("status", sa.String(20), nullable=False, index=True),
        sa.Column("sos_request_id", sa.Integer, sa.ForeignKey("sos_requests.id")),
        sa.Column("created_at", MOMENT, nullable=False),
        sa.Column("simulated", sa.Boolean, nullable=False),
        sa.CheckConstraint("status IN ('NEW', 'REQUEST_MADE', 'SENT_TO_NEWS', 'DISMISSED')"))
    op.create_table(
        "restock_orders",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("recommendation_id", sa.Integer, sa.ForeignKey("recommendations.id"), nullable=False),
        sa.Column("place_type", sa.String(20), nullable=False),
        sa.Column("place_id", sa.Integer, nullable=False),
        sa.Column("place", sa.String(100), nullable=False),
        sa.Column("item", sa.String(20), nullable=False),
        sa.Column("amount", sa.Integer, nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("created_at", MOMENT, nullable=False),
        sa.Column("delivered_at", MOMENT),
        sa.CheckConstraint("status IN ('ORDERED', 'DELIVERED', 'CANCELLED')"))
    with op.batch_alter_table("ai_reviews") as table:
        table.add_column(sa.Column("message_id", sa.Integer))
        table.create_foreign_key("fk_ai_reviews_message", "public_messages", ["message_id"], ["id"])
        table.create_index("ix_ai_reviews_message_id", ["message_id"])


def downgrade():
    with op.batch_alter_table("ai_reviews") as table:
        table.drop_index("ix_ai_reviews_message_id")
        table.drop_constraint("fk_ai_reviews_message", type_="foreignkey")
        table.drop_column("message_id")
    for table in ("restock_orders", "public_messages", "road_closures"):
        op.drop_table(table)
    for table, name, _, _ in reversed(COLUMNS):
        op.drop_column(table, name)
