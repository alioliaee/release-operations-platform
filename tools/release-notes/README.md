# Release Notes Generator

Active transitional release-notes utility imported from the current Jenkins release flow.

## Current behavior

`generate-release-notes.py`:

1. reads Git commits between a previous/current tag;
2. extracts `WEPOD-<number>` Jira keys from commit subjects;
3. fetches Jira issue metadata;
4. groups issues into feature, bug-fix and technical/improvement sections;
5. renders an RTL HTML release-notes document.

## Standalone usage

Run from a checked-out Git repository that contains the relevant tags/history:

```bash
python generate-release-notes.py \
  --last-tag 3.12.0.0 \
  --current-tag 3.13.0.0 \
  --output ReleaseNotes.html \
  --jira-auth "$JIRA_AUTH"
```

The current CLI contract is preserved for Jenkins compatibility. Do not commit Jira credentials or generated secrets into this repository.

## Target direction

The compatibility script should evolve into two layers:

```text
Git + Jira collectors
        |
        v
machine-readable Release Notes model / JSON
        |
        +--> HTML renderer
        +--> Operations Portal
        +--> e-mail / messenger presentation
```

HTML should become a presentation format rather than the release-note source of truth.

## Known transition concerns

The imported baseline is intentionally preserved before hardening. Important items to address with regression tests include:

- TLS certificate verification is globally disabled by the current script;
- Jira Basic auth is passed as a command-line argument;
- Jira-derived values are inserted into HTML without consistent escaping;
- a failed Git range lookup falls back to the last N commits, which can hide an invalid tag/ref;
- Jira requests are sequential and partial Jira failures still produce an apparently successful HTML report;
- PR-number extraction depends on commit-subject text while merge commits are excluded;
- the current report loads its font from an external CDN and is therefore not fully self-contained/offline;
- Jira `timespent` is cumulative issue time, so the current “heaviest task in this release” label should be treated as presentation shorthand rather than release-scoped effort evidence.

Until these are hardened, use this as the current compatibility implementation, not as a security boundary or authoritative release ledger.
