# Owner, Dependency & Request Matrix

Status: Phase 1 execution baseline for ROP-009 — 2026-09-13.

This document translates the frozen project architecture into organizational ownership and external dependency requests. Individual assignee names are intentionally left to organizational assignment; owner roles/teams are the source of truth until named owners are confirmed.

## 1. Ownership model

| Area | Project Responsibility | External Owner / Team | Required Outcome | Current Status |
|---|---|---|---|---|
| Project architecture | Maintain Phase 1 architecture, ADRs and implementation boundaries | Project Owner / DevOps | Keep implementation aligned with frozen architecture | DONE / ongoing governance |
| GitLab release pipeline | Build/test/config gate/package/sign/publish | DevOps + GitLab/CI platform owner | Runner/identity and pipeline capability available | PENDING implementation |
| Production Controller | Intake, validation, approval, Linux deploy, health, rollback | DevOps + Linux/Infrastructure owner | `prod-automation-01` ready with required service identities | PENDING host verification/implementation |
| Network/API Gateway | Narrow Production → Event Receiver HTTPS forwarding path | Network / API Gateway owner | Approved and configured event route to `devops-control-01` | EXTERNAL DEPENDENCY |
| Security review | Telemetry auth, interim secret handling, service-account scope | Information Security | Approve controls or specify required changes | EXTERNAL DEPENDENCY |
| FTP publishing | Non-Prod release landing and dedicated publisher identity | FTP/File Transfer service owner | Dedicated automation identity with upload/list/rename only | EXTERNAL DEPENDENCY |
| FTP bridge | Non-Prod → Production transfer job | File Transfer / Infrastructure owner | Confirm job behavior, ownership and operational support | EXTERNAL DEPENDENCY |
| Production FTP landing | Production artifact landing | FTP/File Transfer service owner | Confirm/maintain `titan.fanapsoft.com:/FileTransfer/deploy` | VERIFIED endpoint; ownership details pending |
| Linux deploy identity | Controlled service lifecycle + approved file deployment | Linux/Infrastructure owner | Dedicated deploy account with narrow sudo/service permissions | EXTERNAL DEPENDENCY |
| Oracle diagnostics | Read/check and future migration path if required | DBA | Dedicated minimum-privilege operational identity | EXTERNAL DEPENDENCY |
| Redis diagnostics | Health/read-only diagnostics | Redis/platform owner | Dedicated minimal diagnostics identity if required | EXTERNAL DEPENDENCY |
| RabbitMQ diagnostics | Management/health read-only access | RabbitMQ/platform owner | Dedicated management-read identity | EXTERNAL DEPENDENCY |
| Elasticsearch diagnostics | Read-only deployment/log diagnostics | Elastic/platform owner | Dedicated read-only diagnostics identity | EXTERNAL DEPENDENCY |
| Jira integration | Read release/issues; explicit release-version write if retained | Jira/application owner | Non-personal reader and constrained writer identities | EXTERNAL DEPENDENCY |
| AI Agent | Read-only investigation through typed Tool Gateway | DevOps / AI platform owner | No direct Production route or credentials | Phase 1 design DONE |

## 2. Request Pack

### RQ-001 — Production Controller host verification

**Owner:** Linux / Infrastructure team

**Target:** existing unused Production-zone Linux VM selected as `prod-automation-01`

Request:

- confirm VM ownership and intended use;
- confirm OS/version and resource baseline;
- provide approved administrative access for initial setup;
- verify per-host connectivity/ACLs for the required Phase 1 destinations;
- approve creation of local Controller service identity.

Required connectivity to verify from the actual VM:

- Production FTP landing: `titan.fanapsoft.com:21`;
- target Linux application hosts: SSH `22`;
- internal `api-dev.wepod.ir:443`;
- Oracle `10.18.100.2:1525`;
- Redis `10.20.19.72:6379` and `10.20.19.73:6379` where applicable;
- RabbitMQ management `10.20.19.73:15672` and AMQP `5672` only where operationally required;
- Elasticsearch `dbelcfpsbpp0501.fst:9200`.

Windows Gateway automation is not part of Phase 1 and WinRM `5986` is not required.

### RQ-002 — Production Linux deployment identity

**Owner:** Linux / Infrastructure team

Request a dedicated Production deployment identity following the existing Beta pattern.

Minimum intended capability:

- write/replace files only in approved application deployment paths;
- read current version/service state;
- `systemctl start/stop/restart/status` only for explicitly owned microservices;
- no unrestricted `sudo`;
- no general root shell;
- auditable machine identity separate from human accounts.

### RQ-003 — Dedicated FTP release publisher identity

**Owner:** FTP / File Transfer service owner

Current FTP account is shared and is transitional only.

Request:

- dedicated non-personal identity for the GitLab Release Runner;
- scoped to the Non-Production release landing directory;
- minimum operations: upload, list and rename;
- no unnecessary delete/admin permissions;
- separate from human FTP access.

Production landing currently confirmed as:

```text
titan.fanapsoft.com:/FileTransfer/deploy
```

### RQ-004 — FTP bridge operational details

**Owner:** FTP / File Transfer / Infrastructure owner

Request confirmation of:

- transfer job owner/service;
- schedule/trigger/frequency;
- copy vs move/delete behavior;
- source and destination path preservation;
- rename propagation behavior;
- Active vs Passive FTP mode where firewall implementation requires it;
- support/escalation owner.

Important: Production files are already observed to become visible before transfer completion. No change to this behavior is required for Phase 1 because Production Controller performs size/stability/hash/signature validation, but the behavior must be operationally documented.

### RQ-005 — Event Receiver route

**Owner:** Network + API Gateway/IIS owner

Target flow:

```text
prod-automation-01
  → HTTPS
  → api-dev.wepod.ir narrow event route
  → Event Receiver on devops-control-01
```

Request:

- approve and configure one narrow Production-originated HTTPS event route;
- backend target: Event Receiver on `devops-control-01`;
- allow only the defined event endpoint/method;
- no `/deploy`, `/restart`, `/execute`, shell or generic command path;
- preserve correlation and source audit information where approved.

Candidate route shape:

```text
POST /ops-events/v1/events
```

The exact URI may change during implementation without changing the architecture.

### RQ-006 — Telemetry security control

**Owner:** Information Security

Request Security decision/approval for one of:

1. mTLS between Production Controller and Event Receiver path; or
2. signed requests with timestamp, nonce and replay protection.

Payload is allow-listed and sanitized. No credentials, PII, raw application payloads, unrestricted logs or arbitrary SQL results are permitted by design.

### RQ-007 — Interim secret handling review

**Owner:** Information Security

No enterprise Secret Manager is currently available to the project.

Request review/acceptance of interim Phase 1 controls:

- GitLab protected/masked variables or protected file variables for Engineering-side CI secrets;
- Production secrets remain only inside Production;
- OS-protected/root-or-service-owned files with restrictive permissions such as `0600` only when no stronger native mechanism is available;
- no secrets in Git, FTP Release Bundles, documentation, logs, command-line arguments or AI context;
- private release-signing key stays Engineering-side; Production receives only public verification key.

Enterprise Secret Manager adoption remains a hardening/backlog item.

### RQ-008 — GitLab release automation identity

**Owner:** GitLab / CI platform owner

Request a non-personal least-privilege identity appropriate to the organization, preferably GitLab-native Job Token, Project Access Token or Deploy Token depending the required operations.

It must replace the current personal Jenkins PAT before GitLab becomes authoritative.

### RQ-009 — Jira automation identities

**Owner:** Jira/application owner

Request separation where practical:

- reader identity for issue/release context and AI/Control Plane read-only tools;
- constrained writer identity only for explicit release-version create/update actions if that workflow remains required.

Do not reuse the current personal Jenkins Jira credential as target-state automation identity.

### RQ-010 — Operational diagnostics identities

**Owners:** DBA / Redis / RabbitMQ / Elastic platform owners

Request dedicated purpose-specific identities only where the Production Controller requires diagnostics.

Target minimums:

- Oracle: connectivity/schema-version/read-only checks (`svc-prod-db-check` pattern);
- Redis: minimal health/diagnostics ACL;
- RabbitMQ: management/health read only;
- Elastic: read-only deployment/log diagnostics.

Application runtime identities must not be reused automatically for Controller diagnostics.

## 3. Project-owned dependencies already resolved

The following decisions are not waiting for external ownership:

- GitLab CI is the target release-creation pipeline.
- Production deployment execution is removed from CI.
- Production Controller is deterministic and locally human-gated.
- Artifact and telemetry channels are separate.
- FTP is transport only; file existence is not readiness.
- Production Controller validates expected size, stability, SHA-256, manifest and signature before `READY`.
- Windows Gateway deployment is out of Phase 1 scope.
- AI Agent has no direct Production route/credential and is read-only/investigative in Phase 1.
- Event Receiver logical placement is `devops-control-01`.

## 4. ROP-009 completion rule

`ROP-009 — Review plan, owners and external dependencies`: **COMPLETE at the project-planning level** when this role-based ownership/request matrix is accepted as the execution baseline.

Named individual assignees and ticket/change-request IDs are operational follow-ups and do not change the Phase 1 architecture. As requests are submitted, record their ticket IDs/status here or in the project tracker.