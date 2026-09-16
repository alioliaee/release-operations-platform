from __future__ import annotations

import hashlib
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote

import requests


class ConfigRepositoryError(RuntimeError):
    pass


@dataclass(frozen=True)
class ConfigFileSnapshot:
    project: str
    environment: str
    file_path: str
    content: str
    branch_commit: str
    file_commit: str
    content_hash: str


@dataclass(frozen=True)
class MergeRequestResult:
    operation_id: str
    branch: str
    commit_id: str
    merge_request_iid: int
    merge_request_url: str


@dataclass(frozen=True)
class MergeRequestStatus:
    iid: int
    state: str
    merged_at: str | None
    merged_by: str | None
    merge_commit_sha: str | None
    web_url: str


class CicdRepositoryProvider:
    def __init__(
        self,
        *,
        repo_path: Path,
        branch: str,
        profiles: dict[str, Any],
        fetch_enabled: bool = True,
        gitlab_base_url: str = "",
        gitlab_project_id: str = "",
        gitlab_token: str | None = None,
        author_name: str = "Release Operations Portal",
        author_email: str = "release-operations@invalid.local",
    ) -> None:
        self.repo_path = repo_path.resolve()
        self.branch = branch
        self.profiles = profiles
        self.fetch_enabled = fetch_enabled
        self.gitlab_base_url = gitlab_base_url.rstrip("/")
        self.gitlab_project_id = gitlab_project_id
        self.gitlab_token = gitlab_token
        self.author_name = author_name
        self.author_email = author_email

    @property
    def read_ready(self) -> bool:
        return (self.repo_path / ".git").exists() or (self.repo_path / "HEAD").exists()

    @property
    def write_ready(self) -> bool:
        return bool(self.gitlab_base_url and self.gitlab_project_id and self.gitlab_token)

    def targets(self) -> dict[str, list[str]]:
        return {
            project: sorted(str(environment) for environment in environments)
            for project, environments in self.profiles.items()
            if isinstance(environments, dict)
        }

    def profile(self, project: str, environment: str) -> dict[str, Any]:
        profile = self.profiles.get(project, {}).get(environment)
        if not isinstance(profile, dict):
            raise ConfigRepositoryError(
                f"Project/environment is not configured: {project} / {environment}"
            )
        if not str(profile.get("cicd_subdir", "")).strip():
            raise ConfigRepositoryError(
                f"Profile {project}/{environment} does not define cicd_subdir."
            )
        return profile

    def refresh(self) -> None:
        self._ensure_repo()
        if not self.fetch_enabled:
            return
        result = self._git("fetch", "origin", self.branch, check=False)
        if result.returncode != 0:
            raise ConfigRepositoryError(
                f"Could not refresh xbank.cicd branch '{self.branch}': {result.stderr.strip() or result.stdout.strip()}"
            )

    def branch_ref(self) -> str:
        self._ensure_repo()
        remote = f"origin/{self.branch}"
        if self._git("rev-parse", "--verify", remote, check=False).returncode == 0:
            return remote
        if self._git("rev-parse", "--verify", self.branch, check=False).returncode == 0:
            return self.branch
        raise ConfigRepositoryError(f"Branch '{self.branch}' was not found in xbank.cicd.")

    def source_commit(self) -> str:
        ref = self.branch_ref()
        return self._git("rev-parse", ref).stdout.strip()

    def list_files(self, project: str, environment: str) -> list[str]:
        profile = self.profile(project, environment)
        prefix = self._normalize_repo_path(str(profile["cicd_subdir"]))
        ref = self.branch_ref()
        result = self._git("ls-tree", "-r", "--name-only", ref, "--", prefix)
        files = [
            line.strip()
            for line in result.stdout.splitlines()
            if line.strip().lower().endswith((".json", ".json5"))
        ]
        return sorted(files, key=str.casefold)

    def read_file(self, project: str, environment: str, file_path: str) -> ConfigFileSnapshot:
        profile = self.profile(project, environment)
        prefix = self._normalize_repo_path(str(profile["cicd_subdir"]))
        normalized = self._normalize_repo_path(file_path)
        if normalized != prefix and not normalized.startswith(prefix.rstrip("/") + "/"):
            raise ConfigRepositoryError("Requested configuration file is outside the configured target.")
        ref = self.branch_ref()
        show = self._git("show", f"{ref}:{normalized}", check=False)
        if show.returncode != 0:
            raise ConfigRepositoryError(f"Configuration file was not found in {ref}: {normalized}")
        file_commit_result = self._git("log", "-1", "--format=%H", ref, "--", normalized)
        content = show.stdout
        return ConfigFileSnapshot(
            project=project,
            environment=environment,
            file_path=normalized,
            content=content,
            branch_commit=self._git("rev-parse", ref).stdout.strip(),
            file_commit=file_commit_result.stdout.strip(),
            content_hash=hashlib.sha256(content.encode("utf-8")).hexdigest(),
        )

    def create_merge_request(
        self,
        *,
        operation_id: str,
        actor: str,
        project: str,
        environment: str,
        file_path: str,
        desired_content: str,
        baseline_commit: str,
        baseline_file_commit: str,
        reason: str,
        diff_summary: str,
    ) -> MergeRequestResult:
        if not self.write_ready:
            raise ConfigRepositoryError(
                "GitLab write integration is not configured. Set PORTAL_GITLAB_TOKEN and GitLab project settings."
            )
        self.refresh()
        current_head = self.source_commit()
        if current_head != baseline_commit:
            raise ConfigRepositoryError(
                "xbank.cicd changed after preview. Refresh the change and review the new diff before creating an MR."
            )
        remote_head = self.remote_branch_head()
        if remote_head != baseline_commit:
            raise ConfigRepositoryError(
                "GitLab target branch changed after preview. Refresh the change and review the new diff before creating an MR."
            )

        safe_id = re.sub(r"[^a-zA-Z0-9._-]+", "-", operation_id).strip("-").lower()
        branch_name = f"config-change/{safe_id}"
        api = self._api_base()
        headers = {"PRIVATE-TOKEN": str(self.gitlab_token)}

        branch_response = requests.post(
            f"{api}/repository/branches",
            headers=headers,
            data={"branch": branch_name, "ref": baseline_commit},
            timeout=20,
        )
        self._raise_api_error(branch_response, "create change branch")

        message = (
            f"config: {project}/{environment} via {operation_id}\n\n"
            f"Requested-By: {actor}\n"
            f"Operation-Id: {operation_id}\n"
            f"Reason: {reason.strip() or 'Not supplied'}"
        )
        commit_payload = {
            "branch": branch_name,
            "commit_message": message,
            "author_name": self.author_name,
            "author_email": self.author_email,
            "actions": [
                {
                    "action": "update",
                    "file_path": self._normalize_repo_path(file_path),
                    "content": desired_content,
                    "last_commit_id": baseline_file_commit,
                }
            ],
        }
        commit_response = requests.post(
            f"{api}/repository/commits",
            headers={**headers, "Content-Type": "application/json"},
            json=commit_payload,
            timeout=30,
        )
        self._raise_api_error(commit_response, "commit configuration change")
        commit_data = commit_response.json()

        mr_description = (
            f"Configuration change requested through Release & Operations Portal.\n\n"
            f"- Operation: `{operation_id}`\n"
            f"- Requested by: `{actor}`\n"
            f"- Project: `{project}`\n"
            f"- Environment: `{environment}`\n"
            f"- File: `{file_path}`\n"
            f"- Baseline: `{baseline_commit}`\n"
            f"- Reason: {reason.strip() or 'Not supplied'}\n\n"
            f"### Diff summary\n{diff_summary}\n\n"
            "This MR changes the configuration source of truth only. "
            "Merging it does not by itself prove that Production has been updated."
        )
        mr_response = requests.post(
            f"{api}/merge_requests",
            headers=headers,
            data={
                "source_branch": branch_name,
                "target_branch": self.branch,
                "title": f"Config change: {project} / {environment} · {operation_id}",
                "description": mr_description,
                "remove_source_branch": "true",
            },
            timeout=30,
        )
        self._raise_api_error(mr_response, "create merge request")
        mr_data = mr_response.json()
        return MergeRequestResult(
            operation_id=operation_id,
            branch=branch_name,
            commit_id=str(commit_data.get("id") or ""),
            merge_request_iid=int(mr_data["iid"]),
            merge_request_url=str(mr_data["web_url"]),
        )

    def remote_branch_head(self) -> str:
        if not self.write_ready:
            raise ConfigRepositoryError("GitLab API integration is not configured.")
        response = requests.get(
            f"{self._api_base()}/repository/branches/{quote(self.branch, safe='')}",
            headers={"PRIVATE-TOKEN": str(self.gitlab_token)},
            timeout=20,
        )
        self._raise_api_error(response, "read target branch")
        data = response.json()
        commit = data.get("commit") or {}
        commit_id = str(commit.get("id") or "").strip()
        if not commit_id:
            raise ConfigRepositoryError("GitLab target branch response did not include a commit id.")
        return commit_id

    def merge_request_status(self, iid: int) -> MergeRequestStatus:
        if not self.write_ready:
            raise ConfigRepositoryError("GitLab API integration is not configured.")
        response = requests.get(
            f"{self._api_base()}/merge_requests/{iid}",
            headers={"PRIVATE-TOKEN": str(self.gitlab_token)},
            timeout=20,
        )
        self._raise_api_error(response, "read merge request status")
        data = response.json()
        merged_by_data = data.get("merged_by") or {}
        merged_by = (
            str(merged_by_data.get("username") or merged_by_data.get("name") or "").strip()
            or None
        )
        return MergeRequestStatus(
            iid=int(data["iid"]),
            state=str(data.get("state") or "unknown"),
            merged_at=str(data["merged_at"]) if data.get("merged_at") else None,
            merged_by=merged_by,
            merge_commit_sha=str(data["merge_commit_sha"]) if data.get("merge_commit_sha") else None,
            web_url=str(data.get("web_url") or ""),
        )

    def _api_base(self) -> str:
        encoded = quote(self.gitlab_project_id, safe="")
        return f"{self.gitlab_base_url}/api/v4/projects/{encoded}"

    def _ensure_repo(self) -> None:
        if not self.read_ready:
            raise ConfigRepositoryError(
                f"xbank.cicd checkout was not found at {self.repo_path}. "
                "Clone it there or set PORTAL_CICD_REPO_PATH."
            )

    def _git(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            ["git", "-C", str(self.repo_path), *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=30,
        )
        if check and result.returncode != 0:
            raise ConfigRepositoryError(
                f"Git command failed: {' '.join(args)}: {result.stderr.strip() or result.stdout.strip()}"
            )
        return result

    @staticmethod
    def _normalize_repo_path(value: str) -> str:
        path = PurePosixPath(value.replace("\\", "/"))
        if path.is_absolute() or ".." in path.parts:
            raise ConfigRepositoryError("Repository path must be relative and cannot traverse upward.")
        return str(path).lstrip("./")

    @staticmethod
    def _raise_api_error(response: requests.Response, action: str) -> None:
        if 200 <= response.status_code < 300:
            return
        text = response.text[:1200]
        raise ConfigRepositoryError(
            f"GitLab could not {action} (HTTP {response.status_code}): {text}"
        )
