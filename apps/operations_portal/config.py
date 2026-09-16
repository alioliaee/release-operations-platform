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
    config_profiles: dict[str, Any] = field(
        default_factory=lambda: _load_json_env("PORTAL_CONFIG_PROFILES_JSON", {})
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

    @property
    def database_path(self) -> Path:
        return self.data_dir / "portal.db"
