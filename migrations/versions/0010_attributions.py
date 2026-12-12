"""base des résultats d'attribution

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-12
"""
import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "awards",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("source", sa.String(length=60), nullable=False, server_default=""),
        sa.Column("country", sa.String(length=2), nullable=False),
        sa.Column("buyer", sa.String(length=300), nullable=False, server_default=""),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("reference", sa.String(length=200), nullable=False, server_default=""),
        sa.Column("supplier", sa.String(length=300), nullable=False, server_default=""),
        sa.Column("supplier_country", sa.String(length=2), nullable=False, server_default=""),
        sa.Column("amount", sa.Float(), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default=""),
        sa.Column("amount_usd", sa.Float(), nullable=True),
        sa.Column("method", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("awarded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("categories", sa.JSON(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
    )
    for col, unique in (("fingerprint", True), ("source", False), ("country", False), ("buyer", False),
                        ("supplier", False), ("awarded_at", False)):
        op.create_index(f"ix_awards_{col}", "awards", [col], unique=unique)


def downgrade():
    op.drop_table("awards")
