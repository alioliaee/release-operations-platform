# Operations Portal v0

The Operations Portal is the operator-facing UI for the Release & Operations Platform.
It starts with two active transitional capabilities and is intended to grow in place as
ReleaseOps, ConfigOps, approvals, deployments and bounded AI tooling are connected.

## v0 capabilities

- Dashboard with capability cards, runtime state and recent evidence.
- **Configuration Intelligence / Quick Compare**: upload Base + Override JSON/JSON5,
  run the existing `tools/config-merge/merge-json.py` quality gate, inspect
  SAFE/REVIEW/FATAL findings, preview the merged candidate and download it locally.
- **Configuration Intelligence / Project Compare**: resolve configured Base and Override
  directories for a project/environment, reproduce the current case-insensitive filename
  discovery semantics against temporary copies, and show file-level quality-gate results.
- **Release Intelligence**: validate a Git ref range, list non-merge commits and discover
  `WEPOD-*` keys while Jira is unavailable from the Linux Portal host.
- **Run History**: SQLite-backed metadata/evidence index containing actor, capability,
  status, timestamps, input fingerprint and non-sensitive summary metadata.

The Portal does **not** persist uploaded Base/Override payloads. Quick Compare returns the
merged candidate in the response for immediate operator download; run history stores only
metadata and hashes.

## Linux quick start

Use Python 3.12+.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt

export PORTAL_ENVIRONMENT=Development
export PORTAL_AUTH_MODE=disabled
export PORTAL_REPOSITORY_ROOT=/srv/release-ops/repos
export PORTAL_DATA_DIR=/var/lib/release-operations-portal

uvicorn apps.operations_portal.main:app --host 0.0.0.0 --port 8080 --workers 1
```

Open `http://<portal-host>:8080`.

`PORTAL_AUTH_MODE=disabled` is for development/initial verification only. It identifies
runs as `dev-operator` and shows a warning badge in the UI.

## Local team authentication

The transition-period local auth mode uses PBKDF2 hashes stored outside the repository.
Generate a password hash:

```bash
python -m apps.operations_portal.auth --hash-password 'replace-this-password'
```

Create a users file, for example `/etc/release-operations-portal/users.json`:

```json
{
  "users": [
    {
      "username": "operator1",
      "password_hash": "pbkdf2_sha256$..."
    }
  ]
}
```

Then configure:

```bash
export PORTAL_AUTH_MODE=local
export PORTAL_USERS_FILE=/etc/release-operations-portal/users.json
export PORTAL_SESSION_SECRET='<long-random-secret>'
```

Keep the users file and session secret outside Git. Local auth is intentionally an adapter;
the Portal can later sit behind organizational SSO/reverse-proxy authentication without
moving capability logic into the UI.

## Repository discovery for Release Intelligence

The Portal only accepts repositories under `PORTAL_REPOSITORY_ROOT`; arbitrary filesystem
paths are rejected. Clone or mirror the repositories that operators should be able to read:

```text
/srv/release-ops/repos/
├── xbank/
├── xbank.coffer/
└── xbank.oauth/
```

The Linux v0 intentionally uses **Git-only mode** because this host currently cannot reach
Jira. The existing legacy-compatible Jira HTML generator remains available under
`tools/release-notes/` for Jenkins/CLI use. Jira enrichment should be added through the
narrow Jira Bridge/provider rather than by enabling the current insecure TLS behavior in a
web-facing process.

## Project-aware configuration profiles

Project Compare is enabled through `PORTAL_CONFIG_PROFILES_JSON`. Each profile defines the
Base tree and environment Override directory that the Portal may read.

Example:

```bash
export PORTAL_CONFIG_PROFILES_JSON='{
  "xbank.coffer": {
    "Production": {
      "base_dir": "/srv/release-ops/work/xbank.coffer/Deployment/publish",
      "override_dir": "/srv/release-ops/cicd/configs/xbank.coffer/production"
    },
    "Staging": {
      "base_dir": "/srv/release-ops/work/xbank.coffer/Deployment/publish",
      "override_dir": "/srv/release-ops/cicd/configs/xbank.coffer/staging"
    }
  }
}'
```

Project Compare copies the Base directory into temporary storage before applying previews.
The configured Base tree is never modified by the Portal.

## Data and security boundaries

- No passwords, Jira credentials, raw configuration payloads or generated merged config are
  written to the SQLite run-history database.
- The current Portal capabilities are read/preview oriented. Before state-changing ConfigOps,
  approvals or deployments are exposed here, CSRF protection and the accepted four-eyes
  policy must be enforced at the Control Plane boundary.
- The UI never becomes the source of truth for merge policy. It calls the existing merge
  engine through a backend adapter.
- No CDN, remote font or public JavaScript dependency is required by the UI.

## Systemd

An example unit is provided at `apps/operations_portal/deploy/operations-portal.service`.
Use a dedicated service account and an environment file readable only by that account.
