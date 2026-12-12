"""assistant WhatsApp

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-12
"""
import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("companies") as b:
        b.add_column(sa.Column("whatsapp_digits", sa.String(length=20), nullable=False, server_default=""))
        b.create_index("ix_companies_whatsapp_digits", ["whatsapp_digits"])
    # numéros déjà saisis : on ne garde que les chiffres
    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id, notify_whatsapp FROM companies WHERE notify_whatsapp <> ''")).fetchall()
    for cid, phone in rows:
        conn.execute(sa.text("UPDATE companies SET whatsapp_digits = :d WHERE id = :i"),
                     {"d": "".join(ch for ch in phone if ch.isdigit())[:20], "i": cid})
    op.create_table(
        "wa_messages",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("wa_id", sa.String(length=120), nullable=False),
        sa.Column("phone", sa.String(length=20), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=True),
        sa.Column("direction", sa.String(length=3), nullable=False, server_default="in"),
        sa.Column("kind", sa.String(length=20), nullable=False, server_default="text"),
        sa.Column("text", sa.Text(), nullable=False, server_default=""),
        sa.Column("tender_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], name="fk_wa_messages_company", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_wa_messages_wa_id", "wa_messages", ["wa_id"], unique=True)
    op.create_index("ix_wa_messages_phone", "wa_messages", ["phone"])
    op.create_index("ix_wa_messages_company_id", "wa_messages", ["company_id"])
    op.create_index("ix_wa_messages_created_at", "wa_messages", ["created_at"])


def downgrade():
    op.drop_table("wa_messages")
    with op.batch_alter_table("companies") as b:
        b.drop_index("ix_companies_whatsapp_digits")
        b.drop_column("whatsapp_digits")
