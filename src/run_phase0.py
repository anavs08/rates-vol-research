"""Run acquisition and screening locally; write a private Markdown summary.

No network operations without explicit confirmation. The report is not intended
for public redistribution. Use --skip-download for manually obtained reports.
"""
import argparse
import csv
import json
import os
import subprocess
import sys
from pathlib import Path

from acquire import DEFAULT_START, DEFAULT_END, ROOT, days


def markdown_cell(value):
    return str(value).replace('|', '&#124;').replace('\n', ' ').replace('\r', ' ')


def private_report(audit, acquisition, start, end, coverage):
    lines = ['# Phase 0 — private feasibility report', '',
             f'Execution-date window (UTC): {start} to {end}.', '',
             'For personal research only. The file provenance and reporting conventions still require validation. '
             'A screen pass is not a priced or executable swaption.', '',
             f"**Audit status:** {audit.get('status', 'blocked')}", '',
             audit.get('reason') or 'No audit reason available.', '']
    if acquisition is not None:
        retrieved = sum(r['status'] in ('downloaded', 'existing_validated') for r in acquisition)
        lines += [f'Acquisition: {retrieved}/{len(acquisition)} reports downloaded or validated from cache.', '',
                  '| Report date | Status | Error |', '|---|---|---|']
        for r in acquisition:
            lines.append('| ' + ' | '.join(markdown_cell(x) for x in (r['report_date'], r['status'], r['error'] or '—')) + ' |')
        lines.append('')
    else:
        lines += ['Acquisition skipped; screening supplied local files only.', '']
    if audit.get('status') != 'screen_complete':
        lines += ['Trade and strike counts remain **unknown**, not zero. Do not calibrate SABR.', '']
        return '\n'.join(lines)
    counts = audit['counts']
    lines += ['## Screening counts (messages, not confirmed trades)', '', '| Metric | Count |', '|---|---:|']
    for label in ('all_messages', 'identified_swaption_messages', 'unmapped_option_like_messages',
                  'screen_candidates', 'target_bucket_candidates'):
        lines.append(f"| {label.replace('_',' ')} | {counts.get(label, 0)} |")
    lines += ['', '## Count-gate candidates', '',
              'Threshold: at least 8 candidate messages and 5 distinct absolute strikes in one day and bucket. '
              'This does not establish moneyness coverage, curve accuracy, valid premiums or model identifiability.', '',
              f"Count-gate cells: {audit['count_gate_cells']}.", '',
              '| UTC date | Expiry | Tail | Messages | Distinct strikes |', '|---|---|---|---:|---:|']
    for row in coverage:
        if str(row['count_gate_pass']).lower() == 'true':
            lines.append('| ' + ' | '.join(markdown_cell(row[k]) for k in ('execution_date_utc','expiry','tail','candidate_messages','distinct_absolute_strikes')) + ' |')
    if not audit['count_gate_cells']:
        lines.append('| — | — | — | — | — |')
    if 'ois_proxy' in audit:
        proxy = audit['ois_proxy']
        lines += ['', '## Separate USD OIS label diagnostic', '', proxy['scope'], '',
                  'These counts never enter the strict screen. A broad bucket can mix contracts. '
                  'The exact-date check groups by both exercise and underlying maturity within each cell.', '',
                  '| Cumulative screen | Messages |', '|---|---:|']
        for key, n in proxy['funnel'].items():
            lines.append(f"| {key.replace('_', ' ')} | {n} |")
        lines += ['', f"Proxy cells meeting the count threshold: {proxy['proxy_count_gate_cells']}. "
                  f"Exact-date groups meeting it: {proxy['exact_date_gate_groups']}.", '',
                  'Occupied proxy cells only. See audit.json for field gaps, daily counts and exact dates.', '',
                  '| UTC date | Expiry | Tail | Messages | Strikes | Span (bp) | Exact-date groups |',
                  '|---|---|---|---:|---:|---:|---:|']
        for cell in proxy['coverage']:
            if cell['candidate_messages']:
                lines.append(f"| {cell['execution_date_utc']} | {cell['expiry']} | {cell['tail']} | "
                             f"{cell['candidate_messages']} | {cell['distinct_absolute_strikes']} | "
                             f"{cell['strike_span_bp']} | {len(cell['exact_dates'])} |")
        if not proxy['funnel']['target_grid']:
            lines.append('| — | — | — | — | — | — | — |')
    lines += ['', '## Next review', '',
              'Review unmapped product groups and missing fields in audit.json. Resolve instrument classifications, '
              'lifecycle messages and premium conventions before building forwards/annuities. The screening is not empirical pricing.', '']
    return '\n'.join(lines)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--start', default=DEFAULT_START)
    p.add_argument('--end', default=DEFAULT_END)
    p.add_argument('--source', choices=['mirror', 'dtcc'], default='mirror')
    p.add_argument('--raw', type=Path, default=ROOT/'data/raw')
    p.add_argument('--out', type=Path, default=ROOT/'outputs/local')
    p.add_argument('--timeout', type=float, default=15)
    p.add_argument('--confirm-permitted-use', action='store_true')
    p.add_argument('--skip-download', action='store_true')
    a = p.parse_args()
    if os.environ.get('GITHUB_ACTIONS') == 'true':
        p.error('Market-data work must be local/private; CI is reserved for synthetic tests.')
    if not list(days(a.start, a.end)):
        p.error('No weekdays selected')
    if not a.skip_download and not a.confirm_permitted_use:
        p.error('Confirm permitted use after checking source terms or use --skip-download.')
    a.raw.mkdir(parents=True, exist_ok=True)
    a.out.mkdir(parents=True, exist_ok=True)
    manifest, audit_file = a.out/'acquisition.json', a.out/'audit.json'
    report = a.out/'PHASE0_REPORT.md'
    # Avoid reading stale outputs if a subprocess fails unexpectedly.
    for path in (audit_file, report, a.out/'daily_bucket_coverage.csv'):
        path.unlink(missing_ok=True)
    acq = None
    with (a.out/'commands.log').open('w', encoding='utf-8') as log:
        acq_rc = 0
        if not a.skip_download:
            manifest.unlink(missing_ok=True)
            cmd = [sys.executable, str(ROOT/'src/acquire.py'), '--source', a.source,
                   '--start', a.start, '--end', a.end, '--out', str(a.raw), '--manifest', str(manifest),
                   '--timeout', str(a.timeout), '--confirm-permitted-use']
            acq_rc = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, check=False).returncode
            if manifest.exists():
                acq = json.loads(manifest.read_text())
        cmd = [sys.executable, str(ROOT/'src/audit.py'), '--start', a.start, '--end', a.end,
               '--raw', str(a.raw), '--out', str(a.out)]
        audit_rc = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, check=False).returncode
    result = json.loads(audit_file.read_text()) if audit_file.exists() else {
        'status': 'blocked', 'reason': 'Audit subprocess did not produce a report. See private commands.log.'}
    coverage = []
    if result.get('status') == 'screen_complete' and (a.out/'daily_bucket_coverage.csv').exists():
        with (a.out/'daily_bucket_coverage.csv').open(newline='') as f:
            coverage = list(csv.DictReader(f))
    report.write_text(private_report(result, acq, a.start, a.end, coverage), encoding='utf-8')
    print(f"Audit status: {result.get('status')}. Private report: {report}")
    return int(bool(acq_rc or audit_rc or result.get('status') != 'screen_complete'))


if __name__ == '__main__':
    raise SystemExit(main())
