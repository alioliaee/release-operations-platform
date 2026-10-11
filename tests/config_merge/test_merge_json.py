from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOL = REPO_ROOT / "tools" / "config-merge" / "merge-json.py"


def run_tool(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(TOOL), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, **(env or {})},
        check=False,
    )


def write(path: Path, data: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return path


class SingleFileModeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.root = Path(self._temp.name)

    def tearDown(self) -> None:
        self._temp.cleanup()

    def analyze(self, base: object, override: object) -> tuple[int, dict, dict | None]:
        base_path = write(self.root / "base.json", base)
        override_path = write(self.root / "override.json", override)
        merged = self.root / "merged.json"
        report = self.root / "report.json"
        result = run_tool(str(base_path), str(override_path), "--quality-gate",
                          "--output", str(merged), "--report-json", str(report))
        merged_data = json.loads(merged.read_text(encoding="utf-8")) if merged.exists() else None
        return result.returncode, json.loads(report.read_text(encoding="utf-8")), merged_data

    def test_nested_secrets_never_reach_the_report(self) -> None:
        _, report, _ = self.analyze(
            {"Endpoints": [{"Name": "core", "ApiKey": "dev"}], "Db": {"Conn": "Server=x;Password=dev"}},
            {
                "Endpoints": [{"Name": "core", "ApiKey": "PROD-API-KEY"}],
                "Db": {"Conn": "Server=prod;Password=PROD-DB-PASS"},
                "Payment": {"ClientSecret": "PROD-CLIENT-SECRET"},
                "Feed": "https://user:PROD-URL-PASS@feed.example",
            },
        )
        text = json.dumps(report)
        for secret in ("PROD-API-KEY", "PROD-DB-PASS", "PROD-CLIENT-SECRET", "PROD-URL-PASS"):
            self.assertNotIn(secret, text)
        ignored = [e for e in report["events"] if e["code"] == "IGNORED_OVERRIDE_KEY"]
        self.assertTrue(ignored)
        self.assertTrue(all(e["override"].startswith("<") for e in ignored))

    def test_null_in_build_is_filled_from_environment(self) -> None:
        code, report, merged = self.analyze({"Timeout": None}, {"Timeout": 30})
        self.assertEqual(0, code)
        self.assertEqual("VALUE_SET", report["events"][0]["code"])
        self.assertEqual({"Timeout": 30}, merged)

    def test_environment_null_needs_review(self) -> None:
        code, report, merged = self.analyze({"Timeout": 30}, {"Timeout": None})
        self.assertEqual(2, code)
        self.assertEqual("VALUE_CLEARED", report["events"][0]["code"])
        self.assertEqual({"Timeout": None}, merged)

    def test_merge_applies_exactly_what_the_report_says(self) -> None:
        _, report, merged = self.analyze({"Name": "svc ", "Port": "80"}, {"Name": "svc", "Port": "80 "})
        self.assertEqual({"Name": "svc", "Port": "80 "}, merged)
        self.assertEqual({"Name", "Port"}, {e["path"] for e in report["events"]})

    def test_startup_job_names_match_after_trimming(self) -> None:
        jobs = lambda name, enabled: {"Jobs": json.dumps({"Jobs": [{"Name": name, "Enabled": enabled}]})}
        _, report, merged = self.analyze({"StartupJobs": jobs("Cleanup", False)}, {"StartupJobs": jobs("Cleanup ", True)})
        inner = json.loads(merged["StartupJobs"]["Jobs"])
        self.assertTrue(inner["Jobs"][0]["Enabled"])
        self.assertNotIn("NEW_STARTUP_JOB", {e["code"] for e in report["events"]})


class GateModeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.root = Path(self._temp.name)
        self.publish = self.root / "Deployment" / "publish"
        self.configs = self.root / "cicd-repo" / "configs"
        self.config_dir = self.configs / "xbank" / "production"
        self.reports = self.root / "reports"
        self.build = 1

    def tearDown(self) -> None:
        self._temp.cleanup()

    def gate(self, previous: Path | None = None, env: dict[str, str] | None = None) -> tuple[dict, Path]:
        state = self.root / f"state-{self.build}.json"
        request = write(self.root / "request.json", {
            "schemaVersion": 1,
            "project": "xbank",
            "environment": "Production",
            "build": f"jenkins-xbank-{self.build}",
            "configCommit": "0123456789abcdef",
            "targets": [{
                "label": "Deployment",
                "publishDir": str(self.publish),
                "configDir": str(self.config_dir),
                "configFolder": "production",
            }],
            "rulesFiles": [str(self.configs / "config-rules.json"), str(self.configs / "xbank" / "config-rules.json")],
            "reportDir": str(self.reports),
            "previousState": str(previous) if previous else None,
            "stateOut": str(state),
        })
        result = run_tool("--gate", str(request), env=env)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.build += 1
        return json.loads((self.reports / "gate-summary.json").read_text(encoding="utf-8")), state

    def test_accepted_findings_are_not_asked_again(self) -> None:
        write(self.publish / "appsettings.json", {"Url": "http://dev", "NewFeature": {"On": True}})
        write(self.config_dir / "appsettings.json", {"Url": "https://prod"})
        first, state = self.gate()
        self.assertEqual("REVIEW", first["status"])
        self.assertEqual(1, first["counts"]["new"])
        self.assertEqual({"Url": "https://prod", "NewFeature": {"On": True}},
                         json.loads((self.publish / "appsettings.json").read_text(encoding="utf-8")))

        write(self.publish / "appsettings.json", {"Url": "http://dev", "NewFeature": {"On": True}})
        second, _ = self.gate(previous=state)
        self.assertEqual("SAFE", second["status"])
        self.assertEqual(0, second["counts"]["new"])
        self.assertEqual(1, second["counts"]["accepted"])
        self.assertEqual(0, second["counts"]["serverChanges"])

    def test_server_changes_are_listed_against_the_previous_build(self) -> None:
        write(self.publish / "appsettings.json", {"Url": "x", "Level": "Info", "Db": {"Password": "a"}})
        write(self.config_dir / "appsettings.json", {"Url": "https://prod-1", "Level": "Info", "Db": {"Password": "SECRET-1"}})
        _, state = self.gate()
        write(self.publish / "appsettings.json", {"Url": "x", "Level": "Info", "Db": {"Password": "a"}})
        write(self.config_dir / "appsettings.json", {"Url": "https://prod-2", "Level": "Info", "Db": {"Password": "SECRET-2"}})
        summary, _ = self.gate(previous=state)
        html = (self.reports / "index.html").read_text(encoding="utf-8")
        self.assertIn("prod-2", html)
        self.assertNotIn("SECRET-", html)
        self.assertNotIn("SECRET-", json.dumps(summary))
        self.assertNotIn("SECRET-", state.read_text(encoding="utf-8"))
        self.assertEqual(1, summary["counts"]["serverChanges"])

    def test_secret_changes_are_detected_with_a_key_without_showing_them(self) -> None:
        key = {"CONFIG_REVIEW_SECRET_KEY": "test-key"}
        write(self.publish / "appsettings.json", {"Db": {"Password": "a"}})
        write(self.config_dir / "appsettings.json", {"Db": {"Password": "SECRET-1"}})
        _, state = self.gate(env=key)
        write(self.publish / "appsettings.json", {"Db": {"Password": "a"}})
        write(self.config_dir / "appsettings.json", {"Db": {"Password": "SECRET-2"}})
        summary, _ = self.gate(previous=state, env=key)
        self.assertEqual(1, summary["counts"]["serverChanges"])
        self.assertNotIn("SECRET-", (self.reports / "index.html").read_text(encoding="utf-8"))

    def test_environment_file_is_matched_by_relative_path(self) -> None:
        write(self.publish / "appsettings.json", {"A": 1})
        write(self.publish / "Plugins" / "appsettings.json", {"A": 1})
        write(self.config_dir / "Plugins" / "appsettings.json", {"A": 2})
        self.gate()
        self.assertEqual({"A": 1}, json.loads((self.publish / "appsettings.json").read_text(encoding="utf-8")))
        self.assertEqual({"A": 2}, json.loads((self.publish / "Plugins" / "appsettings.json").read_text(encoding="utf-8")))

    def test_ambiguous_file_name_blocks_the_build(self) -> None:
        write(self.publish / "One" / "settings.json", {"A": 1})
        write(self.publish / "Two" / "settings.json", {"A": 1})
        write(self.config_dir / "settings.json", {"A": 2})
        summary, _ = self.gate()
        self.assertEqual("FATAL", summary["status"])
        self.assertEqual("AMBIGUOUS_FILENAME_MATCH", summary["findings"][0]["code"])

    def test_rules_flag_forbidden_and_missing_values(self) -> None:
        write(self.publish / "appsettings.json", {"Services": {"CoreUrl": "x"}, "ConnectionStrings": {"Main": ""}})
        write(self.config_dir / "appsettings.json", {"Services": {"CoreUrl": "http://localhost:5000"}, "ConnectionStrings": {"Main": ""}})
        write(self.configs / "config-rules.json", {
            "schemaVersion": 1,
            "rules": [
                {"id": "no-localhost", "severity": "FATAL", "environments": ["production"],
                 "paths": ["*Url*"], "forbid": "(?i)localhost|127\\.0\\.0\\.1", "message": "No local addresses in Production."},
                {"id": "db-required", "severity": "REVIEW", "paths": ["ConnectionStrings.Main"], "requireNonEmpty": True},
                {"id": "staging-only", "severity": "FATAL", "environments": ["staging"], "paths": ["*"], "forbid": "x"},
            ],
        })
        summary, _ = self.gate()
        self.assertEqual("FATAL", summary["status"])
        results = {r["id"]: r for r in summary["rules"]}
        self.assertEqual(1, results["no-localhost"]["violations"])
        self.assertEqual(1, results["db-required"]["violations"])
        self.assertEqual(0, results["staging-only"]["checkedFiles"])

    def test_invalid_rules_file_blocks_the_build(self) -> None:
        write(self.publish / "appsettings.json", {"A": 1})
        write(self.config_dir / "appsettings.json", {"A": 1})
        write(self.configs / "xbank" / "config-rules.json", {"schemaVersion": 1, "rules": [{"id": "bad", "paths": ["A"]}]})
        summary, _ = self.gate()
        self.assertEqual("FATAL", summary["status"])
        self.assertEqual("RULES_INVALID", summary["findings"][0]["code"])

    def test_state_from_another_environment_is_ignored(self) -> None:
        write(self.publish / "appsettings.json", {"A": 1, "B": 2})
        write(self.config_dir / "appsettings.json", {"A": 1})
        other = write(self.root / "other.json", {
            "schemaVersion": 1, "project": "xbank", "environment": "Staging",
            "acceptedFindings": [], "snapshot": {},
        })
        summary, _ = self.gate(previous=other)
        self.assertEqual("REVIEW", summary["status"])
        self.assertIn("Staging", summary["previousNote"])

    def test_missing_environment_folder_is_reported_not_crashed(self) -> None:
        write(self.publish / "appsettings.json", {"A": 1})
        summary, _ = self.gate()
        self.assertEqual("CONFIG_DIRECTORY_MISSING", summary["findings"][0]["code"])
        self.assertTrue((self.reports / "index.html").exists())
        self.assertTrue((self.reports / "review.txt").exists())


if __name__ == "__main__":
    unittest.main()
