from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import asyncio
from contextlib import asynccontextmanager, suppress
from app.config.settings import settings
from app.database.connection import connect_db, close_db, get_db
from app.services.bootstrap import bootstrap_accounts, configured_bootstrap_accounts
from app.services.room_transfers import run_room_transfers
from app.services.whatsapp_delivery import run_whatsapp
from app.api.routes import auth, dashboard, properties, units, tenants, rent, maintenance, super_admin, smtp, bookings, whatsapp
from app.api.routes import whatsapp_business
from app.api.routes.misc import (
    router as document_router,
    expense_router,
    notification_router,
    agreement_router,
    announcement_router,
    tenant_dashboard_router,
)
import os
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    accounts = configured_bootstrap_accounts(settings)
    await connect_db()
    try:
        if accounts:
            await bootstrap_accounts(get_db(), accounts)
        os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
        logger.info(f"PropertyHub API started — {settings.APP_ENV}")
        transfer_worker = asyncio.create_task(run_room_transfers(get_db()))
        whatsapp_worker = asyncio.create_task(run_whatsapp(get_db(), settings))
        try:
            yield
        finally:
            for worker in (transfer_worker, whatsapp_worker):
                worker.cancel()
            for worker in (transfer_worker, whatsapp_worker):
                with suppress(asyncio.CancelledError):
                    await worker
    finally:
        await close_db()
        logger.info("PropertyHub API stopped")


app = FastAPI(
    title="PropertyHub Multi-Tenant API",
    version=settings.APP_VERSION,
    description="Multi-Building Rental & Tenant Management Multi-Tenant SaaS API",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
)

@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, error: RequestValidationError):
    if request.method in ("POST", "PUT") and request.url.path.startswith("/api/v1/super-admin/organizations"):
        # Pydantic validation errors can include the submitted input, including a key.
        detail = [{field: item[field] for field in ("loc", "msg", "type")} for item in error.errors()]
        return JSONResponse(status_code=422, content={"detail": detail})
    return await request_validation_exception_handler(request, error)


# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)

# Static files for uploads
if os.path.exists(settings.UPLOAD_DIR):
    app.mount("/uploads", StaticFiles(directory=settings.UPLOAD_DIR), name="uploads")

# Routes
API_PREFIX = "/api/v1"
app.include_router(auth.router, prefix=API_PREFIX)
app.include_router(whatsapp.router, prefix=API_PREFIX)
app.include_router(whatsapp_business.router, prefix=API_PREFIX)
app.include_router(super_admin.router, prefix=API_PREFIX)
app.include_router(dashboard.router, prefix=API_PREFIX)
app.include_router(bookings.router, prefix=API_PREFIX)
app.include_router(properties.router, prefix=API_PREFIX)
app.include_router(units.router, prefix=API_PREFIX)
app.include_router(tenants.router, prefix=API_PREFIX)
app.include_router(rent.router, prefix=API_PREFIX)
app.include_router(maintenance.router, prefix=API_PREFIX)
app.include_router(smtp.router, prefix=API_PREFIX)
app.include_router(document_router, prefix=API_PREFIX)
app.include_router(expense_router, prefix=API_PREFIX)
app.include_router(notification_router, prefix=API_PREFIX)
app.include_router(agreement_router, prefix=API_PREFIX)
app.include_router(announcement_router, prefix=API_PREFIX)
app.include_router(tenant_dashboard_router, prefix=API_PREFIX)


@app.get("/api/health")
async def health():
    return {"status": "ok", "app": settings.APP_NAME, "version": settings.APP_VERSION}
