"""PostGIS location columns with spatial indexes (PostgreSQL only)"""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

TABLES = ("disasters", "sos_requests", "hospitals", "shelters", "rescue_teams")


def upgrade():
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ADD COLUMN location geography(Point, 4326) "
                   "GENERATED ALWAYS AS (ST_SetSRID(ST_MakePoint(lon, lat), 4326)::geography) STORED")
        op.execute(f"CREATE INDEX ix_{table}_location ON {table} USING gist (location)")


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        for table in TABLES:
            op.execute(f"ALTER TABLE {table} DROP COLUMN location")
