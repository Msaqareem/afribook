import click

from app.services.auth_service import PhoneAlreadyRegistered, ValidationError, create_admin_user
from app.utils.phone import mask_phone


def register_cli(app) -> None:
    @app.cli.command("create-admin")
    @click.option("--phone", prompt="Admin phone number")
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    def create_admin(phone, password):
        """Create a super-admin account (the only way admins are created)."""
        try:
            user = create_admin_user(phone, password)
        except ValidationError as exc:
            raise click.ClickException(str(exc))
        except PhoneAlreadyRegistered:
            raise click.ClickException("That phone number is already registered.")
        click.echo(f"Admin created for {mask_phone(user.phone_e164)}.")

    @app.cli.command("reset-admin-password")
    @click.option("--phone", prompt="Admin phone number")
    @click.option("--password", prompt="New password", hide_input=True, confirmation_prompt=True)
    def reset_admin_password(phone, password):
        """Set a new password for an existing ADMIN (works without SMS; needs access to this computer/server)."""
        from sqlalchemy import select

        from app.extensions import db
        from app.models.user import ROLE_ADMIN, User
        from app.services.auth_service import validate_password
        from app.utils.phone import normalize_ke_phone

        try:
            validate_password(password)
        except ValidationError as exc:
            raise click.ClickException(str(exc))
        e164 = normalize_ke_phone(phone)
        user = db.session.scalar(select(User).where(User.phone_e164 == e164)) if e164 else None
        if user is None or user.role != ROLE_ADMIN:
            raise click.ClickException("No admin account with that phone number.")
        user.set_password(password)      # also signs out every existing session of this admin
        db.session.commit()
        click.echo(f"Password changed for admin {mask_phone(user.phone_e164)}.")

    @app.cli.command("expire-holds")
    def expire_holds_cmd():
        """Mark expired payment holds as expired (run every minute by the worker in Bucket 7)."""
        from app.services.booking_service import expire_holds

        click.echo(f"Expired {expire_holds()} hold(s).")

    @app.cli.command("reconcile-payments")
    def reconcile_payments_cmd():
        """Ask the payment provider about payments whose callback is overdue (run every minute by the worker)."""
        from app.services.payment_service import reconcile_pending

        r = reconcile_pending()
        click.echo(f"checked {r['checked']}, resolved {r['resolved']}, timed out {r['timed_out']}.")

    @app.cli.command("send-sms")
    def send_sms_cmd():
        """Send queued SMS messages that are due (retries failures with back-off)."""
        from app.services.notification_service import send_due

        r = send_due()
        click.echo(f"sent {r['sent']}, will retry {r['retry']}, gave up {r['failed']}.")

    @app.cli.command("queue-reminders")
    def queue_reminders_cmd():
        """Queue reminder SMS for bookings starting within SMS_REMINDER_HOURS_BEFORE."""
        from app.services.notification_service import queue_reminders

        click.echo(f"queued {queue_reminders()} reminder(s).")

    @app.cli.command("run-jobs")
    def run_jobs_cmd():
        """One pass of ALL background jobs: expire holds, reconcile payments, queue reminders, send SMS."""
        from app.services.notification_service import run_jobs

        for name, value in run_jobs().items():
            click.echo(f"{name}: {value}")

    @app.cli.command("worker")
    @click.option("--interval", default=30, show_default=True, help="Seconds between passes.")
    def worker_cmd(interval):
        """Run all background jobs forever (keep this running next to `flask run`). Ctrl+C stops it."""
        import logging
        import time

        from app.services.notification_service import run_jobs

        log = logging.getLogger("worker")
        click.echo(f"Worker started: every {interval}s. Ctrl+C to stop.")
        while True:
            try:
                result = run_jobs()
                busy = {k: v for k, v in result.items() if v not in (0, {"sent": 0, "retry": 0, "failed": 0},
                                                                    {"checked": 0, "resolved": 0, "timed_out": 0})}
                if busy:
                    log.info("jobs: %s", busy)
            except Exception:
                log.exception("worker pass failed")
            time.sleep(max(5, int(interval)))