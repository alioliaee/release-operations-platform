from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from apps.operations_portal.history import RunHistoryStore, utc_now
from apps.operations_portal.services.config_merge import ConfigMergeService
from apps.operations_portal.services.release_notes import ReleaseNotesService

REPO_ROOT = Path(__file__).resolve().parents[2]


class ConfigMergeServiceTests(unittest.TestCase):
    def test_quick_compare_uses_existing_policy_engine(self) -> None:
        service = ConfigMergeService(REPO_ROOT / "tools" / "config-merge" / "merge-json.py")
        result = service.analyze_bytes(
            base_bytes=b'{"Feature":{"Enabled":false}}',
            override_bytes=b'{"Feature":{"Enabled":true}}',
        )
        self.assertEqual("SAFE", result.status)
        self.assertEqual(1, result.counts["SAFE"])
        self.assertIn('"Enabled": true', result.merged_text or "")

    def test_quick_compare_accepts_json5_syntax(self) -> None:
        service = ConfigMergeService(REPO_ROOT / "tools" / "config-merge" / "merge-json.py")
        result = service.analyze_bytes(
            base_bytes=b'{Feature: {Enabled: false,}}',
            override_bytes=b'{// environment override\nFeature: {Enabled: true,},}',
        )
        self.assertEqual("SAFE", result.status)
        self.assertIn('"Enabled": true', result.merged_text or "")


class RunHistoryStoreTests(unittest.TestCase):
    def test_history_stores_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as temp_root:
            store = RunHistoryStore(Path(temp_root) / "portal.db")
            record = store.record(
                capability="config-compare.quick",
                actor="operator1",
                status="SAFE",
                started_at=utc_now(),
                input_hash="abc123",
                summary={"counts": {"SAFE": 1}},
            )
            recent = store.recent()
            self.assertEqual(record.run_id, recent[0].run_id)
            self.assertEqual("operator1", recent[0].actor)


class ReleaseNotesServiceTests(unittest.TestCase):
    def test_git_only_release_range(self) -> None:
        with tempfile.TemporaryDirectory() as temp_root:
            root = Path(temp_root)
            repo = root / "sample"
            repo.mkdir()
            self._git(repo, "init")
            self._git(repo, "config", "user.email", "test@example.invalid")
            self._git(repo, "config", "user.name", "Test User")
            (repo / "file.txt").write_text("one", encoding="utf-8")
            self._git(repo, "add", ".")
            self._git(repo, "commit", "-m", "initial WEPOD-100")
            self._git(repo, "tag", "v1")
            (repo / "file.txt").write_text("two", encoding="utf-8")
            self._git(repo, "add", ".")
            self._git(repo, "commit", "-m", "WEPOD-101 improve release flow")
            self._git(repo, "tag", "v2")

            result = ReleaseNotesService(root).generate(repository="sample", previous_ref="v1", current_ref="v2")
            self.assertEqual(1, len(result.commits))
            self.assertEqual(["WEPOD-101"], result.tickets)

    @staticmethod
    def _git(repo: Path, *args: str) -> None:
        subprocess.run(["git", "-C", str(repo), *args], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


if __name__ == "__main__":
    unittest.main()
