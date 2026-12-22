"""bookings can be cancelled / marked no-show; a cancelled booking frees its time slot

Revision ID: 0010_cancel_no_show
Revises: 0009_venue_bookings
Create Date: 2026-12-22

"""
from alembic import op
import sqlalchemy as sa

revision = "0010_cancel_no_show"
down_revision = "0009_venue_bookings"
branch_labels = None
depends_on = None

TIMESTAMP = sa.DateTime(timezone=True)


def upgrade():
    op.add_column("bookings", sa.Column("cancelled_at", TIMESTAMP, nullable=True))
    op.add_column("bookings", sa.Column("cancelled_by", sa.String(length=10), nullable=True))
    op.drop_constraint(op.f("ck_bookings_status_valid"), "bookings", type_="check")
    op.create_check_constraint(op.f("ck_bookings_status_valid"), "bookings",
                               "status IN ('confirmed','completed','cancelled','no_show')")
    # Cancelled bookings no longer block the calendar.
    op.execute("ALTER TABLE bookings DROP CONSTRAINT ex_bookings_no_overlap")
    op.execute(
        "ALTER TABLE bookings ADD CONSTRAINT ex_bookings_no_overlap "
        "EXCLUDE USING gist (business_id WITH =, tstzrange(starts_at, ends_at, '[)') WITH &&) "
        "WHERE (status <> 'cancelled')"
    )


def downgrade():
    left = op.get_bind().execute(sa.text("SELECT count(*) FROM bookings WHERE status IN ('cancelled','no_show')")).scalar()
    if left:
        raise RuntimeError(f"Cannot downgrade: {left} cancelled/no-show booking(s) exist. Handle them first.")
    op.execute("ALTER TABLE bookings DROP CONSTRAINT ex_bookings_no_overlap")
    op.execute(
        "ALTER TABLE bookings ADD CONSTRAINT ex_bookings_no_overlap "
        "EXCLUDE USING gist (business_id WITH =, tstzrange(starts_at, ends_at, '[)') WITH &&)"
    )
    op.drop_constraint(op.f("ck_bookings_status_valid"), "bookings", type_="check")
    op.create_check_constraint(op.f("ck_bookings_status_valid"), "bookings", "status IN ('confirmed','completed')")
    op.drop_column("bookings", "cancelled_by")
    op.drop_column("bookings", "cancelled_at")
