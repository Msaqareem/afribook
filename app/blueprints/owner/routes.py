from datetime import datetime

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user

from app.models.business import PAYMENT_PAYBILL, PAYMENT_TILL
from app.models.user import ROLE_OWNER
from app.security import role_required
from app.services import availability_service, booking_admin_service, booking_service, business_service, catalog_service, photo_service
from app.utils.timeutil import utcnow
from app.services.errors import ValidationError
from app.utils.kenya import KENYA_COUNTIES

bp = Blueprint("owner", __name__)


def _profile_defaults(business) -> dict:
    if business is None:
        return {"contact_phone": current_user.phone_e164, "is_public": "on"}
    return {
        "name": business.name, "slug": business.slug, "category_id": str(business.category_id),
        "county": business.county, "address": business.address,
        "contact_phone": business.contact_phone, "description": business.description or "",
        "is_public": "on" if business.is_public else "",
    }


def _page_url(business) -> str:
    if business is None:
        return ""
    base = current_app.config.get("APP_BASE_URL") or request.host_url.rstrip("/")
    return f"{base}/{business.slug}"


def _owner_business():
    business = business_service.get_business_for_owner(current_user.id)
    if business is None:
        flash("Set up your business profile first.", "info")
    return business


@bp.get("/dashboard")
@role_required(ROLE_OWNER)
def dashboard():
    business = business_service.get_business_for_owner(current_user.id)
    total, active = catalog_service.count_services(business.id) if business else (0, 0)
    open_days = (sum(1 for _, w in availability_service.weekly_summary(business.id) if w)
                 if business else 0)
    stats = today_rows = None
    if business is not None:
        stats = booking_admin_service.stats(business)
        today_rows = booking_admin_service.list_bookings(business, "today")
    return render_template("owner/dashboard.html", business=business, service_total=total,
                           service_active=active, open_days=open_days, stats=stats, today_rows=today_rows,
                           now=utcnow(), page_url=_page_url(business))


@bp.route("/settings/profile", methods=["GET", "POST"])
@role_required(ROLE_OWNER)
def profile():
    business = business_service.get_business_for_owner(current_user.id)
    categories = business_service.list_active_categories()

    def render(values, status=200):
        return render_template(
            "owner/profile.html", business=business, values=values,
            category_options=[(c.id, c.name) for c in categories],
            county_options=[(name, name) for name in KENYA_COUNTIES],
        ), status

    if request.method == "POST":
        creating = business is None
        try:
            business = business_service.save_profile(current_user, request.form)
        except ValidationError as exc:
            flash(str(exc), "error")
            return render(request.form, 400)
        flash(
            ("Business created. Next, add your payment details." if current_app.config.get("BOOKING_MODE") == "online"
             else "Business created.") if creating else "Business profile saved.",
            "success",
        )
        online = current_app.config.get("BOOKING_MODE") == "online"
        if creating and not online:
            flash("Business created. Next, add your services and opening hours.", "success")
            return redirect(url_for("catalog.list_services"))
        return redirect(url_for("owner.payment" if creating and online else "owner.dashboard"))
    return render(_profile_defaults(business))


@bp.route("/settings/payment", methods=["GET", "POST"])
@role_required(ROLE_OWNER)
def payment():
    business = business_service.get_business_for_owner(current_user.id)
    if business is None:
        flash("Set up your business profile first.", "info")
        return redirect(url_for("owner.profile"))

    account = business.payment_account
    defaults = {
        "payment_type": account.payment_type if account else PAYMENT_TILL,
        "shortcode": account.shortcode if account else "",
        "account_reference_template": (account.account_reference_template or "") if account else "",
    }

    def render(values, status=200):
        return render_template(
            "owner/payment.html", business=business, account=account, values=values,
            till=PAYMENT_TILL, paybill=PAYMENT_PAYBILL,
        ), status

    if request.method == "POST":
        try:
            business_service.save_payment_account(business, request.form)
        except ValidationError as exc:
            flash(str(exc), "error")
            return render(request.form, 400)
        flash("Payment details saved.", "success")
        return redirect(url_for("owner.dashboard"))
    return render(defaults)



# ------------------------------------------------------------------------------- photos
@bp.route("/settings/photos", methods=["GET", "POST"])
@role_required(ROLE_OWNER)
def photos():
    business = _owner_business()
    if business is None:
        return redirect(url_for("owner.profile"))
    if request.method == "POST":
        try:
            photo_service.add(business, request.files.get("photo"), request.form.get("caption"))
            flash("Photo added to your booking page.", "success")
        except ValidationError as exc:
            flash(str(exc), "error")
        return redirect(url_for("owner.photos"))
    return render_template("owner/photos.html", business=business, photos=photo_service.list_for(business.id))


@bp.post("/settings/photos/<int:photo_id>/cover")
@role_required(ROLE_OWNER)
def photo_cover(photo_id):
    business = _owner_business()
    if business is None:
        return redirect(url_for("owner.profile"))
    try:
        photo_service.set_cover(business, photo_id)
        flash("Cover photo updated.", "success")
    except ValidationError as exc:
        flash(str(exc), "error")
    return redirect(url_for("owner.photos"))


@bp.post("/settings/photos/<int:photo_id>/delete")
@role_required(ROLE_OWNER)
def photo_delete(photo_id):
    business = _owner_business()
    if business is None:
        return redirect(url_for("owner.profile"))
    try:
        photo_service.delete(business, photo_id)
        flash("Photo deleted.", "success")
    except ValidationError as exc:
        flash(str(exc), "error")
    return redirect(url_for("owner.photos"))


# ------------------------------------------------------------------------------- bookings
@bp.get("/bookings")
@role_required(ROLE_OWNER)
def bookings():
    business = _owner_business()
    if business is None:
        return redirect(url_for("owner.profile"))
    scope = request.args.get("scope", "today")
    if scope not in booking_admin_service.SCOPES:
        scope = "today"
    return render_template("owner/bookings.html", business=business, scope=scope, now=utcnow(),
                           rows=booking_admin_service.list_bookings(business, scope))


@bp.post("/bookings/<int:booking_id>/<action>")
@role_required(ROLE_OWNER)
def booking_action(booking_id, action):
    business = _owner_business()
    if business is None:
        return redirect(url_for("owner.profile"))
    booking = booking_admin_service.get_for_business(business.id, booking_id)
    if booking is None or action not in ("cancel", "no-show", "done"):
        abort(404)
    try:
        if action == "cancel":
            booking_admin_service.cancel(booking, "owner")
            flash(f"Booking {booking.public_reference} cancelled. The customer has been texted and the time is open again.", "success")
        elif action == "no-show":
            booking_admin_service.mark_no_show(booking)
            flash(f"Booking {booking.public_reference} marked as no-show.", "success")
        else:
            booking_admin_service.mark_completed(booking)
            flash(f"Booking {booking.public_reference} marked as done.", "success")
    except booking_admin_service.BookingActionError as exc:
        flash(str(exc), "error")
    return redirect(request.form.get("next") or url_for("owner.bookings"))


@bp.route("/bookings/new", methods=["GET", "POST"])
@role_required(ROLE_OWNER)
def booking_new():
    """Owner adds a booking by hand (customer phoned or walked in). Pick service and day, then a free time."""
    business = _owner_business()
    if business is None:
        return redirect(url_for("owner.profile"))
    services = catalog_service.list_active_services(business.id)
    tz = availability_service._business_tz(business)
    today = utcnow().astimezone(tz).date()
    service = next((s for s in services if str(s.id) == request.values.get("service_id", "")), None)
    try:
        day = datetime.strptime(request.values.get("date", ""), "%Y-%m-%d").date()
    except ValueError:
        day = today
    day = max(day, today)
    if request.method == "POST" and service is not None:
        try:
            booking = booking_admin_service.create_manual(
                business, service.id, request.form.get("start"), request.form.get("name"), request.form.get("phone"))
        except (booking_service.SlotUnavailable, ValidationError) as exc:
            flash(str(exc), "error")
        else:
            flash(f"Booking {booking.public_reference} added. The customer has been texted.", "success")
            return redirect(url_for("owner.bookings", scope="upcoming"))
    slots = availability_service.get_slots_for_day(business, service, day) if service else []
    return render_template("owner/booking_new.html", business=business, services=services, service=service,
                           day=day, today=today, slots=slots, values=request.values)
