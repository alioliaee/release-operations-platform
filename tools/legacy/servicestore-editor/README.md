# ServiceStore Configuration Editor (Legacy)

Status: imported legacy tool; migration source, not a target platform component.

This desktop Tkinter utility edits ServiceStore configuration through the existing Configuration API. It is being retained inside the Release & Operations Platform because the capability belongs to configuration management and should ultimately surface through the Operations Portal rather than remain a separate operator desktop application.

## Current capabilities

- Fetch configuration by platform and environment.
- Edit JSON with syntax highlighting and search.
- Show an in-editor diff against the fetched configuration.
- Upload/sync configuration through the existing API.
- Persist basic local settings.

## Why it lives here

Configuration management is part of the Release & Operations Platform domain. The reusable parts of this tool are the API contract/client behavior, JSON validation, search/diff concepts, and operator workflow. The Tkinter UI itself is considered legacy.

## Known issues before production reuse

1. The token can be persisted in `appsettings.json` as plaintext. Do not commit or distribute a real token.
2. Tkinter widgets are accessed from worker threads in the current implementation; Tkinter is not thread-safe.
3. HTTP concerns, configuration state, diff logic, and UI code are tightly coupled in one module.
4. HTTP retry/error handling needs explicit policy for retryable status codes.
5. Diff flattening currently does not model list/array paths comprehensively.
6. Some editor behavior is regex-based and can mis-handle complex escaped JSON strings.
7. Automated tests are not present for the API client, diff engine, or state transitions.

## Target migration

Do not extend the Tkinter code as the long-term solution. Migrate incrementally:

```text
legacy desktop app
    |
    +--> extract Configuration API client
    +--> extract JSON validation / diff service
    +--> define typed configuration contracts
    +--> add audit + authorization rules
    +--> expose capability in Operations Portal
    +--> retire desktop UI when feature parity is reached
```

Suggested future module boundary:

```text
components/
  configuration-management/
    api/
    domain/
    infrastructure/
    tests/

portal/
  configuration/
```

The imported Python file is kept as a reference implementation and temporary operator tool only.
