# Release & Operations Platform

Internal platform for release management, configuration validation,
deployment orchestration, production telemetry, and bounded AI-assisted operations.

## Current Goals

- Migrate release pipeline from Jenkins to GitLab CI
- Standardize signed release bundles
- Build Production Release Controller
- Implement deployment progress, timeout and rollback
- Implement Production-to-Control-Plane telemetry
- Build Operations Portal
- Introduce a read-only bounded AI Operations Agent

## Current Components

- `components/configuration_management/` — UI-independent ServiceStore configuration client and structural JSON diff extracted from the legacy desktop editor.
- `tools/legacy/servicestore-editor/` — migration notes for the reviewed Tkinter ServiceStore editor.
- `docs/architecture/` — accepted target architecture and supporting architecture records.

## Security

Do not commit:

- passwords
- API tokens
- private keys
- PFX files
- production secrets
- database connection strings
- sensitive production topology details
