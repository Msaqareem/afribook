"""Validated, resized business photo uploads and cover-photo management."""
import io
import uuid
from pathlib import Path

from flask import current_app
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import func, select, update

from app.extensions import db
from app.models.business import Business
from app.models.photo import BusinessPhoto
from app.services.errors import ValidationError

MAX_PHOTOS = 6
MAX_BYTES = 2 * 1024 * 1024
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}


def _folder(business_id: int) -> Path:
    return Path(current_app.config["UPLOAD_FOLDER"]) / str(business_id)


def list_for(business_id: int) -> list[BusinessPhoto]:
    return list(db.session.scalars(select(BusinessPhoto).where(
        BusinessPhoto.business_id == business_id
    ).order_by(BusinessPhoto.is_cover.desc(), BusinessPhoto.sort_order, BusinessPhoto.id)))


def _normalise_image(data: bytes) -> bytes:
    try:
        with Image.open(io.BytesIO(data)) as probe:
            if probe.format not in ALLOWED_FORMATS:
                raise ValidationError("Use a JPG, PNG or WebP image.")
            probe.verify()
        with Image.open(io.BytesIO(data)) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
            output = io.BytesIO()
            image.save(output, format="JPEG", quality=82, optimize=True, progressive=True)
            return output.getvalue()
    except ValidationError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise ValidationError("That image file is invalid or too large to process.") from None


def add(business: Business, storage, caption: str | None) -> BusinessPhoto:
    count = db.session.scalar(select(func.count()).select_from(BusinessPhoto).where(
        BusinessPhoto.business_id == business.id
    )) or 0
    if count >= MAX_PHOTOS:
        raise ValidationError(f"You can add up to {MAX_PHOTOS} photos.")
    if storage is None or not storage.filename:
        raise ValidationError("Choose a photo to upload.")
    data = storage.read(MAX_BYTES + 1)
    if not data:
        raise ValidationError("That file is empty.")
    if len(data) > MAX_BYTES:
        raise ValidationError("Photo must be 2 MB or smaller.")
    caption = " ".join((caption or "").split()) or None
    if caption and len(caption) > 120:
        raise ValidationError("Caption must be 120 characters or fewer.")
    jpeg = _normalise_image(data)
    filename = f"{uuid.uuid4().hex}.jpg"
    folder = _folder(business.id)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / filename
    path.write_bytes(jpeg)
    try:
        photo = BusinessPhoto(
            business_id=business.id, filename=filename, caption=caption,
            sort_order=int(count), is_cover=(count == 0),
        )
        db.session.add(photo)
        db.session.commit()
        return photo
    except Exception:
        db.session.rollback()
        path.unlink(missing_ok=True)
        raise


def set_cover(business: Business, photo_id: int) -> None:
    photo = db.session.get(BusinessPhoto, photo_id)
    if photo is None or photo.business_id != business.id:
        raise ValidationError("Photo not found.")
    db.session.execute(update(BusinessPhoto).where(
        BusinessPhoto.business_id == business.id
    ).values(is_cover=False))
    photo.is_cover = True
    db.session.commit()


def delete(business: Business, photo_id: int) -> None:
    photo = db.session.get(BusinessPhoto, photo_id)
    if photo is None or photo.business_id != business.id:
        raise ValidationError("Photo not found.")
    was_cover, filename = photo.is_cover, photo.filename
    db.session.delete(photo)
    db.session.commit()
    (_folder(business.id) / filename).unlink(missing_ok=True)
    if was_cover:
        next_photo = db.session.scalar(select(BusinessPhoto).where(
            BusinessPhoto.business_id == business.id
        ).order_by(BusinessPhoto.sort_order, BusinessPhoto.id).limit(1))
        if next_photo:
            next_photo.is_cover = True
            db.session.commit()
