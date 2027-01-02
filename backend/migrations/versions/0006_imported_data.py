"""Starting numbers of imported places, so that a test can restore them"""
import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

TABLES = ("hospitals", "shelters", "rescue_teams")


def upgrade():
    for table in TABLES:
        op.add_column(table, sa.Column("start_values", sa.Text))


def downgrade():
    for table in TABLES:
        op.drop_column(table, "start_values")
