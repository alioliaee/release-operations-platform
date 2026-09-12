# Target Architecture v1

Status: Accepted as the Phase 1 project architecture on 2026-09-12. Organizational Network/Security/Ops approvals are still required for implementation changes that cross their control boundaries.

## 1. Architecture goals

The platform must:

- standardize release creation and deployment;
- preserve the Production isolation boundary;
- remove Production execution from CI;
- make deployments asynchronous, stateful, observable and rollback-safe;
- support signed release bundles across the existing FTP bridge;
- provide closed-loop release visibility through a narrow HTTPS telemetry path;
- support a bounded read-only AI Agent without direct Production access;
- reduce reliance on personal credentials.

## 2. Zones

### Engineering / Connected Zone

Primary capabilities:

- GitLab source and CI/CD;
- Jira integration;
- release metadata and reports;
- Control Plane / Operations Portal;
- Event Receiver and Event Store;
- Tool Gateway;
- AI Agent Runtime.

### Production / Isolated Zone

Primary capabilities:

- Production FTP landing;
- Production Controller / Deployment Executor;
- local release validation and approval;
- Linux deployment, health checks and rollback;
- local audit/state;
- access to operational dependencies for narrowly-scoped diagnostics;
- outbound sanitized telemetry through an approved HTTPS route.

The Windows Gateway is not a Phase 1 deployment target. RDP remains a human administration path only.

## 3. Components

### `gitlab-runner-release-01`

Responsibilities:

- checkout/version validation;
- build/test;
- config merge/quality gate;
- release notes;
- release bundle assembly;
- SHA-256 checksums;
- digital signing;
- publish to Non-Production FTP landing.

Must not:

- SSH/RDP/WinRM to Production;
- call Production deploy endpoints.

### `devops-control-01`

Responsibilities:

- Operations Portal;
- release metadata/lifecycle view;
- Event Receiver and Event Store;
- Tool Gateway;
- audit of management-plane actions;
- read-only operational APIs for Agent Runtime.

The Event Receiver is hosted here in Phase 1. The existing `api-dev.wepod.ir` path only forwards a narrow authenticated event route to it; the Control Plane itself is not moved into Production.

### `prod-automation-01`

Existing unused Linux VM in the same Production placement as the Beta Linux host; exact per-host ACLs remain to be verified when access is restored.

Responsibilities:

- watch/import Production FTP landing;
- quarantine inbound artifacts;
- tolerate partial transfers;
- validate expected size, stability, SHA-256, manifest, signature and replay/environment rules;
- maintain release/job state;
- expose local operator UI;
- execute deployment plan after human approval;
- deploy to Phase 1 Linux application targets using a restricted service identity;
- run health checks;
- perform rollback;
- persist local audit/event queue;
- emit sanitized status events.

### `ai-agent-01`

Responsibilities:

- read-only investigation/planning;
- correlation across GitLab, Jira, release/config/deployment history;
- explain failures and readiness;
- suggest actions.

Must not:

- receive direct Production routes or credentials;
- run arbitrary shell/SQL;
- approve or execute Production deployment in Phase 1.

## 4. Release flow

```text
Git tag / release input
  ↓
GitLab CI
  ↓
Build + Test
  ↓
Configuration Quality Gate
  ↓
Release Notes
  ↓
Release Bundle
  ↓
Checksums + Signature
  ↓
Non-Prod FTP Landing
  ↓
Asynchronous Transfer Job
  ↓
Production FTP Landing
  ↓
Production Controller Quarantine
  ↓
Readiness + Integrity + Signature Validation
  ↓
READY
  ↓
VDI / Local Operator Approval
  ↓
DEPLOYING
  ↓
VERIFYING
  ↓
SUCCEEDED / FAILED / ROLLING_BACK / ROLLED_BACK
  ↓
Sanitized HTTPS Events
  ↓
api-dev.wepod.ir narrow event route
  ↓
Event Receiver on devops-control-01
  ↓
Control Plane / Dashboard / Agent
```

## 5. Release bundle contract

Target structure:

```text
release-<releaseId>/
├── manifest.json
├── deployment-plan.json
├── checksums.sha256
├── signature.sig
├── metadata/
├── reports/
│   ├── release-notes.html
│   └── config-report.html
└── artifacts/
    ├── <service>.zip
    └── ...
```

The exact schema is defined during Release Pipeline implementation. `deployment-plan.json` must not contain arbitrary shell commands.

FTP is transport only. A file becoming visible in the Production landing area does not mean the release is complete or trusted.

## 6. Production Controller state model

Minimum states:

```text
RECEIVED
VALIDATING
READY
APPROVED
DEPLOYING
VERIFYING
SUCCEEDED
FAILED
ROLLING_BACK
ROLLED_BACK
REJECTED
INVALID
```

Deployment execution returns a durable `jobId`. Progress is derived from explicit steps, not elapsed-time guessing.

Each deployment step must support:

- start/end timestamps;
- status;
- timeout;
- structured failure reason;
- correlation ID;
- retry policy where safe;
- rollback behavior where applicable.

## 7. Verified network facts used by this architecture

From the tested Production-zone Linux host:

- `api-dev.wepod.ir` resolves internally to `10.20.19.49`;
- `10.20.19.49:443` is reachable and serves HTTPS through Microsoft IIS 10.0;
- internal traffic uses split/internal DNS and does not require the public CDN path;
- Oracle is reachable on observed port `1525`;
- Redis `6379`, RabbitMQ `5672/15672`, Elastic `9200`, and an FTP endpoint on `21` are reachable from the tested host;
- Windows gateway RDP `3389` is reachable;
- WinRM HTTPS `5986` is currently refused/not listening.

These findings verify the tested Beta/Production-zone host only. Exact `prod-automation-01` ACL behavior remains `VERIFY` until tested directly.

## 8. Identity model

Current-state risks:

- Jenkins uses a personal GitLab PAT;
- Jenkins uses a personal Jira credential;
- FTP account is shared;
- Windows Gateway administration uses a personal domain account.

Positive existing pattern:

- the Beta Deployment Agent uses a dedicated Linux service account with narrow sudo access limited to microservice lifecycle commands such as `systemctl start/stop/restart/status`.

Target principle:

```text
Human identity != Machine identity
Application identity != Operations identity
Read identity != Write identity where practical
```

New platform automation must not depend on personal credentials.

## 9. Windows automation position

Windows Gateway deployment is explicitly out of Phase 1 scope.

Therefore WinRM `5986` not listening is not a Phase 1 blocker. RDP remains for human administration only.

If Windows deployment becomes a future requirement, evaluate one of:

1. restricted WinRM over HTTPS with a dedicated automation account; or
2. a local Windows executor with a narrow command contract.

## 10. Interim secret handling

No approved enterprise Secret Manager is currently available for this project.

Phase 1 therefore uses an interim minimum-exposure model until an organizational secret-management platform is available:

### Engineering-side secrets

- Use GitLab protected/masked CI variables or protected file variables where suitable.
- Runner-local secrets may be stored only in OS-protected locations with least-privilege filesystem permissions.
- Replace Jenkins personal PAT/Jira credentials with non-personal identities before the new pipeline becomes authoritative.

### Production-side secrets

- Keep Production credentials only inside the Production zone.
- Prefer OS-native protected credential mechanisms where available.
- Fallback credentials must live outside source repositories in root/service-owned files with restrictive permissions such as `0600`.
- Do not pass secrets in command-line arguments or write them to logs.
- Do not place credentials in Release Bundles, FTP metadata, Git, documentation or AI context.

### Signing keys

- Private signing key remains on the Engineering/release side only.
- Production receives only the public verification key.

Adopting an enterprise Secret Manager remains a post-MVP hardening item and should replace the interim mechanism without changing service interfaces.

## 11. Telemetry placement

Phase 1 placement is selected:

```text
prod-automation-01
  → HTTPS
  → api-dev.wepod.ir narrow event route
  → Event Receiver on devops-control-01
  → Event Store
```

The public/internal gateway is a transport/forwarding boundary only. It must not expose `/deploy`, `/restart`, `/execute`, arbitrary shell, arbitrary SQL or equivalent generic action routes.

The final authentication mechanism remains to be selected with Security: mTLS or signed requests with timestamp, nonce and replay protection.

## 12. Remaining implementation verification / organizational approvals

The architecture itself is frozen for Phase 1. The following items remain implementation or organizational gates rather than architecture-choice blockers:

- exact `prod-automation-01` host connectivity/ACL tests;
- exact Production FTP landing hostname/path and transfer service ownership;
- FTP active/passive details for implementation/firewall work;
- Network/Security/API Gateway approval and implementation of the narrow Event Receiver route;
- telemetry authentication choice: mTLS or signed request;
- approval/creation of dedicated CI, FTP, deployment and diagnostics service identities;
- verification of interim secret-storage controls;
- availability of dedicated read-only diagnostics users for Oracle/Redis/RabbitMQ/Elastic where required.

## 13. G0 distinction

The Phase 1 **project architecture is frozen** by the project owner.

`G0 Architecture Approved` in the organizational sense must not be claimed until Network, Security and Operations have reviewed the changes under their control and no unresolved P0 issue remains.
