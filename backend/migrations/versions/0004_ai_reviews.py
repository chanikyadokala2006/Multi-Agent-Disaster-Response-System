"""Reviews written by the AI team"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ai_reviews",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("sos_request_id", sa.Integer, sa.ForeignKey("sos_requests.id"), index=True),
        sa.Column("news_id", sa.Integer, sa.ForeignKey("news_reports.id"), index=True),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))


def downgrade():
    op.drop_table("ai_reviews")
