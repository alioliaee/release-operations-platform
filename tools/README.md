# Tools

This directory contains operator-facing and migration-period utilities that are still actively useful while the Release & Operations Platform is being built.

These tools are **not** the long-term Control Plane architecture. They are compatibility capabilities that must remain usable from CI and from an operator workstation while their logic is progressively exposed through typed platform services and the Operations Portal.

## Active transitional tools

| Tool | Path | Current purpose | Target direction |
|---|---|---|---|
| Configuration Merge / Quality Gate | `tools/config-merge/` | Merge Base + environment configuration, classify SAFE/REVIEW/FATAL changes, produce evidence and visual reports | ReleaseOps configuration-validation capability exposed through the Control Plane / Portal while preserving the current merge policy |
| XBank unified Jenkins pipeline | `tools/jenkins/Jenkinsfile` | Reference copy of the current Jenkins job: build, configuration check (`merge-json.py --gate`), packaging, FTP release with Agent manifest, Deployment Agent v2 deploy | Replaced by GitLab CI + Control Plane release flow |
| Release Notes Generator | `tools/release-notes/` | Build Jira-aware HTML release notes from Git history and version tags | Release metadata / Release Intelligence capability with machine-readable output plus Portal rendering |

## Legacy references

`tools/legacy/` contains reviewed legacy applications retained only as migration references. Active transitional tools must not be placed there while they are still operationally used.

## Transition rule

During the Jenkins-to-platform migration:

1. preserve the current operational behavior first;
2. add regression tests around the compatibility behavior;
3. extract reusable domain/service APIs behind the CLI;
4. let Jenkins, CLI and the Operations Portal call the same implementation;
5. retire compatibility entrypoints only after equivalent platform behavior is proven.

Do not copy business rules into UI code. The Portal is an interaction layer; merge/release-note behavior remains in reusable backend capabilities.
