import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from apps.api.middleware import ObservabilityMiddleware, RateLimitMiddleware
from apps.api.routers import (
    auth,
    copilot,
    dashboard,
    erp,
    forecasting,
    health,
    imports,
    intelligence,
    inventory,
    jobs,
    notifications,
    optimization,
    organizations,
    products,
    purchase_orders,
    reports,
    stores,
    suppliers,
)
from packages.domain.config import get_settings

logger = structlog.get_logger("stocky.api")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Stocky API",
        description="Stocky – AI-Powered Inventory Intelligence & Decision System",
        version="0.1.0",
        openapi_url="/api/v1/openapi.json",
        docs_url="/api/v1/docs",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(RateLimitMiddleware, max_requests=400, window_seconds=60)
    app.add_middleware(ObservabilityMiddleware)

    @app.exception_handler(Exception)
    async def _unhandled_exception_handler(request: Request, exc: Exception):
        logger.error("unhandled_exception", path=str(request.url.path), error=str(exc))
        return JSONResponse(
            status_code=500,
            content={"detail": "An internal server error occurred."},
        )

    api_v1_prefix = "/api/v1"
    app.include_router(health.router, prefix=api_v1_prefix)
    app.include_router(auth.router, prefix=api_v1_prefix)
    app.include_router(organizations.router, prefix=api_v1_prefix)
    app.include_router(jobs.router, prefix=api_v1_prefix)
    app.include_router(stores.router, prefix=api_v1_prefix)
    app.include_router(suppliers.router, prefix=api_v1_prefix)
    app.include_router(products.router, prefix=api_v1_prefix)
    app.include_router(imports.router, prefix=api_v1_prefix)
    app.include_router(inventory.router, prefix=api_v1_prefix)
    app.include_router(dashboard.router, prefix=api_v1_prefix)
    app.include_router(forecasting.router, prefix=api_v1_prefix)
    app.include_router(intelligence.router, prefix=api_v1_prefix)
    app.include_router(optimization.router, prefix=api_v1_prefix)
    app.include_router(purchase_orders.router, prefix=api_v1_prefix)
    app.include_router(copilot.router, prefix=api_v1_prefix)
    app.include_router(reports.router, prefix=api_v1_prefix)
    app.include_router(notifications.router, prefix=api_v1_prefix)
    app.include_router(erp.router, prefix=api_v1_prefix)
    app.add_api_route("/metrics", health.metrics_endpoint, methods=["GET"], include_in_schema=False)

    return app


app = create_app()
