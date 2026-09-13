# Pre-Migration Baseline — 2026-09-13

Status: Captured for ROP-008 before Release & Operations Platform migration work.

This document records non-secret references only. Backup archives and credential material are intentionally not stored in this repository.

## Jenkins baseline

Current Jenkins runs on the existing Windows host used by the project.

A lightweight baseline archive was created locally from the current Jenkins installation containing:

- `NewMainPipeLine` job `config.xml`;
- Jenkins Windows service metadata.

Local backup archive:

```text
C:\Temp\ROP-Jenkins-Baseline.zip
```

SHA-256:

```text
C8492D177EF52573AD743C8009816B8E437CE72570F9C3D6D5AF86F7CBF72BCB
```

The archive itself is not committed to Git because Jenkins job configuration may contain internal environment details. Credentials, PAT values, TOTP seeds, private keys and `credentials.xml` are explicitly excluded from the repository baseline.

## Deployment Agent baseline

Repository:

```text
alioliaee/deploymentAgent
```

Pre-migration reference branch:

```text
backup/pre-rop-migration-2026-09-13
```

Reference commit:

```text
614652a7b562c34b7efd1e285a19eadebf2d0153
```

This reference preserves the current Deployment Agent code state before the job-based Production Controller/Deployment Executor redesign.

## ROP-008 result

`ROP-008 — Backup/export current Jenkins and Deployment Agent references before migration`: **COMPLETE**.

Any future migration change should preserve or replace these references with an explicitly documented newer baseline.