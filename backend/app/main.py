"""FastAPI application factory."""

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.core import audit_router, health
from app.core.config import Settings, get_settings
from app.core.errors import install_error_handlers
from app.core.logging import RequestContextMiddleware, configure_logging
from app.core.ratelimit import SlidingWindowLimiter
from app.core.security_headers import SecurityHeadersMiddleware
from app.modules.academics import router as academics_router
from app.modules.attendance import router as attendance_router
from app.modules.fees import router as fees_router
from app.modules.invoices import router as invoices_router
from app.modules.jobs import router as jobs_router
from app.modules.notices import router as notices_router
from app.modules.notifications import router as notifications_router
from app.modules.payments import router as payments_router
from app.modules.payroll import router as payroll_router
from app.modules.privacy import router as privacy_router
from app.modules.reports import router as reports_router
from app.modules.schools import router as schools_router
from app.modules.students import router as students_router
from app.modules.upi import router as upi_router
from app.modules.users import router as users_router

API_V1_PREFIX = "/api/v1"


def build_api_router() -> APIRouter:
    api = APIRouter(prefix=API_V1_PREFIX)
    api.include_router(health.router)
    api.include_router(users_router.auth_router)
    api.include_router(users_router.me_router)
    api.include_router(users_router.teachers_router)
    api.include_router(schools_router.router)
    api.include_router(audit_router.router)
    api.include_router(academics_router.router)
    api.include_router(students_router.router)
    api.include_router(students_router.webhook_router)
    api.include_router(students_router.intake_router)
    api.include_router(fees_router.router)
    api.include_router(payments_router.router)
    api.include_router(invoices_router.router)
    api.include_router(jobs_router.router)
    api.include_router(notifications_router.router)
    api.include_router(notices_router.router)
    api.include_router(attendance_router.students_router)
    api.include_router(attendance_router.teachers_router)
    api.include_router(attendance_router.holidays_router)
    api.include_router(payroll_router.router)
    api.include_router(reports_router.router)
    api.include_router(reports_router.exports_router)
    api.include_router(upi_router.router)
    api.include_router(privacy_router.router)
    return api


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    # OpenAPI docs only outside production (brief §9).
    docs_enabled = not settings.is_production
    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        docs_url="/api/docs" if docs_enabled else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if docs_enabled else None,
    )
    app.state.auth_limiter = SlidingWindowLimiter(settings.auth_rate_limit_per_minute)

    install_error_handlers(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
    )
    app.add_middleware(RequestContextMiddleware)
    # Outermost: error responses and CORS preflights get the headers too.
    app.add_middleware(SecurityHeadersMiddleware, hsts=settings.is_production)

    app.include_router(health.root_router)
    app.include_router(build_api_router())
    return app


app = create_app()
