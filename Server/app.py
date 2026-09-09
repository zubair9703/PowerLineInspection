"""FastAPI application."""

from fastapi import FastAPI

from .routes import router


def create_app():
    app = FastAPI(title="PL Inspection", version="0.1.0")
    app.include_router(router)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return app
