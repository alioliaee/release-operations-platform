# Identity & Access Baseline

Status: Current-state baseline as of 2026-09-12. Secret values are intentionally excluded.

This document records identity ownership and access patterns relevant to the Release & Operations Platform. Unknown details remain `VERIFY` until confirmed.

## 1. Current identities

| System / Capability | Current Identity Type | Used By | Current Access / Purpose | Current Storage / Auth Model | Target Direction |
|---|---|---|---|---|---|
| Beta Linux / Deployment Agent operations | Dedicated service account | Deployment Agent / service-level versioning and deployment operations | Service execution, versioned deployment actions; exact sudo/command scope `VERIFY` | Linux service account / auth mechanism `VERIFY` | Keep concept; reuse or replace with a narrowly-scoped Production deployment service identity |
| General Production administration | Personal user account | Human operator | Most other Production-zone administration scenarios | Personal enterprise/domain/Linux credentials depending target | Keep for human admin only; automation must not depend on this identity |
| GitLab access from Jenkins | Personal PAT | Jenkins | Repository/API access used by current Jenkins pipeline | Jenkins credential store | Replace with non-personal least-privilege CI identity such as Job Token / Project Access Token / Deploy Token as appropriate |
| Jira access from Jenkins | Personal credential | Jenkins | Reads Jira context and current pipeline also creates/ensures Jira versions | Jenkins credential store | Replace with dedicated release automation identity; split read and write scopes where practical |
| Redis | Application-specific user | Application | Runtime application access; exact privileges `VERIFY` | Redis auth/ACL configuration | Do not reuse application identity for Controller. Create diagnostics/read-only service identity if Controller access is required |
| RabbitMQ | Application-specific user | Application | Runtime messaging access; exact permissions `VERIFY` | RabbitMQ user/permission model | Do not reuse application identity for Controller. Create read-only management/diagnostic identity if needed |
| Elasticsearch | Application-specific user | Application | Runtime/logging access; exact privileges `VERIFY` | Elastic security realm/configuration | Do not reuse application identity for Controller. Create read-only diagnostics identity if needed |
| Oracle Database | Application-specific user | Application | Runtime DB access; exact schema grants `VERIFY` | Oracle user/schema | Do not reuse application runtime identity for Controller. Create purpose-specific read/check identity and separate migration execution identity only if required |
| FTP publish | `VERIFY` | Jenkins / operator | Upload/rename/list observed on Non-Prod side | Current FTP account/storage `VERIFY` | Dedicated release-publisher service identity |
| Deploy Agent authentication | Machine secret (TOTP) | Jenkins | Authenticates current synchronous deployment request | Jenkins credential store | Remove from CI deployment path; replace with Controller-side deployment authentication/workflow |
| Windows Gateway administration | Personal account | Human operator | RDP/admin scenarios; exact privilege `VERIFY` | AD/domain/local auth `VERIFY` | Keep for human admin; use dedicated restricted automation identity only if Windows automation is introduced |

## 2. Key current-state findings

### Personal identities are embedded in automation

Two current automation dependencies are personal:

- GitLab PAT used by Jenkins.
- Jira credential used by Jenkins.

This creates avoidable coupling to an individual employee account and complicates rotation, audit and offboarding.

Target rule:

> CI and platform automation must not depend on a human personal token when a dedicated service/project identity is available.

### Production human and machine identities are already partially separated

A dedicated Linux service account exists for the Deployment Agent and service-level deployment/versioning activities on Beta. This is a good foundation.

However, most other Production operations are still performed using the operator's personal account.

Target rule:

- Personal accounts remain for interactive/human administration.
- `prod-automation-01` must use purpose-specific service identities for machine actions.
- No password/token belonging to a human user should be embedded in the Production Controller.

### Application runtime users must not become automation users

Redis, RabbitMQ, Elasticsearch and Oracle currently have separate users intended for the application.

These identities should not be copied into the Production Controller merely because the network ports are reachable.

Target pattern:

```text
Application runtime identity
    ≠
Operations diagnostics identity
    ≠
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
| `svc-prod-linux-deployer` | Production Controller → Linux targets | Deploy only approved service paths; controlled restart/status commands |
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

## 5. Items still to verify

- Exact Linux deployment service-account sudo/command restrictions.
- Whether the existing Beta Agent service account can/should be reused for `prod-automation-01` or a new Production-specific identity is required.
- Exact FTP account ownership, whether it is shared with humans, and current permission set.
- Exact GitLab PAT scopes currently granted to Jenkins.
- Exact Jira personal credential privileges beyond issue reads and release-version creation.
- Windows account type/privilege currently used for RDP administration.
- Exact application-user privileges in Redis, RabbitMQ, Elastic and Oracle.
- Whether dedicated read-only diagnostics identities can be created in each platform.
- Approved enterprise secret storage mechanism for the new platform.

## 6. Security design consequence

The Release & Operations Platform should move away from this pattern:

```text
Jenkins / Operator
   ↓
personal credentials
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

The existing Beta service account proves that this separation is already operationally feasible for at least part of the deployment path.