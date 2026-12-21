"""Add cumulative route fares in integer paise.

Revision ID: d08f4a217e31
Revises: b914c2d8a672
"""
from alembic import op
import sqlalchemy as sa

revision = "d08f4a217e31"
down_revision = "b914c2d8a672"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("route_stops", sa.Column("fare_from_origin_paise", sa.Integer(), nullable=True))
    op.execute("UPDATE route_stops SET fare_from_origin_paise = CAST(ROUND(stage_fare * 100) AS INTEGER)")


def downgrade():
    op.drop_column("route_stops", "fare_from_origin_paise")
