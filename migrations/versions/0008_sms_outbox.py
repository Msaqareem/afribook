"""sms_messages outbox (confirmations, reminders, retries)

Revision ID: 0008_sms_outbox
Revises: 0007_payments
Create Date: 2026-11-08

"""
from alembic import op
import sqlalchemy as sa

revision = "0008_sms_outbox"
down_revision = "0007_payments"
branch_labels = None
depends_on = None

TIMESTAMP = sa.DateTime(timezone=True)


def upgrade():
    op.create_table(
        "sms_messages",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("dedupe_key", sa.String(length=80), nullable=False),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("to_phone", sa.String(length=16), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("booking_id", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("next_attempt_at", TIMESTAMP, server_default=sa.text("now()"), nullable=False),
        sa.Column("sent_at", TIMESTAMP, nullable=True),
        sa.Column("provider_message_id", sa.String(length=80), nullable=True),
        sa.Column("last_error", sa.String(length=120), nullable=True),
        sa.Column("created_at", TIMESTAMP, server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status IN ('queued','sent','failed')", name=op.f("ck_sms_messages_status_valid")),
        sa.ForeignKeyConstraint(["booking_id"], ["bookings.id"], name=op.f("fk_sms_messages_booking_id_bookings"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sms_messages")),
        sa.UniqueConstraint("dedupe_key", name=op.f("uq_sms_messages_dedupe_key")),
    )
    op.create_index("ix_sms_messages_due", "sms_messages", ["status", "next_attempt_at"], unique=False)
    op.execute("ALTER TABLE sms_messages ENABLE ROW LEVEL SECURITY")


def downgrade():
    op.drop_index("ix_sms_messages_due", table_name="sms_messages")
    op.drop_table("sms_messages")
