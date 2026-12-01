from contextlib import asynccontextmanager
from threading import Lock

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import FileResponse
from starlette.staticfiles import StaticFiles

from app.applications import ApplicationInput, get_application, update_application
from app.career_ops import CareerOpsError, scan_and_import
from app.config import CHECKOUT, Settings
from app.db import database_engine
from app.google_sheets import SheetsError, sync_google_sheets
from app.job_matching import MatchDecision, list_match_reviews, resolve_match_review
from app.jobs import list_jobs
from app.workspaces import WorkspaceInput, create_workspace, list_workspaces


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    engine = database_engine(settings.database_path)
    scanning = Lock()

    @asynccontextmanager
    async def lifespan(_app):
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(
        title="CareerLift", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
    )

    @app.middleware("http")
    async def guard_writes(request: Request, call_next):
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            expected_origin = f"{request.url.scheme}://{request.url.netloc}"
            if request.headers.getlist("origin") != [expected_origin]:
                return JSONResponse({"detail": "Same-origin request required"}, status_code=403)
        return await call_next(request)

    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"], www_redirect=False
    )

    @app.get("/api/health")
    def health():
        if not settings.database_path.is_file():
            raise HTTPException(status_code=503, detail="Database setup required")
        try:
            with engine.connect() as connection:
                revision = connection.execute(text("SELECT version_num FROM alembic_version"))
                if revision.scalar() is None:
                    raise HTTPException(status_code=503, detail="Database setup required")
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Database unavailable") from None
        return {"status": "ok"}

    @app.post("/api/google-sheets/sync")
    def sync():
        try:
            return sync_google_sheets(engine, settings.google_spreadsheet_id)
        except SheetsError as error:
            raise HTTPException(status_code=error.status_code, detail=str(error)) from None
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Check local database migrations.") from None

    @app.post("/api/career-ops/scan")
    def scan():
        if not scanning.acquire(blocking=False):
            raise HTTPException(status_code=409, detail="A Career Ops scan is already running.")
        try:
            return scan_and_import(engine, settings.career_ops_checkout, settings.career_ops_portals)
        except CareerOpsError as error:
            raise HTTPException(status_code=error.status_code, detail=str(error)) from None
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Check local database migrations.") from None
        finally:
            scanning.release()

    @app.get("/api/job-matches")
    def job_matches():
        try:
            return list_match_reviews(engine)
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Could not load matching suggestions.") from None

    @app.post("/api/job-matches/{review_id}/resolve")
    def decide_match(review_id: int, decision: MatchDecision):
        try:
            job_id = resolve_match_review(engine, review_id, decision.job_id)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from None
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Could not save the match decision.") from None
        if job_id is None:
            raise HTTPException(status_code=404, detail="This matching suggestion is no longer pending.")
        return {"job_id": job_id}

    @app.get("/api/workspaces")
    def workspaces():
        try:
            return list_workspaces(engine)
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Check local database migrations.") from None

    @app.post("/api/workspaces", status_code=201)
    def add_workspace(workspace: WorkspaceInput):
        try:
            return create_workspace(engine, workspace)
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Check local database migrations.") from None

    @app.get("/api/jobs")
    def job_board():
        try:
            return list_jobs(engine)
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Check local database migrations.") from None

    @app.get("/api/jobs/{job_id}/application")
    def application_detail(job_id: int):
        try:
            application = get_application(engine, job_id)
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Could not load the application.") from None
        if application is None:
            raise HTTPException(status_code=404, detail="Job not found.")
        return application

    @app.put("/api/jobs/{job_id}/application")
    def save_application(job_id: int, payload: ApplicationInput):
        try:
            application = update_application(engine, job_id, payload)
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Could not save the application.") from None
        if application is None:
            raise HTTPException(status_code=404, detail="Job not found.")
        return application

    frontend = CHECKOUT / "frontend" / "build"
    if (frontend / "index.html").is_file():
        @app.get("/jobs")
        @app.get("/home")
        def page():
            return FileResponse(frontend / "index.html")

        app.mount("/", StaticFiles(directory=frontend, html=True), name="frontend")

    return app
