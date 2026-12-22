"""pay-at-venue bookings: bookings.payment_mode, payment_attempt_id becomes optional

Revision ID: 0009_venue_bookings
Revises: 0008_sms_outbox
Create Date: 2026-12-21

"""
from alembic import op
import sqlalchemy as sa

revision = "0009_venue_bookings"
down_revision = "0008_sms_outbox"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("bookings", sa.Column("payment_mode", sa.String(length=10), server_default="online", nullable=False))
    op.alter_column("bookings", "payment_attempt_id", existing_type=sa.Integer(), nullable=True)
    op.create_check_constraint(op.f("ck_bookings_payment_mode_valid"), "bookings", "payment_mode IN ('online','venue')")
    op.create_check_constraint(op.f("ck_bookings_online_has_attempt"), "bookings",
                               "payment_mode = 'venue' OR payment_attempt_id IS NOT NULL")


def downgrade():
    left = op.get_bind().execute(sa.text("SELECT count(*) FROM bookings WHERE payment_mode = 'venue'")).scalar()
    if left:
        raise RuntimeError(f"Cannot downgrade: {left} pay-at-venue booking(s) have no payment attempt. Handle them first.")
    op.drop_constraint(op.f("ck_bookings_online_has_attempt"), "bookings", type_="check")
    op.drop_constraint(op.f("ck_bookings_payment_mode_valid"), "bookings", type_="check")
    op.alter_column("bookings", "payment_attempt_id", existing_type=sa.Integer(), nullable=False)
    op.drop_column("bookings", "payment_mode")
