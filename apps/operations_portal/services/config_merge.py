from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class ConfigMergeError(RuntimeError):
    pass


@dataclass(frozen=True)
class ConfigMergeResult:
    status: str
    counts: dict[str, int]
    events: list[dict[str, Any]]
    merged_text: str | None
    report: dict[str, Any]
    input_hash: str
    stdout: str


@dataclass(frozen=True)
class ProjectCompareResult:
    status: str
    counts: dict[str, int]
    items: list[dict[str, Any]]
    findings: list[dict[str, Any]]
    input_hash: str


class ConfigMergeService:
    def __init__(self, tool_path: Path) -> None:
        self.tool_path = tool_path.resolve()
        if not self.tool_path.exists():
            raise ConfigMergeError(f"Configuration merge tool was not found: {self.tool_path}")

    def analyze_bytes(self, *, base_bytes: bytes, override_bytes: bytes) -> ConfigMergeResult:
        input_hash = hashlib.sha256(base_bytes + b"\0" + override_bytes).hexdigest()
        with tempfile.TemporaryDirectory(prefix="portal-config-") as temp_root:
            temp_dir = Path(temp_root)
            base_path = temp_dir / "base.json"
            override_path = temp_dir / "override.json"
            merged_path = temp_dir / "merged.json"
            report_path = temp_dir / "report.json"
            base_path.write_bytes(base_bytes)
            override_path.write_bytes(override_bytes)
            return self._execute(
                base_path=base_path,
                override_path=override_path,
                merged_path=merged_path,
                report_path=report_path,
                input_hash=input_hash,
            )

    def analyze_profile(self, profile: dict[str, Any]) -> ProjectCompareResult:
        base_dir = Path(str(profile.get("base_dir", ""))).expanduser().resolve()
        override_dir = Path(str(profile.get("override_dir", ""))).expanduser().resolve()
        if not base_dir.is_dir():
            raise ConfigMergeError(f"Configured base directory does not exist: {base_dir}")
        if not override_dir.is_dir():
            raise ConfigMergeError(f"Configured override directory does not exist: {override_dir}")

        base_files = sorted(path for path in base_dir.rglob("*.json") if path.is_file())
        override_files = sorted(path for path in override_dir.rglob("*.json") if path.is_file())
        base_by_name: dict[str, list[Path]] = {}
        for path in base_files:
            base_by_name.setdefault(path.name.casefold(), []).append(path)

        findings: list[dict[str, Any]] = []
        items: list[dict[str, Any]] = []
        touched: set[str] = set()
        digest = hashlib.sha256()

        with tempfile.TemporaryDirectory(prefix="portal-project-config-") as temp_root:
            temp_dir = Path(temp_root)
            work_dir = temp_dir / "base"
            shutil.copytree(base_dir, work_dir)

            if not override_files:
                findings.append(self._finding("REVIEW", "NO_OVERRIDE_FILES", str(override_dir), "No override JSON files were found."))

            for override_file in override_files:
                digest.update(override_file.read_bytes())
                matches = base_by_name.get(override_file.name.casefold(), [])
                if not matches:
                    findings.append(
                        self._finding(
                            "REVIEW",
                            "NO_BASE_FILE_MATCH",
                            str(override_file.relative_to(override_dir)),
                            "No Base JSON matched this Override by filename.",
                        )
                    )
                    continue
                if len(matches) > 1:
                    findings.append(
                        self._finding(
                            "REVIEW",
                            "AMBIGUOUS_FILENAME_MATCH",
                            str(override_file.relative_to(override_dir)),
                            f"Override matched {len(matches)} Base files by filename; all matches are previewed.",
                        )
                    )

                for base_file in matches:
                    relative_base = base_file.relative_to(base_dir)
                    target_copy = work_dir / relative_base
                    key = str(relative_base).casefold()
                    if key in touched:
                        findings.append(
                            self._finding(
                                "REVIEW",
                                "MULTIPLE_OVERRIDE_FILES",
                                str(relative_base),
                                "The same Base file is targeted by more than one Override; previews are applied sequentially.",
                            )
                        )
                    touched.add(key)
                    digest.update(base_file.read_bytes())

                    report_path = temp_dir / f"report-{len(items):04d}.json"
                    result = self._execute(
                        base_path=target_copy,
                        override_path=override_file,
                        merged_path=target_copy,
                        report_path=report_path,
                        input_hash=hashlib.sha256(base_file.read_bytes() + b"\0" + override_file.read_bytes()).hexdigest(),
                    )
                    items.append(
                        {
                            "base": str(relative_base),
                            "override": str(override_file.relative_to(override_dir)),
                            "status": result.status,
                            "counts": result.counts,
                            "events": result.events,
                        }
                    )

        all_statuses = [item["status"] for item in items] + [finding["severity"] for finding in findings]
        status = self._overall_status(all_statuses)
        counts = {
            "SAFE": sum(item["counts"].get("SAFE", 0) for item in items),
            "REVIEW": sum(item["counts"].get("REVIEW", 0) for item in items)
            + sum(1 for finding in findings if finding["severity"] == "REVIEW"),
            "FATAL": sum(item["counts"].get("FATAL", 0) for item in items)
            + sum(1 for finding in findings if finding["severity"] == "FATAL"),
        }
        return ProjectCompareResult(
            status=status,
            counts=counts,
            items=items,
            findings=findings,
            input_hash=digest.hexdigest(),
        )

    def _execute(
        self,
        *,
        base_path: Path,
        override_path: Path,
        merged_path: Path,
        report_path: Path,
        input_hash: str,
    ) -> ConfigMergeResult:
        command = [
            sys.executable,
            str(self.tool_path),
            str(base_path),
            str(override_path),
            "--output",
            str(merged_path),
            "--quality-gate",
            "--report-json",
            str(report_path),
        ]
        process_env = os.environ.copy()
        process_env["PYTHONIOENCODING"] = "utf-8"
        process_env["PYTHONUTF8"] = "1"
        process = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=process_env,
            timeout=45,
            check=False,
        )
        if process.returncode not in {0, 1, 2}:
            raise ConfigMergeError(
                f"Configuration merge returned unexpected exit code {process.returncode}: {process.stdout[-1200:]}"
            )
        if not report_path.exists():
            raise ConfigMergeError(f"Configuration merge did not produce a report: {process.stdout[-1200:]}")

        report = json.loads(report_path.read_text(encoding="utf-8"))
        status = str(report.get("status", "FATAL")).upper()
        merged_text = merged_path.read_text(encoding="utf-8") if merged_path.exists() else None
        return ConfigMergeResult(
            status=status,
            counts={key: int(value) for key, value in report.get("counts", {}).items()},
            events=list(report.get("events", [])),
            merged_text=merged_text,
            report=report,
            input_hash=input_hash,
            stdout=process.stdout[-4000:],
        )

    @staticmethod
    def _finding(severity: str, code: str, path: str, message: str) -> dict[str, str]:
        return {"severity": severity, "code": code, "path": path, "message": message}

    @staticmethod
    def _overall_status(statuses: list[str]) -> str:
        rank = {"SAFE": 0, "SUCCESS": 0, "REVIEW": 1, "FATAL": 2, "FAILED": 2}
        if not statuses:
            return "SAFE"
        return max((status.upper() for status in statuses), key=lambda value: rank.get(value, 2))
