"""FastAPI application."""

from fastapi import FastAPI

from .routes import inspections, media


def create_app():
    app = FastAPI(title="PL Inspection", version="0.1.0")
    app.include_router(inspections)
    app.include_router(media)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return app
