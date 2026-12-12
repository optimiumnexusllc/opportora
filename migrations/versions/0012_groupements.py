"""espace de groupement

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-12
"""
import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "consortia",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("tender_id", sa.Integer(), nullable=False),
        sa.Column("lead_company_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False, server_default=""),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="preparation"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["tender_id"], ["tenders.id"], name="fk_consortia_tender", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["lead_company_id"], ["companies.id"], name="fk_consortia_lead", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tender_id", "lead_company_id", name="uq_consortia_tender_lead"),
    )
    op.create_index("ix_consortia_tender_id", "consortia", ["tender_id"])
    op.create_index("ix_consortia_lead_company_id", "consortia", ["lead_company_id"])
    op.create_table(
        "consortium_members",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("consortium_id", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False, server_default="membre"),
        sa.Column("share_pct", sa.Float(), nullable=True),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["consortium_id"], ["consortia.id"], name="fk_cmembers_consortium", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], name="fk_cmembers_company", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("consortium_id", "company_id", name="uq_consortium_members"),
    )
    op.create_index("ix_consortium_members_consortium_id", "consortium_members", ["consortium_id"])
    op.create_index("ix_consortium_members_company_id", "consortium_members", ["company_id"])
    op.create_table(
        "consortium_tasks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("consortium_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("assignee_company_id", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="a_faire"),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["consortium_id"], ["consortia.id"], name="fk_ctasks_consortium", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["assignee_company_id"], ["companies.id"], name="fk_ctasks_assignee", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_consortium_tasks_consortium_id", "consortium_tasks", ["consortium_id"])
    op.create_table(
        "consortium_messages",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("consortium_id", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["consortium_id"], ["consortia.id"], name="fk_cmessages_consortium", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], name="fk_cmessages_company", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_cmessages_user", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_consortium_messages_consortium_id", "consortium_messages", ["consortium_id"])


def downgrade():
    for table in ("consortium_messages", "consortium_tasks", "consortium_members", "consortia"):
        op.drop_table(table)
