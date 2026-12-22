from datetime import datetime
from typing import Optional

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db

SMS_QUEUED = "queued"
SMS_SENT = "sent"
SMS_FAILED = "failed"      # gave up after SMS_MAX_ATTEMPTS
SMS_STATUSES = (SMS_QUEUED, SMS_SENT, SMS_FAILED)

KIND_CONFIRMED_CUSTOMER = "booking_confirmed_customer"
KIND_CONFIRMED_BUSINESS = "booking_confirmed_business"
KIND_REMINDER_CUSTOMER = "booking_reminder_customer"
KIND_REVIEW_CUSTOMER = "payment_review_customer"
KIND_CANCELLED_CUSTOMER = "booking_cancelled_customer"
KIND_CANCELLED_BUSINESS = "booking_cancelled_business"


class SmsMessage(db.Model):
    """The SMS outbox. A row is written in the SAME database transaction as the event that causes it
    (for example the booking), so a confirmed booking always has its SMS queued, and a rolled-back one never does.
    A background command then sends queued rows and retries failures. `dedupe_key` makes queueing idempotent."""

    __tablename__ = "sms_messages"
    __table_args__ = (
        CheckConstraint("status IN ('queued','sent','failed')", name="status_valid"),
        Index("ix_sms_messages_due", "status", "next_attempt_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    dedupe_key: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    to_phone: Mapped[str] = mapped_column(String(16), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    booking_id: Mapped[Optional[int]] = mapped_column(ForeignKey("bookings.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default=SMS_QUEUED)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    provider_message_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
