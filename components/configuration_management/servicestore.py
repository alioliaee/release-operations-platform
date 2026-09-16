from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, MutableMapping, Protocol
from urllib.parse import quote

import requests


class ConfigurationError(RuntimeError):
    """Base error for configuration-management operations."""


class ConfigurationAuthError(ConfigurationError):
    """Raised when the upstream service rejects authentication/authorization."""


class ConfigurationTransportError(ConfigurationError):
    """Raised when the upstream service cannot be reached reliably."""


class ConfigurationProtocolError(ConfigurationError):
    """Raised when the upstream service returns an unexpected response."""


class HTTPSession(Protocol):
    def get(self, url: str, **kwargs: Any) -> Any: ...
    def post(self, url: str, **kwargs: Any) -> Any: ...


@dataclass(frozen=True)
class ServiceStoreSettings:
    base_url: str
    environments: Mapping[str, int]
    platforms: tuple[str, ...]
    timeout_seconds: float = 30.0

    def __post_init__(self) -> None:
        if not self.base_url or not self.base_url.strip():
            raise ValueError("base_url must not be empty")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be greater than zero")
        if not self.environments:
            raise ValueError("at least one environment must be configured")
        if not self.platforms:
            raise ValueError("at least one platform must be configured")


class ServiceStoreClient:
    """Small, UI-agnostic client for the existing ServiceStore Configuration API."""

    def __init__(
        self,
        settings: ServiceStoreSettings,
        *,
        session: HTTPSession | None = None,
    ) -> None:
        self._settings = settings
        self._session = session or requests.Session()

    def fetch_configuration(
        self,
        *,
        platform: str,
        environment: str,
        token: str,
    ) -> dict[str, Any]:
        environment_id = self._validate_request(platform, environment, token)
        url = (
            f"{self._settings.base_url.rstrip('/')}/"
            f"{quote(platform, safe='')}Configuration/get"
        )
        response = self._request(
            "get",
            url,
            headers={"Authorization": token.strip()},
            params={"Environment": environment_id},
        )

        try:
            payload = response.json()
        except (ValueError, TypeError) as exc:
            raise ConfigurationProtocolError(
                "Configuration service returned invalid JSON."
            ) from exc

        value = payload.get("value") if isinstance(payload, Mapping) else None
        if not isinstance(value, MutableMapping):
            raise ConfigurationProtocolError(
                "Configuration service response does not contain an object-valued 'value'."
            )
        return dict(value)

    def set_configuration(
        self,
        *,
        platform: str,
        environment: str,
        token: str,
        config: Mapping[str, Any],
    ) -> None:
        environment_id = self._validate_request(platform, environment, token)
        if not isinstance(config, Mapping):
            raise TypeError("config must be a mapping/object")

        url = (
            f"{self._settings.base_url.rstrip('/')}/"
            f"{quote(platform, safe='')}Configuration/set"
        )
        self._request(
            "post",
            url,
            headers={
                "Authorization": token.strip(),
                "Content-Type": "application/json",
            },
            json={
                "environment": environment_id,
                "config": dict(config),
            },
        )

    def _validate_request(self, platform: str, environment: str, token: str) -> int:
        if platform not in self._settings.platforms:
            raise ValueError(f"unsupported platform: {platform!r}")
        if environment not in self._settings.environments:
            raise ValueError(f"unknown environment: {environment!r}")
        if not token or not token.strip():
            raise ValueError("token must not be empty")
        return self._settings.environments[environment]

    def _request(self, method: str, url: str, **kwargs: Any) -> Any:
        kwargs["timeout"] = self._settings.timeout_seconds

        try:
            request_method = getattr(self._session, method)
            response = request_method(url, **kwargs)
        except (requests.ConnectionError, requests.Timeout) as exc:
            raise ConfigurationTransportError(
                f"Configuration service {method.upper()} failed: {exc}"
            ) from exc
        except requests.RequestException as exc:
            raise ConfigurationTransportError(
                f"Configuration service request failed: {exc}"
            ) from exc

        status_code = getattr(response, "status_code", None)
        if status_code in (401, 403):
            raise ConfigurationAuthError(
                f"Configuration service rejected credentials (HTTP {status_code})."
            )
        if not isinstance(status_code, int):
            raise ConfigurationProtocolError(
                "Configuration service response has no valid HTTP status code."
            )
        if not 200 <= status_code < 300:
            raise ConfigurationProtocolError(
                f"Configuration service returned HTTP {status_code}."
            )

        return response


def flatten_json(value: Any, parent: str = "") -> dict[str, Any]:
    """
    Flatten JSON-like mappings/lists into stable dotted/indexed paths.

    Example:
        {"a": {"b": [1, {"c": 2}]}}
    becomes:
        {"a.b[0]": 1, "a.b[1].c": 2}
    """
    flattened: dict[str, Any] = {}

    if isinstance(value, Mapping):
        if not value and parent:
            flattened[parent] = {}
        for key, child in value.items():
            child_key = f"{parent}.{key}" if parent else str(key)
            flattened.update(flatten_json(child, child_key))
        return flattened

    if isinstance(value, list):
        if not value and parent:
            flattened[parent] = []
        for index, child in enumerate(value):
            child_key = f"{parent}[{index}]"
            flattened.update(flatten_json(child, child_key))
        return flattened

    if not parent:
        flattened["$"] = value
    else:
        flattened[parent] = value
    return flattened


@dataclass(frozen=True)
class ConfigurationDiff:
    added: frozenset[str]
    removed: frozenset[str]
    modified: frozenset[str]

    @property
    def has_changes(self) -> bool:
        return bool(self.added or self.removed or self.modified)


def compute_diff(original: Any, current: Any) -> ConfigurationDiff:
    original_flat = flatten_json(original)
    current_flat = flatten_json(current)

    original_keys = set(original_flat)
    current_keys = set(current_flat)

    return ConfigurationDiff(
        added=frozenset(current_keys - original_keys),
        removed=frozenset(original_keys - current_keys),
        modified=frozenset(
            key
            for key in original_keys & current_keys
            if original_flat[key] != current_flat[key]
        ),
    )
