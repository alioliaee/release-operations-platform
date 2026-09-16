from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from .services.runtime_configuration import (
    RuntimeConfigurationPortalError,
    RuntimeConfigurationPortalService,
    runtime_configuration_errors,
)


def build_runtime_configuration_router(
    *,
    service: RuntimeConfigurationPortalService,
    templates: Jinja2Templates,
    base_context: Callable[..., dict[str, Any]],
    actor_for: Callable[[Request], str | None],
    redirect_if_anonymous: Callable[[Request], RedirectResponse | None],
    require_csrf: Callable[[Request, str], None],
) -> APIRouter:
    router = APIRouter()

    def checked_csrf(request: Request, submitted: str) -> None:
        try:
            require_csrf(request, submitted)
        except Exception as exc:
            raise RuntimeConfigurationPortalError(str(exc)) from exc

    def context(request: Request, *, title: str = "Runtime configuration") -> dict[str, Any]:
        result = base_context(request, page="runtime-config", title=title)
        result.update(
            {
                "runtime_read_ready": service.read_ready,
                "runtime_write_ready": service.write_ready,
                "runtime_platforms": service.platforms,
                "runtime_environments": service.environments,
                "runtime_requests": service.recent(25),
            }
        )
        return result

    @router.get("/configuration/runtime", response_class=HTMLResponse)
    def runtime_configuration_page(
        request: Request,
        platform: str = "",
        environment: str = "",
        event: str = "",
    ):
        if redirect := redirect_if_anonymous(request):
            return redirect
        ctx = context(request)
        ctx.update(
            {
                "selected_platform": platform,
                "selected_environment": environment,
                "event": event,
            }
        )
        try:
            if platform and environment and service.read_ready:
                ctx["current_json"] = service.current_json(
                    platform=platform,
                    environment=environment,
                )
        except runtime_configuration_errors() as exc:
            ctx["error"] = str(exc)
        return templates.TemplateResponse(
            request=request,
            name="runtime_config.html",
            context=ctx,
        )

    @router.post("/configuration/runtime/preview", response_class=HTMLResponse)
    def runtime_configuration_preview(
        request: Request,
        platform: str = Form(...),
        environment: str = Form(...),
        proposed_content: str = Form(...),
        reason: str = Form(""),
        release_id: str = Form(""),
        emergency_change_id: str = Form(""),
        csrf: str = Form(...),
    ):
        if redirect := redirect_if_anonymous(request):
            return redirect
        ctx = context(request)
        ctx.update(
            {
                "selected_platform": platform,
                "selected_environment": environment,
                "proposed_content": proposed_content,
                "reason": reason,
                "release_id": release_id,
                "emergency_change_id": emergency_change_id,
            }
        )
        try:
            checked_csrf(request, csrf)
            preview, _ = service.preview(
                platform=platform,
                environment=environment,
                proposed_content=proposed_content,
            )
            ctx["preview"] = preview
            return templates.TemplateResponse(
                request=request,
                name="runtime_config.html",
                context=ctx,
            )
        except runtime_configuration_errors() as exc:
            ctx["error"] = str(exc)
            return templates.TemplateResponse(
                request=request,
                name="runtime_config.html",
                context=ctx,
                status_code=400,
            )

    @router.post("/configuration/runtime/request")
    def runtime_configuration_request(
        request: Request,
        platform: str = Form(...),
        environment: str = Form(...),
        proposed_content: str = Form(...),
        reason: str = Form(...),
        release_id: str = Form(""),
        emergency_change_id: str = Form(""),
        preview_before_hash: str = Form(...),
        preview_after_hash: str = Form(...),
        csrf: str = Form(...),
    ):
        if redirect := redirect_if_anonymous(request):
            return redirect
        actor = actor_for(request) or ""
        try:
            checked_csrf(request, csrf)
            record = service.create_request(
                platform=platform,
                environment=environment,
                actor_id=actor,
                reason=reason,
                proposed_content=proposed_content,
                preview_before_hash=preview_before_hash,
                preview_after_hash=preview_after_hash,
                release_id=release_id,
                emergency_change_id=emergency_change_id,
            )
            return RedirectResponse(
                url=f"/configuration/runtime/requests/{record.request_id}?event=created",
                status_code=303,
            )
        except runtime_configuration_errors() as exc:
            ctx = context(request)
            ctx.update(
                {
                    "selected_platform": platform,
                    "selected_environment": environment,
                    "proposed_content": proposed_content,
                    "reason": reason,
                    "release_id": release_id,
                    "emergency_change_id": emergency_change_id,
                    "error": str(exc),
                }
            )
            try:
                preview, _ = service.preview(
                    platform=platform,
                    environment=environment,
                    proposed_content=proposed_content,
                )
                ctx["preview"] = preview
            except runtime_configuration_errors():
                pass
            return templates.TemplateResponse(
                request=request,
                name="runtime_config.html",
                context=ctx,
                status_code=400,
            )

    @router.get(
        "/configuration/runtime/requests/{request_id}",
        response_class=HTMLResponse,
    )
    def runtime_configuration_request_detail(
        request: Request,
        request_id: str,
        event: str = "",
    ):
        if redirect := redirect_if_anonymous(request):
            return redirect
        ctx = context(request, title="Runtime configuration request")
        try:
            record = service.get(request_id)
            ctx.update(
                {
                    "runtime_record": record,
                    "event": event,
                }
            )
        except runtime_configuration_errors() as exc:
            ctx["error"] = str(exc)
            return templates.TemplateResponse(
                request=request,
                name="runtime_config_request.html",
                context=ctx,
                status_code=404,
            )
        return templates.TemplateResponse(
            request=request,
            name="runtime_config_request.html",
            context=ctx,
        )

    @router.post("/configuration/runtime/requests/{request_id}/approve")
    def runtime_configuration_approve(
        request: Request,
        request_id: str,
        reference: str = Form(""),
        csrf: str = Form(...),
    ):
        if redirect := redirect_if_anonymous(request):
            return redirect
        try:
            checked_csrf(request, csrf)
            service.approve(
                request_id,
                actor_id=actor_for(request) or "",
                reference=reference,
            )
            return RedirectResponse(
                url=f"/configuration/runtime/requests/{request_id}?event=approved",
                status_code=303,
            )
        except runtime_configuration_errors() as exc:
            ctx = context(request, title="Runtime configuration request")
            try:
                record = service.get(request_id)
            except runtime_configuration_errors():
                record = None
            ctx.update({"runtime_record": record, "error": str(exc)})
            return templates.TemplateResponse(
                request=request,
                name="runtime_config_request.html",
                context=ctx,
                status_code=400,
            )

    @router.post("/configuration/runtime/requests/{request_id}/apply")
    def runtime_configuration_apply(
        request: Request,
        request_id: str,
        proposed_content: str = Form(...),
        csrf: str = Form(...),
    ):
        if redirect := redirect_if_anonymous(request):
            return redirect
        try:
            checked_csrf(request, csrf)
            service.apply(
                request_id,
                actor_id=actor_for(request) or "",
                proposed_content=proposed_content,
            )
            return RedirectResponse(
                url=f"/configuration/runtime/requests/{request_id}?event=applied",
                status_code=303,
            )
        except runtime_configuration_errors() as exc:
            ctx = context(request, title="Runtime configuration request")
            try:
                record = service.get(request_id)
            except runtime_configuration_errors():
                record = None
            ctx.update(
                {
                    "runtime_record": record,
                    "apply_content": proposed_content,
                    "error": str(exc),
                }
            )
            return templates.TemplateResponse(
                request=request,
                name="runtime_config_request.html",
                context=ctx,
                status_code=400,
            )

    return router
