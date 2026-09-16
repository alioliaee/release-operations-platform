import json
import argparse
import sys
import io
import copy
import os
import hashlib
import html
import contextlib
from datetime import datetime, timezone

# ---------------------------------------------------------
# EXCEPTIONS CONFIGURATION (Case-Insensitive)
# ---------------------------------------------------------
# Root keys that are preserved from Override when missing from Base.
PRESERVE_FROM_OVERRIDE = ['kestrel']

# Root subtrees where Override-only dictionary keys are also preserved.
# This changes only the Serilog subtree; strict behavior remains everywhere else.
PRESERVE_EXTRA_KEYS_IN_SUBTREE = ['serilog']

# Operational fields preserved from Override for matching StartupJobs.
STARTUP_JOB_OVERRIDE_FIELDS = ['enabled', 'interval']

# Values on sensitive paths never appear in console or quality-gate reports.
SENSITIVE_PATH_MARKERS = [
    'password', 'secret', 'token', 'apikey', 'api_key', 'authorization',
    'connectionstring', 'privatekey', 'totp'
]

SEVERITY_RANK = {'SAFE': 0, 'REVIEW': 1, 'FATAL': 2}
QUALITY_GATE_EXIT_CODES = {'SAFE': 0, 'REVIEW': 2, 'FATAL': 1}

# ---------------------------------------------------------
# SETUP PATH FOR LOCAL LIBRARY IMPORT (OFFLINE MODE)
# ---------------------------------------------------------
script_dir = os.path.dirname(os.path.abspath(__file__))
if script_dir not in sys.path:
    sys.path.insert(0, script_dir)

try:
    import json5
except ImportError:
    print("❌ Error: 'json5' module not found.")
    print(f"   👉 Please verify that the 'json5' folder exists at: {os.path.join(script_dir, 'json5')}")
    print("   👉 Alternatively, install it via 'pip install json5'")
    sys.exit(1)

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')


def find_file_recursive(filename, search_root='.'):
    if os.path.exists(filename):
        return filename

    print(f"🔍 '{filename}' not found directly. Attempting Case-Insensitive Search...")

    target_name = os.path.basename(filename)
    target_dir = os.path.dirname(filename)

    if target_dir and os.path.exists(target_dir):
        try:
            files_in_dir = os.listdir(target_dir)
            for f in files_in_dir:
                if f.lower() == target_name.lower():
                    found_path = os.path.join(target_dir, f)
                    print(f"✅ Found (Case Mismatch Corrected): {found_path}")
                    return found_path
        except Exception as e:
            print(f"⚠️ Error scanning directory {target_dir}: {e}")

    for root, dirs, files in os.walk(search_root):
        if 'node_modules' in dirs: dirs.remove('node_modules')
        if '.git' in dirs: dirs.remove('.git')
        if '__pycache__' in dirs: dirs.remove('__pycache__')
        if 'cicd-repo' in dirs: dirs.remove('cicd-repo')
        if 'bin' in dirs: dirs.remove('bin')
        if 'obj' in dirs: dirs.remove('obj')
        if 'json5' in dirs: dirs.remove('json5')

        for f in files:
            if f.lower() == target_name.lower():
                found_path = os.path.join(root, f)
                print(f"✅ Found (Recursive & Case-Insensitive): {found_path}")
                return found_path

    return None


def find_key_case_insensitive(mapping, expected_key):
    """Returns the actual key from mapping, or None when it is absent."""
    expected_lower = expected_key.lower()
    for actual_key in mapping.keys():
        if actual_key.lower() == expected_lower:
            return actual_key
    return None


def is_sensitive_path(path):
    normalized = path.replace('[', '.').replace(']', '').lower()
    return any(marker in normalized for marker in SENSITIVE_PATH_MARKERS)


def value_for_output(path, value):
    """Returns a report/log-safe representation with bounded output size."""
    if is_sensitive_path(path):
        return '[REDACTED]'
    try:
        rendered = json.dumps(value, ensure_ascii=False, sort_keys=True)
    except Exception:
        rendered = str(value)
    if len(rendered) > 1000:
        rendered = rendered[:997] + '...'
    return rendered


def json_type(value):
    if value is None:
        return 'null'
    if isinstance(value, bool):
        return 'boolean'
    if isinstance(value, (int, float)):
        return 'number'
    if isinstance(value, str):
        return 'string'
    if isinstance(value, dict):
        return 'object'
    if isinstance(value, list):
        return 'array'
    return type(value).__name__


def add_event(events, severity, code, path, message, base_value=None, override_value=None):
    event = {
        'severity': severity,
        'code': code,
        'path': path or '$',
        'message': message,
    }
    if base_value is not None:
        event['base'] = value_for_output(path, base_value)
    if override_value is not None:
        event['override'] = value_for_output(path, override_value)
    events.append(event)


def determine_severity(events):
    highest = 'SAFE'
    for event in events:
        if SEVERITY_RANK[event['severity']] > SEVERITY_RANK[highest]:
            highest = event['severity']
    return highest


def parse_embedded_json(value):
    """Parses an embedded JSON/JSON5 string while also accepting an object value."""
    if isinstance(value, str):
        return json5.loads(value), True
    return copy.deepcopy(value), False


def get_jobs_list(container):
    """Returns the Jobs array from the embedded StartupJobs container."""
    if not isinstance(container, dict):
        raise ValueError("embedded StartupJobs value must be an object")

    jobs_key = find_key_case_insensitive(container, 'jobs')
    if jobs_key is None or not isinstance(container[jobs_key], list):
        raise ValueError("embedded StartupJobs object must contain a Jobs array")

    return jobs_key, container[jobs_key]


def check_case_insensitive_duplicates(value, source_name, events, path='$'):
    if isinstance(value, dict):
        seen = {}
        for key, child in value.items():
            key_lower = key.lower()
            current_path = f"{path}.{key}" if path != '$' else key
            if key_lower in seen:
                add_event(
                    events,
                    'FATAL',
                    'DUPLICATE_CASE_INSENSITIVE_KEY',
                    current_path,
                    f"{source_name} contains keys '{seen[key_lower]}' and '{key}' that differ only by case."
                )
            else:
                seen[key_lower] = key
            check_case_insensitive_duplicates(child, source_name, events, current_path)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            check_case_insensitive_duplicates(child, source_name, events, f"{path}[{index}]")


def validate_startup_job_field(job, field_name, source_name, job_path, events):
    actual_key = find_key_case_insensitive(job, field_name)
    if actual_key is None:
        return

    value = job[actual_key]
    field_path = f"{job_path}.{actual_key}"
    if field_name == 'enabled' and not isinstance(value, bool):
        add_event(
            events, 'FATAL', 'INVALID_STARTUP_JOB_ENABLED', field_path,
            f"{source_name} StartupJobs.Enabled must be a boolean.", override_value=value
        )
    elif field_name == 'interval' and (not isinstance(value, str) or not value.strip()):
        add_event(
            events, 'FATAL', 'INVALID_STARTUP_JOB_INTERVAL', field_path,
            f"{source_name} StartupJobs.Interval must be a non-empty string when present.",
            override_value=value
        )


def build_job_map(jobs, source_name, path, events):
    result = {}
    for index, job in enumerate(jobs):
        job_path = f"{path}[{index}]"
        if not isinstance(job, dict):
            add_event(
                events, 'FATAL', 'INVALID_STARTUP_JOB', job_path,
                f"{source_name} StartupJobs entry must be an object.", override_value=job
            )
            continue

        name_key = find_key_case_insensitive(job, 'name')
        if name_key is None or not isinstance(job[name_key], str) or not job[name_key].strip():
            add_event(
                events, 'FATAL', 'INVALID_STARTUP_JOB_NAME', job_path,
                f"{source_name} StartupJobs entry must have a non-empty string Name."
            )
            continue

        name = job[name_key].strip()
        name_lower = name.lower()
        if name_lower in result:
            add_event(
                events, 'FATAL', 'DUPLICATE_STARTUP_JOB_NAME', f"{job_path}.{name_key}",
                f"{source_name} contains duplicate StartupJobs Name '{name}'."
            )
        else:
            result[name_lower] = (name, job, job_path)

        validate_startup_job_field(job, 'enabled', source_name, job_path, events)
        validate_startup_job_field(job, 'interval', source_name, job_path, events)

    return result


def analyze_startup_jobs(base_value, override_value, path, events):
    if not isinstance(base_value, dict) or not isinstance(override_value, dict):
        add_event(
            events, 'FATAL', 'STARTUP_JOBS_TYPE_CHANGED', path,
            'StartupJobs must be an object in both Base and Override.',
            base_value, override_value
        )
        return

    base_outer_key = find_key_case_insensitive(base_value, 'jobs')
    override_outer_key = find_key_case_insensitive(override_value, 'jobs')
    if base_outer_key is None or override_outer_key is None:
        add_event(
            events, 'REVIEW', 'STARTUP_JOBS_MISSING_CONTAINER', path,
            'Jobs is missing from Base or Override; Base StartupJobs will be kept unchanged.'
        )
        return

    try:
        base_container, _ = parse_embedded_json(base_value[base_outer_key])
        override_container, _ = parse_embedded_json(override_value[override_outer_key])
        _, base_jobs = get_jobs_list(base_container)
        _, override_jobs = get_jobs_list(override_container)
    except Exception as exc:
        add_event(
            events, 'FATAL', 'INVALID_EMBEDDED_STARTUP_JOBS_JSON', f"{path}.Jobs",
            f"Could not parse embedded StartupJobs JSON: {exc}"
        )
        return

    check_case_insensitive_duplicates(base_container, 'Base embedded StartupJobs', events, f"{path}.Jobs")
    check_case_insensitive_duplicates(override_container, 'Override embedded StartupJobs', events, f"{path}.Jobs")
    base_map = build_job_map(base_jobs, 'Base', f"{path}.Jobs", events)
    override_map = build_job_map(override_jobs, 'Override', f"{path}.Jobs", events)

    for name_lower, (name, base_job, base_job_path) in base_map.items():
        if name_lower not in override_map:
            add_event(
                events, 'REVIEW', 'NEW_STARTUP_JOB', base_job_path,
                f"Job '{name}' exists only in Base. Its Base Enabled/Interval values will be used."
            )
            continue

        _, override_job, override_job_path = override_map[name_lower]
        for field_name in STARTUP_JOB_OVERRIDE_FIELDS:
            base_field = find_key_case_insensitive(base_job, field_name)
            override_field = find_key_case_insensitive(override_job, field_name)
            if override_field is None:
                if base_field is not None:
                    add_event(
                        events, 'REVIEW', 'MISSING_STARTUP_JOB_RUNTIME_VALUE',
                        f"{base_job_path}.{base_field}",
                        f"Override job '{name}' does not define {base_field}; the Base value will be used.",
                        base_value=base_job[base_field]
                    )
                continue
            destination_path = f"{base_job_path}.{base_field or override_field}"
            base_field_value = base_job.get(base_field) if base_field is not None else None
            override_field_value = override_job[override_field]
            if base_field is None or base_field_value != override_field_value:
                add_event(
                    events, 'SAFE', 'STARTUP_JOB_RUNTIME_VALUE', destination_path,
                    f"Job '{name}' operational value will be taken from Override.",
                    base_field_value, override_field_value
                )

        ignored_override_fields = {
            key.lower(): key for key in override_job.keys()
            if key.lower() not in {'name', *STARTUP_JOB_OVERRIDE_FIELDS}
        }
        base_fields = {key.lower(): key for key in base_job.keys()}
        for field_lower, override_actual in ignored_override_fields.items():
            if field_lower not in base_fields or base_job[base_fields[field_lower]] != override_job[override_actual]:
                add_event(
                    events, 'REVIEW', 'IGNORED_STARTUP_JOB_FIELD',
                    f"{override_job_path}.{override_actual}",
                    f"Override field '{override_actual}' for job '{name}' is not an operational field and will be ignored.",
                    base_job.get(base_fields.get(field_lower)), override_job[override_actual]
                )

    for name_lower, (name, _, override_job_path) in override_map.items():
        if name_lower not in base_map:
            add_event(
                events, 'REVIEW', 'REMOVED_STARTUP_JOB', override_job_path,
                f"Job '{name}' exists only in Override and will not be reintroduced."
            )


def analyze_config_changes(base, override, events, path='', is_root=True, in_serilog=False):
    base_map = {key.lower(): key for key in base.keys()}
    override_map = {key.lower(): key for key in override.keys()}

    for key_lower, base_key in base_map.items():
        current_path = f"{path}.{base_key}" if path else base_key
        if key_lower not in override_map:
            add_event(
                events, 'REVIEW', 'BASE_ONLY_KEY', current_path,
                'Key exists only in Base and will keep its Base value; structural additions require review.',
                base[base_key]
            )
            continue

        override_key = override_map[key_lower]
        base_value = base[base_key]
        override_value = override[override_key]

        if is_root and key_lower == 'startupjobs':
            analyze_startup_jobs(base_value, override_value, current_path, events)
            continue

        base_type = json_type(base_value)
        override_type = json_type(override_value)
        if base_type != override_type:
            add_event(
                events, 'FATAL', 'TYPE_CHANGED', current_path,
                f"Type changed from {base_type} in Base to {override_type} in Override.",
                base_value, override_value
            )
        elif isinstance(base_value, dict):
            child_in_serilog = in_serilog or (is_root and key_lower in PRESERVE_EXTRA_KEYS_IN_SUBTREE)
            analyze_config_changes(
                base_value, override_value, events, current_path,
                is_root=False, in_serilog=child_in_serilog
            )
        elif isinstance(base_value, list):
            if base_value != override_value:
                add_event(
                    events, 'REVIEW', 'ARRAY_REPLACED', current_path,
                    'Array differs and will be replaced completely by Override.',
                    base_value, override_value
                )
        elif base_value != override_value:
            add_event(
                events, 'SAFE', 'SCALAR_UPDATED', current_path,
                'Shared scalar value will be taken from Override.',
                base_value, override_value
            )

    for key_lower, override_key in override_map.items():
        if key_lower in base_map:
            continue
        current_path = f"{path}.{override_key}" if path else override_key
        if is_root and key_lower in PRESERVE_FROM_OVERRIDE:
            add_event(
                events, 'SAFE', 'PRESERVED_ROOT_EXCEPTION', current_path,
                'Override-only root exception will be preserved.',
                override_value=override[override_key]
            )
        elif in_serilog:
            add_event(
                events, 'SAFE', 'PRESERVED_SERILOG_KEY', current_path,
                'Override-only Serilog key will be preserved.',
                override_value=override[override_key]
            )
        else:
            add_event(
                events, 'REVIEW', 'IGNORED_OVERRIDE_KEY', current_path,
                'Override-only key is outside an allowed exception and will be ignored.',
                override_value=override[override_key]
            )


def create_quality_report(base, override, base_path, override_path, candidate_sha256=None, initial_events=None):
    events = list(initial_events or [])
    if base is not None and override is not None:
        check_case_insensitive_duplicates(base, 'Base', events)
        check_case_insensitive_duplicates(override, 'Override', events)
        if isinstance(base, dict) and isinstance(override, dict):
            analyze_config_changes(base, override, events)

    severity = determine_severity(events)
    counts = {
        level: sum(1 for event in events if event['severity'] == level)
        for level in ('SAFE', 'REVIEW', 'FATAL')
    }
    return {
        'schemaVersion': 1,
        'generatedAtUtc': datetime.now(timezone.utc).isoformat(),
        'status': severity,
        'baseFile': os.path.abspath(base_path) if base_path else None,
        'overrideFile': os.path.abspath(override_path) if override_path else None,
        'candidateSha256': candidate_sha256,
        'counts': counts,
        'events': events,
    }


def write_quality_reports(report, json_path=None, html_path=None):
    if json_path:
        os.makedirs(os.path.dirname(os.path.abspath(json_path)), exist_ok=True)
        with open(json_path, 'w', encoding='utf-8') as handle:
            json.dump(report, handle, indent=2, ensure_ascii=False)

    if not html_path:
        return

    os.makedirs(os.path.dirname(os.path.abspath(html_path)), exist_ok=True)
    rows = []
    for event in report['events']:
        rows.append(
            '<tr class="{severity}"><td>{severity}</td><td>{code}</td><td>{path}</td>'
            '<td>{message}</td><td><pre>{base}</pre></td><td><pre>{override}</pre></td></tr>'.format(
                severity=html.escape(event['severity']),
                code=html.escape(event['code']),
                path=html.escape(event['path']),
                message=html.escape(event['message']),
                base=html.escape(event.get('base', '')),
                override=html.escape(event.get('override', '')),
            )
        )

    document = '''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Configuration Merge Quality Gate</title>
<style>
body{{font-family:Segoe UI,Arial,sans-serif;margin:24px;color:#172033}}h1{{margin-bottom:6px}}
.summary{{display:flex;gap:12px;margin:18px 0}}.card{{padding:10px 16px;border-radius:8px;background:#eef2f7}}
table{{border-collapse:collapse;width:100%;font-size:13px}}th,td{{border:1px solid #d9e0ea;padding:8px;vertical-align:top;text-align:left}}
th{{background:#172033;color:white}}.REVIEW{{background:#fff7d6}}.FATAL{{background:#ffe1e1}}.SAFE{{background:#eef9f0}}
pre{{white-space:pre-wrap;word-break:break-word;max-width:420px;margin:0}}.meta{{color:#526075;font-size:13px}}
</style></head><body>
<h1>Configuration Merge Quality Gate</h1>
<div class="meta">Status: <strong>{status}</strong><br>Base: {base}<br>Override: {override}<br>Candidate SHA256: {sha}</div>
<div class="summary"><div class="card">SAFE: {safe}</div><div class="card">REVIEW: {review}</div><div class="card">FATAL: {fatal}</div></div>
<table><thead><tr><th>Severity</th><th>Code</th><th>Path</th><th>Reason</th><th>Base</th><th>Override</th></tr></thead>
<tbody>{rows}</tbody></table></body></html>'''.format(
        status=html.escape(report['status']),
        base=html.escape(report.get('baseFile') or ''),
        override=html.escape(report.get('overrideFile') or ''),
        sha=html.escape(report.get('candidateSha256') or 'Not generated'),
        safe=report['counts']['SAFE'], review=report['counts']['REVIEW'], fatal=report['counts']['FATAL'],
        rows=''.join(rows) or '<tr><td colspan="6">No differences detected.</td></tr>'
    )
    with open(html_path, 'w', encoding='utf-8') as handle:
        handle.write(document)


def aggregate_final_behavior(code, message):
    decisions = {
        'BASE_ONLY_KEY': 'Keep the value from the new build (Base).',
        'IGNORED_OVERRIDE_KEY': 'Exclude this Override-only key from the final configuration.',
        'ARRAY_REPLACED': 'Replace the entire Base array with the Environment Override array.',
        'NEW_STARTUP_JOB': 'Keep the new job and its Base runtime settings.',
        'REMOVED_STARTUP_JOB': 'Do not reintroduce the Override-only job.',
        'MISSING_STARTUP_JOB_RUNTIME_VALUE': 'Use the runtime value from the new build because Override does not define it.',
        'IGNORED_STARTUP_JOB_FIELD': 'Ignore this non-operational Override field and keep the new-build definition.',
        'STARTUP_JOBS_MISSING_CONTAINER': 'Keep StartupJobs from the new build unchanged.',
        'CONFIG_DIRECTORY_MISSING': 'Keep the new-build configuration unchanged because the environment directory is missing.',
        'NO_OVERRIDE_FILES': 'Keep the new-build configuration unchanged because no environment JSON files were found.',
        'NO_BASE_FILE_MATCH': 'Ignore this environment file because no corresponding new-build file exists.',
        'AMBIGUOUS_FILENAME_MATCH': 'Apply the environment file to every same-named new-build file, preserving the existing pipeline behavior.',
        'MULTIPLE_OVERRIDE_FILES': 'Apply the matching environment files sequentially to the same new-build file.',
    }
    return decisions.get(code, message or 'Apply the merge behavior described by the report.')


def compact_report_path(path):
    if not path:
        return '<unknown>'
    normalized = path.replace('\\', '/')
    for marker in ('/Deployment-Disaster/', '/Deployment/', '/cicd-repo/'):
        if marker in normalized:
            return marker.strip('/') + '/' + normalized.split(marker, 1)[1]
    return os.path.basename(normalized)


def load_quality_reports(report_dir):
    reports = []
    for filename in sorted(os.listdir(report_dir), key=str.lower):
        if not filename.lower().endswith('.json'):
            continue
        path = os.path.join(report_dir, filename)
        try:
            with open(path, 'r', encoding='utf-8-sig') as handle:
                report = json.load(handle)
        except Exception as exc:
            print(f"⚠️ Aggregate report skipped unreadable JSON '{path}': {exc}")
            continue
        if isinstance(report, dict) and report.get('schemaVersion') == 1 and isinstance(report.get('events'), list):
            report['_sourceReport'] = filename
            reports.append(report)
    return reports


def write_aggregate_quality_report(report_dir, output_html, output_css, project, environment, build):
    if not os.path.isdir(report_dir):
        raise ValueError(f"Report directory does not exist: {report_dir}")

    reports = load_quality_reports(report_dir)
    review_reports = [report for report in reports if report.get('status') in ('REVIEW', 'FATAL')]
    review_reports.sort(key=lambda item: compact_report_path(item.get('baseFile')).lower())
    total_review_events = sum(
        1 for report in review_reports for event in report['events']
        if event.get('severity') in ('REVIEW', 'FATAL')
    )
    safe_count = sum(1 for report in reports if report.get('status') == 'SAFE')
    review_count = sum(1 for report in reports if report.get('status') == 'REVIEW')
    fatal_count = sum(1 for report in reports if report.get('status') == 'FATAL')

    sidebar_items = []
    sections = []
    for index, report in enumerate(review_reports, start=1):
        section_id = f"file-{index}"
        base_path = compact_report_path(report.get('baseFile'))
        override_path = compact_report_path(report.get('overrideFile'))
        filename = os.path.basename(base_path.replace('\\', '/'))
        status = report.get('status', 'REVIEW')
        relevant_events = [
            event for event in report['events']
            if event.get('severity') in ('REVIEW', 'FATAL')
        ]

        sidebar_items.append(
            f'<a class="file-link {status.lower()}" href="#{section_id}">'
            f'<span class="file-name">{html.escape(filename)}</span>'
            f'<span class="file-count">{len(relevant_events)}</span></a>'
        )

        changes = []
        for event_index, event in enumerate(relevant_events, start=1):
            severity = event.get('severity', 'REVIEW')
            code = event.get('code', 'CHANGE')
            key_path = event.get('path', '$')
            base_value = event.get('base', '<missing>')
            override_value = event.get('override', '<missing>')
            final_behavior = aggregate_final_behavior(code, event.get('message'))
            changes.append(f'''
<article class="change-card {severity.lower()}">
  <div class="change-heading">
    <div><span class="level {severity.lower()}">{html.escape(severity)}</span>
      <span class="change-number">Change {event_index}</span></div>
    <code class="key-path">{html.escape(str(key_path))}</code>
    <span class="change-code">{html.escape(str(code))}</span>
  </div>
  <div class="compare-grid">
    <section class="value-panel base-panel">
      <h3>New build <small>Base</small></h3>
      <pre>{html.escape(str(base_value))}</pre>
    </section>
    <section class="value-panel override-panel">
      <h3>Environment configuration <small>Override</small></h3>
      <pre>{html.escape(str(override_value))}</pre>
    </section>
  </div>
  <div class="decision"><strong>Final merge behavior</strong><span>{html.escape(final_behavior)}</span></div>
</article>''')

        sections.append(f'''
<section class="file-section" id="{section_id}">
  <div class="file-header">
    <div><span class="level {status.lower()}">{html.escape(status)}</span><h2>{html.escape(filename)}</h2></div>
    <div class="file-paths"><div><b>New build:</b> {html.escape(base_path)}</div>
      <div><b>Environment:</b> {html.escape(override_path)}</div></div>
  </div>
  {''.join(changes) or '<p class="empty">No review-level changes were recorded.</p>'}
</section>''')

    if not sections:
        sections.append('''<section class="empty-state"><h2>No manual review required</h2>
<p>All analyzed configuration files were classified as SAFE.</p></section>''')

    os.makedirs(os.path.dirname(os.path.abspath(output_html)), exist_ok=True)
    os.makedirs(os.path.dirname(os.path.abspath(output_css)), exist_ok=True)
    document = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Configuration Merge Review</title><link rel="stylesheet" href="{html.escape(os.path.basename(output_css))}"></head>
<body><header class="topbar"><div><p class="eyebrow">Jenkins configuration quality gate</p>
<h1>Configuration Merge Review</h1><p>{html.escape(project)} · {html.escape(environment)} · {html.escape(build)}</p></div>
<div class="approval-note">Review highlighted changes, then return to the Jenkins input step and approve or abort.</div></header>
<div class="stats"><div><strong>{len(reports)}</strong><span>Analyzed files</span></div>
<div class="safe-stat"><strong>{safe_count}</strong><span>Safe</span></div>
<div class="review-stat"><strong>{review_count}</strong><span>Review files</span></div>
<div class="fatal-stat"><strong>{fatal_count}</strong><span>Fatal files</span></div>
<div><strong>{total_review_events}</strong><span>Highlighted changes</span></div></div>
<div class="workspace"><aside><div class="aside-title">Files requiring attention</div>
{''.join(sidebar_items) or '<p class="aside-empty">Nothing to review.</p>'}</aside>
<main>{''.join(sections)}</main></div></body></html>'''

    stylesheet = '''
:root{--bg:#f3f5f8;--panel:#fff;--ink:#152033;--muted:#617086;--line:#dce2ea;--blue:#2463eb;--green:#147a46;--green-bg:#eaf8f0;--amber:#9a5a00;--amber-bg:#fff4d6;--red:#b42318;--red-bg:#feeceb;--base:#eaf2ff;--override:#fff2df}
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.5 "Segoe UI",Arial,sans-serif}.topbar{display:flex;justify-content:space-between;gap:24px;align-items:center;padding:24px 32px;background:#101827;color:#fff;border-bottom:4px solid var(--blue)}.topbar h1{margin:1px 0 3px;font-size:25px}.topbar p{margin:0;color:#bdc8d8}.eyebrow{text-transform:uppercase;letter-spacing:.12em;font-size:11px}.approval-note{max-width:430px;padding:11px 14px;background:#1d2a3e;border:1px solid #34435a;border-radius:8px;color:#dce7f8}.stats{display:grid;grid-template-columns:repeat(5,minmax(120px,1fr));gap:12px;padding:16px 24px;background:#fff;border-bottom:1px solid var(--line)}.stats div{display:flex;flex-direction:column;padding:10px 14px;border-left:4px solid #8592a6;background:#f8fafc;border-radius:6px}.stats strong{font-size:22px}.stats span{color:var(--muted)}.stats .safe-stat{border-color:var(--green)}.stats .review-stat{border-color:#dc8a00}.stats .fatal-stat{border-color:var(--red)}.workspace{display:grid;grid-template-columns:290px minmax(0,1fr);gap:18px;padding:18px;align-items:start}aside{position:sticky;top:16px;max-height:calc(100vh - 32px);overflow:auto;background:#172033;color:#fff;border-radius:10px;padding:12px;box-shadow:0 8px 25px #15203322}.aside-title{padding:8px 9px 13px;color:#b9c6d8;font-size:12px;text-transform:uppercase;letter-spacing:.08em}.file-link{display:flex;align-items:center;justify-content:space-between;gap:9px;color:#eef4ff;text-decoration:none;padding:10px;margin:3px 0;border-radius:7px;border-left:4px solid #dc8a00;background:#202c40}.file-link:hover{background:#2a3952}.file-link.fatal{border-left-color:#ef5b51}.file-name{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.file-count{min-width:25px;text-align:center;padding:1px 6px;border-radius:20px;background:#34435a}.aside-empty{padding:10px;color:#b9c6d8}main{min-width:0}.file-section{scroll-margin-top:16px;margin-bottom:20px;background:var(--panel);border:1px solid var(--line);border-radius:10px;box-shadow:0 5px 18px #15203312;overflow:hidden}.file-header{display:flex;justify-content:space-between;gap:20px;padding:17px 19px;background:#f9fafc;border-bottom:1px solid var(--line)}.file-header>div:first-child{display:flex;align-items:center;gap:10px}.file-header h2{margin:0;font-size:18px}.file-paths{color:var(--muted);font-size:12px;text-align:right;word-break:break-all}.level{display:inline-block;padding:3px 8px;border-radius:20px;font-size:11px;font-weight:700;letter-spacing:.04em}.level.review{color:var(--amber);background:var(--amber-bg)}.level.fatal{color:var(--red);background:var(--red-bg)}.change-card{margin:16px;border:1px solid #ead9a7;border-left:5px solid #dc8a00;border-radius:8px;overflow:hidden;background:#fff}.change-card.fatal{border-color:#f3b7b3;border-left-color:var(--red)}.change-heading{display:grid;grid-template-columns:auto minmax(220px,1fr) auto;align-items:center;gap:12px;padding:11px 13px;background:#fffbef;border-bottom:1px solid #ead9a7}.change-card.fatal .change-heading{background:#fff3f2;border-color:#f3b7b3}.change-number{margin-left:7px;color:var(--muted);font-size:12px}.key-path{font-weight:700;color:#243b64;white-space:normal;word-break:break-word}.change-code{color:var(--muted);font-size:11px}.compare-grid{display:grid;grid-template-columns:1fr 1fr}.value-panel{min-width:0}.value-panel+ .value-panel{border-left:1px solid var(--line)}.value-panel h3{margin:0;padding:9px 13px;font-size:13px;border-bottom:1px solid var(--line)}.value-panel h3 small{font-weight:400;color:var(--muted)}.base-panel h3{background:var(--base)}.override-panel h3{background:var(--override)}pre{margin:0;min-height:64px;padding:14px;white-space:pre-wrap;overflow-wrap:anywhere;font:12px/1.55 Consolas,"Courier New",monospace;background:#fcfdff}.decision{display:flex;gap:15px;padding:10px 13px;background:#f5f8fc;border-top:1px solid var(--line)}.decision strong{min-width:145px}.decision span{color:#34445b}.empty,.empty-state{padding:30px;text-align:center;color:var(--muted)}@media(max-width:900px){.stats{grid-template-columns:repeat(2,1fr)}.workspace{grid-template-columns:1fr}aside{position:static;max-height:none}.file-header{display:block}.file-paths{text-align:left;margin-top:9px}.compare-grid{grid-template-columns:1fr}.value-panel+ .value-panel{border-left:0;border-top:1px solid var(--line)}.change-heading{grid-template-columns:1fr}.decision{display:block}.decision strong{display:block;margin-bottom:4px}}
'''.strip()

    with open(output_html, 'w', encoding='utf-8') as handle:
        handle.write(document)
    with open(output_css, 'w', encoding='utf-8') as handle:
        handle.write(stylesheet)
    print(
        f"✅ Aggregate HTML report created: {output_html} "
        f"(files={len(reports)}, review={review_count}, fatal={fatal_count}, changes={total_review_events})"
    )


def merge_startup_jobs(base_value, override_value, path):
    """
    Keeps the job list and all job definitions from Base, but copies Enabled and
    Interval from matching Override jobs. Override-only jobs are not introduced.
    """
    result = copy.deepcopy(base_value)

    if not isinstance(base_value, dict) or not isinstance(override_value, dict):
        print(f"   ⚠️ STARTUP JOBS: '{path}' is not an object in both files; keeping Base unchanged.")
        return result

    base_jobs_outer_key = find_key_case_insensitive(base_value, 'jobs')
    override_jobs_outer_key = find_key_case_insensitive(override_value, 'jobs')

    if base_jobs_outer_key is None or override_jobs_outer_key is None:
        print(f"   ⚠️ STARTUP JOBS: Missing Jobs value in Base or Override for '{path}'; keeping Base unchanged.")
        return result

    try:
        base_container, base_was_string = parse_embedded_json(base_value[base_jobs_outer_key])
        override_container, _ = parse_embedded_json(override_value[override_jobs_outer_key])
        base_inner_jobs_key, base_jobs = get_jobs_list(base_container)
        _, override_jobs = get_jobs_list(override_container)
    except Exception as e:
        print(f"   ⚠️ STARTUP JOBS: Could not parse '{path}.Jobs': {e}. Keeping Base unchanged.")
        return result

    override_jobs_by_name = {}
    for override_job in override_jobs:
        if not isinstance(override_job, dict):
            continue
        name_key = find_key_case_insensitive(override_job, 'name')
        if name_key is None or not isinstance(override_job[name_key], str):
            continue
        override_jobs_by_name[override_job[name_key].lower()] = override_job

    updated_fields = 0
    matched_jobs = 0

    for base_job in base_jobs:
        if not isinstance(base_job, dict):
            continue

        base_name_key = find_key_case_insensitive(base_job, 'name')
        if base_name_key is None or not isinstance(base_job[base_name_key], str):
            continue

        job_name = base_job[base_name_key]
        override_job = override_jobs_by_name.get(job_name.lower())
        if override_job is None:
            print(f"   🆕 STARTUP JOBS: '{job_name}' is new in Base; keeping Base settings.")
            continue

        matched_jobs += 1
        for field_lower in STARTUP_JOB_OVERRIDE_FIELDS:
            override_field_key = find_key_case_insensitive(override_job, field_lower)
            if override_field_key is None:
                continue

            base_field_key = find_key_case_insensitive(base_job, field_lower)
            destination_key = base_field_key if base_field_key is not None else override_field_key
            old_value = base_job.get(destination_key)
            new_value = override_job[override_field_key]

            if old_value != new_value or base_field_key is None:
                print(f"   🕒 STARTUP JOBS: '{job_name}.{destination_key}' <- Override ({new_value})")
                base_job[destination_key] = copy.deepcopy(new_value)
                updated_fields += 1

    base_container[base_inner_jobs_key] = base_jobs
    if base_was_string:
        result[base_jobs_outer_key] = json.dumps(base_container, ensure_ascii=False, separators=(',', ':'))
    else:
        result[base_jobs_outer_key] = base_container

    print(
        f"   🛡️ STARTUP JOBS: Kept {len(base_jobs)} Base job(s), "
        f"matched {matched_jobs}, updated {updated_fields} operational field(s)."
    )
    return result


def strict_merge(base, override, path="", is_root=True, preserve_extra_keys=False):
    """
    Merges Override into Base with strict structure preservation.

    Exceptions:
      * StartupJobs: Base owns the job list; Override owns Enabled/Interval for
        jobs that exist in both files.
      * Serilog: Override-only dictionary keys are preserved recursively.
      * Kestrel: preserved from Override when missing from the Base root.
    """
    result = copy.deepcopy(base)
    override_map = {k.lower(): k for k in override.keys()}

    for base_key in base.keys():
        key_lower = base_key.lower()
        current_path = f"{path}.{base_key}" if path else base_key

        if is_root and key_lower == 'startupjobs':
            if key_lower in override_map:
                override_key_actual = override_map[key_lower]
                result[base_key] = merge_startup_jobs(
                    base[base_key], override[override_key_actual], current_path
                )
            else:
                print(f"   🛡️ STARTUP JOBS: '{current_path}' is absent from Override; keeping Base unchanged.")
            continue

        if key_lower in override_map:
            override_key_actual = override_map[key_lower]
            base_val = base[base_key]
            ovr_val = override[override_key_actual]

            if isinstance(base_val, dict) and isinstance(ovr_val, dict):
                child_preserves_extras = preserve_extra_keys or (
                    is_root and key_lower in PRESERVE_EXTRA_KEYS_IN_SUBTREE
                )
                result[base_key] = strict_merge(
                    base_val,
                    ovr_val,
                    path=current_path,
                    is_root=False,
                    preserve_extra_keys=child_preserves_extras
                )
            else:
                b_str = str(base_val).strip()
                o_str = str(ovr_val).strip()

                if b_str != o_str:
                    print(f"   📝 Updating '{current_path}':")
                    print(f"       Old: {value_for_output(current_path, base_val)}")
                    print(f"       New: {value_for_output(current_path, ovr_val)}")
                    result[base_key] = copy.deepcopy(ovr_val)
                else:
                    print(f"   🔹 Match '{current_path}': Values identical.")

    base_keys_lower = {k.lower() for k in base.keys()}

    if preserve_extra_keys:
        for override_key in override.keys():
            if override_key.lower() not in base_keys_lower:
                current_path = f"{path}.{override_key}" if path else override_key
                print(f"   ➕ SERILOG: Preserving Override-only key '{current_path}'.")
                result[override_key] = copy.deepcopy(override[override_key])

    elif is_root:
        for override_key in override.keys():
            override_key_lower = override_key.lower()
            if (
                override_key_lower in PRESERVE_FROM_OVERRIDE
                and override_key_lower not in base_keys_lower
            ):
                print(f"   🛡️ EXCEPTION: Preserving '{override_key}' from Override (Missing in Base).")
                result[override_key] = copy.deepcopy(override[override_key])
            elif override_key_lower not in base_keys_lower:
                print(f"   🚫 Ignoring key '{override_key}' (Not found in Base Structure).")

    return result


def load_json_file(file_path):
    real_path = find_file_recursive(file_path)
    if not real_path:
        print(f"❌ Error: Could not find file '{file_path}' anywhere (even with case-insensitive search).")
        return None, None

    try:
        with open(real_path, 'r', encoding='utf-8-sig') as f:
            return json5.load(f), real_path
    except Exception as e:
        print(f"❌ Error parsing JSON5 file ({real_path}): {e}")
        return None, real_path


def write_json_document(file_path, value):
    """Writes JSON through a sibling temporary file so readers never see a partial document."""
    absolute_path = os.path.abspath(file_path)
    os.makedirs(os.path.dirname(absolute_path), exist_ok=True)
    temporary_path = absolute_path + '.tmp'
    with open(temporary_path, 'w', encoding='utf-8') as handle:
        json.dump(value, handle, indent=2, ensure_ascii=False)
    os.replace(temporary_path, absolute_path)


def execute_batch_item(item):
    """Executes one quality-gated merge and always returns a report document."""
    base_file = item.get('baseFile')
    override_file = item.get('overrideFile')
    output_file = item.get('outputFile') or base_file
    report_json = item.get('reportJson')

    if not base_file or not override_file or not report_json:
        raise ValueError('Every batch item requires baseFile, overrideFile, and reportJson.')

    # Per-key merge logging is useful in interactive mode but extremely expensive
    # for dozens of Jenkins files. Batch mode keeps only one concise line per file.
    suppressed_output = io.StringIO()
    with contextlib.redirect_stdout(suppressed_output):
        base_data, base_real_path = load_json_file(base_file)
        override_data, override_real_path = load_json_file(override_file)

        if base_data is None or override_data is None:
            events = []
            if base_data is None:
                add_event(
                    events, 'FATAL', 'BASE_LOAD_FAILED', '$',
                    f"Base file could not be found or parsed: {base_file}"
                )
            if override_data is None:
                add_event(
                    events, 'FATAL', 'OVERRIDE_LOAD_FAILED', '$',
                    f"Override file could not be found or parsed: {override_file}"
                )
            report = create_quality_report(
                None, None, base_real_path or base_file,
                override_real_path or override_file, initial_events=events
            )
            write_json_document(report_json, report)
            return report

        if not isinstance(base_data, dict) or not isinstance(override_data, dict):
            events = []
            add_event(
                events, 'FATAL', 'INVALID_ROOT_TYPE', '$',
                'Root JSON elements must be objects.', base_data, override_data
            )
            report = create_quality_report(
                None, None, base_real_path, override_real_path, initial_events=events
            )
            write_json_document(report_json, report)
            return report

        report = create_quality_report(
            base_data, override_data, base_real_path, override_real_path
        )
        if report['status'] == 'FATAL':
            write_json_document(report_json, report)
            return report

        result_data = strict_merge(base_data, override_data, is_root=True)
        output_json = json.dumps(result_data, indent=4, ensure_ascii=False)
        output_absolute = os.path.abspath(output_file)
        os.makedirs(os.path.dirname(output_absolute), exist_ok=True)
        temporary_output = output_absolute + '.merge-tmp'
        with open(temporary_output, 'w', encoding='utf-8') as handle:
            handle.write(output_json)
        os.replace(temporary_output, output_absolute)

        report['candidateSha256'] = hashlib.sha256(output_json.encode('utf-8')).hexdigest()
        write_json_document(report_json, report)
        return report


def run_batch_manifest(manifest_path, summary_path=None):
    with open(manifest_path, 'r', encoding='utf-8-sig') as handle:
        manifest = json.load(handle)

    items = manifest.get('items') if isinstance(manifest, dict) else None
    if not isinstance(items, list) or not items:
        raise ValueError('Batch manifest must contain a non-empty items array.')

    results = []
    overall_status = 'SAFE'
    for index, item in enumerate(items, start=1):
        try:
            report = execute_batch_item(item)
        except Exception as exc:
            base_file = item.get('baseFile') if isinstance(item, dict) else '<invalid item>'
            override_file = item.get('overrideFile') if isinstance(item, dict) else '<invalid item>'
            report_json = item.get('reportJson') if isinstance(item, dict) else None
            events = []
            add_event(
                events, 'FATAL', 'BATCH_ITEM_FAILED', '$',
                f"Unexpected batch merge failure: {exc}"
            )
            report = create_quality_report(
                None, None, base_file, override_file, initial_events=events
            )
            if report_json:
                write_json_document(report_json, report)

        status = report['status']
        if SEVERITY_RANK[status] > SEVERITY_RANK[overall_status]:
            overall_status = status
        results.append({
            'id': item.get('id') if isinstance(item, dict) else None,
            'status': status,
            'baseFile': report.get('baseFile'),
            'overrideFile': report.get('overrideFile'),
            'reportJson': item.get('reportJson') if isinstance(item, dict) else None,
            'counts': report.get('counts'),
            'events': report.get('events', []),
        })
        print(
            f"[{index}/{len(items)}] {status}: "
            f"{os.path.basename(str(report.get('baseFile') or '<unknown>'))}"
        )

    summary = {
        'schemaVersion': 1,
        'generatedAtUtc': datetime.now(timezone.utc).isoformat(),
        'status': overall_status,
        'counts': {
            level: sum(1 for item in results if item['status'] == level)
            for level in ('SAFE', 'REVIEW', 'FATAL')
        },
        'items': results,
    }
    if summary_path:
        write_json_document(summary_path, summary)

    print(
        f"🧭 Batch Quality Gate: {overall_status} "
        f"(files={len(results)}, safe={summary['counts']['SAFE']}, "
        f"review={summary['counts']['REVIEW']}, fatal={summary['counts']['FATAL']})"
    )
    return QUALITY_GATE_EXIT_CODES[overall_status]


def main():
    parser = argparse.ArgumentParser(description="Merges JSON files (Smart Case-Insensitive Search & Strict Mode).")
    parser.add_argument('base_file', nargs='?', help="Path to base JSON.")
    parser.add_argument('override_file', nargs='?', help="Path to override JSON.")
    parser.add_argument('-o', '--output', help="Output file.")
    parser.add_argument('--inplace', action='store_true', help="Overwrite base.")
    parser.add_argument(
        '--quality-gate', action='store_true',
        help="Analyze risk, redact sensitive values, and return 0=SAFE, 2=REVIEW, 1=FATAL."
    )
    parser.add_argument('--report-json', help="Write the quality-gate JSON report to this path.")
    parser.add_argument('--report-html', help="Write the quality-gate HTML report to this path.")
    parser.add_argument('--batch-manifest', help="Merge all files listed in one batch manifest using one Python process.")
    parser.add_argument('--batch-summary', help="Write the batch status summary to this path.")
    parser.add_argument('--aggregate-report-dir', help="Build a visual aggregate report from JSON reports in this directory.")
    parser.add_argument('--aggregate-output', help="Aggregate HTML output path (defaults to <report-dir>/index.html).")
    parser.add_argument('--aggregate-css-output', help="Aggregate CSS output path (defaults to <report-dir>/config-review.css).")
    parser.add_argument('--aggregate-project', default='Unknown project', help="Project label for the aggregate report.")
    parser.add_argument('--aggregate-environment', default='Unknown environment', help="Environment label for the aggregate report.")
    parser.add_argument('--aggregate-build', default='Unknown build', help="Build label for the aggregate report.")

    args = parser.parse_args()

    if args.batch_manifest:
        try:
            sys.exit(run_batch_manifest(args.batch_manifest, args.batch_summary))
        except Exception as exc:
            print(f"❌ Batch merge failed: {exc}")
            sys.exit(1)

    if args.aggregate_report_dir:
        aggregate_output = args.aggregate_output or os.path.join(args.aggregate_report_dir, 'index.html')
        aggregate_css_output = args.aggregate_css_output or os.path.join(args.aggregate_report_dir, 'config-review.css')
        try:
            write_aggregate_quality_report(
                args.aggregate_report_dir,
                aggregate_output,
                aggregate_css_output,
                args.aggregate_project,
                args.aggregate_environment,
                args.aggregate_build
            )
        except Exception as exc:
            print(f"❌ Error creating aggregate HTML report: {exc}")
            sys.exit(1)
        sys.exit(0)

    if not args.base_file or not args.override_file:
        parser.error('base_file and override_file are required unless batch or aggregate mode is used.')

    base_data, base_real_path = load_json_file(args.base_file)
    override_data, override_real_path = load_json_file(args.override_file)

    if base_data is None or override_data is None:
        if args.quality_gate:
            events = []
            if base_data is None:
                add_event(
                    events, 'FATAL', 'BASE_LOAD_FAILED', '$',
                    f"Base file could not be found or parsed: {args.base_file}"
                )
            if override_data is None:
                add_event(
                    events, 'FATAL', 'OVERRIDE_LOAD_FAILED', '$',
                    f"Override file could not be found or parsed: {args.override_file}"
                )
            report = create_quality_report(
                None, None, base_real_path or args.base_file,
                override_real_path or args.override_file, initial_events=events
            )
            write_quality_reports(report, args.report_json, args.report_html)
            print("❌ Quality Gate: FATAL - configuration could not be loaded.")
            sys.exit(QUALITY_GATE_EXIT_CODES['FATAL'])

        if base_data is None:
            print(f"⚠️ Warning: Base file '{args.base_file}' not found. Skipping merge.")
            sys.exit(0)
        print(f"❌ Error: Override file '{args.override_file}' could not be loaded.")
        sys.exit(1)

    if not isinstance(base_data, dict) or not isinstance(override_data, dict):
        print("❌ Error: Root JSON elements must be objects.")
        if args.quality_gate:
            events = []
            add_event(
                events, 'FATAL', 'INVALID_ROOT_TYPE', '$',
                'Root JSON elements must be objects.', base_data, override_data
            )
            report = create_quality_report(
                None, None, base_real_path, override_real_path, initial_events=events
            )
            write_quality_reports(report, args.report_json, args.report_html)
        sys.exit(1)

    pre_merge_report = None
    if args.quality_gate:
        pre_merge_report = create_quality_report(
            base_data, override_data, base_real_path, override_real_path
        )
        if pre_merge_report['status'] == 'FATAL':
            write_quality_reports(pre_merge_report, args.report_json, args.report_html)
            print("❌ Quality Gate: FATAL - merge was not applied.")
            sys.exit(QUALITY_GATE_EXIT_CODES['FATAL'])

    print(f"🔄 Merging '{override_real_path}' into '{base_real_path}' (Strict Mode)...")
    result_data = strict_merge(base_data, override_data, is_root=True)
    output_json = json.dumps(result_data, indent=4, ensure_ascii=False)

    if args.output:
        output_path = args.output
    elif args.inplace:
        output_path = base_real_path
    else:
        output_path = "merged_output.json"

    try:
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(output_json)
        print(f"✅ Operation successful. Result saved to '{output_path}'.")
    except IOError as e:
        print(f"❌ Error writing to output file '{output_path}': {e}")
        sys.exit(1)

    if args.quality_gate:
        candidate_sha256 = hashlib.sha256(output_json.encode('utf-8')).hexdigest()
        pre_merge_report['candidateSha256'] = candidate_sha256
        write_quality_reports(pre_merge_report, args.report_json, args.report_html)
        status = pre_merge_report['status']
        print(
            f"🧭 Quality Gate: {status} "
            f"(SAFE={pre_merge_report['counts']['SAFE']}, "
            f"REVIEW={pre_merge_report['counts']['REVIEW']}, "
            f"FATAL={pre_merge_report['counts']['FATAL']})"
        )
        sys.exit(QUALITY_GATE_EXIT_CODES[status])


if __name__ == "__main__":
    main()
