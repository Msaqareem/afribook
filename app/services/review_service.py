"""Verified reviews: only completed bookings, one review per booking."""
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.booking import BOOKING_COMPLETED, Booking
from app.models.review import Review
from app.services.errors import ValidationError


def list_for_business(business_id: int, limit: int = 10) -> list[Review]:
    return list(db.session.scalars(select(Review).where(
        Review.business_id == business_id
    ).order_by(Review.created_at.desc()).limit(limit)))


def summary(business_id: int) -> dict:
    count, average = db.session.execute(select(
        func.count(Review.id), func.coalesce(func.avg(Review.rating), 0)
    ).where(Review.business_id == business_id)).one()
    return {"count": int(count or 0), "average": round(float(average or 0), 1)}


def get_for_booking(booking_id: int) -> Review | None:
    return db.session.scalar(select(Review).where(Review.booking_id == booking_id))


def create(booking: Booking, rating_raw, comment_raw, customer_name: str) -> Review:
    if booking.status != BOOKING_COMPLETED:
        raise ValidationError("You can only review a completed appointment.")
    if get_for_booking(booking.id):
        raise ValidationError("You have already reviewed this booking.")
    try:
        rating = int(rating_raw)
    except (TypeError, ValueError):
        raise ValidationError("Choose a star rating.") from None
    if not 1 <= rating <= 5:
        raise ValidationError("Choose a star rating.")
    comment = " ".join((comment_raw or "").split()) or None
    if comment and len(comment) > 500:
        raise ValidationError("Review must be 500 characters or fewer.")
    review = Review(
        business_id=booking.business_id, booking_id=booking.id,
        customer_name=(customer_name or "Customer")[:80], rating=rating, comment=comment,
    )
    db.session.add(review)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        raise ValidationError("This booking has already been reviewed.") from None
    return review
