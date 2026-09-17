from __future__ import annotations

from .services.demo_mode import DemoServiceStoreSession


def _platform_from_servicestore_url(url: str) -> str:
    parts = url.rstrip("/").split("/")
    if len(parts) < 2:
        raise ValueError(f"Unexpected demo ServiceStore URL: {url}")
    resource = parts[-2]
    marker = "Configuration"
    if marker not in resource:
        raise ValueError(f"Unexpected demo ServiceStore URL: {url}")
    return resource.split(marker, 1)[0]


# Keep the production ServiceStoreClient untouched; only the demo transport is patched.
DemoServiceStoreSession._platform_from_url = staticmethod(_platform_from_servicestore_url)  # type: ignore[method-assign]

from .demo_main import app  # noqa: E402,F401
