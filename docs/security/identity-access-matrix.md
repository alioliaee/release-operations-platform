# Identity & Access Baseline

Status: Current-state baseline as of 2026-09-12. Secret values are intentionally excluded.

This document records identity ownership and access patterns relevant to the Release & Operations Platform. Unknown details remain `VERIFY` until confirmed.

## 1. Current identities

| System / Capability | Current Identity Type | Used By | Current Access / Purpose | Current Storage / Auth Model | Target Direction |
|---|---|---|---|---|---|
| Beta Linux / Deployment Agent operations | Dedicated Linux service account | Deployment Agent / service-level versioning and deployment operations | Restricted sudo for microservice lifecycle only: `systemctl start`, `stop`, `restart`, `status` and related lifecycle commands for owned services | Linux service account; exact authentication mechanism `VERIFY` | Strong model to preserve. Use the same least-privilege pattern for Production deployment identities; do not widen to unrestricted sudo |
| General Production administration | Personal user account | Human operator | Most other Production-zone administration scenarios | Personal enterprise/domain/Linux credentials depending target | Keep for human admin only; automation must not depend on this identity |
| GitLab access from Jenkins | Personal PAT | Jenkins | Repository/API access used by current Jenkins pipeline | Jenkins credential store | Replace with non-personal least-privilege CI identity such as Job Token / Project Access Token / Deploy Token as appropriate |
| Jira access from Jenkins | Personal credential | Jenkins | Reads Jira context and current pipeline also creates/ensures Jira versions | Jenkins credential store | Replace with dedicated release automation identity; split read and write scopes where practical |
| Redis | Application-specific user | Application | Runtime application access; exact privileges `VERIFY` | Redis auth/ACL configuration | Do not reuse application identity for Controller. Create diagnostics/read-only service identity if Controller access is required |
| RabbitMQ | Application-specific user | Application | Runtime messaging access; exact permissions `VERIFY` | RabbitMQ user/permission model | Do not reuse application identity for Controller. Create read-only management/diagnostic identity if needed |
| Elasticsearch | Application-specific user | Application | Runtime/logging access; exact privileges `VERIFY` | Elastic security realm/configuration | Do not reuse application identity for Controller. Create read-only diagnostics identity if needed |
| Oracle Database | Application-specific user | Application | Runtime DB access; exact schema grants `VERIFY` | Oracle user/schema | Do not reuse application runtime identity for Controller. Create purpose-specific read/check identity and separate migration execution identity only if required |
| FTP publish | Shared account | Jenkins + human operator(s) | Upload/rename/list observed on Non-Prod side; exact full permission set `VERIFY` | Shared FTP credential; exact storage outside Jenkins usage `VERIFY` | Replace automation use with a dedicated release-publisher service identity. Human access should use a separate identity if operationally required |
| Deploy Agent authentication | Machine secret (TOTP) | Jenkins | Authenticates current synchronous deployment request | Jenkins credential store | Remove from CI deployment path; replace with Controller-side deployment authentication/workflow |
| Windows Gateway administration | Personal domain account | Human operator | RDP/admin scenarios; exact local/server privilege `VERIFY` | Enterprise/domain authentication | Keep for human admin only; never embed this personal domain identity in automation. Create a dedicated restricted automation identity only if Windows automation is introduced |

## 2. Key current-state findings

### Personal identities are embedded in automation

Two current automation dependencies are personal:

- GitLab PAT used by Jenkins.
- Jira credential used by Jenkins.

This creates avoidable coupling to an individual employee account and complicates rotation, audit and offboarding.

Target rule:

> CI and platform automation must not depend on a human personal token when a dedicated service/project identity is available.

### Production human and machine identities are already partially separated

A dedicated Linux service account exists for the Deployment Agent and service-level deployment/versioning activities on Beta.

Its sudo access is already constrained to microservice lifecycle operations rather than unrestricted administration. The known allowed class of operations includes:

```text
systemctl start <owned-service>
systemctl stop <owned-service>
systemctl restart <owned-service>
systemctl status <owned-service>
```

This is the preferred security pattern for the future Production deployment path.

Target rule:

- Personal accounts remain for interactive/human administration.
- `prod-automation-01` uses purpose-specific service identities for machine actions.
- Linux deployment identities receive command/service-specific sudo rules rather than broad sudo access.
- No password/token belonging to a human user is embedded in the Production Controller.

### Shared FTP identity is a transitional risk

The current FTP credential is shared between automation and human use.

Risks:

- weak attribution of who uploaded/renamed a file;
- human credential rotation can affect CI or release automation;
- automation credential compromise may also expose interactive access;
- permissions cannot be cleanly scoped by workload.

Target rule:

- GitLab Release Runner receives a dedicated FTP publisher identity.
- Human FTP access, if still required, uses a separate human identity.
- The release-publisher identity is limited to the required landing directory and operations such as upload/list/rename only.

### Windows administration is currently human-only

The Windows Gateway is administered through the operator's personal domain account.

This is acceptable for interactive administration but not for automated deployment.

Current network discovery also shows that WinRM over HTTPS on port 5986 is not currently listening on the gateway, while RDP is reachable.

Target rule:

- Do not automate RDP or store a personal domain account in the Controller.
- If Windows deployment enters scope, either:
  1. enable/review a restricted WinRM-over-HTTPS path with a dedicated automation account; or
  2. deploy a local Windows-side executor with a constrained service identity.

### Application runtime users must not become automation users

Redis, RabbitMQ, Elasticsearch and Oracle currently have separate users intended for the application.

These identities should not be copied into the Production Controller merely because the network ports are reachable.

Target pattern:

```text
Application runtime identity
    !=
Operations diagnostics identity
    !=
Deployment/migration identity
```

Where Controller access is required, use the minimum separate identity necessary for that use case.

## 3. Target identities for Phase 1

Names are illustrative; final naming should follow organizational conventions.

| Target Identity | Component | Minimum Intended Capability |
|---|---|---|
| `svc-gitlab-release-runner` or GitLab-native job/project token | GitLab Release Runner | Read source, create/read CI artifacts, access only required repositories |
| `svc-release-ftp-publisher` | GitLab Release Runner | Upload/list/rename only on Non-Prod FTP release landing path |
| `svc-jira-release-reader` | Control Plane / Agent tools | Read issues/releases only |
| `svc-jira-release-writer` | Explicit Release Service action | Create/update release version metadata only if required |
| `svc-prod-controller` | `prod-automation-01` local runtime | Run Controller service locally; no interactive human login required |
| `svc-prod-linux-deployer` | Production Controller → Linux targets | Deploy only approved service paths; `systemctl` lifecycle commands only for explicitly owned microservices; no unrestricted sudo |
| `svc-prod-elastic-reader` | Production Controller | Read-only deployment diagnostics/search scope |
| `svc-prod-rabbit-reader` | Production Controller | Read-only management/health diagnostics |
| `svc-prod-redis-reader` | Production Controller | Minimal diagnostics/health access if Redis ACL model permits it |
| `svc-prod-db-check` | Production Controller | Connectivity/schema-version/read-only checks |
| `svc-prod-db-migrator` | Production Controller, only if migrations are automated | Execute approved migration package with constrained schema privileges; separate from read identity |
| `svc-prod-windows-deployer` | Future Windows automation | Restricted WinRM/service/file deployment operations only; no general domain-admin rights |
| `svc-prod-event-sender` | Production Controller | Authenticate only to the narrow outbound telemetry/event route |

## 4. Phase 1 access principles

1. **Human identity != machine identity.**
2. **Application identity != operations identity.**
3. Separate read from write when practical, especially Jira and database operations.
4. No Agent Runtime receives direct Production credentials.
5. No arbitrary shell or arbitrary SQL credential is exposed to the AI tool layer.
6. Service identities are scoped to destination, action and environment.
7. Credential values must remain in approved secret stores/credential stores, never this repository.
8. Rotation/offboarding of a human account must not break the release platform.
9. Production deployment should remain human-approved even though execution uses service identities.
10. Linux deployment sudo rules should use explicit command/service allow-lists rather than broad `sudo ALL`.
11. Shared human/automation credentials are transitional only and should be removed from the target state.

## 5. Items still to verify

- Exact authentication method for the existing Beta Linux service account and its complete sudoers rule set.
- Whether the existing Beta Agent service account can/should be reused for `prod-automation-01` or a new Production-specific identity is required.
- Exact shared FTP permission set and where the shared credential is stored for human use.
- Whether separate FTP identities can be provisioned for GitLab release publishing and human operations.
- Exact GitLab PAT scopes currently granted to Jenkins.
- Exact Jira personal credential privileges beyond issue reads and release-version creation.
- Exact privilege level of the personal domain account on the Windows Gateway.
- Exact application-user privileges in Redis, RabbitMQ, Elastic and Oracle.
- Whether dedicated read-only diagnostics identities can be created in each platform.
- Approved enterprise secret storage mechanism for the new platform.

## 6. Security design consequence

The Release & Operations Platform should move away from this pattern:

```text
Jenkins / Operator
   ↓
personal or shared credentials
   ↓
many systems
```

and toward:

```text
GitLab Runner / Control Plane / Production Controller
   ↓
purpose-specific service identities
   ↓
minimum required actions
```

The existing Beta Linux deployment account is an important positive example: automation already works with a dedicated account whose privileged commands are constrained to the lifecycle of owned microservices. The target Production design should extend this pattern instead of replacing it with a more privileged account.
