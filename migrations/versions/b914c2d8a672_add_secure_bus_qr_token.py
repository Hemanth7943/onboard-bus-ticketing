"""Add secure bus QR token.

Revision ID: b914c2d8a672
Revises: 759c04fd95ee
"""
from alembic import op
import sqlalchemy as sa

revision = "b914c2d8a672"
down_revision = "759c04fd95ee"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("buses") as batch_op:
        batch_op.add_column(sa.Column("qr_token", sa.String(length=64), nullable=True))
        batch_op.create_index("ix_buses_qr_token", ["qr_token"], unique=True)


def downgrade():
    with op.batch_alter_table("buses") as batch_op:
        batch_op.drop_index("ix_buses_qr_token")
        batch_op.drop_column("qr_token")
