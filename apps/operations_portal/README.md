# Operations Portal

The Operations Portal is the operator-facing UI for the Release & Operations Platform.

Configuration follows a Git-backed model:

- **Release Config Review** — compare release/build configuration output with environment configuration from `xbank.cicd`; read-only, difference-focused, Araxis-style.
- **Change Configuration** — edit the current `xbank.cicd` configuration, preview the exact structural diff, then create a branch + commit + GitLab Merge Request. The Portal does not auto-merge.
- **History** — records requester, time, target, hashes and GitLab MR references. GitLab remains authoritative for repository history.
- **Release Intelligence** — Git-only release range analysis while Jira is unavailable from the Portal host.

The old manual upload/merge screen is no longer the primary operator workflow. `/config-compare` redirects to Release Config Review.

## Windows development quick start

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt

$env:PORTAL_ENVIRONMENT = "Development"
$env:PORTAL_AUTH_MODE = "disabled"
$env:PORTAL_DATA_DIR = "C:\ReleaseOps\Data"
$env:PORTAL_REPOSITORY_ROOT = "C:\ReleaseOps\Repos"
$env:PORTAL_CICD_REPO_PATH = "C:\ReleaseOps\Repos\xbank.cicd"
$env:PORTAL_CICD_BRANCH = "config-setup"
$env:PORTAL_CICD_FETCH_ENABLED = "true"

python -m uvicorn apps.operations_portal.main:app --host 127.0.0.1 --port 8080 --workers 1
```

Clone the CICD repository before opening the Configuration screens:

```powershell
cd C:\ReleaseOps\Repos
git clone -b config-setup https://gitlab.dotin.ir/digitalbank/xbank.cicd.git
```

Use the authentication method already approved for your GitLab workstation/server. Do not put GitLab credentials in this repository.

## Configure release review targets

`PORTAL_CONFIG_REVIEW_PROFILES_JSON` maps each project/environment to `release_dir` (or `release_dir_template`) and `cicd_subdir`.

Static release workspace example:

```powershell
$env:PORTAL_CONFIG_REVIEW_PROFILES_JSON = @'
{
  "xbank.coffer": {
    "Production": {
      "release_dir": "C:\\ReleaseOps\\Work\\xbank.coffer\\Deployment\\publish",
      "cicd_subdir": "configs/xbank.coffer/production"
    }
  }
}
'@
```

Versioned release directory example:

```json
{
  "xbank.coffer": {
    "Production": {
      "release_dir_template": "C:\\ReleaseOps\\Releases\\xbank.coffer\\{release_id}\\publish",
      "cicd_subdir": "configs/xbank.coffer/production"
    }
  }
}
```

When `release_dir_template` is used, the operator enters a safe release/build identifier and the Portal resolves the matching release output directory.

The Portal compares matching JSON/JSON5 files by filename, reports ambiguity/missing-file findings and then shows only structural differences. It never mutates the release directory.

## Enable GitLab Merge Request creation

Preview works without write credentials. MR creation requires authenticated Portal identity and a GitLab API token supplied at runtime:

```powershell
$env:PORTAL_AUTH_MODE = "local"
$env:PORTAL_GITLAB_BASE_URL = "https://gitlab.dotin.ir"
$env:PORTAL_GITLAB_PROJECT_ID = "digitalbank/xbank.cicd"
$env:PORTAL_GITLAB_TOKEN = "<secret-from-approved-secret-mechanism>"
```

`PORTAL_GITLAB_TOKEN` must not be committed or written to Portal history.

The token needs the minimum GitLab permissions required to create a branch from `config-setup`, create a commit updating the reviewed file, and create a Merge Request.

The Portal uses the GitLab API for writes and the local checkout for reads. MR creation is protected by both the observed local branch baseline and the live GitLab target-branch head; if `xbank.cicd` changes after preview, submit is rejected and the operator must review again.

## Important workflow boundary

```text
Merge Request merged
      !=
Production configuration applied
```

A merged MR changes source of truth. A later controlled ConfigOps provider will apply a selected config revision to the target environment with approval, verification and rollback evidence.

This separation allows the platform to track application version and configuration revision independently.

## Security

- Portal actor identity comes from the authenticated session, never from a user-editable "requested by" field.
- State-changing forms use CSRF validation.
- MR creation is disabled while `PORTAL_AUTH_MODE=disabled`.
- Raw configuration content is not stored in SQLite history.
- GitLab token values are never included in operation history or MR descriptions.
- The Portal does not auto-merge configuration MRs.
- Production apply remains a separate controlled operation.
