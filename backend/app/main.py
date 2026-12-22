"""API application. Every route sits under /api/v1 (TR-BE-02)."""

from fastapi import APIRouter, Depends, FastAPI

from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.core.ids import ids_in_range
from app.core.logging import configure_logging, install_request_logging
from app.models import registry  # noqa: F401 - registers every model
from app.modules.access.routes import router as access_router
from app.modules.appointments.routes import router as appointments_router
from app.modules.assessments.routes import router as assessments_router
from app.modules.audit import service as _audit  # noqa: F401 - installs the audit hook
from app.modules.audit.routes import router as activity_router
from app.modules.auth.routes import router as auth_router
from app.modules.billing.changes import changes_router as billing_changes_router
from app.modules.billing.dayclose import dayclose_router as billing_dayclose_router
from app.modules.billing.payments import payments_router as billing_payments_router
from app.modules.billing.prints import prints_router as billing_prints_router
from app.modules.billing.refunds import refunds_router as billing_refunds_router
from app.modules.billing.routes import router as billing_router
from app.modules.checklists.routes import router as checklists_router
from app.modules.consultations.notes import notes_router as consultation_notes_router
from app.modules.consultations.routes import router as consultations_router
from app.modules.files.routes import router as files_router
from app.modules.followups.routes import router as followups_router
from app.modules.health.routes import router as health_router
from app.modules.journeys.routes import router as journeys_router
from app.modules.masters.routes import router as masters_router
from app.modules.migration.routes import router as migration_router
from app.modules.notifications.routes import router as notifications_router
from app.modules.org.routes import router as org_router
from app.modules.patients.routes import router as patients_router
from app.modules.pharmacy.routes import router as pharmacy_router
from app.modules.settings.routes import router as settings_router

API_PREFIX = "/api/v1"


def create_app() -> FastAPI:
    settings = get_settings()  # refuses to start without SQLALCHEMY_DATABASE_URI
    configure_logging(settings.LOG_LEVEL)
    app = FastAPI(
        title="Renew Clinic API",
        version="0.1.0",
        openapi_url=f"{API_PREFIX}/openapi.json",
        docs_url=f"{API_PREFIX}/docs" if not settings.is_production_like else None,
        redoc_url=None,
    )
    install_error_handlers(app)
    install_request_logging(app)
    # An integer id past the database range answers 404 before it reaches a query (Verify R5).
    api = APIRouter(prefix=API_PREFIX, dependencies=[Depends(ids_in_range)])
    api.include_router(health_router)
    api.include_router(auth_router)
    api.include_router(files_router)
    api.include_router(org_router)
    api.include_router(access_router)
    api.include_router(activity_router)
    api.include_router(notifications_router)
    api.include_router(settings_router)
    api.include_router(masters_router)
    api.include_router(migration_router)
    api.include_router(patients_router)
    api.include_router(appointments_router)
    api.include_router(journeys_router)
    api.include_router(checklists_router)
    api.include_router(assessments_router)
    api.include_router(consultations_router)
    api.include_router(consultation_notes_router)
    # F-11: billing, payments and bill prints; each task of F-11 fills its own router.
    api.include_router(billing_router)
    api.include_router(billing_changes_router)
    api.include_router(billing_payments_router)
    api.include_router(billing_refunds_router)
    api.include_router(billing_dayclose_router)
    api.include_router(billing_prints_router)
    api.include_router(pharmacy_router)
    api.include_router(followups_router)
    app.include_router(api)
    return app
