"""caution de soumission : partenaires et demandes

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-12
"""
import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "bond_providers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False, server_default="banque"),
        sa.Column("countries", sa.JSON(), nullable=False),
        sa.Column("contact_email", sa.String(length=200), nullable=False),
        sa.Column("contact_phone", sa.String(length=40), nullable=False, server_default=""),
        sa.Column("min_amount_usd", sa.Float(), nullable=True),
        sa.Column("max_amount_usd", sa.Float(), nullable=True),
        sa.Column("fee_pct", sa.Float(), nullable=False, server_default="1"),
        sa.Column("min_fee_usd", sa.Float(), nullable=False, server_default="0"),
        sa.Column("processing_days", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("commission_pct", sa.Float(), nullable=False, server_default="0"),
        sa.Column("brand_id", sa.Integer(), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["brand_id"], ["brands.id"], name="fk_bond_providers_brand", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "bond_requests",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("tender_id", sa.Integer(), nullable=False),
        sa.Column("provider_id", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Float(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("validity_days", sa.Integer(), nullable=False, server_default="120"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="envoyee"),
        sa.Column("message", sa.Text(), nullable=False, server_default=""),
        sa.Column("quote_fee", sa.Float(), nullable=True),
        sa.Column("quote_conditions", sa.Text(), nullable=False, server_default=""),
        sa.Column("commission_amount", sa.Float(), nullable=True),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], name="fk_bond_requests_company", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tender_id"], ["tenders.id"], name="fk_bond_requests_tender", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["provider_id"], ["bond_providers.id"], name="fk_bond_requests_provider", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    for col in ("company_id", "tender_id", "provider_id", "token_hash"):
        op.create_index(f"ix_bond_requests_{col}", "bond_requests", [col])


def downgrade():
    op.drop_table("bond_requests")
    op.drop_table("bond_providers")
