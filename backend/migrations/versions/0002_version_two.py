"""outside news links, weather readings, anonymised requests"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("sos_requests", sa.Column("anonymised", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("news_reports", sa.Column("url", sa.String(500), nullable=True))
    op.create_index("ix_news_reports_url", "news_reports", ["url"], unique=True)
    op.create_table("weather_readings", sa.Column("id", sa.Integer(), primary_key=True),
                    sa.Column("rain_24h_mm", sa.Double(), nullable=False), sa.Column("source", sa.String(100), nullable=False),
                    sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False))


def downgrade():
    op.drop_table("weather_readings")
    op.drop_index("ix_news_reports_url", "news_reports")
    op.drop_column("news_reports", "url")
    op.drop_column("sos_requests", "anonymised")
