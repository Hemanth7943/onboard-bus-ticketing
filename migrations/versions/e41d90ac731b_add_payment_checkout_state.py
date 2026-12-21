"""Add provider checkout state and paise amounts.

Revision ID: e41d90ac731b
Revises: d08f4a217e31
"""
from alembic import op
import sqlalchemy as sa

revision = "e41d90ac731b"
down_revision = "d08f4a217e31"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("tickets", sa.Column("fare_amount_paise", sa.Integer(), nullable=True))
    op.execute("UPDATE tickets SET fare_amount_paise = CAST(ROUND(fare_amount * 100) AS INTEGER)")
    with op.batch_alter_table("tickets") as batch_op:
        batch_op.alter_column("fare_amount_paise", existing_type=sa.Integer(), nullable=False)

    op.add_column("payments", sa.Column("amount_paise", sa.Integer(), nullable=True))
    op.execute("UPDATE payments SET amount_paise = CAST(ROUND(amount * 100) AS INTEGER)")
    op.add_column("payments", sa.Column("checkout_mode", sa.String(length=20), nullable=False, server_default="legacy"))
    op.add_column("payments", sa.Column("provider_order_id", sa.String(length=100), nullable=True))
    op.add_column("payments", sa.Column("provider_payment_id", sa.String(length=100), nullable=True))
    op.add_column("payments", sa.Column("provider_signature", sa.String(length=256), nullable=True))
    op.add_column("payments", sa.Column("failure_reason", sa.String(length=255), nullable=True))
    with op.batch_alter_table("payments") as batch_op:
        batch_op.alter_column("amount_paise", existing_type=sa.Integer(), nullable=False)
        batch_op.create_index("ix_payments_provider_order_id", ["provider_order_id"], unique=True)
        batch_op.create_index("ix_payments_provider_payment_id", ["provider_payment_id"], unique=True)


def downgrade():
    with op.batch_alter_table("payments") as batch_op:
        batch_op.drop_index("ix_payments_provider_payment_id")
        batch_op.drop_index("ix_payments_provider_order_id")
    op.drop_column("payments", "failure_reason")
    op.drop_column("payments", "provider_signature")
    op.drop_column("payments", "provider_payment_id")
    op.drop_column("payments", "provider_order_id")
    op.drop_column("payments", "checkout_mode")
    op.drop_column("payments", "amount_paise")
    op.drop_column("tickets", "fare_amount_paise")
