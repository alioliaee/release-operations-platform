from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


def _load_json_env(name: str, default: Any) -> Any:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Environment variable {name} is not valid JSON: {exc}") from exc


def _load_bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _load_string_tuple_env(name: str) -> tuple[str, ...]:
    value = _load_json_env(name, [])
    if not isinstance(value, list):
        raise RuntimeError(f"Environment variable {name} must be a JSON array.")
    return tuple(str(item).strip() for item in value if str(item).strip())


def _load_int_mapping_env(name: str) -> dict[str, int]:
    value = _load_json_env(name, {})
    if not isinstance(value, dict):
        raise RuntimeError(f"Environment variable {name} must be a JSON object.")
    result: dict[str, int] = {}
    for key, item in value.items():
        clean_key = str(key).strip()
        if not clean_key or isinstance(item, bool) or not isinstance(item, int):
            raise RuntimeError(
                f"Environment variable {name} must map non-empty names to integer IDs."
            )
        result[clean_key] = item
    return result


@dataclass(frozen=True)
class PortalSettings:
    app_name: str = "Wepod Release & Operations"
    environment: str = field(default_factory=lambda: os.getenv("PORTAL_ENVIRONMENT", "Development"))
    auth_mode: str = field(default_factory=lambda: os.getenv("PORTAL_AUTH_MODE", "disabled").strip().lower())
    session_secret: str = field(default_factory=lambda: os.getenv("PORTAL_SESSION_SECRET", "dev-only-change-me"))
    users_file: Path | None = field(
        default_factory=lambda: Path(os.environ["PORTAL_USERS_FILE"]).expanduser().resolve()
        if os.getenv("PORTAL_USERS_FILE")
        else None
    )
    data_dir: Path = field(
        default_factory=lambda: Path(os.getenv("PORTAL_DATA_DIR", "./var/operations-portal")).expanduser().resolve()
    )
    repository_root: Path = field(
        default_factory=lambda: Path(os.getenv("PORTAL_REPOSITORY_ROOT", "./repositories")).expanduser().resolve()
    )
    config_review_profiles: dict[str, Any] = field(
        default_factory=lambda: _load_json_env("PORTAL_CONFIG_REVIEW_PROFILES_JSON", {})
    )
    cicd_repo_path: Path = field(
        default_factory=lambda: Path(
            os.getenv("PORTAL_CICD_REPO_PATH", "./repositories/xbank.cicd")
        ).expanduser().resolve()
    )
    cicd_branch: str = field(default_factory=lambda: os.getenv("PORTAL_CICD_BRANCH", "config-setup").strip())
    cicd_fetch_enabled: bool = field(
        default_factory=lambda: _load_bool_env("PORTAL_CICD_FETCH_ENABLED", True)
    )
    gitlab_base_url: str = field(
        default_factory=lambda: os.getenv("PORTAL_GITLAB_BASE_URL", "https://gitlab.dotin.ir").rstrip("/")
    )
    gitlab_project_id: str = field(
        default_factory=lambda: os.getenv("PORTAL_GITLAB_PROJECT_ID", "digitalbank/xbank.cicd").strip()
    )
    gitlab_token: str | None = field(default_factory=lambda: os.getenv("PORTAL_GITLAB_TOKEN") or None)
    gitlab_author_name: str = field(
        default_factory=lambda: os.getenv("PORTAL_GITLAB_AUTHOR_NAME", "Release Operations Portal")
    )
    gitlab_author_email: str = field(
        default_factory=lambda: os.getenv("PORTAL_GITLAB_AUTHOR_EMAIL", "release-operations@invalid.local")
    )
    servicestore_base_url: str | None = field(
        default_factory=lambda: os.getenv("PORTAL_SERVICESTORE_BASE_URL") or None
    )
    servicestore_token: str | None = field(
        default_factory=lambda: os.getenv("PORTAL_SERVICESTORE_TOKEN") or None
    )
    servicestore_environments: dict[str, int] = field(
        default_factory=lambda: _load_int_mapping_env("PORTAL_SERVICESTORE_ENVIRONMENTS_JSON")
    )
    servicestore_platforms: tuple[str, ...] = field(
        default_factory=lambda: _load_string_tuple_env("PORTAL_SERVICESTORE_PLATFORMS_JSON")
    )
    servicestore_timeout_seconds: float = field(
        default_factory=lambda: float(os.getenv("PORTAL_SERVICESTORE_TIMEOUT_SECONDS", "30"))
    )
    max_upload_bytes: int = field(
        default_factory=lambda: int(os.getenv("PORTAL_MAX_UPLOAD_BYTES", str(2 * 1024 * 1024)))
    )

    def validate(self) -> None:
        if self.auth_mode not in {"disabled", "local"}:
            raise RuntimeError("PORTAL_AUTH_MODE must be either 'disabled' or 'local'.")
        if self.auth_mode == "local":
            if not self.users_file:
                raise RuntimeError("PORTAL_USERS_FILE is required when PORTAL_AUTH_MODE=local.")
            if self.session_secret == "dev-only-change-me":
                raise RuntimeError("PORTAL_SESSION_SECRET must be changed when local authentication is enabled.")
        if not self.cicd_branch:
            raise RuntimeError("PORTAL_CICD_BRANCH cannot be empty.")
        if self.servicestore_timeout_seconds <= 0:
            raise RuntimeError("PORTAL_SERVICESTORE_TIMEOUT_SECONDS must be greater than zero.")

    @property
    def database_path(self) -> Path:
        return self.data_dir / "portal.db"

    @property
    def gitlab_write_ready(self) -> bool:
        return bool(self.gitlab_base_url and self.gitlab_project_id and self.gitlab_token)

    @property
    def servicestore_read_ready(self) -> bool:
        return bool(
            self.servicestore_base_url
            and self.servicestore_token
            and self.servicestore_environments
            and self.servicestore_platforms
        )

    @property
    def servicestore_write_ready(self) -> bool:
        return self.servicestore_read_ready and self.auth_mode != "disabled"
