"""Acquire dated public CFTC rates reports with an explicit rights check.

Python 3.10+, standard library. No scraping or credential workarounds.
"""
import argparse
import csv
import hashlib
import json
import shutil
import urllib.request
import zipfile
from datetime import date, timedelta, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_START = '2026-12-07'
DEFAULT_END = '2026-12-11'


def days(start, end):
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    if a > b:
        raise ValueError('start must be <= end')
    while a <= b:
        if a.weekday() < 5:
            yield a
        a += timedelta(days=1)


def target(day, source):
    if source == 'dtcc':
        filename = f'CFTC_CUMULATIVE_RATES_{day:%Y_%m_%d}.zip'
        return f'https://pddata.dtcc.com/ppd/api/report/cumulative/cftc/{filename}', filename
    filename = f'cftc_rates_{day.isoformat()}.parquet'
    url = ('https://huggingface.co/datasets/trader298/dtcc-sdr/resolve/main/'
           f'rates/regulator=cftc/date={day.isoformat()}/data.parquet')
    return url, filename


def validate(path, source):
    if source == 'dtcc':
        with zipfile.ZipFile(path) as z:
            members = [m for m in z.infolist() if not m.is_dir() and m.filename.lower().endswith('.csv')]
            if len(members) != 1 or z.testzip() is not None:
                raise ValueError('Expected exactly one intact CSV in ZIP')
    else:
        with path.open('rb') as f:
            if f.read(4) != b'PAR1':
                raise ValueError('Not a Parquet file')
            f.seek(-4, 2)
            if f.read(4) != b'PAR1':
                raise ValueError('Truncated Parquet file')


def sha256(path):
    with path.open('rb') as f:
        h = hashlib.sha256()
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def fetch(day, source, out, timeout):
    url, filename = target(day, source)
    path = out / filename
    part = out / (filename + '.part')
    record = {'report_date': day.isoformat(), 'source': source, 'url': url,
              'filename': filename, 'status': 'failed', 'bytes': 0, 'sha256': None, 'error': None,
              'attempted_at_utc': datetime.now(timezone.utc).isoformat()}
    try:
        if path.exists():
            validate(path, source)
            record['status'] = 'existing_validated'
        else:
            request = urllib.request.Request(url, headers={'User-Agent': 'rates-vol-research/0.1'})
            with urllib.request.urlopen(request, timeout=timeout) as response, part.open('wb') as f:
                shutil.copyfileobj(response, f)
            validate(part, source)
            part.replace(path)
            record['status'] = 'downloaded'
        record.update(bytes=path.stat().st_size, sha256=sha256(path))
    except Exception as e:
        record['error'] = f'{type(e).__name__}: {e}'
        part.unlink(missing_ok=True)
    return record


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--start', default=DEFAULT_START)
    p.add_argument('--end', default=DEFAULT_END)
    p.add_argument('--source', choices=['mirror', 'dtcc'], default='mirror')
    p.add_argument('--out', type=Path, default=ROOT / 'data/raw')
    p.add_argument('--manifest', type=Path, default=ROOT / 'outputs/local/acquisition.json')
    p.add_argument('--timeout', type=float, default=15)
    p.add_argument('--confirm-permitted-use', action='store_true', help='Confirm access/download and use are permitted by applicable terms; no redistribution.')
    p.add_argument('--dry-run', action='store_true', help='List URLs without downloading')
    a = p.parse_args()
    selected = list(days(a.start, a.end))
    if not selected:
        p.error('No weekdays selected')
    if a.dry_run:
        for d in selected:
            print(target(d, a.source)[0])
        return 0
    if not a.confirm_permitted_use:
        p.error('Review provider terms, then explicitly confirm permitted use; or use --dry-run.')
    a.out.mkdir(parents=True, exist_ok=True)
    a.manifest.parent.mkdir(parents=True, exist_ok=True)
    results = []
    for d in selected:
        result = fetch(d, a.source, a.out, a.timeout)
        results.append(result)
        print(d, result['status'], result['error'] or result['filename'], flush=True)
    a.manifest.write_text(json.dumps(results, indent=2) + '\n')
    return int(any(r['status'] == 'failed' for r in results))


if __name__ == '__main__':
    raise SystemExit(main())
