from __future__ import annotations

import os
import unittest

os.environ.setdefault("PORTAL_AUTH_MODE", "disabled")
os.environ.setdefault("PORTAL_CICD_FETCH_ENABLED", "false")

from fastapi.testclient import TestClient

from apps.operations_portal.main import app


class PortalRouteRenderingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_operator_pages_render(self) -> None:
        for path in (
            "/",
            "/configuration/review",
            "/configuration/change",
            "/configuration/runtime",
            "/release-notes",
            "/runs",
            "/login",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(200, response.status_code)
                self.assertIn("text/html", response.headers.get("content-type", ""))

    def test_persian_rtl_shell_is_rendered(self) -> None:
        response = self.client.get("/")
        self.assertIn('lang="fa" dir="rtl"', response.text)
        self.assertIn("بازبینی کانفیگ نسخه", response.text)
        self.assertIn("کانفیگ Runtime", response.text)
        self.assertIn("تاریخچه و شواهد", response.text)
        self.assertIn("fa-theme.css", response.text)

    def test_runtime_configuration_page_explains_disconnected_state(self) -> None:
        response = self.client.get("/configuration/runtime")
        self.assertEqual(200, response.status_code)
        self.assertIn("ServiceStore", response.text)
        self.assertIn("PORTAL_SERVICESTORE_", response.text)

    def test_legacy_config_compare_redirects_to_release_review(self) -> None:
        response = self.client.get("/config-compare", follow_redirects=False)
        self.assertEqual(308, response.status_code)
        self.assertEqual("/configuration/review", response.headers["location"])

    def test_health_endpoint(self) -> None:
        response = self.client.get("/healthz")
        self.assertEqual(200, response.status_code)
        self.assertEqual("ok", response.json()["status"])


if __name__ == "__main__":
    unittest.main()
