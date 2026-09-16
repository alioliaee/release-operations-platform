from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from .auth import load_users, verify_password
from .config import PortalSettings
from .history import RunHistoryStore, utc_now
from .services.config_merge import ConfigMergeError, ConfigMergeService
from .services.release_notes import ReleaseNotesError, ReleaseNotesService

BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parents[1]
settings = PortalSettings()
settings.validate()
settings.data_dir.mkdir(parents=True, exist_ok=True)

app = FastAPI(title=settings.app_name, version="0.1.0")
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.session_secret,
    same_site="lax",
    https_only=False,
    max_age=60 * 60 * 10,
)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")

history = RunHistoryStore(settings.database_path)
config_merge = ConfigMergeService(REPO_ROOT / "tools" / "config-merge" / "merge-json.py")
release_notes = ReleaseNotesService(settings.repository_root)


def actor_for(request: Request) -> str | None:
    if settings.auth_mode == "disabled":
        return "dev-operator"
    actor = request.session.get("actor")
    return str(actor) if actor else None


def redirect_if_anonymous(request: Request) -> RedirectResponse | None:
    if actor_for(request) is None:
        return RedirectResponse(url=f"/login?next={request.url.path}", status_code=303)
    return None


def base_context(request: Request, *, page: str, title: str) -> dict[str, Any]:
    return {
        "request": request,
        "page": page,
        "title": title,
        "app_name": settings.app_name,
        "portal_environment": settings.environment,
        "actor": actor_for(request),
        "auth_disabled": settings.auth_mode == "disabled",
    }


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok", "component": "operations-portal"}


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = "/") -> HTMLResponse:
    context = base_context(request, page="login", title="Sign in")
    context["next"] = next if next.startswith("/") else "/"
    return templates.TemplateResponse(request=request, name="login.html", context=context)


@app.post("/login", response_class=HTMLResponse)
def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    next: str = Form("/"),
):
    if settings.auth_mode == "disabled":
        request.session["actor"] = "dev-operator"
        return RedirectResponse(url=next if next.startswith("/") else "/", status_code=303)

    users = load_users(settings.users_file)  # type: ignore[arg-type]
    password_hash = users.get(username.strip())
    if password_hash and verify_password(password, password_hash):
        request.session["actor"] = username.strip()
        return RedirectResponse(url=next if next.startswith("/") else "/", status_code=303)

    context = base_context(request, page="login", title="Sign in")
    context.update({"next": next, "error": "Username or password is not valid."})
    return templates.TemplateResponse(request=request, name="login.html", context=context, status_code=401)


@app.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse(url="/login", status_code=303)


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    if redirect := redirect_if_anonymous(request):
        return redirect
    recent_runs = history.recent(8)
    counts = history.counts()
    context = base_context(request, page="dashboard", title="Operations overview")
    context.update(
        {
            "recent_runs": recent_runs,
            "counts": counts,
            "repository_count": len(release_notes.list_repositories()),
            "profile_count": sum(len(environments) for environments in settings.config_profiles.values()),
        }
    )
    return templates.TemplateResponse(request=request, name="dashboard.html", context=context)


@app.get("/config-compare", response_class=HTMLResponse)
def config_compare_page(request: Request, mode: str = "quick"):
    if redirect := redirect_if_anonymous(request):
        return redirect
    context = base_context(request, page="config", title="Configuration intelligence")
    context.update(
        {
            "mode": mode if mode in {"quick", "project"} else "quick",
            "profiles": settings.config_profiles,
        }
    )
    return templates.TemplateResponse(request=request, name="config_compare.html", context=context)


@app.post("/config-compare/quick", response_class=HTMLResponse)
async def config_compare_quick(
    request: Request,
    base_file: UploadFile,
    override_file: UploadFile,
):
    if redirect := redirect_if_anonymous(request):
        return redirect
    actor = actor_for(request) or "unknown"
    started_at = utc_now()
    context = base_context(request, page="config", title="Configuration intelligence")
    context.update({"mode": "quick", "profiles": settings.config_profiles})

    try:
        base_bytes = await base_file.read(settings.max_upload_bytes + 1)
        override_bytes = await override_file.read(settings.max_upload_bytes + 1)
        if len(base_bytes) > settings.max_upload_bytes or len(override_bytes) > settings.max_upload_bytes:
            raise ConfigMergeError(f"Each file must be <= {settings.max_upload_bytes // 1024} KiB.")
        result = config_merge.analyze_bytes(base_bytes=base_bytes, override_bytes=override_bytes)
        run = history.record(
            capability="config-compare.quick",
            actor=actor,
            status=result.status,
            started_at=started_at,
            input_hash=result.input_hash,
            summary={"counts": result.counts, "event_count": len(result.events)},
        )
        context.update({"result": result, "run": run})
        return templates.TemplateResponse(request=request, name="config_compare.html", context=context)
    except (ConfigMergeError, ValueError) as exc:
        history.record(
            capability="config-compare.quick",
            actor=actor,
            status="FAILED",
            started_at=started_at,
            input_hash=None,
            summary={"error": str(exc)[:500]},
        )
        context["error"] = str(exc)
        return templates.TemplateResponse(request=request, name="config_compare.html", context=context, status_code=400)


@app.post("/config-compare/project", response_class=HTMLResponse)
def config_compare_project(
    request: Request,
    project: str = Form(...),
    environment: str = Form(...),
):
    if redirect := redirect_if_anonymous(request):
        return redirect
    actor = actor_for(request) or "unknown"
    started_at = utc_now()
    context = base_context(request, page="config", title="Configuration intelligence")
    context.update({"mode": "project", "profiles": settings.config_profiles, "selected_project": project, "selected_environment": environment})

    try:
        profile = settings.config_profiles.get(project, {}).get(environment)
        if not isinstance(profile, dict):
            raise ConfigMergeError("Selected project/environment is not configured on this Portal instance.")
        result = config_merge.analyze_profile(profile)
        run = history.record(
            capability="config-compare.project",
            actor=actor,
            status=result.status,
            started_at=started_at,
            input_hash=result.input_hash,
            summary={"project": project, "environment": environment, "counts": result.counts, "files": len(result.items)},
        )
        context.update({"project_result": result, "run": run})
        return templates.TemplateResponse(request=request, name="config_compare.html", context=context)
    except (ConfigMergeError, ValueError) as exc:
        history.record(
            capability="config-compare.project",
            actor=actor,
            status="FAILED",
            started_at=started_at,
            input_hash=None,
            summary={"project": project, "environment": environment, "error": str(exc)[:500]},
        )
        context["error"] = str(exc)
        return templates.TemplateResponse(request=request, name="config_compare.html", context=context, status_code=400)


@app.get("/release-notes", response_class=HTMLResponse)
def release_notes_page(request: Request):
    if redirect := redirect_if_anonymous(request):
        return redirect
    context = base_context(request, page="release-notes", title="Release intelligence")
    context.update({"repositories": release_notes.list_repositories(), "jira_state": "Unavailable from Linux Portal · Git-only mode"})
    return templates.TemplateResponse(request=request, name="release_notes.html", context=context)


@app.post("/release-notes", response_class=HTMLResponse)
def release_notes_generate(
    request: Request,
    repository: str = Form(...),
    previous_ref: str = Form(...),
    current_ref: str = Form("HEAD"),
):
    if redirect := redirect_if_anonymous(request):
        return redirect
    actor = actor_for(request) or "unknown"
    started_at = utc_now()
    context = base_context(request, page="release-notes", title="Release intelligence")
    context.update(
        {
            "repositories": release_notes.list_repositories(),
            "jira_state": "Unavailable from Linux Portal · Git-only mode",
            "selected_repository": repository,
            "previous_ref": previous_ref,
            "current_ref": current_ref,
        }
    )
    try:
        result = release_notes.generate(repository=repository, previous_ref=previous_ref, current_ref=current_ref)
        run = history.record(
            capability="release-notes.git",
            actor=actor,
            status="SUCCESS",
            started_at=started_at,
            input_hash=result.input_hash,
            summary={"repository": repository, "commit_count": len(result.commits), "ticket_count": len(result.tickets)},
        )
        context.update({"result": result, "run": run})
        return templates.TemplateResponse(request=request, name="release_notes.html", context=context)
    except ReleaseNotesError as exc:
        history.record(
            capability="release-notes.git",
            actor=actor,
            status="FAILED",
            started_at=started_at,
            input_hash=None,
            summary={"repository": repository, "error": str(exc)[:500]},
        )
        context["error"] = str(exc)
        return templates.TemplateResponse(request=request, name="release_notes.html", context=context, status_code=400)


@app.get("/runs", response_class=HTMLResponse)
def runs_page(request: Request):
    if redirect := redirect_if_anonymous(request):
        return redirect
    context = base_context(request, page="runs", title="Run history")
    context["runs"] = history.recent(100)
    return templates.TemplateResponse(request=request, name="runs.html", context=context)
