# Operations Portal

The Operations Portal is the operator-facing UI for the Release & Operations Platform.

Configuration now has two deliberately separate paths:

- **Release Config Review** — compare release/build configuration output with environment configuration from `xbank.cicd`; read-only, difference-focused, Araxis-style.
- **Change Configuration (Git)** — edit the current `xbank.cicd` configuration, preview the exact structural diff, then create a branch + commit + GitLab Merge Request. The Portal does not auto-merge.
- **Runtime Configuration** — read the live ServiceStore configuration, preview a runtime diff, create a release-correlated or out-of-release change request, enforce Production four-eyes approval, and apply only the exact reviewed payload.
- **History** — records requester, time, target, hashes and GitLab MR references. GitLab remains authoritative for repository history; Runtime Configuration also has durable workflow/audit records in the Portal database.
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

Clone the CICD repository before opening the Git-backed Configuration screens:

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

## Enable Runtime Configuration / ServiceStore

Runtime Configuration is intentionally separate from Git-backed configuration editing. It talks to the existing ServiceStore Configuration API through the `components/configuration_management` domain.

Configure it only on the Portal host and keep the credential outside the repository:

```powershell
$env:PORTAL_SERVICESTORE_BASE_URL = "https://<servicestore-host>/<base-path>"
$env:PORTAL_SERVICESTORE_TOKEN = "<authorization-value-from-approved-secret-mechanism>"
$env:PORTAL_SERVICESTORE_ENVIRONMENTS_JSON = '{"staging":1,"prod":2}'
$env:PORTAL_SERVICESTORE_PLATFORMS_JSON = '["ios","android"]'
$env:PORTAL_SERVICESTORE_TIMEOUT_SECONDS = "30"
```

With ServiceStore configured and `PORTAL_AUTH_MODE=disabled`, the Portal permits live read/Preview for development but disables Create / Approve / Apply. State-changing Runtime operations require authenticated human identity (`PORTAL_AUTH_MODE=local`).

The Production workflow is:

```text
Read current config
      -> Preview
      -> Create request
      -> PENDING_APPROVAL
      -> second authenticated human approves
      -> APPROVED
      -> original requester resubmits the exact reviewed JSON
      -> hash + baseline revalidation
      -> Apply to ServiceStore
      -> COMPLETED
```

A change can be associated with a normal `release_id`, or can happen outside a release using `emergency_change_id` / Change/Incident reference. Out-of-release Production changes do not bypass approval or hash checks.

Important Runtime security properties:

- ServiceStore credentials are resolved server-side; the browser never supplies or stores them.
- Raw desired configuration is not stored in the workflow database.
- Workflow persistence contains hashes, metadata, redacted diff and approval evidence.
- Production requester and approver must be two different authenticated human identities.
- The approval is bound to the exact reviewed `after_hash`.
- The current upstream baseline is re-read before Apply to prevent stale overwrite.
- In the current Portal baseline, the original requester performs Apply after second-human approval so execution identity remains unambiguous in the existing audit model.

## Important workflow boundary

```text
Merge Request merged
      !=
Production configuration applied
```

A merged MR changes source of truth. Runtime Configuration is the controlled path for applying a reviewed runtime payload to ServiceStore. Application version and configuration revision remain independently traceable.

## Security

- Portal actor identity comes from the authenticated session, never from a user-editable "requested by" field.
- State-changing forms use CSRF validation.
- MR creation is disabled while `PORTAL_AUTH_MODE=disabled`.
- Runtime Create / Approve / Apply are disabled while `PORTAL_AUTH_MODE=disabled`.
- Raw runtime configuration content is not stored in SQLite workflow history.
- GitLab and ServiceStore token values are never included in operation history, workflow records, or rendered forms.
- The Portal does not auto-merge configuration MRs.
- Production Runtime apply remains four-eyes controlled.
