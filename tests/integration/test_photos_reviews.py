from datetime import timedelta
from io import BytesIO

import pytest

from PIL import Image
from sqlalchemy import select

from app.extensions import db
from app.models.booking import Booking, BookingIntent
from app.models.photo import BusinessPhoto
from app.models.review import Review
from app.services import booking_admin_service, review_service
from app.services.errors import ValidationError
from tests.integration.test_booking import hold, open_shop
from tests.integration.test_services import owner_with_business


def png_file():
    stream = BytesIO()
    Image.new("RGB", (48, 32), "seagreen").save(stream, format="PNG")
    stream.seek(0)
    return stream


def test_owner_can_upload_set_cover_and_delete_business_photos(app, tmp_path):
    app.config["UPLOAD_FOLDER"] = str(tmp_path)
    owner = owner_with_business(app)
    owner.post("/settings/photos", data={
        "photo": (png_file(), "front.png"), "caption": "Front desk"
    }, content_type="multipart/form-data")
    owner.post("/settings/photos", data={
        "photo": (png_file(), "inside.png"), "caption": "Inside"
    }, content_type="multipart/form-data")

    with app.app_context():
        photos = list(db.session.scalars(select(BusinessPhoto).order_by(BusinessPhoto.id)))
        assert len(photos) == 2
        first_id, second_id = photos[0].id, photos[1].id
        assert photos[0].is_cover is True
        assert photos[0].filename.endswith(".jpg")

    owner.post(f"/settings/photos/{second_id}/cover")
    with app.app_context():
        assert db.session.get(BusinessPhoto, first_id).is_cover is False
        assert db.session.get(BusinessPhoto, second_id).is_cover is True

    page = app.test_client().get("/glow-salon")
    assert page.status_code == 200 and b"Front desk" in page.data
    with app.app_context():
        photo = db.session.get(BusinessPhoto, second_id)
        image_response = app.test_client().get(f"/glow-salon/photo/{photo.filename}")
        assert image_response.status_code == 200
        assert image_response.mimetype == "image/jpeg"

    owner.post(f"/settings/photos/{second_id}/delete")
    with app.app_context():
        assert db.session.get(BusinessPhoto, second_id) is None
        assert db.session.get(BusinessPhoto, first_id).is_cover is True


def test_photo_upload_rejects_invalid_image_and_more_than_six(app, tmp_path):
    app.config["UPLOAD_FOLDER"] = str(tmp_path)
    owner = owner_with_business(app)
    bad = owner.post("/settings/photos", data={
        "photo": (BytesIO(b"not an image"), "bad.png")
    }, content_type="multipart/form-data")
    assert bad.status_code == 302
    with app.app_context():
        assert list(db.session.scalars(select(BusinessPhoto))) == []

    for i in range(6):
        owner.post("/settings/photos", data={
            "photo": (png_file(), f"photo-{i}.png")
        }, content_type="multipart/form-data")
    owner.post("/settings/photos", data={
        "photo": (png_file(), "seventh.png")
    }, content_type="multipart/form-data")
    with app.app_context():
        assert len(list(db.session.scalars(select(BusinessPhoto)))) == 6


def test_only_completed_bookings_can_leave_one_verified_review(app):
    app.config["BOOKING_MODE"] = "venue"
    open_shop(app)
    hold(app)
    with app.app_context():
        booking = db.session.scalar(select(Booking))
        intent = db.session.get(BookingIntent, booking.booking_intent_id)
        with pytest.raises(ValidationError):
            review_service.create(booking, "5", "Too early", intent.customer_name)
        booking_admin_service.mark_completed(booking, now=booking.starts_at + timedelta(hours=1))
        review_service.create(booking, "5", "Great service", intent.customer_name)
        with pytest.raises(ValidationError):
            review_service.create(booking, "4", "Second review", intent.customer_name)
        saved = db.session.scalar(select(Review))
        assert saved.rating == 5 and saved.comment == "Great service"
        token = intent.public_token
    response = app.test_client().get(f"/booking-status/{token}")
    assert response.status_code == 200 and b"Thanks for sharing your experience" in response.data


def test_customer_can_submit_review_from_completed_booking_status_link(app):
    app.config["BOOKING_MODE"] = "venue"
    open_shop(app)
    hold(app)
    with app.app_context():
        booking = db.session.scalar(select(Booking))
        intent = db.session.get(BookingIntent, booking.booking_intent_id)
        booking_admin_service.mark_completed(booking, now=booking.starts_at + timedelta(hours=1))
        token = intent.public_token
    response = app.test_client().post(f"/booking-status/{token}/review", data={
        "rating": "4", "comment": "Friendly and quick"
    })
    assert response.status_code == 302
    with app.app_context():
        saved = db.session.scalar(select(Review))
        assert saved.rating == 4 and saved.comment == "Friendly and quick"
    page = app.test_client().get("/glow-salon")
    assert b"Verified booking" in page.data and b"Friendly and quick" in page.data
