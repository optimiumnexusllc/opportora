"""décision « on y va ou pas » : capacité des entreprises, critères et dossiers

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-12
"""
import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("companies") as b:
        b.add_column(sa.Column("annual_turnover", sa.Float(), nullable=True))
        b.add_column(sa.Column("years_in_business", sa.Integer(), nullable=True))
        b.add_column(sa.Column("similar_contracts", sa.Integer(), nullable=True))
        b.add_column(sa.Column("staff_count", sa.Integer(), nullable=True))
    with op.batch_alter_table("tenders") as b:
        b.add_column(sa.Column("requirements", sa.JSON(), nullable=True))
    op.create_table(
        "tender_dossiers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("tender_id", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(length=200), nullable=False, server_default=""),
        sa.Column("pages", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("ocr", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("text", sa.Text(), nullable=False, server_default=""),
        sa.Column("requirements", sa.JSON(), nullable=False),
        sa.Column("engine", sa.String(length=20), nullable=False, server_default="rules"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], name="fk_tender_dossiers_company", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tender_id"], ["tenders.id"], name="fk_tender_dossiers_tender", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "tender_id", name="uq_tender_dossiers_company_tender"),
    )
    op.create_index("ix_tender_dossiers_company_id", "tender_dossiers", ["company_id"])
    op.create_index("ix_tender_dossiers_tender_id", "tender_dossiers", ["tender_id"])


def downgrade():
    op.drop_table("tender_dossiers")
    with op.batch_alter_table("tenders") as b:
        b.drop_column("requirements")
    with op.batch_alter_table("companies") as b:
        for c in ("staff_count", "similar_contracts", "years_in_business", "annual_turnover"):
            b.drop_column(c)
