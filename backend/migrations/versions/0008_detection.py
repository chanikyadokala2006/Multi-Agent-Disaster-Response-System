"""Disasters that the app finds by itself"""
import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("disasters", sa.Column("area_known", sa.Boolean, nullable=False, server_default=sa.true()))
    op.add_column("disasters", sa.Column("confirmed", sa.Boolean, nullable=False, server_default=sa.true()))
    op.add_column("disasters", sa.Column("measured", sa.Float, nullable=False, server_default="0"))
    op.create_table(
        "detections",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("type", sa.String(40), nullable=False, index=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False),
        sa.Column("headline", sa.String(300), nullable=False),
        sa.Column("signs", sa.Text, nullable=False),
        sa.Column("signs_now", sa.Boolean, nullable=False),
        sa.Column("disaster_id", sa.Integer, sa.ForeignKey("disasters.id")),
        sa.Column("simulated", sa.Boolean, nullable=False),
        sa.Column("happened_at", sa.DateTime(timezone=True)),
        sa.Column("first_seen", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("severity IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')"),
        sa.CheckConstraint("status IN ('WATCHING', 'RECORDED', 'OVER')"))


def downgrade():
    op.drop_table("detections")
    for column in ("measured", "confirmed", "area_known"):
        op.drop_column("disasters", column)
