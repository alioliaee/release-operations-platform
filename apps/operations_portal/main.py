from __future__ import annotations

import secrets
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from .auth import load_users, verify_password
from .config import PortalSettings
from .history import RunHistoryStore, utc_now
from .runtime_routes import build_runtime_configuration_router
from .services.config_repository import CicdRepositoryProvider, ConfigRepositoryError
from .services.config_review import ConfigChangeService, ConfigReviewService, display_value
from .services.release_notes import ReleaseNotesError, ReleaseNotesService
from .services.runtime_configuration import RuntimeConfigurationPortalService

BASE_DIR = Path(__file__).resolve().parent
settings = PortalSettings()
settings.validate()
settings.data_dir.mkdir(parents=True, exist_ok=True)

app = FastAPI(title=settings.app_name, version="0.3.0")
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.session_secret,
    same_site="lax",
    https_only=False,
    max_age=60 * 60 * 10,
)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")
templates.env.filters["display_value"] = display_value

history = RunHistoryStore(settings.database_path)
config_repository = CicdRepositoryProvider(
    repo_path=settings.cicd_repo_path,
    branch=settings.cicd_branch,
    profiles=settings.config_review_profiles,
    fetch_enabled=settings.cicd_fetch_enabled,
    gitlab_base_url=settings.gitlab_base_url,
    gitlab_project_id=settings.gitlab_project_id,
    gitlab_token=settings.gitlab_token,
    author_name=settings.gitlab_author_name,
    author_email=settings.gitlab_author_email,
)
config_review = ConfigReviewService(config_repository)
config_change = ConfigChangeService(config_repository)
release_notes = ReleaseNotesService(settings.repository_root)
runtime_configuration = RuntimeConfigurationPortalService(
    base_url=settings.servicestore_base_url,
    token=settings.servicestore_token,
    environments=settings.servicestore_environments,
    platforms=settings.servicestore_platforms,
    database_path=settings.database_path,
    auth_enabled=settings.auth_mode != "disabled",
    timeout_seconds=settings.servicestore_timeout_seconds,
)


def actor_for(request: Request) -> str | None:
    if settings.auth_mode == "disabled":
        return "dev-operator"
    actor = request.session.get("actor")
    return str(actor) if actor else None


def redirect_if_anonymous(request: Request) -> RedirectResponse | None:
    if actor_for(request) is None:
        return RedirectResponse(url=f"/login?next={request.url.path}", status_code=303)
    return None


def csrf_token(request: Request) -> str:
    token = request.session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf_token"] = token
    return str(token)


def require_csrf(request: Request, submitted: str) -> None:
    expected = request.session.get("csrf_token")
    if not expected or not secrets.compare_digest(str(expected), submitted):
        raise ConfigRepositoryError(
            "The form session expired or CSRF validation failed. Reload the page and try again."
        )


def base_context(request: Request, *, page: str, title: str) -> dict[str, Any]:
    return {
        "request": request,
        "page": page,
        "title": title,
        "app_name": settings.app_name,
        "portal_environment": settings.environment,
        "actor": actor_for(request),
        "auth_disabled": settings.auth_mode == "disabled",
        "csrf_token": csrf_token(request),
        "config_read_ready": config_repository.read_ready,
        "config_write_ready": config_repository.write_ready
        and settings.auth_mode != "disabled",
    }


def config_context(request: Request, *, page: str, title: str) -> dict[str, Any]:
    context = base_context(request, page=page, title=title)
    context.update(
        {
            "targets": config_repository.targets(),
            "cicd_branch": settings.cicd_branch,
            "cicd_repo_path": str(settings.cicd_repo_path),
        }
    )
    return context


app.include_router(
    build_runtime_configuration_router(
        service=runtime_configuration,
        templates=templates,
        base_context=base_context,
        actor_for=actor_for,
        redirect_if_anonymous=redirect_if_anonymous,
        require_csrf=require_csrf,
    )
)


def sync_config_change_history() -> None:
    if not config_repository.write_ready:
        return
    for run in history.recent(100):
        if run.capability != "configuration.change-request" or run.status != "MR_OPEN":
            continue
        iid = run.summary.get("merge_request_iid")
        if not iid:
            continue
        try:
            state = config_repository.merge_request_status(int(iid))
        except ConfigRepositoryError:
            continue
        if state.state == "merged":
            history.update_status(
                run.run_id,
                status="MR_MERGED",
                summary_patch={
                    "merged_at": state.merged_at,
                    "merged_by": state.merged_by,
                    "merge_commit_sha": state.merge_commit_sha,
                    "merge_request_url": state.web_url
                    or run.summary.get("merge_request_url"),
                },
            )
        elif state.state == "closed":
            history.update_status(
                run.run_id,
                status="MR_CLOSED",
                summary_patch={
                    "merge_request_url": state.web_url
                    or run.summary.get("merge_request_url"),
                },
            )


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok", "component": "operations-portal"}


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = "/") -> HTMLResponse:
    context = base_context(request, page="login", title="Sign in")
    context["next"] = next if next.startswith("/") else "/"
    return templates.TemplateResponse(
        request=request, name="login.html", context=context
    )


@app.post("/login", response_class=HTMLResponse)
def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    next: str = Form("/"),
):
    if settings.auth_mode == "disabled":
        request.session["actor"] = "dev-operator"
        return RedirectResponse(
            url=next if next.startswith("/") else "/", status_code=303
        )

    users = load_users(settings.users_file)  # type: ignore[arg-type]
    password_hash = users.get(username.strip())
    if password_hash and verify_password(password, password_hash):
        request.session["actor"] = username.strip()
        return RedirectResponse(
            url=next if next.startswith("/") else "/", status_code=303
        )

    context = base_context(request, page="login", title="Sign in")
    context.update({"next": next, "error": "Username or password is not valid."})
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context=context,
        status_code=401,
    )


@app.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse(url="/login", status_code=303)


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    if redirect := redirect_if_anonymous(request):
        return redirect
    recent_runs = history.recent(8)
    context = base_context(request, page="dashboard", title="Operations overview")
    context.update(
        {
            "recent_runs": recent_runs,
            "repository_count": len(release_notes.list_repositories()),
            "target_count": sum(
                len(items) for items in config_repository.targets().values()
            ),
        }
    )
    return templates.TemplateResponse(
        request=request, name="dashboard.html", context=context
    )


@app.get("/config-compare")
def legacy_config_compare_redirect() -> RedirectResponse:
    return RedirectResponse(url="/configuration/review", status_code=308)


@app.get("/configuration/review", response_class=HTMLResponse)
def configuration_review_page(request: Request):
    if redirect := redirect_if_anonymous(request):
        return redirect
    context = config_context(
        request, page="config-review", title="Release config review"
    )
    return templates.TemplateResponse(
        request=request, name="config_review.html", context=context
    )


@app.post("/configuration/review", response_class=HTMLResponse)
def configuration_review_run(
    request: Request,
    project: str = Form(...),
    environment: str = Form(...),
    release_id: str = Form(""),
    csrf: str = Form(...),
):
    if redirect := redirect_if_anonymous(request):
        return redirect
    actor = actor_for(request) or "unknown"
    started_at = utc_now()
    context = config_context(
        request, page="config-review", title="Release config review"
    )
    context.update(
        {
            "selected_project": project,
            "selected_environment": environment,
            "release_id": release_id,
        }
    )
    try:
        require_csrf(request, csrf)
        result = config_review.review_release(
            project=project,
            environment=environment,
            release_id=release_id,
        )
        run = history.record(
            capability="configuration.release-review",
            actor=actor,
            status=result.status,
            started_at=started_at,
            input_hash=result.input_hash,
            summary={
                "project": project,
                "environment": environment,
                "release_id": result.release_id,
                "cicd_commit": result.cicd_commit,
                "changed": result.changed,
                "added": result.added,
                "removed": result.removed,
                "finding_count": len(result.findings),
            },
        )
        context.update({"result": result, "run": run})
        return templates.TemplateResponse(
            request=request, name="config_review.html", context=context
        )
    except ConfigRepositoryError as exc:
        history.record(
            capability="configuration.release-review",
            actor=actor,
            status="FAILED",
            started_at=started_at,
            input_hash=None,
            summary={
                "project": project,
                "environment": environment,
                "error": str(exc)[:500],
            },
        )
        context["error"] = str(exc)
        return templates.TemplateResponse(
            request=request,
            name="config_review.html",
            context=context,
            status_code=400,
        )


@app.get("/configuration/change", response_class=HTMLResponse)
def configuration_change_page(
    request: Request,
    project: str = "",
    environment: str = "",
    file: str = "",
):
    if redirect := redirect_if_anonymous(request):
        return redirect
    context = config_context(
        request, page="config-change", title="Change configuration"
    )
    context.update(
        {
            "selected_project": project,
            "selected_environment": environment,
            "selected_file": file,
        }
    )
    try:
        if project and environment and config_repository.read_ready:
            config_repository.refresh()
            files = config_repository.list_files(project, environment)
            context["files"] = files
            if file:
                context["snapshot"] = config_repository.read_file(
                    project, environment, file
                )
    except ConfigRepositoryError as exc:
        context["error"] = str(exc)
    return templates.TemplateResponse(
        request=request, name="config_change.html", context=context
    )


@app.post("/configuration/change/preview", response_class=HTMLResponse)
def configuration_change_preview(
    request: Request,
    project: str = Form(...),
    environment: str = Form(...),
    file_path: str = Form(...),
    proposed_content: str = Form(...),
    reason: str = Form(""),
    csrf: str = Form(...),
):
    if redirect := redirect_if_anonymous(request):
        return redirect
    context = config_context(
        request, page="config-change", title="Change configuration"
    )
    context.update(
        {
            "selected_project": project,
            "selected_environment": environment,
            "selected_file": file_path,
            "reason": reason,
        }
    )
    try:
        require_csrf(request, csrf)
        preview = config_change.preview(
            project=project,
            environment=environment,
            file_path=file_path,
            desired_content=proposed_content,
            reason=reason,
        )
        context.update(
            {
                "files": config_repository.list_files(project, environment),
                "snapshot": preview.snapshot,
                "preview": preview,
            }
        )
        return templates.TemplateResponse(
            request=request, name="config_change.html", context=context
        )
    except ConfigRepositoryError as exc:
        context["error"] = str(exc)
        return templates.TemplateResponse(
            request=request,
            name="config_change.html",
            context=context,
            status_code=400,
        )


@app.post("/configuration/change/submit", response_class=HTMLResponse)
def configuration_change_submit(
    request: Request,
    project: str = Form(...),
    environment: str = Form(...),
    file_path: str = Form(...),
    proposed_content: str = Form(...),
    reason: str = Form(""),
    operation_id: str = Form(...),
    baseline_commit: str = Form(...),
    baseline_file_commit: str = Form(...),
    csrf: str = Form(...),
):
    if redirect := redirect_if_anonymous(request):
        return redirect
    actor = actor_for(request) or "unknown"
    started_at = utc_now()
    context = config_context(
        request, page="config-change", title="Change configuration"
    )
    context.update(
        {
            "selected_project": project,
            "selected_environment": environment,
            "selected_file": file_path,
            "reason": reason,
        }
    )
    try:
        require_csrf(request, csrf)
        if settings.auth_mode == "disabled":
            raise ConfigRepositoryError(
                "GitLab MR creation is disabled while PORTAL_AUTH_MODE=disabled. "
                "Enable authenticated operator identity first."
            )
        preview = config_change.preview(
            project=project,
            environment=environment,
            file_path=file_path,
            desired_content=proposed_content,
            reason=reason,
            operation_id=operation_id,
        )
        if (
            preview.snapshot.branch_commit != baseline_commit
            or preview.snapshot.file_commit != baseline_file_commit
        ):
            raise ConfigRepositoryError(
                "xbank.cicd changed after preview. Reload and review the updated "
                "diff before creating an MR."
            )
        mr = config_change.create_merge_request(preview=preview, actor=actor)
        run = history.record(
            capability="configuration.change-request",
            actor=actor,
            status="MR_OPEN",
            started_at=started_at,
            input_hash=preview.desired_hash,
            summary={
                "operation_id": preview.operation_id,
                "project": project,
                "environment": environment,
                "file_path": file_path,
                "baseline_commit": baseline_commit,
                "diff_count": len(preview.diffs),
                "merge_request_iid": mr.merge_request_iid,
                "merge_request_url": mr.merge_request_url,
                "branch": mr.branch,
                "commit_id": mr.commit_id,
                "reason": reason[:500],
            },
        )
        context.update(
            {
                "files": config_repository.list_files(project, environment),
                "snapshot": preview.snapshot,
                "preview": preview,
                "mr": mr,
                "run": run,
            }
        )
        return templates.TemplateResponse(
            request=request, name="config_change.html", context=context
        )
    except ConfigRepositoryError as exc:
        history.record(
            capability="configuration.change-request",
            actor=actor,
            status="FAILED",
            started_at=started_at,
            input_hash=None,
            summary={
                "operation_id": operation_id,
                "project": project,
                "environment": environment,
                "file_path": file_path,
                "error": str(exc)[:500],
            },
        )
        context["error"] = str(exc)
        return templates.TemplateResponse(
            request=request,
            name="config_change.html",
            context=context,
            status_code=400,
        )


@app.get("/release-notes", response_class=HTMLResponse)
def release_notes_page(request: Request):
    if redirect := redirect_if_anonymous(request):
        return redirect
    context = base_context(
        request, page="release-notes", title="Release intelligence"
    )
    context.update(
        {
            "repositories": release_notes.list_repositories(),
            "jira_state": "Unavailable from Portal host · Git-only mode",
        }
    )
    return templates.TemplateResponse(
        request=request, name="release_notes.html", context=context
    )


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
    context = base_context(
        request, page="release-notes", title="Release intelligence"
    )
    context.update(
        {
            "repositories": release_notes.list_repositories(),
            "jira_state": "Unavailable from Portal host · Git-only mode",
            "selected_repository": repository,
            "previous_ref": previous_ref,
            "current_ref": current_ref,
        }
    )
    try:
        result = release_notes.generate(
            repository=repository,
            previous_ref=previous_ref,
            current_ref=current_ref,
        )
        run = history.record(
            capability="release-notes.git",
            actor=actor,
            status="SUCCESS",
            started_at=started_at,
            input_hash=result.input_hash,
            summary={
                "repository": repository,
                "commit_count": len(result.commits),
                "ticket_count": len(result.tickets),
            },
        )
        context.update({"result": result, "run": run})
        return templates.TemplateResponse(
            request=request, name="release_notes.html", context=context
        )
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
        return templates.TemplateResponse(
            request=request,
            name="release_notes.html",
            context=context,
            status_code=400,
        )


@app.get("/runs", response_class=HTMLResponse)
def runs_page(request: Request):
    if redirect := redirect_if_anonymous(request):
        return redirect
    sync_config_change_history()
    context = base_context(request, page="runs", title="Operation history")
    context["runs"] = history.recent(100)
    return templates.TemplateResponse(
        request=request, name="runs.html", context=context
    )
