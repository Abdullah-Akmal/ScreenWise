import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from app.api import applications, auth, feedback, interviews, jobs, public
from app.config import settings
from app.db import engine

# Setup logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger(__name__)

if settings.sentry_dsn:
    import sentry_sdk

    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        send_default_pii=False,
        traces_sample_rate=settings.sentry_traces_sample_rate,
    )

app = FastAPI(title="ScreenWise API", version="0.1.0")

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
for module in (auth, jobs, applications, interviews, public, feedback):
    app.include_router(module.router)

# Example health check
@app.get("/health")
def health():
    return {"ok": True}


@app.get("/health/ready")
def readiness():
    """Report whether this API can reach its required database."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        log.exception("Readiness check failed")
        return JSONResponse(status_code=503, content={"ok": False, "database": "unavailable"})
    return {"ok": True, "database": "ok"}


# Add startup/shutdown events for worker/background task monitoring
@app.on_event("startup")
async def startup_event():
    log.info("ScreenWise API starting up")

@app.on_event("shutdown")
async def shutdown_event():
    log.info("ScreenWise API shutting down")
