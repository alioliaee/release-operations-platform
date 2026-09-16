# ServiceStore Configuration Editor (Legacy)

Status: reviewed legacy tool; migration source, not a target platform component.

The reviewed desktop Tkinter utility edits ServiceStore configuration through the existing Configuration API. Its capability belongs to configuration management and should ultimately surface through the Operations Portal rather than remain a separate operator desktop application.

The raw Tkinter application is intentionally not adopted as platform runtime code. The reusable behavior has started moving into `components/configuration_management/`.

## Current legacy capabilities

- Fetch configuration by platform and environment.
- Edit JSON with syntax highlighting and search.
- Show an in-editor diff against the fetched configuration.
- Upload/sync configuration through the existing API.
- Persist basic local settings.

## Why it belongs to this platform

Configuration management is part of the Release & Operations Platform domain. The reusable parts of the legacy tool are the API contract/client behavior, JSON validation, search/diff concepts, and operator workflow. The Tkinter UI itself is legacy.

## Known issues before any direct production reuse

1. The token can be persisted in `appsettings.json` as plaintext.
2. Tkinter widgets are accessed from worker threads; Tkinter is not thread-safe.
3. HTTP concerns, configuration state, diff logic, and UI code are tightly coupled in one module.
4. HTTP retry/error handling needs an explicit policy for retryable status codes.
5. The legacy diff flattening does not model list/array paths comprehensively.
6. Some editor behavior is regex-based and can mis-handle complex escaped JSON strings.
7. Automated tests are not present in the legacy application for the API client, diff engine, or state transitions.

## Migration path

```text
legacy desktop app
    |
    +--> extract Configuration API client        [started]
    +--> extract JSON validation / diff service  [started]
    +--> define typed configuration contracts    [started]
    +--> add audit + authorization rules
    +--> expose capability in Operations Portal
    +--> retire desktop UI when feature parity is reached
```

Current platform target:

```text
components/
  configuration_management/
    servicestore.py
    tests (repository-level)

portal/
  configuration/   # future
```

The original desktop source remains useful as a behavioral reference while the platform-native capability is built out.
