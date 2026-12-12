"""marque blanche et suivi des dossiers

Marques (configuration, domaines personnalisés, images), rattachement des entreprises,
utilisateurs et paiements à une marque ; suivi de la check-list et des rappels.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-12
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "brands",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("slug", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_brands_slug", "brands", ["slug"], unique=True)
    op.create_table(
        "brand_assets",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("brand_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("mime", sa.String(length=40), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("sha", sa.String(length=64), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("height", sa.Integer(), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(["brand_id"], ["brands.id"], name="fk_brand_assets_brand", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("brand_id", "kind", name="uq_brand_assets_brand_kind"),
    )
    op.create_index("ix_brand_assets_brand_id", "brand_assets", ["brand_id"])
    op.create_table(
        "brand_domains",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("brand_id", sa.Integer(), nullable=False),
        sa.Column("domain", sa.String(length=253), nullable=False),
        sa.Column("token", sa.String(length=64), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_check_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(length=300), nullable=False, server_default=""),
        sa.ForeignKeyConstraint(["brand_id"], ["brands.id"], name="fk_brand_domains_brand", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_brand_domains_brand_id", "brand_domains", ["brand_id"])
    op.create_index("ix_brand_domains_domain", "brand_domains", ["domain"], unique=True)

    with op.batch_alter_table("companies") as b:
        b.add_column(sa.Column("brand_id", sa.Integer(), nullable=True))
        b.add_column(sa.Column("accepted_terms_at", sa.DateTime(timezone=True), nullable=True))
        b.create_index("ix_companies_brand_id", ["brand_id"])
        b.create_foreign_key("fk_companies_brand", "brands", ["brand_id"], ["id"])
    with op.batch_alter_table("matches") as b:
        b.add_column(sa.Column("checklist_done", sa.JSON(), nullable=False, server_default="[]"))
        b.add_column(sa.Column("reminded_at", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("created_at", sa.DateTime(timezone=True), nullable=True))
    with op.batch_alter_table("payments") as b:
        b.add_column(sa.Column("brand_id", sa.Integer(), nullable=True))
        b.add_column(sa.Column("commission_pct", sa.Float(), nullable=False, server_default="0"))
        b.create_index("ix_payments_brand_id", ["brand_id"])
        b.create_foreign_key("fk_payments_brand", "brands", ["brand_id"], ["id"])
    with op.batch_alter_table("subscriptions") as b:
        b.add_column(sa.Column("reminder_sent_at", sa.DateTime(timezone=True), nullable=True))
    with op.batch_alter_table("users") as b:
        b.add_column(sa.Column("brand_admin_id", sa.Integer(), nullable=True))
        b.create_foreign_key("fk_users_brand_admin", "brands", ["brand_admin_id"], ["id"])


def downgrade():
    with op.batch_alter_table("users") as b:
        b.drop_constraint("fk_users_brand_admin", type_="foreignkey")
        b.drop_column("brand_admin_id")
    with op.batch_alter_table("subscriptions") as b:
        b.drop_column("reminder_sent_at")
    with op.batch_alter_table("payments") as b:
        b.drop_constraint("fk_payments_brand", type_="foreignkey")
        b.drop_index("ix_payments_brand_id")
        b.drop_column("commission_pct")
        b.drop_column("brand_id")
    with op.batch_alter_table("matches") as b:
        b.drop_column("created_at")
        b.drop_column("reminded_at")
        b.drop_column("checklist_done")
    with op.batch_alter_table("companies") as b:
        b.drop_constraint("fk_companies_brand", type_="foreignkey")
        b.drop_index("ix_companies_brand_id")
        b.drop_column("accepted_terms_at")
        b.drop_column("brand_id")
    op.drop_table("brand_domains")
    op.drop_table("brand_assets")
    op.drop_table("brands")
