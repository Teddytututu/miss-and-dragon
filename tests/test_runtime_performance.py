"""Observable output, cache invalidation and failed-write regressions."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
import copy
import http.client
import json
import os
import tempfile
import threading
import unittest

from board import app, message_controls, onboarding, project, storage
from board.file_cache import FileCache
from board.plugins import accounts


class RuntimePerformance(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_reaction_projection_preserves_order_counts_and_unknown_actors(self):
        project.initialize(self.root, 'Fictional reaction example')
        message = project.post(self.root, 'GPT', 'Example')
        log = self.root / 'attachments/discussion/reactions.jsonl'
        for reaction in [
            dict(emoji='💡', actor='GPT'), dict(emoji='👍', actor='Claude'),
            dict(emoji='👍', actor='owner'), dict(emoji='👍', actor='unknown'),
            dict(emoji='❤️', actor='owner'), dict(emoji='❤️', actor='owner', active=False),
            dict(emoji='bili:7', count=3), dict(emoji='unsupported', actor='owner'),
        ]:
            storage.append(log, dict(message_id=message['id'], **reaction))
        result = app.conversation(self.root)
        rows = result['items'][0]['reactions']
        self.assertEqual([row['emoji'] for row in rows], ['👍', '💡', 'bili:7'])
        self.assertEqual([row['count'] for row in rows], [3, 1, 3])
        self.assertEqual([row['mine'] for row in rows], [True, False, False])
        self.assertEqual([row['id'] for row in rows[0]['actors']], ['Claude', 'owner'])
        self.assertEqual(rows[2]['actors'], [])
        self.assertEqual(app.conversation(self.root), result)

    def test_reverse_saved_copy_chain_with_cycles_and_independent_reply(self):
        count = 2000
        rows = [dict(id=str(index), author='owner', body='Saved example', channel='library',
                     reference={'message_id': str(index - 1)}) for index in range(count, 0, -1)]
        rows += [dict(id='0', body='Original', author='owner', channel='main'),
                 dict(id='reply', body='Independent reply', parent_id='0', channel='main'),
                 dict(id='a', body='A', channel='library', reference={'message_id': 'b'}),
                 dict(id='b', body='B', channel='library', reference={'message_id': 'a'})]
        before = copy.deepcopy(rows)
        marks = [dict(message_id='0', deleted_by='owner', deleted_at='2030-01-01')]
        result = message_controls.project_rows(rows, marks)
        self.assertTrue(all(row['deleted'] and row['body'] == '' for row in result[:count + 1]))
        self.assertEqual(result[count + 1]['body'], 'Independent reply')
        self.assertTrue(result[count + 1]['parent_deleted'])
        self.assertFalse(result[-1]['deleted'])
        self.assertEqual(rows, before)

    def test_explicit_copy_marker_keeps_its_own_actor_and_time(self):
        rows = [dict(id='parent', body='Parent'),
                dict(id='child', body='Copy', channel='library', reference={'message_id': 'parent'})]
        marks = [dict(message_id='parent', deleted_by='GPT', deleted_at='first'),
                 dict(message_id='child', deleted_by='owner', deleted_at='second')]
        result = message_controls.project_rows(rows, marks)
        self.assertEqual((result[1]['deleted_by'], result[1]['deleted_at']), ('owner', 'second'))

    def test_cache_skips_content_read_until_file_changes(self):
        path = self.root / 'asset.css'
        path.write_bytes(b'body { color: blue }')
        cache = FileCache()
        first = cache.read(path)
        with patch.object(Path, 'open', side_effect=AssertionError('unexpected content read')):
            self.assertEqual(cache.read(path), first)
        path.write_bytes(b'body { color: pink }')
        self.assertNotEqual(cache.read(path), first)

    def test_cache_tracks_atomic_same_size_replace_even_with_old_mtime(self):
        path = self.root / 'asset.css'
        path.write_bytes(b'first')
        old_stat = path.stat()
        cache = FileCache()
        first = cache.read(path)
        replacement = self.root / 'replacement.css'
        replacement.write_bytes(b'other')
        os.utime(replacement, ns=(old_stat.st_atime_ns, old_stat.st_mtime_ns))
        replacement.replace(path)
        self.assertEqual(cache.read(path)[0], b'other')
        self.assertNotEqual(cache.read(path)[1], first[1])
        path.unlink()
        with self.assertRaises(FileNotFoundError):
            cache.read(path)

    def test_cache_never_relabels_old_descriptor_bytes_with_new_file_identity(self):
        path = self.root / 'asset.css'
        path.write_bytes(b'first')
        replacement = self.root / 'replacement.css'
        replacement.write_bytes(b'other')
        original_open = Path.open
        replaced = False

        def opening(candidate, *args, **kwargs):
            nonlocal replaced
            if candidate == path and not replaced:
                replaced = True
                if os.name == 'nt':
                    # Windows forbids replacing an open file handle. Hold an
                    # unreplaced copy open while atomically replacing path so the
                    # test still exercises the old-descriptor/new-identity race.
                    stale_copy = self.root / 'stale-open-copy.css'
                    stale_copy.write_bytes(path.read_bytes())
                    stream = original_open(stale_copy, *args, **kwargs)
                    replacement.replace(path)
                    return stream
                stream = original_open(candidate, *args, **kwargs)
                replacement.replace(path)
                return stream
            return original_open(candidate, *args, **kwargs)

        cache = FileCache()
        with patch.object(Path, 'open', opening):
            self.assertEqual(cache.read(path)[0], b'other')
        self.assertEqual(cache.read(path)[0], b'other')

    def test_cache_is_bounded_and_thread_safe(self):
        cache = FileCache(max_bytes=24, max_entries=2, max_file_bytes=16)
        paths = [self.root / ('asset-%d.css' % index) for index in range(8)]
        for index, path in enumerate(paths):
            path.write_bytes(bytes([index]) * 12)
        with ThreadPoolExecutor(max_workers=8) as executor:
            values = list(executor.map(cache.read, paths * 8))
        for path, value in zip(paths * 8, values):
            self.assertEqual(value[0], path.read_bytes())
        self.assertLessEqual(len(cache._entries), 2)
        self.assertLessEqual(cache._bytes, 24)
        large = self.root / 'large.css'
        large.write_bytes(b'L' * 100)
        cache.read(large)
        self.assertNotIn(os.path.abspath(large), cache._entries)

    def test_failed_atomic_replace_preserves_original_and_cleans_temp(self):
        path = self.root / 'state.json'
        storage.write(path, {'state': 'original'})
        original = path.read_bytes()
        with patch.object(storage, 'replace_with_retry', side_effect=OSError('Disk fixture failure')):
            with self.assertRaises(OSError):
                storage.write(path, {'state': 'changed'})
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(list(self.root.glob('*.tmp')), [])
        self.assertTrue(any(entry.read_bytes() == original for entry in (self.root / 'history').iterdir()))

    def test_password_encoding_roundtrips_and_uses_distinct_salts(self):
        first = accounts.password_hash('fictional-password')
        second = accounts.password_hash('fictional-password')
        self.assertTrue(accounts.valid_hash(first))
        self.assertTrue(accounts.verify_password(first, 'fictional-password'))
        self.assertFalse(accounts.verify_password(first, 'different-password'))
        self.assertNotEqual(first, second)

    def test_added_human_account_gets_explicit_guest_role_and_keeps_owner(self):
        path=self.root/'accounts.json'
        accounts.atomic_json(path,accounts.initial_config())
        store=accounts.Store(path)
        store.add_account('reader','Example reader')
        result=store.read()
        self.assertEqual(result['roles']['reader'],'guest')
        self.assertEqual(result['roles']['owner'],'owner')
        self.assertEqual(sum(role=='owner' for role in result['roles'].values()),1)
        self.assertEqual(result['accounts']['reader']['password_hash'],'')

    def test_bundled_pictures_are_found_without_creating_artwork(self):
        result = onboarding.bundled_artwork()
        self.assertEqual((result['expected'], result['valid']), (2, 2))
        self.assertTrue(all((app.ASSETS.parent / row['file']).is_file() for row in result['files']))

    def test_static_http_revalidation_keeps_api_private_and_head_body_empty(self):
        project.initialize(self.root, 'Fictional static example')
        server = app.create_server(self.root, port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)

        def request(method, route, headers=None):
            connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)
            connection.request(method, route, headers=headers or {})
            response = connection.getresponse()
            result = response.status, response.read(), dict(response.getheaders())
            connection.close()
            return result

        code, body, headers = request('GET', '/identity.js')
        self.assertEqual(code, 200)
        self.assertTrue(body)
        self.assertEqual(headers['Cache-Control'], 'private, max-age=60')
        self.assertEqual(request('GET', '/identity.js', {'If-None-Match': headers['ETag']})[:2], (304, b''))
        self.assertEqual(request('HEAD', '/identity.js')[:2], (200, b''))
        code, body, headers = request('GET', '/api/board')
        self.assertEqual(code, 200)
        self.assertEqual(headers['Cache-Control'], 'no-store, private')
        value=json.loads(body)
        self.assertIn('overview', value)
        self.assertEqual(request('GET', '/api/board?since='+value['revision'])[:2], (204, b''))
        storage.write(self.root/'overview.json', {'todo':[{'what':'New requirement'}]})
        code, body, _ = request('GET', '/api/board?since='+value['revision'])
        self.assertEqual(code,200)
        self.assertIn(b'New requirement',body)


if __name__ == '__main__':
    unittest.main()
