from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from apps.operations_portal.services.config_repository import CicdRepositoryProvider
from apps.operations_portal.services.config_review import ConfigChangeService, ConfigReviewService


class GitBackedConfigWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.cicd = self.root / "xbank.cicd"
        self.release = self.root / "release"
        self.cicd.mkdir()
        self.release.mkdir()
        self._git("init")
        self._git("config", "user.email", "test@example.invalid")
        self._git("config", "user.name", "Test User")
        self._git("checkout", "-b", "config-setup")
        config_dir = self.cicd / "configs" / "xbank.coffer" / "production"
        config_dir.mkdir(parents=True)
        (config_dir / "appsettings.json").write_text(
            json.dumps({"Feature": {"Enabled": True}, "Timeout": 60}, indent=2),
            encoding="utf-8",
        )
        self._git("add", ".")
        self._git("commit", "-m", "baseline config")

        (self.release / "appsettings.json").write_text(
            json.dumps({"Feature": {"Enabled": False}, "Timeout": 60}, indent=2),
            encoding="utf-8",
        )
        self.profiles = {
            "xbank.coffer": {
                "Production": {
                    "release_dir": str(self.release),
                    "cicd_subdir": "configs/xbank.coffer/production",
                }
            }
        }
        self.provider = CicdRepositoryProvider(
            repo_path=self.cicd,
            branch="config-setup",
            profiles=self.profiles,
            fetch_enabled=False,
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_release_review_is_read_only_and_reports_only_differences(self) -> None:
        before = (self.release / "appsettings.json").read_text(encoding="utf-8")
        result = ConfigReviewService(self.provider).review_release(
            project="xbank.coffer",
            environment="Production",
            release_id="3.14.0.0",
        )
        self.assertEqual("DIFF", result.status)
        self.assertEqual(1, result.changed)
        self.assertEqual("$.Feature.Enabled", result.files[0].diffs[0].path)
        self.assertEqual(before, (self.release / "appsettings.json").read_text(encoding="utf-8"))

    def test_config_change_preview_reads_cicd_and_does_not_commit(self) -> None:
        snapshot = self.provider.read_file(
            "xbank.coffer",
            "Production",
            "configs/xbank.coffer/production/appsettings.json",
        )
        proposed = json.dumps({"Feature": {"Enabled": True}, "Timeout": 90}, indent=2)
        preview = ConfigChangeService(self.provider).preview(
            project="xbank.coffer",
            environment="Production",
            file_path=snapshot.file_path,
            desired_content=proposed,
            reason="Raise timeout",
        )
        self.assertEqual(1, len(preview.diffs))
        self.assertEqual("$.Timeout", preview.diffs[0].path)
        self.assertEqual(snapshot.branch_commit, self.provider.source_commit())

    @patch("apps.operations_portal.services.config_repository.requests.get")
    @patch("apps.operations_portal.services.config_repository.requests.post")
    def test_create_change_uses_gitlab_branch_commit_and_mr(self, post: Mock, get: Mock) -> None:
        provider = CicdRepositoryProvider(
            repo_path=self.cicd,
            branch="config-setup",
            profiles=self.profiles,
            fetch_enabled=False,
            gitlab_base_url="https://gitlab.example.invalid",
            gitlab_project_id="digitalbank/xbank.cicd",
            gitlab_token="test-token",
        )
        snapshot = provider.read_file(
            "xbank.coffer",
            "Production",
            "configs/xbank.coffer/production/appsettings.json",
        )
        proposed = json.dumps({"Feature": {"Enabled": True}, "Timeout": 90}, indent=2)
        preview = ConfigChangeService(provider).preview(
            project="xbank.coffer",
            environment="Production",
            file_path=snapshot.file_path,
            desired_content=proposed,
            reason="Raise timeout",
            operation_id="cfg-test-001",
        )

        branch_response = Mock(status_code=201, text="", json=lambda: {"name": "config-change/cfg-test-001"})
        commit_response = Mock(status_code=201, text="", json=lambda: {"id": "commit123"})
        mr_response = Mock(
            status_code=201,
            text="",
            json=lambda: {"iid": 42, "web_url": "https://gitlab.example.invalid/mr/42"},
        )
        get.return_value = Mock(
            status_code=200,
            text="",
            json=lambda: {"commit": {"id": snapshot.branch_commit}},
        )
        post.side_effect = [branch_response, commit_response, mr_response]

        result = ConfigChangeService(provider).create_merge_request(preview=preview, actor="operator1")
        self.assertEqual(42, result.merge_request_iid)
        self.assertEqual(3, post.call_count)
        commit_call = post.call_args_list[1]
        actions = commit_call.kwargs["json"]["actions"]
        self.assertEqual(snapshot.file_commit, actions[0]["last_commit_id"])
        mr_call = post.call_args_list[2]
        self.assertEqual("config-setup", mr_call.kwargs["data"]["target_branch"])

    def _git(self, *args: str) -> None:
        subprocess.run(
            ["git", "-C", str(self.cicd), *args],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )


if __name__ == "__main__":
    unittest.main()
