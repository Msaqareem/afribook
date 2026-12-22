"""Run the SMS / reminder / housekeeping loop inside the web process (RUN_BACKGROUND_JOBS=true).

This replaces a separate `flask worker` service so one cheap web service is enough. It is safe if several
copies run (the SMS sender uses row locks, reminders are de-duplicated). `flask worker` still works too.
"""
import logging
import threading
import time

log = logging.getLogger(__name__)
_started = False


def start_background_jobs(app, interval_seconds: int = 30) -> None:
    global _started
    if _started:
        return
    _started = True

    def loop():
        from app.extensions import db
        from app.services import notification_service

        log.info("background jobs started (every %ss)", interval_seconds)
        while True:
            try:
                with app.app_context():
                    try:
                        notification_service.run_jobs()
                    finally:
                        db.session.remove()
            except Exception:
                log.exception("background job loop error")
            time.sleep(interval_seconds)

    threading.Thread(target=loop, name="afribook-jobs", daemon=True).start()
