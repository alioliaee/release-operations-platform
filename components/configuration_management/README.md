# Configuration Management

This component is the UI-independent migration target for the legacy ServiceStore Tkinter editor.

## Scope

- ServiceStore Configuration API client.
- Explicit platform/environment validation.
- No persistence of API tokens.
- JSON flattening and structural diff, including array/list paths.
- Stable exception types for auth, transport, and protocol failures.

The legacy desktop application remains a reference for operator workflow and UI behavior. New platform work should depend on this component (or its future service/API boundary), not on Tkinter.

## Next steps

1. Add audit metadata and actor identity to write operations.
2. Define authorization rules per environment.
3. Add optimistic concurrency/version checks if the upstream API supports them.
4. Introduce retry policy only for explicitly retryable operations/status codes.
5. Expose this capability through the Operations Portal.
6. Keep production writes behind the platform approval/audit model.
