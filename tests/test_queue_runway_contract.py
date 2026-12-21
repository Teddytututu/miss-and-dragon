"""Only verified approved pending GPU capacity contributes to replenishment."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import tempfile
import unittest

from board.replenish_gate import finite_nonnegative_hours, should_trigger
from scripts.run_patrol_hooks import read_queue_extra_hours, run_patrol_once

NOW = datetime(2026, 12, 11, 4, tzinfo=timezone.utc)


class QueueRunwayContract(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.queue = self.root / 'fixture-queue.json'

    def read(self, value, **kwargs):
        self.queue.write_text(json.dumps(dict(at=NOW.isoformat(), **value)), encoding='utf-8')
        return read_queue_extra_hours(self.queue, NOW, **kwargs)

    @staticmethod
    def job(identifier, hours, **kwargs):
        return dict(id=identifier, state='queued', approved=True, pending_gpu_hours=hours, **kwargs)

    def test_running_unapproved_and_duplicate_jobs_cannot_inflate_pending_hours(self):
        first = self.job('approved', 7, task='T001')
        rows = [first, dict(first), self.job('second', 2),
                dict(self.job('running', 100), state='running'),
                dict(self.job('blocked', 100), state='blocked'),
                dict(self.job('draft', 100), approved=False),
                dict(self.job('integer-flag', 100), approved=1),
                {'id': 'unknown', 'state': 'queued', 'pending_gpu_hours': 100}]
        self.assertEqual(self.read({'job_forecasts': rows}), 9)

    def test_job_and_task_identifiers_both_exclude_capacity_already_counted(self):
        rows = [self.job('job-1', 7, task='T001'), self.job('job-2', 8, task='T002'), self.job('job-3', 3, task='T003')]
        self.assertEqual(self.read({'job_forecasts': rows}, excluded_ids={'T001', 'job-2'}), 3)

    def test_conflicting_duplicate_observations_use_the_smaller_supported_amount(self):
        rows = [self.job('same', 10), self.job('same', 12),
                self.job('conflict', 10), dict(self.job('conflict', 10), state='running')]
        self.assertEqual(self.read({'job_forecasts': rows}), 10)
        self.assertEqual(self.read({'job_forecasts': list(reversed(rows))}), 10)

    def test_nonfinite_negative_boolean_string_and_unidentified_hours_are_ignored(self):
        values = [None, -1, True, '12', float('nan'), float('inf'), 10 ** 1000]
        rows = [self.job(str(index), value) for index, value in enumerate(values)]
        rows += [self.job('', 100), self.job('valid-zero', 0), self.job('valid', 1.25)]
        self.assertEqual(self.read({'job_forecasts': rows}), 1.25)
        self.assertEqual(self.read({'job_forecasts': [self.job('a', 1e308), self.job('b', 1e308)]}), 0)

    def test_job_forecasts_are_authoritative_even_when_empty_or_malformed(self):
        for value in ([], None, {}, 'invalid', [None, 1, {}]):
            with self.subTest(value=value):
                self.assertEqual(self.read({'job_forecasts': value, 'tasks': {'T001': {'approved_pending_card_hours_left': 100}}}), 0)

    def test_legacy_total_or_pending_only_data_is_not_approval_evidence(self):
        self.assertEqual(self.read({'tasks': {'T001': {'card_hours_left': 80, 'pending_card_hours_left': 60}}}), 0)
        self.assertEqual(self.read({'tasks': [{'task': 'T001', 'card_hours_left': 80, 'pending_card_hours_left': 60}]}), 0)

    def test_explicit_task_aggregates_are_deduplicated_and_honor_overview_exclusions(self):
        tasks = {'T001': {'card_hours_left': 100, 'approved_pending_card_hours_left': 7},
                 'T002': {'pending_card_hours_left': 100},
                 'T003': {'approved_pending_card_hours_left': 2}}
        self.assertEqual(self.read({'tasks': tasks}), 9)
        self.assertEqual(self.read({'tasks': tasks}, excluded_ids={'T001'}), 2)
        rows = [{'id': 'one', 'task': 'T001', 'approved_pending_card_hours_left': 7},
                {'id': 'two', 'task': 'T001', 'approved_pending_card_hours_left': 7},
                {'task': 'T003', 'approved_pending_card_hours_left': 2}]
        self.assertEqual(self.read({'tasks': rows}), 9)
        self.assertEqual(self.read({'tasks': rows}, excluded_ids={'T001'}), 2)

    def test_missing_stale_error_and_future_snapshots_do_not_count(self):
        self.assertEqual(read_queue_extra_hours(self.queue, NOW), 0)
        self.assertEqual(read_queue_extra_hours(None, NOW), 0)
        for extra in ({'stale': True}, {'error': 'fixture error'}, {'queue_support_error': 'fixture error'},
                      {'observed_at': (NOW - timedelta(minutes=21)).isoformat()},
                      {'observed_at': (NOW + timedelta(minutes=6)).isoformat()}, {'observed_at': 'invalid'}):
            with self.subTest(extra=extra):
                self.assertEqual(self.read({'job_forecasts': [self.job('valid', 7)], **extra}), 0)
        self.queue.write_text('{invalid', encoding='utf-8')
        self.assertEqual(read_queue_extra_hours(self.queue, NOW), 0)

    def test_patrol_merges_only_additional_approved_pending_jobs(self):
        overview = self.root / 'overview.json'
        value = dict(todo=[], automation={'enabled': False},
                     tickets=[dict(id='T001', task='task-one', approved=True, status='pending', gpu_hours=12)],
                     tasks=[dict(id='T001', approved=True, status='pending', gpu_hours=12)])
        overview.write_text(json.dumps(value), encoding='utf-8')
        before = overview.read_bytes()
        self.read({'job_forecasts': [self.job('T001', 12), self.job('another-job', 12, task='task-one'),
                                    self.job('extra', 3), self.job('extra', 3), self.job('last', 4),
                                    dict(self.job('running', 100), state='running')]})
        result = run_patrol_once(overview, self.root / 'cursor.json', self.root / 'outbox.jsonl', now=NOW, queue_estimate_path=self.queue)
        self.assertEqual(result['approved_hours'], 19)
        self.assertEqual((result['trigger_reason'], result['emitted']), ('low_runway', 1))
        self.assertEqual(overview.read_bytes(), before)

    def test_patrol_task_aggregate_overlap_is_excluded_without_losing_other_tasks(self):
        overview = self.root / 'overview.json'
        overview.write_text(json.dumps(dict(todo=[], tickets=[dict(id='T001', approved=True, status='pending', gpu_hours=12)])), encoding='utf-8')
        self.read({'tasks': {'T001': {'approved_pending_card_hours_left': 100}, 'T002': {'approved_pending_card_hours_left': 2}}})
        result = run_patrol_once(overview, self.root / 'cursor.json', self.root / 'outbox.jsonl', now=NOW, queue_estimate_path=self.queue)
        self.assertEqual(result['approved_hours'], 14)

    def test_numeric_hour_compatibility_rejects_boolean_nonfinite_and_overflow(self):
        for value in (True, False, None, [], {}, -1, '-1', 'bad', '', float('nan'), 'NaN', float('inf'), 'inf', '1e309', 10 ** 1000):
            with self.subTest(value=str(value)[:100]):
                self.assertEqual(finite_nonnegative_hours(value), 0)
        for value, expected in ((0, 0), ('0', 0), ('12.5', 12.5), (' 2e1 ', 20), (3.25, 3.25)):
            with self.subTest(value=value):
                self.assertEqual(finite_nonnegative_hours(value), expected)

    def test_bad_overview_and_extra_hours_cannot_hide_the_low_runway_signal(self):
        invalid = [True, None, -1, 'bad', float('nan'), float('inf'), 10 ** 1000]
        tickets = [dict(approved=True, status='pending', gpu_hours=value) for value in invalid]
        tickets += [dict(approved=True, status='pending', gpu_hours='2.5'),
                    dict(approved=False, status='pending', gpu_hours=100),
                    dict(approved=True, status='running', gpu_hours=100), None]
        for extra in invalid:
            with self.subTest(extra=str(extra)[:100]):
                verdict = should_trigger(tickets, [], NOW, extra_approved_hours=extra)
                self.assertEqual(verdict.approved_pending_hours, 2.5)
                self.assertEqual((verdict.trigger, verdict.reason), (True, 'low_runway'))
        self.assertEqual(should_trigger(tickets, [], NOW, extra_approved_hours='3.5').approved_pending_hours, 6)

    def test_total_overflow_is_unknown_capacity_not_sufficient_runway(self):
        huge = dict(approved=True, status='pending', gpu_hours=1e308)
        for tickets, extra in (([huge, huge], 0), ([huge], 1e308)):
            verdict = should_trigger(tickets, [], NOW, extra_approved_hours=extra)
            self.assertEqual(verdict.approved_pending_hours, 0)
            self.assertEqual((verdict.trigger, verdict.reason), (True, 'low_runway'))

    def test_invalid_overview_hours_do_not_exclude_a_valid_explicit_queue_job(self):
        overview = self.root / 'overview.json'
        overview.write_text(json.dumps(dict(todo=[], tickets=[dict(id='T001', approved=True, status='pending', gpu_hours=True)])), encoding='utf-8')
        self.read({'job_forecasts': [self.job('T001', 4)]})
        result = run_patrol_once(overview, self.root / 'cursor.json', self.root / 'outbox.jsonl', now=NOW, queue_estimate_path=self.queue)
        self.assertEqual(result['approved_hours'], 4)

    def patrol(self, tickets, rows, *, tasks=None):
        overview = self.root / 'overview.json'
        value = dict(todo=[], tickets=tickets, tasks=tasks or [], automation={'enabled': False})
        overview.write_text(json.dumps(value), encoding='utf-8')
        before = overview.read_bytes()
        self.read({'job_forecasts': rows})
        result = run_patrol_once(overview, self.root / 'cursor.json', self.root / 'outbox.jsonl', now=NOW, queue_estimate_path=self.queue)
        self.assertEqual(overview.read_bytes(), before)
        return result

    def test_exact_local_approval_fills_only_an_absent_remote_approval_field(self):
        unknown = self.job('job-one', 4, task='shared-task')
        unknown.pop('approved')
        self.assertEqual(self.read({'job_forecasts': [unknown]}), 0)
        self.assertEqual(self.read({'job_forecasts': [unknown]}, approved_ids={'job-one'}), 4)
        self.assertEqual(self.read({'job_forecasts': [unknown]}, approved_ids={'shared-task', 'other-job'}), 0)
        for explicit in (False, None, 0, 1, 'true', [], {}):
            with self.subTest(explicit=explicit):
                self.assertEqual(self.read({'job_forecasts': [dict(unknown, approved=explicit)]}, approved_ids={'job-one'}), 0)
        self.assertEqual(self.read({'job_forecasts': [dict(unknown, approved=True)]}), 4)

    def test_revocation_wins_over_old_remote_true_without_affecting_same_task_siblings(self):
        one = self.job('job-one', 7, task='shared-task')
        two = self.job('job-two', 3, task='shared-task')
        self.assertEqual(self.read({'job_forecasts': [one, two]}, approved_ids={'job-one'}, revoked_ids={'job-one'}), 3)
        one.pop('approved')
        self.assertEqual(self.read({'job_forecasts': [one, two]}, approved_ids={'job-one'}, revoked_ids={'job-one'}), 3)

    def test_pending_submitting_submitted_and_queue_states_preserve_approval_without_double_counting(self):
        ticket = dict(id='job-one', task='shared-task', approved=True, status='pending', gpu_hours=6)
        job = dict(id='job-one', task='shared-task', state='queued', pending_gpu_hours=6)
        for status in ('pending', 'submitting', 'submitted'):
            with self.subTest(status=status):
                result = self.patrol([dict(ticket, status=status)], [job])
                self.assertEqual(result['approved_hours'], 6)
        for state in ('running', 'blocked', 'succeeded', 'failed'):
            with self.subTest(queue_state=state):
                result = self.patrol([dict(ticket, status='submitted')], [dict(job, state=state)])
                self.assertEqual(result['approved_hours'], 0)

    def test_only_active_explicit_local_approvals_authorize_a_missing_queue_flag(self):
        job = dict(id='job-one', task='shared-task', state='queued', pending_gpu_hours=4)
        rows = [dict(id='job-one', status='submitted'),
                dict(id='job-one', approved=False, status='pending'),
                dict(id='job-one', approved=1, status='submitted'),
                dict(id='job-one', approved=True, status='staged'),
                dict(id='other-job', task='shared-task', approved=True, status='submitted'),
                dict(task='job-one', approved=True, status='submitted')]
        for ticket in rows:
            with self.subTest(ticket=ticket):
                self.assertEqual(self.patrol([ticket], [job])['approved_hours'], 0)

    def test_submitted_local_approval_does_not_override_explicit_queue_denial(self):
        ticket = dict(id='job-one', approved=True, status='submitted')
        for value in (False, None, 1, 'true'):
            with self.subTest(value=value):
                job = dict(id='job-one', state='queued', pending_gpu_hours=4, approved=value)
                self.assertEqual(self.patrol([ticket], [job])['approved_hours'], 0)

    def test_cancelled_finished_or_unapproved_local_ticket_revokes_remote_true(self):
        job = self.job('job-one', 7, task='shared-task')
        sibling = self.job('job-two', 3, task='shared-task')
        for status in ('cancelled', 'canceled', 'rejected', 'archived', 'done', 'failed'):
            with self.subTest(status=status):
                ticket = dict(id='job-one', task='shared-task', approved=True, status=status, gpu_hours=7)
                self.assertEqual(self.patrol([ticket], [job, sibling])['approved_hours'], 3)
        ticket = dict(id='job-one', task='shared-task', approved=False, status='submitted', gpu_hours=7)
        self.assertEqual(self.patrol([ticket], [job, sibling])['approved_hours'], 3)

    def test_duplicate_overview_projection_cannot_hide_a_revocation(self):
        old = dict(id='job-one', task='shared-task', approved=True, status='pending', gpu_hours=7)
        cancelled = dict(old, status='cancelled')
        job = self.job('job-one', 7, task='shared-task')
        self.assertEqual(self.patrol([old], [job], tasks=[cancelled])['approved_hours'], 0)
        self.assertEqual(self.patrol([cancelled], [job], tasks=[old])['approved_hours'], 0)

    def test_invalid_explicit_thresholds_are_rejected_before_any_patrol_write(self):
        overview = self.root / 'overview.json'
        overview.write_text(json.dumps(dict(todo=[], tickets=[])), encoding='utf-8')
        cursor, outbox = self.root / 'invalid-cursor.json', self.root / 'invalid-outbox.jsonl'
        for value in (True, False, -1, 0, 337, float('nan'), float('inf'), '48'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                run_patrol_once(overview, cursor, outbox, threshold_hours=value, now=NOW)
        self.assertFalse(cursor.exists())
        self.assertFalse(outbox.exists())

    def test_revocation_requires_job_evidence_and_preserves_confirmed_overview_hours(self):
        aggregate = {'tasks': {'shared-task': {'approved_pending_card_hours_left': 100}}}
        self.assertEqual(self.read(aggregate, revoked_ids={'revoked-job'}), 0)
        overview = self.root / 'overview.json'
        overview.write_text(json.dumps(dict(todo=[], tickets=[
            dict(id='revoked-job', task='shared-task', approved=False, status='submitted', gpu_hours=100),
            dict(id='confirmed-job', task='other-task', approved=True, status='pending', gpu_hours=3),
        ])), encoding='utf-8')
        self.read(aggregate)
        result = run_patrol_once(overview, self.root / 'cursor.json', self.root / 'outbox.jsonl', now=NOW, queue_estimate_path=self.queue)
        self.assertEqual(result['approved_hours'], 3)
        self.assertEqual((result['trigger_reason'], result['emitted']), ('low_runway', 1))


if __name__ == '__main__':
    unittest.main()
