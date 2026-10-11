# Configuration Merge / Quality Gate

Active transitional configuration merge engine imported from the current Jenkins release flow.

## Why it lives here

This is not a throwaway helper. It contains release-time configuration policy used to construct and validate release artifacts. It is separate from `components/configuration_management/`, which manages runtime ServiceStore configuration changes and their approval/audit lifecycle.

The long-term platform should expose this capability through a backend service/API and Operations Portal without duplicating the merge rules in UI or CI code.

## Entrypoint

`merge-json.py`

## Dependency

The script requires the Python `json5` package. The existing Jenkins environment may currently satisfy this through its offline/sibling package arrangement. For standalone use, install or provide `json5` in the execution environment.

## Common standalone examples

Analyze, merge and produce machine/human reports:

```bash
python merge-json.py base.json override.json \
  --quality-gate \
  --output merged.json \
  --report-json report.json \
  --report-html report.html
```

In-place compatibility mode:

```bash
python merge-json.py base.json override.json --quality-gate --inplace --report-json report.json
```

Batch mode used by the Jenkins orchestration:

```bash
python merge-json.py --batch-manifest batch-manifest.json --batch-summary batch-summary.json
```

Aggregate visual report:

```bash
python merge-json.py \
  --aggregate-report-dir config-merge-reports \
  --aggregate-output config-merge-reports/index.html \
  --aggregate-css-output config-merge-reports/config-review.css
```

Quality-gate exit codes are compatibility behavior and must remain stable during migration:

- `0` = SAFE
- `2` = REVIEW
- `1` = FATAL

## Important current policies

The imported baseline currently includes special handling for:

- root `Kestrel` preservation from Override when absent in Base;
- recursive preservation of Override-only keys inside `Serilog`;
- `StartupJobs`, where Base owns the job definition/list and matching Override jobs provide `Enabled` / `Interval` runtime values;
- sensitive path redaction in reports;
- SAFE / REVIEW / FATAL evidence generation.

## Known transition concerns

These are intentionally documented before refactoring so compatibility is not changed silently:

- file fallback discovery can recursively locate a same-named file when an exact path is missing; the platform service should become deterministic and fail clearly on ambiguous/wrong paths;
- StartupJobs analysis normalizes job names more aggressively than the merge executor in the imported baseline; regression tests should lock expected behavior before fixing this mismatch;
- report schema should eventually include engine/policy version and input hashes in addition to the candidate SHA-256;
- current Jenkins still owns some orchestration policy such as discovering matching Base/Override files and creating synthetic REVIEW events. That orchestration must be extracted before Jenkins can be retired.

Do not change these behaviors casually while Jenkins still depends on this compatibility tool.

## Gate mode (Jenkins)

One call runs the whole release-time check:

```bash
python merge-json.py --gate config-gate-request.json
```

The request names the project, environment, build, config repository commit, one
or more targets (`label`, `publishDir`, `configDir`, `configFolder`), the rules
files, the report folder, the previous state file (may be empty) and where to
write the new state. The tool:

1. matches each environment file to the build file at the same relative path
   (falls back to a unique file name; several matches block the build);
2. merges with the strict policy above and writes the final files in place;
3. compares every finding with the last approved build's state, so only new
   findings need a decision;
4. lists what changes in the final configuration compared with that build;
5. applies `configs/config-rules.json` and `configs/<project>/config-rules.json`;
6. writes `index.html`, `config-review.css`, `gate-summary.json`, `review.txt`
   and `summary.txt` to the report folder, and the new state file.

Exit code 0 means the summary was written; read its `status`
(`SAFE`, `REVIEW` or `FATAL`). Exit code 1 means the tool failed.

Secret values never appear in any output, at any depth. With the
`CONFIG_REVIEW_SECRET_KEY` environment variable set, a secret is shown as
`[REDACTED <hmac>]`, so a changed secret is visible as changed.

### Rules file

```json
{
  "schemaVersion": 1,
  "rules": [
    {"id": "no-localhost-in-production", "severity": "FATAL", "environments": ["production"],
     "paths": ["*Url*", "ConnectionStrings.*"], "forbid": "(?i)localhost|127\\.0\\.0\\.1",
     "message": "Production must not point at local addresses."},
    {"id": "main-db-required", "severity": "FATAL", "paths": ["ConnectionStrings.Main"],
     "requireNonEmpty": true, "message": "The main database connection must be set."}
  ]
}
```

`paths` and `files` use `*` as a wildcard over key paths such as
`Services.CoreUrl` or `StartupJobs.Jobs[Name=Cleanup].Enabled`. `environments`
are config folder names (`production`, `staging`, `disaster`). Each rule uses
exactly one of `forbid` (a regular expression) or `requireNonEmpty: true`.

Start new rules with `"severity": "REVIEW"` and a `files` filter (for example
`["appsettings.json"]`). A rule without `files` checks every configuration file
of the build, so a `requireNonEmpty` rule fails once per file that lacks the key.
Switch a rule to `FATAL` only after it has run cleanly on real builds.
