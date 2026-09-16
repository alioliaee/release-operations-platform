from __future__ import annotations

import os
import unittest

os.environ.setdefault("PORTAL_AUTH_MODE", "disabled")

from fastapi.testclient import TestClient

from apps.operations_portal.main import app


class PortalRouteRenderingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_operator_pages_render(self) -> None:
        for path in ("/", "/config-compare", "/release-notes", "/runs", "/login"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(200, response.status_code)
                self.assertIn("text/html", response.headers.get("content-type", ""))

    def test_health_endpoint(self) -> None:
        response = self.client.get("/healthz")
        self.assertEqual(200, response.status_code)
        self.assertEqual("ok", response.json()["status"])


if __name__ == "__main__":
    unittest.main()
