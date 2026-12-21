"""Persist bus arrival time for destination-based expiry."""
from alembic import op
import sqlalchemy as sa

revision = "77ac9bf73d41"
down_revision = "63b2a970cc11"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("tickets", sa.Column("destination_arrived_at", sa.DateTime(), nullable=True))
    op.create_index("ix_tickets_destination_arrived_at", "tickets", ["destination_arrived_at"])


def downgrade():
    op.drop_index("ix_tickets_destination_arrived_at", table_name="tickets")
    op.drop_column("tickets", "destination_arrived_at")
