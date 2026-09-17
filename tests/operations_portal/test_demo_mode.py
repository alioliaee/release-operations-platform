from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest

from apps.operations_portal.services.config_review import ConfigChangeService
from apps.operations_portal.services.demo_mode import DemoCicdRepositoryProvider, DemoConfigReviewService


class DemoProviderTests(unittest.TestCase):
    def test_release_review_is_deterministic_and_read_only(self) -> None:
        repository = DemoCicdRepositoryProvider()
        service = DemoConfigReviewService(repository)
        before = repository.read_file(
            "xbank.coffer",
            "Production",
            "configs/xbank.coffer/production/appsettings.json",
        ).content
        result = service.review_release(
            project="xbank.coffer",
            environment="Production",
            release_id="3.14.0.0-demo",
        )
        after = repository.read_file(
            "xbank.coffer",
            "Production",
            "configs/xbank.coffer/production/appsettings.json",
        ).content
        self.assertEqual(before, after)
        self.assertGreater(result.changed, 0)
        self.assertGreater(len(result.findings), 0)

    def test_config_change_creates_local_merge_request_without_network(self) -> None:
        repository = DemoCicdRepositoryProvider()
        service = ConfigChangeService(repository)
        path = "configs/xbank.coffer/production/appsettings.json"
        current = repository.read_file("xbank.coffer", "Production", path)
        desired = current.content.replace('"RedisTimeoutSeconds": 4', '"RedisTimeoutSeconds": 9')
        preview = service.preview(
            project="xbank.coffer",
            environment="Production",
            file_path=path,
            desired_content=desired,
            reason="demo test",
        )
        mr = service.create_merge_request(preview=preview, actor="ali.demo")
        self.assertEqual(241, mr.merge_request_iid)
        self.assertTrue(mr.branch.startswith("config-change/"))
        self.assertEqual("opened", repository.merge_request_status(241).state)


class DemoEntrypointSmokeTests(unittest.TestCase):
    def test_demo_app_renders_without_external_services(self) -> None:
        with tempfile.TemporaryDirectory() as temp_root:
            env = os.environ.copy()
            env["PORTAL_DEMO_DATA_DIR"] = temp_root
            env["PORTAL_DEMO_RESET"] = "true"
            code = r'''
from fastapi.testclient import TestClient
from apps.operations_portal.demo import app
client = TestClient(app)
login = client.post('/login', data={'username':'ali.demo','password':'demo1234','next':'/'}, follow_redirects=False)
assert login.status_code == 303, login.text
assert client.get('/').status_code == 200
assert client.get('/configuration/review').status_code == 200
assert client.get('/configuration/change?project=xbank.coffer&environment=Production').status_code == 200
runtime = client.get('/configuration/runtime?platform=Coffer&environment=Production')
assert runtime.status_code == 200, runtime.text
assert 'ShowAggregatedAccounts' in runtime.text
assert client.get('/release-notes').status_code == 200
'''
            process = subprocess.run(
                [sys.executable, "-c", code],
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=45,
                check=False,
            )
            if process.returncode != 0:
                self.fail(f"Demo smoke test failed:\nSTDOUT:\n{process.stdout}\nSTDERR:\n{process.stderr}")


if __name__ == "__main__":
    unittest.main()
