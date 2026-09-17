from __future__ import annotations

import json
import os
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import requests
from fastapi import Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .auth import hash_password
from .services.config_repository import MergeRequestResult, MergeRequestStatus
from .services.config_review import ConfigChangeService
from .services.demo_mode import (
    DEMO_ACTORS,
    DEMO_ENVIRONMENTS,
    DEMO_PLATFORMS,
    DemoCicdRepositoryProvider,
    DemoConfigReviewService,
    DemoReleaseNotesService,
    DemoServiceStoreSession,
)


DEMO_PASSWORD = "demo1234"
DEMO_ROOT = Path(os.getenv("PORTAL_DEMO_DATA_DIR", "./var/operations-portal-demo")).expanduser().resolve()
DEMO_ROOT.mkdir(parents=True, exist_ok=True)
USERS_FILE = DEMO_ROOT / "users.json"

if os.getenv("PORTAL_DEMO_RESET", "").strip().lower() in {"1", "true", "yes", "on"}:
    database = DEMO_ROOT / "portal.db"
    if database.exists():
        database.unlink()

if not USERS_FILE.exists():
    USERS_FILE.write_text(
        json.dumps(
            {
                "users": [
                    {"username": actor, "password_hash": hash_password(DEMO_PASSWORD)}
                    for actor in DEMO_ACTORS
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

# Configure the normal Portal exactly as a connected instance would be configured,
# but point every external adapter at deterministic in-memory transports.
os.environ["PORTAL_ENVIRONMENT"] = "Demo · Offline"
os.environ["PORTAL_AUTH_MODE"] = "local"
os.environ["PORTAL_SESSION_SECRET"] = "demo-only-session-secret-change-in-production"
os.environ["PORTAL_USERS_FILE"] = str(USERS_FILE)
os.environ["PORTAL_DATA_DIR"] = str(DEMO_ROOT)
os.environ["PORTAL_CICD_FETCH_ENABLED"] = "false"
os.environ["PORTAL_GITLAB_TOKEN"] = "demo-token-never-used-on-network"
os.environ["PORTAL_SERVICESTORE_BASE_URL"] = "https://demo.invalid/servicestore"
os.environ["PORTAL_SERVICESTORE_TOKEN"] = "demo-token"
os.environ["PORTAL_SERVICESTORE_ENVIRONMENTS_JSON"] = json.dumps(DEMO_ENVIRONMENTS)
os.environ["PORTAL_SERVICESTORE_PLATFORMS_JSON"] = json.dumps(DEMO_PLATFORMS)

_demo_servicestore_session = DemoServiceStoreSession(DEMO_ENVIRONMENTS)
_original_session_factory = requests.Session
requests.Session = lambda: _demo_servicestore_session  # type: ignore[assignment]
try:
    from . import main as portal
finally:
    requests.Session = _original_session_factory  # type: ignore[assignment]


class PortalDemoCicdProvider(DemoCicdRepositoryProvider):
    def __init__(self) -> None:
        super().__init__()
        self._pending: dict[int, dict[str, str]] = {}

    def create_merge_request(self, **kwargs):  # type: ignore[no-untyped-def]
        result = super().create_merge_request(**kwargs)
        local_url = f"/demo/gitlab/merge_requests/{result.merge_request_iid}"
        self._pending[result.merge_request_iid] = {
            "project": str(kwargs["project"]),
            "environment": str(kwargs["environment"]),
            "file_path": str(kwargs["file_path"]),
            "desired_content": str(kwargs["desired_content"]),
            "operation_id": str(kwargs["operation_id"]),
            "actor": str(kwargs["actor"]),
            "reason": str(kwargs.get("reason") or ""),
            "commit_id": result.commit_id,
        }
        self._mrs[result.merge_request_iid] = replace(
            self._mrs[result.merge_request_iid], web_url=local_url
        )
        return MergeRequestResult(
            operation_id=result.operation_id,
            branch=result.branch,
            commit_id=result.commit_id,
            merge_request_iid=result.merge_request_iid,
            merge_request_url=local_url,
        )

    def pending_merge_request(self, iid: int) -> dict[str, str] | None:
        return self._pending.get(iid)

    def merge_demo(self, iid: int, *, actor: str) -> MergeRequestStatus:
        pending = self._pending.get(iid)
        if not pending:
            raise KeyError(iid)
        current = self._mrs[iid]
        if current.state == "merged":
            return current
        key = (pending["project"], pending["environment"])
        self._files[key][pending["file_path"]] = pending["desired_content"]
        merge_commit = pending["commit_id"]
        self._branch_commit = merge_commit
        merged = MergeRequestStatus(
            iid=iid,
            state="merged",
            merged_at=datetime.now(timezone.utc).isoformat(),
            merged_by=actor,
            merge_commit_sha=merge_commit,
            web_url=f"/demo/gitlab/merge_requests/{iid}",
        )
        self._mrs[iid] = merged
        return merged


# Replace only provider implementations. Route/domain code remains the same code used by production.
demo_repository = PortalDemoCicdProvider()
portal.config_repository = demo_repository
portal.config_review = DemoConfigReviewService(demo_repository)
portal.config_change = ConfigChangeService(demo_repository)
portal.release_notes = DemoReleaseNotesService()
app = portal.app

# Seed the evidence view once so the dashboard is not empty on the first walkthrough.
if not portal.history.recent(1):
    started = datetime.now(timezone.utc).isoformat()
    portal.history.record(
        capability="configuration.release-review",
        actor="ali.demo",
        status="REVIEW",
        started_at=started,
        input_hash="demo-review-evidence",
        summary={
            "project": "xbank.coffer",
            "environment": "Production",
            "release_id": "3.14.0.0-demo",
            "changed": 4,
            "added": 1,
            "removed": 1,
            "demo": True,
        },
    )
    portal.history.record(
        capability="configuration.change-request",
        actor="reza.ops",
        status="MR_MERGED",
        started_at=started,
        input_hash="demo-mr-evidence",
        summary={
            "operation_id": "cfg-demo-history",
            "project": "xbank.oauth",
            "environment": "Beta",
            "merge_request_iid": 238,
            "merge_request_url": "/demo/gitlab/merge_requests/238",
            "merged_by": "sara.approver",
            "merged_at": started,
            "demo": True,
        },
    )


@app.get("/demo/switch/{actor}")
def demo_switch_actor(request: Request, actor: str, next: str = "/"):
    if actor not in DEMO_ACTORS:
        return HTMLResponse("Unknown demo actor", status_code=404)
    request.session["actor"] = actor
    target = next if next.startswith("/") else "/"
    return RedirectResponse(url=target, status_code=303)


@app.get("/demo/gitlab/merge_requests/{iid}", response_class=HTMLResponse)
def demo_merge_request_page(request: Request, iid: int):
    if redirect := portal.redirect_if_anonymous(request):
        return redirect
    pending = demo_repository.pending_merge_request(iid)
    status = demo_repository.merge_request_status(iid)
    context = portal.base_context(request, page="demo-mr", title="GitLab Merge Request دمو")
    context.update({"demo_mr": pending, "demo_mr_status": status})
    return portal.templates.TemplateResponse(
        request=request,
        name="demo_merge_request.html",
        context=context,
        status_code=200 if pending or iid == 238 else 404,
    )


@app.post("/demo/gitlab/merge_requests/{iid}/merge")
def demo_merge_request_merge(
    request: Request,
    iid: int,
    csrf: str = Form(...),
):
    if redirect := portal.redirect_if_anonymous(request):
        return redirect
    try:
        portal.require_csrf(request, csrf)
        demo_repository.merge_demo(iid, actor=portal.actor_for(request) or "demo-user")
    except KeyError:
        return HTMLResponse("Demo merge request not found", status_code=404)
    portal.sync_config_change_history()
    return RedirectResponse(url="/runs", status_code=303)
