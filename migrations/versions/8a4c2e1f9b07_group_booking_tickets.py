"""Support multiple individual tickets linked to one group payment."""
from alembic import op
import sqlalchemy as sa

revision = "8a4c2e1f9b07"
down_revision = "77ac9bf73d41"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("payments", sa.Column("passenger_count", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("tickets", sa.Column("payment_id", sa.Integer(), nullable=True))
    with op.batch_alter_table("tickets") as batch:
        batch.create_index("ix_tickets_payment_id", ["payment_id"])
        batch.create_foreign_key("fk_tickets_payment_id_payments", "payments", ["payment_id"], ["id"], ondelete="SET NULL")
    # Preserve existing records and link their tickets to their existing payment.
    op.execute("UPDATE tickets SET payment_id=(SELECT payments.id FROM payments WHERE payments.ticket_id=tickets.id LIMIT 1) WHERE payment_id IS NULL")


def downgrade():
    with op.batch_alter_table("tickets") as batch:
        batch.drop_constraint("fk_tickets_payment_id_payments", type_="foreignkey")
        batch.drop_index("ix_tickets_payment_id")
        batch.drop_column("payment_id")
    op.drop_column("payments", "passenger_count")
