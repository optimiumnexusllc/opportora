"""rédaction assistée des pièces de l'offre

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-12
"""
import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "drafts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("tender_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("fields", sa.JSON(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False, server_default=""),
        sa.Column("engine", sa.String(length=20), nullable=False, server_default="modele"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], name="fk_drafts_company", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tender_id"], ["tenders.id"], name="fk_drafts_tender", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "tender_id", "kind", name="uq_drafts_company_tender_kind"),
    )
    op.create_index("ix_drafts_company_id", "drafts", ["company_id"])
    op.create_index("ix_drafts_tender_id", "drafts", ["tender_id"])


def downgrade():
    op.drop_table("drafts")
