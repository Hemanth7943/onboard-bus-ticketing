"""Add AC route metadata and minimal Shakti eligibility records."""
from alembic import op
import sqlalchemy as sa

revision = "4d2c1a9e7b61"
down_revision = "8a4c2e1f9b07"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("routes", sa.Column("is_ac", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("tickets", sa.Column("is_zero_fare", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        "eligibility_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("aadhaar_last4", sa.String(length=4), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("gender", sa.String(length=24), nullable=False),
        sa.Column("state", sa.String(length=80), nullable=False),
        sa.CheckConstraint("length(aadhaar_last4) = 4", name="chk_eligibility_aadhaar_last4"),
    )
    op.create_index("ix_eligibility_records_aadhaar_last4", "eligibility_records", ["aadhaar_last4"])
    op.create_index("ix_eligibility_records_name", "eligibility_records", ["name"])
    op.create_index("ix_eligibility_records_state", "eligibility_records", ["state"])


def downgrade():
    op.drop_index("ix_eligibility_records_state", table_name="eligibility_records")
    op.drop_index("ix_eligibility_records_name", table_name="eligibility_records")
    op.drop_index("ix_eligibility_records_aadhaar_last4", table_name="eligibility_records")
    op.drop_table("eligibility_records")
    op.drop_column("tickets", "is_zero_fare")
    op.drop_column("routes", "is_ac")
