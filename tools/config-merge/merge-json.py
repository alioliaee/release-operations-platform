import json
import argparse
import sys
import io
import copy
import os
import re
import hmac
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

REDACTED = '[REDACTED]'

# Optional key for comparing secret values between builds without revealing
# them. When set (environment variable CONFIG_REVIEW_SECRET_KEY), a secret is
# shown as "[REDACTED <12 hex HMAC>]", so a changed secret is visible as changed.
_SECRET_KEY = None

# Credentials embedded in otherwise ordinary strings.
_URL_USERINFO = re.compile(r'(?i)\b([a-z][a-z0-9+.-]*://)([^/@\s:]+):([^/@\s]+)@')
_INLINE_SECRET = re.compile(
    r'(?i)\b(password|pwd|secret|token|api[-_]?key|access[-_]?key|client[-_]?secret)(\s*=\s*)([^;]*)'
)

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


def join_path(path, key):
    return f"{path}.{key}" if path and path != '$' else str(key)


def is_sensitive_path(path):
    # Only key names count; list positions and job names in brackets do not.
    normalized = re.sub(r'\[[^\]]*\]', '.', path or '').lower()
    return any(marker in normalized for marker in SENSITIVE_PATH_MARKERS)


def secret_marker(value):
    """Replaces a secret. Empty values stay visible; they reveal nothing."""
    if value is None or value == '':
        return value
    if not _SECRET_KEY:
        return REDACTED
    material = json.dumps(value, ensure_ascii=False, sort_keys=True).encode('utf-8')
    tag = hmac.new(_SECRET_KEY, material, hashlib.sha256).hexdigest()[:12]
    return f"{REDACTED[:-1]} {tag}]"


def redact_text(text):
    text = _URL_USERINFO.sub(lambda m: f"{m.group(1)}{m.group(2)}:{REDACTED}@", text)
    return _INLINE_SECRET.sub(lambda m: f"{m.group(1)}{m.group(2)}{REDACTED}", text)


def redact_value(path, value):
    """Returns a copy of value with every secret replaced, at any depth."""
    if is_sensitive_path(path):
        return secret_marker(value)
    if isinstance(value, dict):
        return {key: redact_value(join_path(path, key), child) for key, child in value.items()}
    if isinstance(value, list):
        return [redact_value(f"{path}[{index}]", child) for index, child in enumerate(value)]
    if isinstance(value, str):
        return redact_text(value)
    return value


def value_for_output(path, value):
    """Returns a report/log-safe representation with bounded output size."""
    safe_value = redact_value(path, value)
    if isinstance(safe_value, str) and safe_value.startswith(REDACTED[:-1]) and is_sensitive_path(path):
        return safe_value
    try:
        rendered = json.dumps(safe_value, ensure_ascii=False, sort_keys=True)
    except Exception:
        rendered = redact_text(str(safe_value))
    if len(rendered) > 1000:
        rendered = rendered[:997] + '...'
    return rendered


def shape_for_output(value):
    """Describes a value without showing it (used for environment-only keys)."""
    if isinstance(value, dict):
        names = ', '.join(sorted(value.keys(), key=str.lower))
        return f"<object with keys: {names}>" if names else '<empty object>'
    if isinstance(value, list):
        return f"<array with {len(value)} item(s)>"
    return f"<{json_type(value)} value hidden>"


def canonical(value):
    """Type-aware equality: 1, 1.0, true and "1" are all different values."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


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


_NOT_GIVEN = object()


def add_event(events, severity, code, path, message, base_value=_NOT_GIVEN, override_value=_NOT_GIVEN,
              override_display=None):
    event = {
        'severity': severity,
        'code': code,
        'path': path or '$',
        'message': message,
    }
    if base_value is not _NOT_GIVEN:
        event['base'] = value_for_output(path, base_value)
    if override_display is not None:
        event['override'] = override_display
    elif override_value is not _NOT_GIVEN:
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
            if base_field is None or canonical(base_field_value) != canonical(override_field_value):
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
            if (
                field_lower not in base_fields
                or canonical(base_job[base_fields[field_lower]]) != canonical(override_job[override_actual])
            ):
                add_event(
                    events, 'REVIEW', 'IGNORED_STARTUP_JOB_FIELD',
                    f"{override_job_path}.{override_actual}",
                    f"Override field '{override_actual}' for job '{name}' is not an operational field and will be ignored.",
                    base_job.get(base_fields.get(field_lower)) if field_lower in base_fields else _NOT_GIVEN,
                    override_display=shape_for_output(override_job[override_actual])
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
        if base_value is None and override_value is not None:
            add_event(
                events, 'SAFE', 'VALUE_SET', current_path,
                'The new build leaves this value empty (null); the environment value will be used.',
                base_value, override_value
            )
        elif override_value is None and base_value is not None:
            add_event(
                events, 'REVIEW', 'VALUE_CLEARED', current_path,
                'The environment sets this value to null; the final value will be null.',
                base_value, override_value
            )
        elif base_type != override_type:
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
            if canonical(base_value) != canonical(override_value):
                add_event(
                    events, 'REVIEW', 'ARRAY_REPLACED', current_path,
                    'Array differs and will be replaced completely by Override.',
                    base_value, override_value
                )
        elif canonical(base_value) != canonical(override_value):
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
                override_display=shape_for_output(override[override_key])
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
        override_jobs_by_name[override_job[name_key].strip().lower()] = override_job

    updated_fields = 0
    matched_jobs = 0

    for base_job in base_jobs:
        if not isinstance(base_job, dict):
            continue

        base_name_key = find_key_case_insensitive(base_job, 'name')
        if base_name_key is None or not isinstance(base_job[base_name_key], str):
            continue

        job_name = base_job[base_name_key]
        override_job = override_jobs_by_name.get(job_name.strip().lower())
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

            if base_field_key is None or canonical(old_value) != canonical(new_value):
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
                if canonical(base_val) != canonical(ovr_val):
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


# ---------------------------------------------------------
# GATE MODE (one call per build; used by Jenkins)
# ---------------------------------------------------------
# Jenkins writes a small request file and runs:
#   python merge-json.py --gate config-gate-request.json
# This mode matches environment files to build files, merges them, compares
# the result with the last approved build of the same project/environment,
# applies the rules files, and writes one report page plus a summary that
# Jenkins reads. Exit code 0 means the summary was written (read its status);
# 1 means the tool itself failed.

GATE_SCHEMA_VERSION = 1
STATE_SCHEMA_VERSION = 1
RULES_SCHEMA_VERSION = 1
SNAPSHOT_FILE_PATTERN = re.compile(r'(?i)^appsettings(\..+)?\.json$')

PLAIN_TITLES = {
    'BASE_ONLY_KEY': 'Key exists only in the new build',
    'IGNORED_OVERRIDE_KEY': 'Environment key is not in the new build',
    'ARRAY_REPLACED': 'List replaced by the environment',
    'VALUE_CLEARED': 'Environment clears a value',
    'NEW_STARTUP_JOB': 'New startup job',
    'REMOVED_STARTUP_JOB': 'Startup job removed from the new build',
    'MISSING_STARTUP_JOB_RUNTIME_VALUE': 'Startup job setting missing in the environment',
    'IGNORED_STARTUP_JOB_FIELD': 'Startup job field ignored',
    'STARTUP_JOBS_MISSING_CONTAINER': 'StartupJobs has no Jobs value',
    'CONFIG_DIRECTORY_MISSING': 'Environment folder missing',
    'NO_OVERRIDE_FILES': 'No environment files',
    'NO_BASE_FILE_MATCH': 'Environment file has no build file',
    'AMBIGUOUS_FILENAME_MATCH': 'Environment file matches several build files',
    'MULTIPLE_OVERRIDE_FILES': 'Several environment files for one build file',
    'TYPE_CHANGED': 'Value type differs',
    'DUPLICATE_CASE_INSENSITIVE_KEY': 'Duplicate key (differs only by case)',
    'BASE_LOAD_FAILED': 'Build file cannot be read',
    'OVERRIDE_LOAD_FAILED': 'Environment file cannot be read',
    'INVALID_ROOT_TYPE': 'File is not a JSON object',
    'RULE_VIOLATION': 'Rule check failed',
    'RULES_INVALID': 'Rules file is invalid',
}

FINAL_FROM_BASE = {
    'BASE_ONLY_KEY', 'NEW_STARTUP_JOB', 'MISSING_STARTUP_JOB_RUNTIME_VALUE', 'IGNORED_STARTUP_JOB_FIELD',
}
FINAL_FROM_OVERRIDE = {'ARRAY_REPLACED', 'VALUE_CLEARED'}
FINAL_TEXT = {
    'IGNORED_OVERRIDE_KEY': '(left out of the final file)',
    'REMOVED_STARTUP_JOB': '(job not included)',
    'STARTUP_JOBS_MISSING_CONTAINER': "(new build's StartupJobs kept)",
    'CONFIG_DIRECTORY_MISSING': '(new build files used unchanged)',
    'NO_OVERRIDE_FILES': '(new build files used unchanged)',
    'NO_BASE_FILE_MATCH': '(environment file not used)',
}


def plain_explanation(code, message):
    extra = {
        'VALUE_CLEARED': 'The final value will be null.',
        'CONFIG_DIRECTORY_MISSING': 'All build configuration files are used unchanged.',
        'NO_OVERRIDE_FILES': 'All build configuration files are used unchanged.',
        'NO_BASE_FILE_MATCH': 'This environment file is not used.',
        'AMBIGUOUS_FILENAME_MATCH': 'Put the environment file at the same relative path as the build file it belongs to.',
        'MULTIPLE_OVERRIDE_FILES': 'Keep exactly one environment file per build file.',
    }
    if code in extra:
        return extra[code]
    return aggregate_final_behavior(code, message)


def load_json_exact(path):
    """Loads one JSON/JSON5 file from an exact path. Returns (data, error)."""
    try:
        with open(path, 'r', encoding='utf-8-sig') as handle:
            return json5.load(handle), None
    except Exception as exc:
        return None, str(exc)


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def relative_posix(path, root):
    return os.path.relpath(path, root).replace('\\', '/')


def list_json_files(root):
    found = []
    for current, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in ('.git', 'node_modules', '__pycache__'))
        for name in sorted(files):
            if name.lower().endswith('.json'):
                found.append(os.path.join(current, name))
    return found


def resolve_relative_ci(root, relative):
    """Finds root/relative, matching every path segment case-insensitively."""
    current = root
    for segment in relative.split('/'):
        if not os.path.isdir(current):
            return None
        wanted = segment.lower()
        match = None
        for entry in sorted(os.listdir(current)):
            if entry.lower() == wanted:
                match = entry
                break
        if match is None:
            return None
        current = os.path.join(current, match)
    return current if os.path.isfile(current) else None


def _list_names(items):
    """Returns ['Name=a', ...] when every item is an object with a unique Name."""
    names = []
    for item in items:
        if not isinstance(item, dict):
            return None
        key = find_key_case_insensitive(item, 'name')
        if key is None or not isinstance(item[key], str) or not item[key].strip():
            return None
        names.append(item[key].strip())
    if len({name.lower() for name in names}) != len(names):
        return None
    return [f"Name={name}" for name in names]


def flatten_leaves(document):
    """Returns [(path, value)] for every leaf. Lists of named objects use
    [Name=x] instead of a position, and embedded StartupJobs JSON is expanded,
    so a diff names the job that changed."""
    leaves = []

    def walk(value, path, in_startup_jobs):
        if isinstance(value, dict):
            if not value:
                leaves.append((path or '$', {}))
                return
            for key, child in value.items():
                walk(child, join_path(path, key), in_startup_jobs or (not path and key.lower() == 'startupjobs'))
        elif isinstance(value, list):
            if not value:
                leaves.append((path or '$', []))
                return
            names = _list_names(value)
            for index, child in enumerate(value):
                segment = f"[{names[index]}]" if names else f"[{index}]"
                walk(child, f"{path}{segment}", in_startup_jobs)
        elif isinstance(value, str) and in_startup_jobs and value.strip()[:1] in ('{', '['):
            try:
                parsed = json5.loads(value)
            except Exception:
                leaves.append((path, value))
                return
            walk(parsed, path, in_startup_jobs)
        else:
            leaves.append((path or '$', value))

    walk(document, '', False)
    return leaves


def render_leaf(path, value):
    return value_for_output(path, value)


def _glob_regex(pattern):
    """'*' matches anything (dots included); everything else is literal; case-insensitive."""
    parts = [re.escape(part) for part in pattern.split('*')]
    return re.compile('^' + '.*'.join(parts) + '$', re.IGNORECASE)


def load_rules(rule_files):
    """Returns (rules, problems). Missing files are fine; invalid ones are problems."""
    rules = []
    problems = []
    for rule_file in rule_files or []:
        if not rule_file or not os.path.isfile(rule_file):
            continue
        data, error = load_json_exact(rule_file)
        if error is not None:
            problems.append((rule_file, f"cannot be read: {error}"))
            continue
        if not isinstance(data, dict) or data.get('schemaVersion') != RULES_SCHEMA_VERSION or not isinstance(data.get('rules'), list):
            problems.append((rule_file, 'must be an object with "schemaVersion": 1 and a "rules" array'))
            continue
        for index, raw in enumerate(data['rules']):
            where = f"rules[{index}]"
            if not isinstance(raw, dict):
                problems.append((rule_file, f"{where} must be an object"))
                continue
            unknown = set(raw) - {'id', 'message', 'severity', 'environments', 'files', 'paths', 'forbid', 'requireNonEmpty'}
            rule_id = raw.get('id')
            severity = raw.get('severity', 'REVIEW')
            paths = raw.get('paths')
            forbid = raw.get('forbid')
            require = raw.get('requireNonEmpty', False)
            error = None
            if unknown:
                error = f"unknown field(s): {', '.join(sorted(unknown))}"
            elif not isinstance(rule_id, str) or not re.fullmatch(r'[A-Za-z0-9._-]{1,80}', rule_id):
                error = 'id must be 1-80 characters of letters, digits, dot, dash or underscore'
            elif severity not in ('REVIEW', 'FATAL'):
                error = 'severity must be REVIEW or FATAL'
            elif not isinstance(paths, list) or not paths or not all(isinstance(p, str) and p for p in paths):
                error = 'paths must be a non-empty list of key-path patterns'
            elif (forbid is None) == (not require):
                error = 'use exactly one of "forbid" (a regular expression) or "requireNonEmpty": true'
            elif require is not False and require is not True:
                error = 'requireNonEmpty must be true or false'
            compiled = None
            if error is None and forbid is not None:
                try:
                    compiled = re.compile(forbid)
                except (re.error, TypeError) as exc:
                    error = f"forbid is not a valid regular expression: {exc}"
            for list_field in ('environments', 'files'):
                if error is None and raw.get(list_field) is not None:
                    value = raw[list_field]
                    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
                        error = f"{list_field} must be a list of names"
            if error is not None:
                problems.append((rule_file, f"{where} ({rule_id or 'no id'}): {error}"))
                continue
            rules.append({
                'id': rule_id,
                'message': str(raw.get('message') or ''),
                'severity': severity,
                'environments': [v.lower() for v in raw.get('environments') or []],
                'files': [_glob_regex(v) for v in raw.get('files') or []],
                'filePatterns': list(raw.get('files') or []),
                'paths': [_glob_regex(v) for v in paths],
                'pathPatterns': list(paths),
                'forbid': compiled,
                'requireNonEmpty': bool(require),
                'source': rule_file,
            })
    return rules, problems


def _scalar_text(value):
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


def evaluate_rules(rules, snapshot_raw, target_folders):
    """snapshot_raw: {file key: [(path, value)]}; target_folders: {label: config folder}.
    Returns (violations, results) where results summarise each rule."""
    violations = []
    results = []
    for rule in rules:
        checked_files = 0
        rule_violations = 0
        for file_key, leaves in snapshot_raw.items():
            label, _, relative = file_key.partition('/')
            folder = (target_folders.get(label) or '').lower()
            if rule['environments'] and folder not in rule['environments']:
                continue
            if rule['files'] and not any(regex.match(relative) for regex in rule['files']):
                continue
            checked_files += 1
            if rule['forbid'] is not None:
                for path, value in leaves:
                    if not any(regex.match(path) for regex in rule['paths']):
                        continue
                    if isinstance(value, (dict, list)) or value is None:
                        continue
                    if rule['forbid'].search(_scalar_text(value)):
                        rule_violations += 1
                        violations.append((rule, file_key, path, value))
            else:
                for pattern, regex in zip(rule['pathPatterns'], rule['paths']):
                    matching = [(path, value) for path, value in leaves if regex.match(path)]
                    if not any(value not in (None, '', [], {}) for _, value in matching):
                        rule_violations += 1
                        violations.append((rule, file_key, pattern, None))
        results.append({
            'id': rule['id'],
            'severity': rule['severity'],
            'message': rule['message'],
            'checkedFiles': checked_files,
            'violations': rule_violations,
            'source': rule['source'],
        })
    return violations, results


def fingerprint(*parts):
    material = json.dumps([str(part) for part in parts], ensure_ascii=False)
    return hashlib.sha256(material.encode('utf-8')).hexdigest()[:20]


def make_finding(target, file_key, override_key, event):
    code = event.get('code', 'CHANGE')
    base_text = event.get('base')
    override_text = event.get('override')
    if code in FINAL_FROM_BASE:
        final_text = base_text
    elif code in FINAL_FROM_OVERRIDE:
        final_text = override_text
    elif event.get('severity') == 'FATAL':
        final_text = '(build stops)'
    else:
        final_text = FINAL_TEXT.get(code)
    return {
        'target': target,
        'file': file_key,
        'overrideFile': override_key,
        'severity': event.get('severity', 'REVIEW'),
        'code': code,
        'title': PLAIN_TITLES.get(code, code.replace('_', ' ').capitalize()),
        'path': event.get('path', '$'),
        'message': event.get('message', ''),
        'explanation': plain_explanation(code, event.get('message')),
        'base': base_text,
        'override': override_text,
        'final': final_text,
        'ruleId': event.get('ruleId'),
        'fingerprint': fingerprint(
            file_key, override_key or '', code, event.get('path', '$'),
            base_text if base_text is not None else '', override_text if override_text is not None else '',
            event.get('ruleId') or '',
        ),
    }


def load_previous_state(path, project, environment):
    """Returns (state, note). A state from another project/environment is ignored."""
    if not path:
        return None, 'No earlier approved build was found, so every finding is shown as new.'
    if not os.path.isfile(path):
        return None, f"Previous state file not found: {path}. Every finding is shown as new."
    try:
        with open(path, 'r', encoding='utf-8-sig') as handle:
            state = json.load(handle)
    except Exception as exc:
        return None, f"Previous state could not be read ({exc}). Every finding is shown as new."
    if not isinstance(state, dict) or state.get('schemaVersion') != STATE_SCHEMA_VERSION:
        return None, 'Previous state has an unknown format. Every finding is shown as new.'
    if str(state.get('project', '')).lower() != project.lower() or \
            str(state.get('environment', '')).lower() != environment.lower():
        return None, (
            f"The earlier build was for {state.get('project')} / {state.get('environment')}, not "
            f"{project} / {environment}. Every finding is shown as new."
        )
    if not isinstance(state.get('acceptedFindings'), list) or not isinstance(state.get('snapshot'), dict):
        return None, 'Previous state is incomplete. Every finding is shown as new.'
    return state, None


def diff_snapshots(previous, current):
    """Returns [{file, path, change, before, after}] sorted by file and path."""
    changes = []
    for file_key in sorted(set(previous) | set(current), key=str.lower):
        before = previous.get(file_key)
        after = current.get(file_key)
        if before is None:
            changes.append({'file': file_key, 'path': '(whole file)', 'change': 'file added', 'before': None, 'after': None})
            continue
        if after is None:
            changes.append({'file': file_key, 'path': '(whole file)', 'change': 'file removed', 'before': None, 'after': None})
            continue
        for path in sorted(set(before) | set(after), key=str.lower):
            if path not in before:
                changes.append({'file': file_key, 'path': path, 'change': 'added', 'before': None, 'after': after[path]})
            elif path not in after:
                changes.append({'file': file_key, 'path': path, 'change': 'removed', 'before': before[path], 'after': None})
            elif before[path] != after[path]:
                changes.append({'file': file_key, 'path': path, 'change': 'changed', 'before': before[path], 'after': after[path]})
    return changes


def _gate_target(target, all_findings, snapshot_raw, files_info):
    label = str(target.get('label') or 'Deployment')
    publish_dir = os.path.abspath(str(target['publishDir']))
    config_dir = os.path.abspath(str(target['configDir']))
    folder = str(target.get('configFolder') or os.path.basename(config_dir))

    def add(file_key, override_key, severity, code, path, message, **values):
        events = []
        add_event(events, severity, code, path, message, **values)
        all_findings.append(make_finding(label, file_key, override_key, events[0]))

    if not os.path.isdir(publish_dir):
        add(f"{label}/", None, 'FATAL', 'BASE_LOAD_FAILED', '$', f"Build output folder does not exist: {publish_dir}")
        return

    merged_targets = {}
    if not os.path.isdir(config_dir):
        add(f"{label}/", None, 'REVIEW', 'CONFIG_DIRECTORY_MISSING', '$',
            f"Environment configuration folder was not found: configs/.../{folder}")
    else:
        overrides = [path for path in list_json_files(config_dir)
                     if not os.path.basename(path).lower().startswith('config-rules')]
        if not overrides:
            add(f"{label}/", None, 'REVIEW', 'NO_OVERRIDE_FILES', '$',
                f"No environment JSON files were found under {folder}.")
        base_files = list_json_files(publish_dir)
        by_name = {}
        for path in base_files:
            by_name.setdefault(os.path.basename(path).lower(), []).append(path)

        for override_path in overrides:
            override_rel = relative_posix(override_path, config_dir)
            override_key = f"{folder}/{override_rel}"
            base_path = resolve_relative_ci(publish_dir, override_rel)
            match_method = 'path'
            if base_path is None:
                candidates = by_name.get(os.path.basename(override_path).lower(), [])
                if not candidates:
                    add(f"{label}/{override_rel}", override_key, 'REVIEW', 'NO_BASE_FILE_MATCH', '$',
                        'No build file has this name, so this environment file is not used.')
                    continue
                if len(candidates) > 1:
                    names = ', '.join(relative_posix(c, publish_dir) for c in candidates)
                    add(f"{label}/{override_rel}", override_key, 'FATAL', 'AMBIGUOUS_FILENAME_MATCH', '$',
                        f"This environment file matches several build files ({names}). Move it to the same "
                        f"relative path as the one build file it belongs to.")
                    continue
                base_path = candidates[0]
                match_method = 'file name'
            base_rel = relative_posix(base_path, publish_dir)
            file_key = f"{label}/{base_rel}"
            if file_key in merged_targets:
                add(file_key, override_key, 'FATAL', 'MULTIPLE_OVERRIDE_FILES', '$',
                    f"Both {merged_targets[file_key]['override']} and {override_key} target this build file.")
                continue
            merged_targets[file_key] = {'path': base_path, 'override': override_key, 'match': match_method}

        for file_key, item in merged_targets.items():
            base_data, base_error = load_json_exact(item['path'])
            override_data, override_error = load_json_exact(
                os.path.join(config_dir, item['override'].split('/', 1)[1].replace('/', os.sep)))
            if base_error or override_error:
                if base_error:
                    add(file_key, item['override'], 'FATAL', 'BASE_LOAD_FAILED', '$', f"Build file cannot be parsed: {base_error}")
                if override_error:
                    add(file_key, item['override'], 'FATAL', 'OVERRIDE_LOAD_FAILED', '$', f"Environment file cannot be parsed: {override_error}")
                item['status'] = 'FATAL'
                continue
            if not isinstance(base_data, dict) or not isinstance(override_data, dict):
                add(file_key, item['override'], 'FATAL', 'INVALID_ROOT_TYPE', '$', 'Both files must contain a JSON object.')
                item['status'] = 'FATAL'
                continue
            report = create_quality_report(base_data, override_data, item['path'], item['override'])
            for event in report['events']:
                if event['severity'] in ('REVIEW', 'FATAL'):
                    all_findings.append(make_finding(label, file_key, item['override'], event))
            item['status'] = report['status']
            item['counts'] = report['counts']
            if report['status'] == 'FATAL':
                continue
            with contextlib.redirect_stdout(io.StringIO()):
                merged = strict_merge(base_data, override_data, is_root=True)
            output_json = json.dumps(merged, indent=4, ensure_ascii=False)
            temporary = item['path'] + '.merge-tmp'
            with open(temporary, 'w', encoding='utf-8') as handle:
                handle.write(output_json)
            os.replace(temporary, item['path'])

    # Snapshot: every merged file plus every appsettings*.json of the build.
    snapshot_paths = {key: item['path'] for key, item in merged_targets.items()}
    for path in list_json_files(publish_dir):
        if SNAPSHOT_FILE_PATTERN.match(os.path.basename(path)):
            snapshot_paths.setdefault(f"{label}/{relative_posix(path, publish_dir)}", path)
    for file_key, path in sorted(snapshot_paths.items()):
        data, error = load_json_exact(path)
        item = merged_targets.get(file_key, {})
        files_info.append({
            'file': file_key,
            'override': item.get('override'),
            'match': item.get('match', 'not overridden'),
            'status': item.get('status', 'SAFE'),
            'sha256': file_sha256(path),
        })
        if error is None:
            snapshot_raw[file_key] = flatten_leaves(data)


def run_gate(request_path):
    global _SECRET_KEY
    with open(request_path, 'r', encoding='utf-8-sig') as handle:
        request = json.load(handle)
    if not isinstance(request, dict) or request.get('schemaVersion') != GATE_SCHEMA_VERSION:
        raise ValueError('Gate request must be an object with "schemaVersion": 1.')
    targets = request.get('targets')
    if not isinstance(targets, list) or not targets:
        raise ValueError('Gate request must contain a non-empty "targets" array.')
    for required in ('project', 'environment', 'reportDir', 'stateOut'):
        if not request.get(required):
            raise ValueError(f'Gate request is missing "{required}".')

    secret_key = os.environ.get(str(request.get('secretKeyEnv') or 'CONFIG_REVIEW_SECRET_KEY'), '')
    _SECRET_KEY = secret_key.encode('utf-8') if secret_key else None

    project = str(request['project'])
    environment = str(request['environment'])
    report_dir = os.path.abspath(str(request['reportDir']))
    os.makedirs(report_dir, exist_ok=True)

    findings = []
    snapshot_raw = {}
    files_info = []
    for target in targets:
        _gate_target(target, findings, snapshot_raw, files_info)

    rules, rule_problems = load_rules(request.get('rulesFiles') or [])
    for rule_file, problem in rule_problems:
        events = []
        add_event(events, 'FATAL', 'RULES_INVALID', '$', f"{os.path.basename(rule_file)}: {problem}")
        findings.append(make_finding('rules', os.path.basename(rule_file), None, events[0]))
    target_folders = {
        str(t.get('label') or 'Deployment'): str(t.get('configFolder') or os.path.basename(str(t['configDir'])))
        for t in targets
    }
    violations, rule_results = evaluate_rules(rules, snapshot_raw, target_folders)
    for rule, file_key, path, value in violations:
        message = rule['message'] or f"Rule {rule['id']} failed."
        if rule['requireNonEmpty']:
            message = f"{message} Required key is missing or empty."
        events = []
        add_event(events, rule['severity'], 'RULE_VIOLATION', path, message,
                  **({} if rule['requireNonEmpty'] else {'override_value': value}))
        events[0]['ruleId'] = rule['id']
        finding = make_finding(file_key.split('/', 1)[0], file_key, None, events[0])
        finding['title'] = f"Rule {rule['id']}"
        finding['explanation'] = rule['message'] or 'A configured rule failed.'
        finding['final'] = finding['override']
        findings.append(finding)

    previous, previous_note = load_previous_state(request.get('previousState'), project, environment)
    accepted = set(previous['acceptedFindings']) if previous else set()
    for finding in findings:
        if finding['severity'] == 'FATAL':
            finding['state'] = 'blocking'
        elif finding['fingerprint'] in accepted:
            finding['state'] = 'accepted'
        else:
            finding['state'] = 'new'

    snapshot = {
        file_key: {path: render_leaf(path, value) for path, value in leaves}
        for file_key, leaves in snapshot_raw.items()
    }
    secrets_comparable = _SECRET_KEY is not None and bool(previous and previous.get('secretsComparable'))
    server_changes = diff_snapshots(previous['snapshot'], snapshot) if previous else None

    blocking = [f for f in findings if f['state'] == 'blocking']
    new = [f for f in findings if f['state'] == 'new']
    accepted_list = [f for f in findings if f['state'] == 'accepted']
    status = 'FATAL' if blocking else ('REVIEW' if new else 'SAFE')

    generated = datetime.now(timezone.utc).isoformat()
    context = {
        'project': project,
        'environment': environment,
        'build': str(request.get('build') or ''),
        'buildUrl': str(request.get('buildUrl') or ''),
        'configCommit': str(request.get('configCommit') or ''),
        'generatedAtUtc': generated,
        'previousBuild': (previous or {}).get('build'),
        'previousConfigCommit': (previous or {}).get('configCommit'),
        'previousNote': previous_note,
        'secretsComparable': secrets_comparable,
        'secretKeyPresent': _SECRET_KEY is not None,
    }

    state = {
        'schemaVersion': STATE_SCHEMA_VERSION,
        'project': project,
        'environment': environment,
        'build': context['build'],
        'configCommit': context['configCommit'],
        'createdAtUtc': generated,
        'secretsComparable': _SECRET_KEY is not None,
        'acceptedFindings': sorted({f['fingerprint'] for f in findings if f['severity'] == 'REVIEW'}),
        'snapshot': snapshot,
    }
    write_json_document(str(request['stateOut']), state)

    summary = {
        'schemaVersion': GATE_SCHEMA_VERSION,
        **context,
        'status': status,
        'counts': {
            'blocking': len(blocking),
            'new': len(new),
            'accepted': len(accepted_list),
            'serverChanges': None if server_changes is None else len(server_changes),
            'rules': len(rules),
            'ruleViolations': len(violations),
            'files': len(files_info),
        },
        'files': files_info,
        'findings': findings,
        'rules': rule_results,
    }
    write_json_document(os.path.join(report_dir, 'gate-summary.json'), summary)
    write_gate_report(report_dir, summary, server_changes)
    write_gate_texts(report_dir, summary)
    print(
        f"🧭 Config check: {status} (blocking={len(blocking)}, new={len(new)}, accepted={len(accepted_list)}, "
        f"rules={len(rules)}, files={len(files_info)}, "
        f"server changes={'n/a' if server_changes is None else len(server_changes)})"
    )
    if previous_note:
        print(f"ℹ️ {previous_note}")
    return 0


def write_gate_texts(report_dir, summary):
    """review.txt feeds the Jenkins approval prompt; summary.txt is the plain record."""
    new = [f for f in summary['findings'] if f['state'] == 'new']
    blocking = [f for f in summary['findings'] if f['state'] == 'blocking']
    lines = []
    for index, finding in enumerate((blocking + new)[:15], start=1):
        lines.append(f"{index}. [{finding['severity']}] {finding['title']}: {finding['file']} -> {finding['path']}")
        lines.append(f"   {finding['explanation']}")
    remaining = len(blocking) + len(new) - 15
    if remaining > 0:
        lines.append(f"... and {remaining} more on the report page.")
    with open(os.path.join(report_dir, 'review.txt'), 'w', encoding='utf-8') as handle:
        handle.write('\n'.join(lines) + '\n')

    counts = summary['counts']
    record = [
        'Configuration check',
        f"Project: {summary['project']}",
        f"Environment: {summary['environment']}",
        f"Build: {summary['build']}",
        f"Config commit: {summary['configCommit'] or 'unknown'}",
        f"Compared with: {summary['previousBuild'] or 'no earlier approved build'}",
        f"Status: {summary['status']}",
        f"Blocking: {counts['blocking']}  New: {counts['new']}  Already accepted: {counts['accepted']}",
        f"Rule violations: {counts['ruleViolations']} of {counts['rules']} rule(s)",
        '',
        'Final files (SHA-256):',
    ]
    for item in summary['files']:
        record.append(f"  {item['sha256']}  {item['file']}  <= {item['override'] or '(not overridden)'}")
    record.append('')
    record.append('Findings:')
    for finding in summary['findings']:
        record.append(
            f"  [{finding['state']}] {finding['severity']} {finding['code']} {finding['file']} -> {finding['path']} "
            f"({finding['fingerprint']})"
        )
    with open(os.path.join(report_dir, 'summary.txt'), 'w', encoding='utf-8') as handle:
        handle.write('\n'.join(record) + '\n')


def _e(value):
    return html.escape('' if value is None else str(value))


def _value_cell(value, empty='—'):
    if value is None:
        return f'<span class="none">{_e(empty)}</span>'
    return f'<code>{_e(value)}</code>'


def _finding_card(finding):
    state = finding['state']
    badge = {'blocking': 'Blocks the build', 'new': 'New', 'accepted': 'Accepted earlier'}[state]
    return f'''
<article class="finding {state}">
  <header><span class="badge {state}">{_e(badge)}</span><h3>{_e(finding['title'])}</h3></header>
  <p class="where"><code>{_e(finding['path'])}</code> in <b>{_e(finding['file'])}</b>{
      f" · environment file <b>{_e(finding['overrideFile'])}</b>" if finding.get('overrideFile') else ''}</p>
  <div class="values">
    <div><span>New build</span>{_value_cell(finding.get('base'))}</div>
    <div><span>Environment</span>{_value_cell(finding.get('override'))}</div>
    <div class="final"><span>Final</span>{_value_cell(finding.get('final'))}</div>
  </div>
  <p class="why">{_e(finding['explanation'])}</p>
</article>'''


def write_gate_report(report_dir, summary, server_changes):
    findings = summary['findings']
    blocking = [f for f in findings if f['state'] == 'blocking']
    new = [f for f in findings if f['state'] == 'new']
    accepted = [f for f in findings if f['state'] == 'accepted']
    counts = summary['counts']
    status = summary['status']
    status_text = {
        'FATAL': 'Blocked: fix the problems below',
        'REVIEW': 'Needs a decision',
        'SAFE': 'Nothing new to decide',
    }[status]

    notes = []
    if summary.get('previousNote'):
        notes.append(summary['previousNote'])
    if not summary.get('secretKeyPresent'):
        notes.append('Secret values are hidden and not compared between builds.')

    sections = []
    if blocking:
        sections.append(f'''<section id="blocking"><h2>Blocking problems <small>{len(blocking)}</small></h2>
<p class="lead">The build stops until these are fixed in the code or the config repository.</p>
{''.join(_finding_card(f) for f in blocking)}</section>''')

    if new:
        decide_lead = 'These findings did not exist in the last approved build.'
    else:
        decide_lead = 'Every finding was already present in the last approved build.'
    sections.append(f'''<section id="decide"><h2>Needs your decision <small>{len(new)}</small></h2>
<p class="lead">{_e(decide_lead)}</p>
{''.join(_finding_card(f) for f in new) or '<p class="empty">Nothing new.</p>'}</section>''')

    if server_changes is None:
        server_body = '<p class="empty">No earlier approved build to compare with.</p>'
    elif not server_changes:
        server_body = '<p class="empty">The final configuration is identical to the last approved build.</p>'
    else:
        groups = {}
        for change in server_changes:
            groups.setdefault(change['file'], []).append(change)
        blocks = []
        for file_key, changes in groups.items():
            rows = ''.join(
                f'<tr class="{_e(c["change"].split()[-1])}"><td><code>{_e(c["path"])}</code></td>'
                f'<td>{_e(c["change"])}</td><td>{_value_cell(c["before"])}</td><td>{_value_cell(c["after"])}</td></tr>'
                for c in changes
            )
            blocks.append(
                f'<h3 class="file">{_e(file_key)} <small>{len(changes)}</small></h3>'
                f'<div class="table"><table><thead><tr><th>Key</th><th>Change</th><th>Before</th><th>After</th>'
                f'</tr></thead><tbody>{rows}</tbody></table></div>'
            )
        server_body = ''.join(blocks)
    compared = f" (compared with {summary['previousBuild']})" if summary.get('previousBuild') else ''
    sections.append(f'''<section id="server"><h2>What changes on the server{_e(compared)}
<small>{'—' if server_changes is None else len(server_changes)}</small></h2>{server_body}</section>''')

    if summary['rules']:
        rows = ''.join(
            f'<tr class="{"bad" if r["violations"] else "ok"}"><td><code>{_e(r["id"])}</code></td><td>{_e(r["severity"])}</td>'
            f'<td>{_e(r["message"])}</td><td>{r["checkedFiles"]}</td>'
            f'<td>{"passed" if not r["violations"] else str(r["violations"]) + " failed"}</td></tr>'
            for r in summary['rules']
        )
        rules_body = (f'<div class="table"><table><thead><tr><th>Rule</th><th>Level</th><th>Checks</th><th>Files</th>'
                      f'<th>Result</th></tr></thead><tbody>{rows}</tbody></table></div>')
    else:
        rules_body = ('<p class="empty">No rules are configured. Add configs/config-rules.json or '
                      'configs/&lt;project&gt;/config-rules.json to the config repository.</p>')
    sections.append(f'<section id="rules"><h2>Rule checks <small>{len(summary["rules"])}</small></h2>{rules_body}</section>')

    sections.append(f'''<details id="accepted"><summary>Already accepted <small>{len(accepted)}</small></summary>
{''.join(_finding_card(f) for f in accepted) or '<p class="empty">None.</p>'}</details>''')

    file_rows = ''.join(
        f'<tr><td>{_e(item["file"])}</td><td>{_e(item["override"] or "—")}</td><td>{_e(item["match"])}</td>'
        f'<td><code>{_e(item["sha256"])}</code></td></tr>'
        for item in summary['files']
    )
    sections.append(f'''<details id="files"><summary>Files checked <small>{len(summary["files"])}</small></summary>
<div class="table"><table><thead><tr><th>Final file</th><th>Environment file</th><th>Matched by</th><th>SHA-256</th></tr></thead>
<tbody>{file_rows}</tbody></table></div></details>''')

    commit = summary.get('configCommit') or 'unknown'
    document = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Config Review</title><link rel="stylesheet" href="config-review.css"></head>
<body><header class="top {status.lower()}"><div>
<p class="eyebrow">Configuration check · {_e(summary['build'])}</p>
<h1>{_e(summary['project'])} · {_e(summary['environment'])}</h1>
<p class="meta">Config commit <code>{_e(commit[:12])}</code> · generated {_e(summary['generatedAtUtc'][:19].replace('T', ' '))} UTC</p>
</div><div class="status">{_e(status_text)}</div></header>
<nav class="stats">
<a href="#blocking" class="stat blocking"><b>{counts['blocking']}</b><span>Blocking</span></a>
<a href="#decide" class="stat new"><b>{counts['new']}</b><span>New, needs decision</span></a>
<a href="#server" class="stat"><b>{'—' if counts['serverChanges'] is None else counts['serverChanges']}</b><span>Server changes</span></a>
<a href="#rules" class="stat"><b>{counts['ruleViolations']}</b><span>Rule violations</span></a>
<a href="#accepted" class="stat"><b>{counts['accepted']}</b><span>Already accepted</span></a>
</nav>
{''.join(f'<p class="note">{_e(n)}</p>' for n in notes)}
<main>{''.join(sections)}</main></body></html>'''

    stylesheet = GATE_STYLESHEET.strip()
    with open(os.path.join(report_dir, 'index.html'), 'w', encoding='utf-8') as handle:
        handle.write(document)
    with open(os.path.join(report_dir, 'config-review.css'), 'w', encoding='utf-8') as handle:
        handle.write(stylesheet)


GATE_STYLESHEET = '''
:root{--bg:#f4f6f9;--panel:#fff;--ink:#172033;--muted:#5d6b80;--line:#dde3eb;--blue:#2257d6;--red:#b42318;--red-bg:#fdecea;--amber:#8a5300;--amber-bg:#fff3d6;--green:#16794a;--green-bg:#e8f6ee;--code:#f6f8fb}
@media (prefers-color-scheme:dark){:root{--bg:#10151e;--panel:#18202c;--ink:#e6ebf2;--muted:#9aa7b8;--line:#2b3646;--blue:#7aa2ff;--red:#ff8a80;--red-bg:#3a1d1d;--amber:#ffc46b;--amber-bg:#3a2d14;--green:#6fd3a0;--green-bg:#14302a;--code:#111823}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.5 "Segoe UI",Arial,sans-serif}
code{font:12.5px/1.45 Consolas,"Courier New",monospace;background:var(--code);padding:1px 5px;border-radius:4px;overflow-wrap:anywhere;white-space:pre-wrap}
.top{display:flex;justify-content:space-between;align-items:center;gap:20px;padding:22px 28px;background:var(--panel);border-bottom:4px solid var(--green)}
.top.review{border-bottom-color:#d98a00}.top.fatal{border-bottom-color:var(--red)}
.top h1{margin:2px 0;font-size:24px}.eyebrow{margin:0;color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.08em}.meta{margin:0;color:var(--muted)}
.status{font-weight:700;padding:9px 14px;border-radius:8px;background:var(--green-bg);color:var(--green)}
.review .status{background:var(--amber-bg);color:var(--amber)}.fatal .status{background:var(--red-bg);color:var(--red)}
.stats{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px;padding:14px 28px}
.stat{display:flex;flex-direction:column;padding:10px 14px;background:var(--panel);border:1px solid var(--line);border-left:4px solid var(--line);border-radius:8px;color:inherit;text-decoration:none}
.stat b{font-size:22px}.stat span{color:var(--muted);font-size:12.5px}.stat.blocking{border-left-color:var(--red)}.stat.new{border-left-color:#d98a00}
.note{margin:0 28px 8px;padding:9px 13px;border-radius:8px;background:var(--panel);border:1px dashed var(--line);color:var(--muted)}
main{padding:6px 28px 40px;max-width:1280px}
section,details{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:16px 20px;margin:14px 0}
h2,summary{font-size:18px;margin:0 0 6px;font-weight:700}summary{cursor:pointer;margin:0}h2 small,summary small,h3 small{color:var(--muted);font-weight:400;margin-left:6px}
.lead,.empty{color:var(--muted);margin:4px 0 12px}
.finding{border:1px solid var(--line);border-left:5px solid #d98a00;border-radius:8px;padding:12px 14px;margin:12px 0}
.finding.blocking{border-left-color:var(--red)}.finding.accepted{border-left-color:var(--line)}
.finding header{display:flex;align-items:center;gap:10px}.finding h3{margin:0;font-size:15px}
.badge{font-size:11px;font-weight:700;padding:2px 8px;border-radius:12px;background:var(--amber-bg);color:var(--amber);white-space:nowrap}
.badge.blocking{background:var(--red-bg);color:var(--red)}.badge.accepted{background:var(--code);color:var(--muted)}
.where{margin:6px 0 10px;color:var(--muted)}.why{margin:10px 0 0}
.values{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}
.values div{display:flex;flex-direction:column;gap:4px;min-width:0}.values span{font-size:11.5px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted)}
.values .final code{outline:2px solid var(--blue)}.none{color:var(--muted)}
h3.file{font-size:14px;margin:14px 0 6px;overflow-wrap:anywhere}
.table{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:13px}
th,td{border-bottom:1px solid var(--line);padding:7px 8px;text-align:left;vertical-align:top}th{color:var(--muted);font-weight:600}
tr.added td:nth-child(2){color:var(--green)}tr.removed td:nth-child(2){color:var(--red)}tr.changed td:nth-child(2){color:var(--amber)}
tr.bad td:last-child{color:var(--red);font-weight:700}tr.ok td:last-child{color:var(--green)}
details>*:not(summary){margin-top:12px}
@media (max-width:760px){.top{display:block;padding:18px 16px}.status{margin-top:10px;display:inline-block}.stats{grid-template-columns:repeat(2,minmax(0,1fr));padding:12px 16px}main{padding:6px 16px 30px}.note{margin:0 16px 8px}.values{grid-template-columns:1fr}section,details{padding:14px}}
'''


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
    parser.add_argument('--gate', help="Run the whole configuration check described by this request file (Jenkins).")

    args = parser.parse_args()

    if args.gate:
        try:
            sys.exit(run_gate(args.gate))
        except Exception as exc:
            print(f"❌ Configuration check failed: {exc}")
            sys.exit(1)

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
