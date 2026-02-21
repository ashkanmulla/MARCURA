"""
Port Tariff Calculator API — FastAPI entry point.
"""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger

from app.api.routes import router
from app.config import get_settings


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title="Port Tariff Calculator API",
        description=(
            "AI-powered Transnet port dues calculator. "
            "Uses RAG + LLM to extract rules from the Tariff Book PDF "
            "and compute Light, Port, VTS, Towage, Pilotage, and Running Lines dues."
        ),
        version=settings.api_version,
        docs_url="/docs",
        redoc_url="/redoc",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(router, prefix="/api")

    @app.on_event("startup")
    async def startup():
        logger.info(f"Port Tariff API v{settings.api_version} starting up")
        logger.info(f"LLM provider: {settings.llm_provider} | Model: {settings.ollama_model}")

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn
    settings = get_settings()
    uvicorn.run(
        "app.main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=True,
        log_level="info",
    )
