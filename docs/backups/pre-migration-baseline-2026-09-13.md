# Pre-Migration Backup Baseline — 2026-09-13

Task: `ROP-008 — Backup/export current Jenkins and Deployment Agent before migration`

This baseline intentionally excludes secret values. Passwords, PAT values, TOTP seeds, private keys, Jenkins `credentials.xml`, Authorization headers and equivalent secrets must not be committed to this repository.

## 1. Deployment Agent

Repository: `alioliaee/deploymentAgent`

Pre-migration backup branch:

```text
backup/pre-rop-migration-2026-09-13
```

Branch was created from the then-current `main` state on 2026-09-13.

Pinned source commit at backup creation:

```text
614652a7b562c34b7efd1e285a19eadebf2d0153
```

This branch is the source-code reference point for the current Deployment Agent before the Release & Operations Platform migration work changes its execution model.

Do not force-update or reuse this branch for new development.

## 2. Jenkins

Current known job:

```text
NewMainPipeLine
```

Known Jenkins home/workspace context:

```text
JENKINS_HOME: C:\ProgramData\Jenkins\.jenkins
Workspace: C:\ProgramData\Jenkins\.jenkins\workspace\NewMainPipeLine
```

The Jenkins pipeline behavior has already been functionally inventoried in `docs/inventory/jenkins-migration.md`.

A filesystem/configuration export is still required to close ROP-008.

### Required non-secret Jenkins export

Collect the following on the Jenkins server before migration changes are applied:

1. Job definition:
   `C:\ProgramData\Jenkins\.jenkins\jobs\NewMainPipeLine\config.xml`
2. Plugin inventory: plugin names and versions only.
3. Jenkins version/build information.
4. Pipeline source reference:
   - if inline Pipeline Script: retained by the job `config.xml`;
   - if Pipeline Script from SCM: record repository, branch and Jenkinsfile/script path without credentials.
5. Logical dependency identifiers already documented by the project:
   - `Jenkins_PAT`
   - `jira-basic-auth`
   - `deploy-agent-totp-secret`
   - managed NuGet config ID `a0e9d41b-250f-45b9-810b-00b6f89ec286`
   - FTP configuration name `Fanapsoft`

### Explicitly excluded

Do **not** include in the documentation repository or share in chat:

- `credentials.xml`;
- master keys / secret key files;
- PAT/token/password values;
- TOTP seed value;
- FTP password;
- Jira password/token;
- private signing keys;
- cookies or Authorization headers.

A secure system-level Jenkins backup may be maintained separately by the infrastructure owner if required by organizational policy, but such a backup is not part of this Git repository.

## 3. ROP-008 status

- Deployment Agent source snapshot/reference: **COMPLETE**.
- Jenkins functional inventory: **COMPLETE**.
- Jenkins non-secret filesystem/configuration export: **PENDING**.

ROP-008 becomes `COMPLETE` when the Jenkins export above is captured and its location/checksum is recorded without exposing secret values.