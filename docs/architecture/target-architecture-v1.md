# Target Architecture v1

Status: Proposed architecture for review. This document consolidates verified current-state findings and the proposed Phase 1 target.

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
- Tool Gateway;
- Event Store;
- AI Agent Runtime.

### Production / Isolated Zone

Primary capabilities:

- Production FTP landing;
- Production Controller / Deployment Executor;
- local release validation and approval;
- deployment, health checks and rollback;
- local audit/state;
- access to target Linux/Windows services and operational dependencies;
- outbound sanitized telemetry through approved HTTPS route.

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
- event receiver/store;
- Tool Gateway;
- audit of management-plane actions;
- read-only operational APIs for Agent Runtime.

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

## 7. Verified network assumptions used by this architecture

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

## 9. Windows automation position

Phase 1 does not require Windows automation unless a concrete deployment workflow needs it.

Current port `5986` is not listening on the Windows gateway. If Windows automation becomes required, choose one of:

1. configure restricted WinRM over HTTPS with a dedicated automation account; or
2. deploy a local Windows executor with a narrow command contract.

RDP remains for human administration, not automated execution.

## 10. Open items before G0 Architecture Approved

The following are not blockers for drafting v1 but must be resolved or explicitly accepted during review:

- exact `prod-automation-01` host connectivity/ACL tests;
- exact Production FTP landing hostname/path and transfer service ownership;
- FTP active/passive details for implementation/firewall work;
- exact Event Receiver placement/route behind `api-dev.wepod.ir` or separate backend;
- telemetry authentication choice (mTLS vs signed requests);
- approved secret-management mechanism;
- whether dedicated read-only diagnostics users can be created for Oracle/Redis/RabbitMQ/Elastic;
- whether Windows automation is required in Phase 1.

## 11. Architecture Freeze approval criteria

G0 may be marked approved when:

- Network, Security and Operations review this document and ADR-001..ADR-004;
- no unresolved P0 security/network architecture issue remains;
- required VM/network/service-account requests are identified;
- artifact and telemetry trust boundaries are accepted;
- Production human-approval model is accepted;
- AI direct-Production prohibition is accepted.
