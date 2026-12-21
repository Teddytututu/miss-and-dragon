"""Owner settings persist atomically and drive the same bounded patrol policy."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
import http.client
import json
import subprocess
import sys
import tempfile
import threading
import unittest

from board import app, project, storage
from board.plugins import accounts, account_server
from board.replenish_gate import saved_runway_threshold
from scripts.run_patrol_hooks import run_patrol_once

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 11, 4, tzinfo=timezone.utc)


class SettingsPersistence(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / 'data'
        project.initialize(self.root, 'Fictional settings fixture')
        self.path = self.root / 'overview.json'
        self.initial = dict(
            settings=dict(showGpuCards=False),
            todo=[],
            tickets=[dict(id='example-ticket', approved=True, status='pending', gpu_hours=30.0)],
            automation=dict(enabled=False),
            unchanged=['Keep owner history', 'Keep disabled functionality'],
        )
        storage.write(self.path, self.initial)

    def server(self, *, read_only=False, with_accounts=False):
        server = (account_server.create_server(self.root, 0) if with_accounts else
                  app.create_server(self.root, 0, read_only=read_only))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)

        def request(method, path='/api/settings', value=None, headers=None):
            connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)
            fields = {'Origin': f'http://127.0.0.1:{server.server_port}', 'Content-Type': 'application/json'}
            fields.update(headers or {})
            connection.request(method, path, json.dumps(value) if value is not None else None, fields)
            response = connection.getresponse()
            raw = response.read()
            result = response.status, json.loads(raw) if raw else None, dict(response.getheaders())
            connection.close()
            return result

        return request

    def test_get_default_and_head_do_not_write_or_enable_anything(self):
        request = self.server()
        before = self.path.read_bytes()
        status, value, headers = request('GET')
        self.assertEqual((status, value), (200, {'settings': {'gpuRunwayAlertHours': 24}}))
        self.assertEqual(headers['Cache-Control'], 'no-store, private')
        self.assertEqual(request('HEAD')[:2], (200, None))
        self.assertEqual(self.path.read_bytes(), before)

    def test_saved_threshold_preserves_other_fields_history_and_snapshot(self):
        request = self.server()
        before = self.path.read_bytes()
        status, value, _ = request('POST', value={'gpuRunwayAlertHours': 48})
        self.assertEqual((status, value), (200, {'settings': {'gpuRunwayAlertHours': 48}}))
        saved = storage.read(self.path)
        expected = dict(self.initial, settings=dict(showGpuCards=False, gpuRunwayAlertHours=48))
        self.assertEqual(saved, expected)
        history = list((self.root / 'history').glob('overview.json.*.before'))
        self.assertTrue(any(entry.read_bytes() == before for entry in history))
        self.assertEqual(request('POST', value={'gpuRunwayAlertHours': 48})[0], 200)
        self.assertEqual(list((self.root / 'history').glob('overview.json.*.before')), history)
        self.assertEqual(request('GET')[1]['settings']['gpuRunwayAlertHours'], 48)
        board = request('GET', '/api/board')[1]
        self.assertEqual(board['overview']['settings']['gpuRunwayAlertHours'], 48)
        self.assertFalse(board['overview']['automation']['enabled'])

    def test_invalid_payloads_and_identity_cannot_modify_settings(self):
        request = self.server()
        before = self.path.read_bytes()
        invalid = [{}, {'gpuRunwayAlertHours': 48, 'enabled': True}]
        invalid += [{'gpuRunwayAlertHours': value} for value in (True, False, 0, 337, 1.5, 48.0, '48', None, [], {})]
        for payload in invalid:
            with self.subTest(payload=payload):
                self.assertEqual(request('POST', value=payload)[0], 400)
        for method in ('GET', 'POST'):
            self.assertEqual(request(method, value={'gpuRunwayAlertHours': 48} if method == 'POST' else None,
                                     headers={'X-Board-Identity': 'GPT'})[0], 403)
        self.assertEqual(request('POST', value={'gpuRunwayAlertHours': 48}, headers={'Origin': 'https://example.invalid'})[0], 403)
        self.assertEqual(self.path.read_bytes(), before)

    def test_read_only_preview_rejects_persistence(self):
        request = self.server(read_only=True)
        before = self.path.read_bytes()
        self.assertEqual(request('GET')[0], 200)
        self.assertEqual(request('POST', value={'gpuRunwayAlertHours': 48})[0], 403)
        self.assertEqual(self.path.read_bytes(), before)

    def test_optional_accounts_allow_only_owner_settings(self):
        config = accounts.initial_config()
        config['accounts']['owner']['password_hash'] = accounts.password_hash('owner-fixture')
        config['accounts']['visitor']['password_hash'] = accounts.password_hash('visitor-fixture')
        accounts.atomic_json(self.root / 'attachments/accounts.json', config)
        request = self.server(with_accounts=True)
        self.assertEqual(request('GET')[0], 401)
        guest = request('POST', '/api/login', {'password': 'visitor-fixture'})[2]['Set-Cookie'].split(';')[0]
        before = self.path.read_bytes()
        for method in ('GET', 'POST'):
            self.assertEqual(request(method, value={'gpuRunwayAlertHours': 48} if method == 'POST' else None,
                                     headers={'Cookie': guest})[0], 403)
        self.assertEqual(self.path.read_bytes(), before)
        owner = request('POST', '/api/login', {'password': 'owner-fixture'})[2]['Set-Cookie'].split(';')[0]
        self.assertEqual(request('POST', value={'gpuRunwayAlertHours': 48}, headers={'Cookie': owner})[0], 200)
        self.assertEqual(request('GET', headers={'Cookie': owner})[1]['settings']['gpuRunwayAlertHours'], 48)

    def test_concurrent_settings_and_other_updates_keep_all_fields(self):
        request = self.server()

        def update(index):
            if index % 2:
                def transform(value):
                    value.setdefault('independent_updates', []).append(index)
                storage.update_json(self.root, 'overview.json', transform)
            else:
                self.assertEqual(request('POST', value={'gpuRunwayAlertHours': 24 + index})[0], 200)

        with ThreadPoolExecutor(max_workers=8) as executor:
            list(executor.map(update, range(20)))
        saved = storage.read(self.path)
        self.assertEqual(sorted(saved['independent_updates']), list(range(1, 20, 2)))
        self.assertIn(saved['settings']['gpuRunwayAlertHours'], range(24, 43, 2))
        self.assertFalse(saved['automation']['enabled'])
        self.assertEqual(saved['unchanged'], self.initial['unchanged'])

    def test_patrol_default_saved_and_explicit_override_precedence(self):
        cursor, outbox = self.root / 'fixture-cursor.json', self.root / 'fixture-outbox.jsonl'
        default = run_patrol_once(self.path, cursor, outbox, now=NOW)
        self.assertEqual((default['threshold_hours'], default['emitted']), (24, 0))
        value = storage.read(self.path)
        value['settings']['gpuRunwayAlertHours'] = 48
        storage.write(self.path, value)
        saved = run_patrol_once(self.path, cursor, outbox, now=NOW)
        self.assertEqual((saved['threshold_hours'], saved['trigger_reason'], saved['emitted']), (48, 'low_runway', 1))
        duplicate = run_patrol_once(self.path, cursor, outbox, now=NOW)
        self.assertEqual((duplicate['emitted'], duplicate['trigger_reason']), (0, 'low_runway_deduped'))
        override = run_patrol_once(self.path, cursor, outbox, threshold_hours=12, now=NOW)
        self.assertEqual((override['threshold_hours'], override['trigger_reason'], override['emitted']), (12, 'sufficient_runway', 0))
        self.assertFalse(storage.read(self.path)['automation']['enabled'])
        self.assertEqual(storage.read(self.path)['settings']['gpuRunwayAlertHours'], 48)

    def test_malformed_saved_thresholds_fall_back_and_invalid_overrides_do_not_write(self):
        for settings in (None, [], '48', {}, *({'gpuRunwayAlertHours': value} for value in (True, 0, 337, 1.5, '48'))):
            with self.subTest(settings=settings):
                self.assertEqual(saved_runway_threshold({'settings': settings}), 24)
        self.assertEqual(saved_runway_threshold({'settings': {'gpuRunwayAlertHours': 1}}), 1)
        self.assertEqual(saved_runway_threshold({'settings': {'gpuRunwayAlertHours': 336}}), 336)
        cursor, outbox = self.root / 'invalid-cursor.json', self.root / 'invalid-outbox.jsonl'
        for value in (True, 0, 337, float('nan'), float('inf'), '48'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                run_patrol_once(self.path, cursor, outbox, threshold_hours=value, now=NOW)
        self.assertFalse(cursor.exists())
        self.assertFalse(outbox.exists())

    def test_cli_omitted_threshold_reads_saved_value(self):
        value = storage.read(self.path)
        value['settings']['gpuRunwayAlertHours'] = 48
        storage.write(self.path, value)
        command = [sys.executable, str(ROOT / 'scripts/run_patrol_hooks.py'), '--overview', str(self.path),
                   '--cursor', str(self.root / 'cli-cursor.json'), '--outbox', str(self.root / 'cli-outbox.jsonl')]
        saved = subprocess.run(command, check=True, capture_output=True, text=True)
        self.assertEqual(json.loads(saved.stdout)['threshold_hours'], 48)
        explicit = subprocess.run(command + ['--threshold-hours', '12'], check=True, capture_output=True, text=True)
        self.assertEqual(json.loads(explicit.stdout)['threshold_hours'], 12)


if __name__ == '__main__':
    unittest.main()
