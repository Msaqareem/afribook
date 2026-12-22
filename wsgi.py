from app import create_app

app = create_app()

if app.config.get("RUN_BACKGROUND_JOBS") and not app.testing:
    from app.background import start_background_jobs

    start_background_jobs(app)
