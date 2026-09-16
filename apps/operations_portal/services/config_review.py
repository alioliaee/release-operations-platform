from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import json5

from .config_repository import (
    CicdRepositoryProvider,
    ConfigFileSnapshot,
    ConfigRepositoryError,
    MergeRequestResult,
)


@dataclass(frozen=True)
class DiffEntry:
    path: str
    change_type: str
    release_value: Any
    cicd_value: Any


@dataclass(frozen=True)
class FileReview:
    release_file: str
    cicd_file: str
    diffs: list[DiffEntry]


@dataclass(frozen=True)
class ReleaseConfigReview:
    project: str
    environment: str
    release_id: str
    release_dir: str
    cicd_commit: str
    files: list[FileReview]
    findings: list[dict[str, str]]
    changed: int
    added: int
    removed: int
    input_hash: str

    @property
    def status(self) -> str:
        if self.findings:
            return "REVIEW"
        return "DIFF" if (self.changed + self.added + self.removed) else "CLEAN"


@dataclass(frozen=True)
class ConfigChangePreview:
    operation_id: str
    snapshot: ConfigFileSnapshot
    desired_content: str
    desired_hash: str
    diffs: list[DiffEntry]
    reason: str


class ConfigReviewService:
    def __init__(self, repository: CicdRepositoryProvider) -> None:
        self.repository = repository

    def review_release(
        self,
        *,
        project: str,
        environment: str,
        release_id: str,
    ) -> ReleaseConfigReview:
        profile = self.repository.profile(project, environment)
        release_template = str(profile.get("release_dir_template", "")).strip()
        if release_template:
            safe_release_id = release_id.strip()
            if not safe_release_id or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-" for ch in safe_release_id):
                raise ConfigRepositoryError(
                    "This profile uses release_dir_template; Release / Build ID is required and may contain only letters, numbers, dot, underscore and hyphen."
                )
            release_dir = Path(
                release_template.format(release_id=safe_release_id)
            ).expanduser().resolve()
        else:
            release_dir = Path(str(profile.get("release_dir", ""))).expanduser().resolve()
        if not release_dir.is_dir():
            raise ConfigRepositoryError(
                f"Release configuration directory does not exist: {release_dir}"
            )

        self.repository.refresh()
        cicd_commit = self.repository.source_commit()
        cicd_files = self.repository.list_files(project, environment)
        release_files = sorted(
            path for path in release_dir.rglob("*")
            if path.is_file() and path.suffix.lower() in {".json", ".json5"}
        )
        release_by_name: dict[str, list[Path]] = {}
        for path in release_files:
            release_by_name.setdefault(path.name.casefold(), []).append(path)

        reviews: list[FileReview] = []
        findings: list[dict[str, str]] = []
        digest = hashlib.sha256()
        matched_release: set[Path] = set()

        for cicd_path in cicd_files:
            snapshot = self.repository.read_file(project, environment, cicd_path)
            digest.update(snapshot.content.encode("utf-8"))
            matches = release_by_name.get(Path(cicd_path).name.casefold(), [])
            if not matches:
                findings.append(
                    {
                        "severity": "REVIEW",
                        "code": "CICD_ONLY_FILE",
                        "path": cicd_path,
                        "message": "The environment configuration exists in xbank.cicd but no release output file matched it by filename.",
                    }
                )
                continue
            if len(matches) > 1:
                findings.append(
                    {
                        "severity": "REVIEW",
                        "code": "AMBIGUOUS_RELEASE_FILE",
                        "path": cicd_path,
                        "message": f"{len(matches)} release files matched this xbank.cicd filename.",
                    }
                )
            cicd_data = _parse_document(snapshot.content, source=cicd_path)
            for release_file in matches:
                matched_release.add(release_file)
                release_text = release_file.read_text(encoding="utf-8-sig")
                digest.update(release_text.encode("utf-8"))
                release_data = _parse_document(release_text, source=str(release_file))
                diffs = structural_diff(release_data, cicd_data)
                if diffs:
                    reviews.append(
                        FileReview(
                            release_file=str(release_file.relative_to(release_dir)),
                            cicd_file=cicd_path,
                            diffs=diffs,
                        )
                    )

        for release_file in release_files:
            if release_file not in matched_release:
                findings.append(
                    {
                        "severity": "REVIEW",
                        "code": "RELEASE_ONLY_FILE",
                        "path": str(release_file.relative_to(release_dir)),
                        "message": "The release contains a JSON configuration file with no matching environment file in xbank.cicd.",
                    }
                )

        changed = sum(1 for item in reviews for diff in item.diffs if diff.change_type == "CHANGED")
        added = sum(1 for item in reviews for diff in item.diffs if diff.change_type == "ADDED_IN_CICD")
        removed = sum(1 for item in reviews for diff in item.diffs if diff.change_type == "MISSING_IN_CICD")
        digest.update(cicd_commit.encode("ascii", errors="ignore"))
        digest.update(release_id.encode("utf-8"))
        return ReleaseConfigReview(
            project=project,
            environment=environment,
            release_id=release_id.strip() or "Unspecified release",
            release_dir=str(release_dir),
            cicd_commit=cicd_commit,
            files=reviews,
            findings=findings,
            changed=changed,
            added=added,
            removed=removed,
            input_hash=digest.hexdigest(),
        )


class ConfigChangeService:
    def __init__(self, repository: CicdRepositoryProvider) -> None:
        self.repository = repository

    def preview(
        self,
        *,
        project: str,
        environment: str,
        file_path: str,
        desired_content: str,
        reason: str,
        operation_id: str | None = None,
    ) -> ConfigChangePreview:
        self.repository.refresh()
        snapshot = self.repository.read_file(project, environment, file_path)
        current_data = _parse_document(snapshot.content, source=file_path)
        desired_data = _parse_document(desired_content, source="proposed configuration")
        diffs = structural_diff(current_data, desired_data, right_label="PROPOSED")
        if not diffs:
            raise ConfigRepositoryError("The proposed configuration is identical to xbank.cicd.")
        return ConfigChangePreview(
            operation_id=operation_id or f"cfg-{uuid.uuid4().hex[:12]}",
            snapshot=snapshot,
            desired_content=desired_content,
            desired_hash=hashlib.sha256(desired_content.encode("utf-8")).hexdigest(),
            diffs=diffs,
            reason=reason.strip(),
        )

    def create_merge_request(
        self,
        *,
        preview: ConfigChangePreview,
        actor: str,
    ) -> MergeRequestResult:
        summary_lines = [
            f"- `{diff.path}`: {diff.change_type}"
            for diff in preview.diffs[:50]
        ]
        if len(preview.diffs) > 50:
            summary_lines.append(f"- … {len(preview.diffs) - 50} more change(s)")
        return self.repository.create_merge_request(
            operation_id=preview.operation_id,
            actor=actor,
            project=preview.snapshot.project,
            environment=preview.snapshot.environment,
            file_path=preview.snapshot.file_path,
            desired_content=preview.desired_content,
            baseline_commit=preview.snapshot.branch_commit,
            baseline_file_commit=preview.snapshot.file_commit,
            reason=preview.reason,
            diff_summary="\n".join(summary_lines),
        )


def structural_diff(left: Any, right: Any, *, path: str = "$", right_label: str = "CICD") -> list[DiffEntry]:
    diffs: list[DiffEntry] = []
    if isinstance(left, dict) and isinstance(right, dict):
        keys = sorted(set(left) | set(right), key=lambda value: str(value).casefold())
        for key in keys:
            child = f"{path}.{key}"
            if key not in left:
                diffs.append(DiffEntry(child, f"ADDED_IN_{right_label}", None, right[key]))
            elif key not in right:
                diffs.append(DiffEntry(child, f"MISSING_IN_{right_label}", left[key], None))
            else:
                diffs.extend(structural_diff(left[key], right[key], path=child, right_label=right_label))
        return diffs

    if isinstance(left, list) and isinstance(right, list):
        if left != right:
            diffs.append(DiffEntry(path, "CHANGED", left, right))
        return diffs

    if type(left) is not type(right) or left != right:
        diffs.append(DiffEntry(path, "CHANGED", left, right))
    return diffs


def display_value(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, indent=2)
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _parse_document(text: str, *, source: str) -> Any:
    try:
        data = json5.loads(text)
    except Exception as exc:
        raise ConfigRepositoryError(f"Could not parse {source} as JSON/JSON5: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigRepositoryError(f"{source} must contain a JSON object at the root.")
    return data
