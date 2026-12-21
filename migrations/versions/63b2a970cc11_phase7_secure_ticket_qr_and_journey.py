"""Add secure ticket QR and payment journey snapshots."""
from alembic import op
import sqlalchemy as sa

revision = "63b2a970cc11"
down_revision = "e41d90ac731b"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("tickets", sa.Column("qr_token", sa.String(length=64), nullable=True))
    op.create_index("ix_tickets_qr_token", "tickets", ["qr_token"], unique=True)
    for name, typ in (("passenger_id", sa.Integer()), ("bus_id", sa.Integer()),
                      ("route_id", sa.Integer()), ("source_stop_id", sa.Integer()),
                      ("destination_stop_id", sa.Integer())):
        op.add_column("payments", sa.Column(name, typ, nullable=True))
    foreign_keys = (("passenger_id", "users"), ("bus_id", "buses"),
                    ("route_id", "routes"), ("source_stop_id", "stops"),
                    ("destination_stop_id", "stops"))
    for col, _ in foreign_keys:
        op.create_index("ix_payments_%s" % col, "payments", [col])
    op.execute("UPDATE payments SET passenger_id=(SELECT passenger_id FROM tickets WHERE tickets.id=payments.ticket_id), bus_id=(SELECT bus_id FROM tickets WHERE tickets.id=payments.ticket_id), route_id=(SELECT route_id FROM tickets WHERE tickets.id=payments.ticket_id), source_stop_id=(SELECT source_stop_id FROM tickets WHERE tickets.id=payments.ticket_id), destination_stop_id=(SELECT destination_stop_id FROM tickets WHERE tickets.id=payments.ticket_id)")
    with op.batch_alter_table("payments") as batch:
        batch.alter_column("ticket_id", existing_type=sa.Integer(), nullable=True)
        for col, target in foreign_keys:
            batch.create_foreign_key("fk_payments_%s" % col, target, [col], ["id"],
                                     ondelete="SET NULL" if col == "passenger_id" else "RESTRICT")


def downgrade():
    with op.batch_alter_table("payments") as batch:
        batch.alter_column("ticket_id", existing_type=sa.Integer(), nullable=False)
        for col in ("destination_stop_id", "source_stop_id", "route_id", "bus_id", "passenger_id"):
            batch.drop_constraint("fk_payments_%s" % col, type_="foreignkey")
    for col in ("destination_stop_id", "source_stop_id", "route_id", "bus_id", "passenger_id"):
        op.drop_index("ix_payments_%s" % col, table_name="payments")
        op.drop_column("payments", col)
    op.drop_index("ix_tickets_qr_token", table_name="tickets")
    op.drop_column("tickets", "qr_token")
