"""An admin among the officials, who can give others access"""
import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("is_admin", sa.Boolean, nullable=False, server_default=sa.false()))
    # Until now there was no way to add officials, so the existing one becomes the admin
    op.execute("UPDATE users SET is_admin = true WHERE role = 'GOVERNMENT'")


def downgrade():
    op.drop_column("users", "is_admin")
