from pathlib import Path

from flask import Blueprint, abort, current_app, redirect, render_template, send_from_directory, url_for
from sqlalchemy import select

from app.extensions import db
from app.models.photo import BusinessPhoto
from flask_login import current_user

from app.security import home_endpoint_for
from app.services import availability_service, business_service, catalog_service, photo_service, review_service

bp = Blueprint("public", __name__)


@bp.get("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for(home_endpoint_for(current_user)))
    return render_template("public/index.html")


@bp.get("/terms")
def terms():
    return render_template("public/terms.html")


@bp.get("/privacy")
def privacy():
    return render_template("public/privacy.html")


@bp.get("/<slug>")
def business_page(slug):
    """Public booking page: afribook.co.ke/<slug>. Static routes (e.g. /login) always win over this."""
    business, preview = business_service.get_viewable_business(slug, current_user)
    if business is None:
        abort(404)
    services = catalog_service.list_active_services(business.id)  # inactive services are never shown
    return render_template(
        "public/business.html", business=business, preview=preview, services=services,
        hours=availability_service.weekly_summary(business.id),
        photos=photo_service.list_for(business.id),
        rating=review_service.summary(business.id),
        reviews=review_service.list_for_business(business.id, limit=10),
    )


@bp.get("/<slug>/photo/<filename>")
def business_photo(slug, filename):
    business, preview = business_service.get_viewable_business(slug, current_user)
    if business is None:
        abort(404)
    photo = db.session.scalar(select(BusinessPhoto).where(
        BusinessPhoto.business_id == business.id, BusinessPhoto.filename == filename))
    if photo is None:
        abort(404)
    folder = Path(current_app.config["UPLOAD_FOLDER"]) / str(business.id)
    return send_from_directory(folder, photo.filename)
