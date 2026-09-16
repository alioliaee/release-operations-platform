from __future__ import annotations

import hashlib
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

TICKET_PATTERN = re.compile(r"\bWEPOD-\d+\b", re.IGNORECASE)
PR_PATTERN = re.compile(r"Pull request #(\d+)", re.IGNORECASE)


class ReleaseNotesError(RuntimeError):
    pass


@dataclass(frozen=True)
class ReleaseCommit:
    sha: str
    subject: str
    tickets: tuple[str, ...]
    pull_requests: tuple[str, ...]


@dataclass(frozen=True)
class ReleaseNotesResult:
    repository: str
    previous_ref: str
    current_ref: str
    commits: list[ReleaseCommit]
    tickets: list[str]
    input_hash: str
    jira_mode: str


class ReleaseNotesService:
    def __init__(self, repository_root: Path) -> None:
        self.repository_root = repository_root.resolve()

    def generate(self, *, repository: str, previous_ref: str, current_ref: str) -> ReleaseNotesResult:
        repo_path = self._resolve_repository(repository)
        previous_ref = previous_ref.strip()
        current_ref = current_ref.strip() or "HEAD"
        if not previous_ref:
            raise ReleaseNotesError("Previous tag/ref is required.")

        self._git(repo_path, "rev-parse", "--verify", f"{previous_ref}^{{commit}}")
        self._git(repo_path, "rev-parse", "--verify", f"{current_ref}^{{commit}}")
        log_output = self._git(
            repo_path,
            "log",
            f"{previous_ref}..{current_ref}",
            "--no-merges",
            "--pretty=format:%H%x1f%s",
        )

        commits: list[ReleaseCommit] = []
        tickets: set[str] = set()
        for raw_line in log_output.splitlines():
            if "\x1f" not in raw_line:
                continue
            sha, subject = raw_line.split("\x1f", 1)
            commit_tickets = tuple(sorted({match.upper() for match in TICKET_PATTERN.findall(subject)}))
            commit_prs = tuple(PR_PATTERN.findall(subject))
            tickets.update(commit_tickets)
            commits.append(
                ReleaseCommit(
                    sha=sha[:12],
                    subject=subject.strip(),
                    tickets=commit_tickets,
                    pull_requests=commit_prs,
                )
            )

        fingerprint = hashlib.sha256(
            (f"{repo_path}\0{previous_ref}\0{current_ref}\0" + "\n".join(f"{c.sha}:{c.subject}" for c in commits)).encode("utf-8")
        ).hexdigest()
        return ReleaseNotesResult(
            repository=repository,
            previous_ref=previous_ref,
            current_ref=current_ref,
            commits=commits,
            tickets=sorted(tickets),
            input_hash=fingerprint,
            jira_mode="git-only",
        )

    def list_repositories(self) -> list[str]:
        if not self.repository_root.exists():
            return []
        repositories: list[str] = []
        for child in sorted(self.repository_root.iterdir()):
            if child.is_dir() and (child / ".git").exists():
                repositories.append(child.name)
        return repositories

    def _resolve_repository(self, repository: str) -> Path:
        candidate = (self.repository_root / repository.strip()).resolve()
        try:
            candidate.relative_to(self.repository_root)
        except ValueError as exc:
            raise ReleaseNotesError("Repository path must stay inside PORTAL_REPOSITORY_ROOT.") from exc
        if not (candidate / ".git").exists():
            raise ReleaseNotesError(f"Repository is not available under the configured repository root: {repository}")
        return candidate

    @staticmethod
    def _git(repo_path: Path, *args: str) -> str:
        process = subprocess.run(
            ["git", "-C", str(repo_path), *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
        if process.returncode != 0:
            message = process.stderr.strip() or process.stdout.strip() or "Unknown Git error"
            raise ReleaseNotesError(message[-1200:])
        return process.stdout
