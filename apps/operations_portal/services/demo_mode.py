from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass
from typing import Any

from .config_repository import ConfigFileSnapshot, ConfigRepositoryError, MergeRequestResult, MergeRequestStatus
from .config_review import FileReview, ReleaseConfigReview, structural_diff
from .release_notes import ReleaseCommit, ReleaseNotesError, ReleaseNotesResult


DEMO_ACTORS = ("ali.demo", "sara.approver", "reza.ops")
DEMO_ENVIRONMENTS = {"Staging": 2, "Production": 3, "Beta": 4}
DEMO_PLATFORMS = ("Coffer", "OAuth", "Gateway")


def demo_profiles() -> dict[str, dict[str, dict[str, str]]]:
    return {
        "xbank.coffer": {
            "Production": {"cicd_subdir": "configs/xbank.coffer/production"},
            "Staging": {"cicd_subdir": "configs/xbank.coffer/staging"},
        },
        "xbank.oauth": {
            "Production": {"cicd_subdir": "configs/xbank.oauth/production"},
            "Beta": {"cicd_subdir": "configs/xbank.oauth/beta"},
        },
        "xbank.gateway": {
            "Production": {"cicd_subdir": "configs/xbank.gateway/production"},
        },
    }


def _json(value: dict[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


class DemoCicdRepositoryProvider:
    """In-memory xbank.cicd/GitLab provider used only when PORTAL_DEMO_MODE=true."""

    def __init__(self) -> None:
        self.branch = "config-setup"
        self.profiles = demo_profiles()
        self._branch_commit = "d3m0c1cd00000000000000000000000000000001".replace("m", "a")
        self._files: dict[tuple[str, str], dict[str, str]] = {}
        self._mrs: dict[int, MergeRequestStatus] = {}
        self._next_mr = 241
        self._seed_files()

    @property
    def read_ready(self) -> bool:
        return True

    @property
    def write_ready(self) -> bool:
        return True

    def targets(self) -> dict[str, list[str]]:
        return {project: sorted(envs) for project, envs in self.profiles.items()}

    def profile(self, project: str, environment: str) -> dict[str, Any]:
        profile = self.profiles.get(project, {}).get(environment)
        if not profile:
            raise ConfigRepositoryError(f"Demo target is not configured: {project} / {environment}")
        return dict(profile)

    def refresh(self) -> None:
        return None

    def source_commit(self) -> str:
        return self._branch_commit

    def remote_branch_head(self) -> str:
        return self._branch_commit

    def list_files(self, project: str, environment: str) -> list[str]:
        self.profile(project, environment)
        return sorted(self._files.get((project, environment), {}), key=str.casefold)

    def read_file(self, project: str, environment: str, file_path: str) -> ConfigFileSnapshot:
        self.profile(project, environment)
        try:
            content = self._files[(project, environment)][file_path]
        except KeyError as exc:
            raise ConfigRepositoryError(f"Demo configuration file was not found: {file_path}") from exc
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        return ConfigFileSnapshot(
            project=project,
            environment=environment,
            file_path=file_path,
            content=content,
            branch_commit=self._branch_commit,
            file_commit=f"f{digest[:39]}",
            content_hash=digest,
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
        if baseline_commit != self._branch_commit:
            raise ConfigRepositoryError("Demo baseline changed after preview; refresh the page.")
        current = self.read_file(project, environment, file_path)
        if baseline_file_commit != current.file_commit:
            raise ConfigRepositoryError("Demo file changed after preview; refresh the page.")
        iid = self._next_mr
        self._next_mr += 1
        branch = f"config-change/{operation_id.lower()}"
        commit_id = hashlib.sha1(
            f"{operation_id}\0{actor}\0{desired_content}".encode("utf-8")
        ).hexdigest()
        url = f"http://demo.local/gitlab/xbank.cicd/-/merge_requests/{iid}"
        self._mrs[iid] = MergeRequestStatus(
            iid=iid,
            state="opened",
            merged_at=None,
            merged_by=None,
            merge_commit_sha=None,
            web_url=url,
        )
        return MergeRequestResult(
            operation_id=operation_id,
            branch=branch,
            commit_id=commit_id,
            merge_request_iid=iid,
            merge_request_url=url,
        )

    def merge_request_status(self, iid: int) -> MergeRequestStatus:
        return self._mrs.get(
            iid,
            MergeRequestStatus(
                iid=iid,
                state="opened",
                merged_at=None,
                merged_by=None,
                merge_commit_sha=None,
                web_url=f"http://demo.local/gitlab/xbank.cicd/-/merge_requests/{iid}",
            ),
        )

    def _seed_files(self) -> None:
        seeds: dict[tuple[str, str], dict[str, dict[str, Any]]] = {
            ("xbank.coffer", "Production"): {
                "appsettings.json": {
                    "FeatureFlags": {"ShowAggregatedAccounts": True, "NewDashboard": False},
                    "Cache": {"RedisTimeoutSeconds": 4, "DefaultTtlSeconds": 300},
                    "StartupJobs": {"Settlement": {"Enabled": True, "Interval": 60}},
                    "Serilog": {"MinimumLevel": "Information"},
                },
                "OAuthAppSettings.json": {
                    "AccessTokenExpiration": 3600,
                    "RefreshTokenExpiration": 86400,
                    "Issuer": "xbank-oauth",
                },
                "ProductionOnlySettings.json": {"CircuitBreaker": {"FailureThreshold": 12}},
            },
            ("xbank.coffer", "Staging"): {
                "appsettings.json": {
                    "FeatureFlags": {"ShowAggregatedAccounts": True, "NewDashboard": True},
                    "Cache": {"RedisTimeoutSeconds": 2, "DefaultTtlSeconds": 120},
                    "StartupJobs": {"Settlement": {"Enabled": True, "Interval": 30}},
                },
                "OAuthAppSettings.json": {"AccessTokenExpiration": 7200, "Issuer": "xbank-oauth-stg"},
            },
            ("xbank.oauth", "Production"): {
                "appsettings.json": {
                    "Token": {"AccessMinutes": 60, "RefreshDays": 30},
                    "Security": {"RequireMfa": True, "MaxFailedLogin": 5},
                }
            },
            ("xbank.oauth", "Beta"): {
                "appsettings.json": {
                    "Token": {"AccessMinutes": 120, "RefreshDays": 14},
                    "Security": {"RequireMfa": False, "MaxFailedLogin": 10},
                }
            },
            ("xbank.gateway", "Production"): {
                "ocelot.json": {
                    "GlobalConfiguration": {"RequestIdKey": "X-Correlation-ID"},
                    "RateLimitOptions": {"EnableRateLimiting": True, "Period": "1s", "Limit": 1800},
                }
            },
        }
        for key, files in seeds.items():
            prefix = self.profiles[key[0]][key[1]]["cicd_subdir"].rstrip("/")
            self._files[key] = {f"{prefix}/{name}": _json(value) for name, value in files.items()}


class DemoConfigReviewService:
    def __init__(self, repository: DemoCicdRepositoryProvider) -> None:
        self.repository = repository

    def review_release(self, *, project: str, environment: str, release_id: str) -> ReleaseConfigReview:
        release_id = release_id.strip() or "3.14.0.0-demo"
        cicd_files = self.repository.list_files(project, environment)
        release_docs = self._release_documents(project, environment)
        reviews: list[FileReview] = []
        findings: list[dict[str, str]] = []
        digest = hashlib.sha256()
        matched: set[str] = set()

        by_name = {name.casefold(): (name, value) for name, value in release_docs.items()}
        for cicd_path in cicd_files:
            snapshot = self.repository.read_file(project, environment, cicd_path)
            name = cicd_path.rsplit("/", 1)[-1]
            match = by_name.get(name.casefold())
            digest.update(snapshot.content.encode("utf-8"))
            if not match:
                findings.append({
                    "severity": "REVIEW",
                    "code": "CICD_ONLY_FILE",
                    "path": cicd_path,
                    "message": "این فایل فقط در کانفیگ محیط وجود دارد و در خروجی نسخه همتایی ندارد.",
                })
                continue
            matched.add(match[0])
            release_text = _json(match[1])
            digest.update(release_text.encode("utf-8"))
            diffs = structural_diff(match[1], json.loads(snapshot.content))
            if diffs:
                reviews.append(FileReview(release_file=match[0], cicd_file=cicd_path, diffs=diffs))

        for name in release_docs:
            if name not in matched:
                findings.append({
                    "severity": "REVIEW",
                    "code": "RELEASE_ONLY_FILE",
                    "path": name,
                    "message": "این فایل در خروجی نسخه وجود دارد ولی در xbank.cicd برای این محیط تعریف نشده است.",
                })

        changed = sum(diff.change_type == "CHANGED" for item in reviews for diff in item.diffs)
        added = sum(diff.change_type == "ADDED_IN_CICD" for item in reviews for diff in item.diffs)
        removed = sum(diff.change_type == "MISSING_IN_CICD" for item in reviews for diff in item.diffs)
        digest.update(release_id.encode("utf-8"))
        return ReleaseConfigReview(
            project=project,
            environment=environment,
            release_id=release_id,
            release_dir="demo://release-output",
            cicd_commit=self.repository.source_commit(),
            files=reviews,
            findings=findings,
            changed=changed,
            added=added,
            removed=removed,
            input_hash=digest.hexdigest(),
        )

    @staticmethod
    def _release_documents(project: str, environment: str) -> dict[str, dict[str, Any]]:
        if project == "xbank.coffer" and environment == "Production":
            return {
                "appsettings.json": {
                    "FeatureFlags": {"ShowAggregatedAccounts": False, "NewDashboard": False},
                    "Cache": {"RedisTimeoutSeconds": 10, "DefaultTtlSeconds": 300},
                    "StartupJobs": {"Settlement": {"Enabled": False, "Interval": 60}},
                },
                "OAuthAppSettings.json": {
                    "AccessTokenExpiration": 3600,
                    "RefreshTokenExpiration": 43200,
                    "Issuer": "xbank-oauth",
                },
                "ReleaseOnlySettings.json": {"Warmup": {"Enabled": True}},
            }
        if project == "xbank.coffer" and environment == "Staging":
            return {
                "appsettings.json": {
                    "FeatureFlags": {"ShowAggregatedAccounts": True, "NewDashboard": True},
                    "Cache": {"RedisTimeoutSeconds": 2, "DefaultTtlSeconds": 120},
                    "StartupJobs": {"Settlement": {"Enabled": True, "Interval": 30}},
                },
                "OAuthAppSettings.json": {"AccessTokenExpiration": 7200, "Issuer": "xbank-oauth-stg"},
            }
        if project == "xbank.oauth":
            return {"appsettings.json": {"Token": {"AccessMinutes": 60, "RefreshDays": 30}, "Security": {"RequireMfa": True, "MaxFailedLogin": 5}}}
        return {"ocelot.json": {"GlobalConfiguration": {"RequestIdKey": "X-Correlation-ID"}, "RateLimitOptions": {"EnableRateLimiting": True, "Period": "1s", "Limit": 1600}}}


class DemoReleaseNotesService:
    def list_repositories(self) -> list[str]:
        return ["xbank.coffer", "xbank.oauth", "xbank.gateway"]

    def generate(self, *, repository: str, previous_ref: str, current_ref: str) -> ReleaseNotesResult:
        if repository not in self.list_repositories():
            raise ReleaseNotesError(f"Demo repository is not available: {repository}")
        previous_ref = previous_ref.strip() or "3.13.0.0"
        current_ref = current_ref.strip() or "3.14.0.0"
        commits = [
            ReleaseCommit("91ab2e41c012", "WEPOD-18421 optimize account aggregation", ("WEPOD-18421",), ()),
            ReleaseCommit("72f28cae1021", "WEPOD-18503 add settlement retry policy", ("WEPOD-18503",), ()),
            ReleaseCommit("1ef937cadfe0", "WEPOD-18544 improve health diagnostics", ("WEPOD-18544",), ()),
            ReleaseCommit("42ac79b702ae", "refactor release configuration discovery", (), ()),
        ]
        digest = hashlib.sha256(
            f"demo\0{repository}\0{previous_ref}\0{current_ref}".encode("utf-8")
        ).hexdigest()
        return ReleaseNotesResult(
            repository=repository,
            previous_ref=previous_ref,
            current_ref=current_ref,
            commits=commits,
            tickets=sorted({ticket for commit in commits for ticket in commit.tickets}),
            input_hash=digest,
            jira_mode="demo-enriched",
        )


@dataclass
class _DemoResponse:
    status_code: int
    payload: dict[str, Any]

    def json(self) -> dict[str, Any]:
        return copy.deepcopy(self.payload)

    @property
    def text(self) -> str:
        return json.dumps(self.payload, ensure_ascii=False)


class DemoServiceStoreSession:
    """requests.Session-compatible in-memory transport for ServiceStoreClient."""

    def __init__(self, environments: dict[str, int]) -> None:
        self._env_by_id = {value: key for key, value in environments.items()}
        self._data: dict[tuple[str, str], dict[str, Any]] = {}
        for platform in DEMO_PLATFORMS:
            for environment in environments:
                self._data[(platform, environment)] = self._seed(platform, environment)

    def get(self, url: str, **kwargs: Any) -> _DemoResponse:
        platform = self._platform_from_url(url)
        environment = self._environment_from_kwargs(kwargs)
        value = self._data.get((platform, environment))
        if value is None:
            return _DemoResponse(404, {"error": "demo configuration not found"})
        return _DemoResponse(200, {"value": copy.deepcopy(value)})

    def post(self, url: str, **kwargs: Any) -> _DemoResponse:
        platform = self._platform_from_url(url)
        body = kwargs.get("json") or {}
        env_id = int(body.get("environment"))
        environment = self._env_by_id[env_id]
        config = body.get("config")
        if not isinstance(config, dict):
            return _DemoResponse(400, {"error": "config must be object"})
        self._data[(platform, environment)] = copy.deepcopy(config)
        return _DemoResponse(200, {"ok": True})

    def _environment_from_kwargs(self, kwargs: dict[str, Any]) -> str:
        env_id = int((kwargs.get("params") or {}).get("Environment"))
        return self._env_by_id[env_id]

    @staticmethod
    def _platform_from_url(url: str) -> str:
        tail = url.rstrip("/").split("/")[-1]
        marker = "Configuration"
        if marker not in tail:
            raise ValueError(f"Unexpected demo ServiceStore URL: {url}")
        return tail.split(marker, 1)[0]

    @staticmethod
    def _seed(platform: str, environment: str) -> dict[str, Any]:
        suffix = environment.lower()
        if platform == "Coffer":
            return {
                "FeatureFlags": {"ShowAggregatedAccounts": True, "EnableNewDashboard": environment != "Production"},
                "Limits": {"DailyTransfer": 50000000, "PerTransaction": 10000000},
                "Cache": {"DefaultTtlSeconds": 300 if environment == "Production" else 120},
                "Metadata": {"Environment": suffix, "Owner": "digital-banking"},
            }
        if platform == "OAuth":
            return {"Token": {"AccessMinutes": 60, "RefreshDays": 30}, "Security": {"RequireMfa": environment == "Production", "MaxFailedLogin": 5}}
        return {"Gateway": {"RateLimitPerSecond": 1800, "ForwardRealIp": True}, "Metadata": {"Environment": suffix}}
