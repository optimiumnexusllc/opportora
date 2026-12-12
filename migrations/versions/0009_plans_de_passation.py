"""plans de passation des marchés

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-12
"""
import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "planned_procurements",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("source", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("country", sa.String(length=2), nullable=False),
        sa.Column("buyer", sa.String(length=300), nullable=False, server_default=""),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("method", sa.String(length=60), nullable=False, server_default=""),
        sa.Column("amount", sa.Float(), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default=""),
        sa.Column("amount_usd", sa.Float(), nullable=True),
        sa.Column("planned_launch", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fiscal_year", sa.Integer(), nullable=True),
        sa.Column("categories", sa.JSON(), nullable=False),
        sa.Column("tender_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["tender_id"], ["tenders.id"], name="fk_planned_procurements_tender", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_planned_procurements_fingerprint", "planned_procurements", ["fingerprint"], unique=True)
    op.create_index("ix_planned_procurements_country", "planned_procurements", ["country"])
    op.create_index("ix_planned_procurements_planned_launch", "planned_procurements", ["planned_launch"])
    op.create_table(
        "plan_matches",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("plan_id", sa.Integer(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("notified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="new"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], name="fk_plan_matches_company", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["plan_id"], ["planned_procurements.id"], name="fk_plan_matches_plan", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "plan_id", name="uq_plan_matches_company_plan"),
    )
    op.create_index("ix_plan_matches_company_id", "plan_matches", ["company_id"])
    op.create_index("ix_plan_matches_plan_id", "plan_matches", ["plan_id"])


def downgrade():
    op.drop_table("plan_matches")
    op.drop_table("planned_procurements")
