"""End-to-end tests with generated fixtures only; no live downloads."""
import csv
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from test_phase0 import trade
from run_phase0 import main


class PrivateRunner(unittest.TestCase):
    def run_local(self, root):
        return subprocess.run([sys.executable, str(ROOT/'src/run_phase0.py'), '--skip-download',
                               '--start', '2026-12-07', '--end', '2026-12-07',
                               '--raw', str(root/'raw'), '--out', str(root/'out')],
                              capture_output=True, text=True, env=__import__('os').environ | {'GITHUB_ACTIONS': 'false'})

    def test_empty_input_is_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = self.run_local(root)
            self.assertEqual(result.returncode, 1, result.stderr)
            report = (root/'out/PHASE0_REPORT.md').read_text()
            self.assertIn('unknown**, not zero', report)
            self.assertFalse((root/'out/daily_bucket_coverage.csv').exists())

    def test_synthetic_zip_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root/'raw'
            raw.mkdir()
            records = [trade(i, str(.03+(i % 5)*.005)) for i in range(1,9)]
            import io
            f = io.StringIO()
            w = csv.DictWriter(f, fieldnames=list(records[0]))
            w.writeheader(); w.writerows(records)
            with zipfile.ZipFile(raw/'CFTC_CUMULATIVE_RATES_2026_12_07.zip', 'w') as z:
                z.writestr('synthetic.csv', f.getvalue())
            result = self.run_local(root)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = (root/'out/PHASE0_REPORT.md').read_text()
            self.assertIn('Count-gate cells: 1', report)
            self.assertIn('| 2026-12-07 | 1Y | 10Y | 8 | 5 |', report)
            self.assertIn('not a priced or executable swaption', report)

    def test_ci_guard(self):
        with patch.dict('os.environ', {'GITHUB_ACTIONS': 'true'}), patch('sys.argv', ['run_phase0.py', '--skip-download']):
            with self.assertRaises(SystemExit) as ctx:
                main()
            self.assertEqual(ctx.exception.code, 2)


if __name__ == '__main__':
    unittest.main()
