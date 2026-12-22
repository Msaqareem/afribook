"""business photos and verified reviews

Revision ID: 0011_photos_reviews
Revises: 0010_cancel_no_show
"""
from alembic import op
import sqlalchemy as sa

revision = "0011_photos_reviews"
down_revision = "0010_cancel_no_show"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "business_photos",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("business_id", sa.Integer(), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("filename", sa.String(80), nullable=False),
        sa.Column("caption", sa.String(120), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_cover", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("business_id", "filename", name="uq_business_photo_file"),
    )
    op.create_index("ix_business_photos_business", "business_photos", ["business_id", "sort_order"])
    op.create_index("ux_business_photos_cover", "business_photos", ["business_id"],
                    unique=True, postgresql_where=sa.text("is_cover"))

    op.create_table(
        "reviews",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("business_id", sa.Integer(), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("booking_id", sa.Integer(), sa.ForeignKey("bookings.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("customer_name", sa.String(80), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.Column("comment", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("rating BETWEEN 1 AND 5", name="rating_range"),
        sa.UniqueConstraint("booking_id", name="uq_review_per_booking"),
    )
    op.create_index("ix_reviews_business_created", "reviews", ["business_id", "created_at"])


def downgrade():
    op.drop_index("ix_reviews_business_created", table_name="reviews")
    op.drop_table("reviews")
    op.drop_index("ux_business_photos_cover", table_name="business_photos")
    op.drop_index("ix_business_photos_business", table_name="business_photos")
    op.drop_table("business_photos")
