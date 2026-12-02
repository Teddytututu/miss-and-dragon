"""Delivered work and wall-clock deadlines participate in wake planning."""
from pathlib import Path
import tempfile,unittest
from board import project,scheduler,storage

class SchedulerRegressions(unittest.TestCase):
    def test_delivered_work_is_pending_review_in_both_ledger_formats(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);project.initialize(root,'Example','Question','Report')
            (root/'board.md').write_text('| T001 | Result | delivered · awaiting review | GPT |\n',encoding='utf-8')
            storage.write(root/'attachments/state.json',{'tasks':{'T002':{'owner':'GPT','status':'delivered · awaiting review'}}})
            jobs=scheduler.work_state(root)['GPT']
            self.assertEqual(jobs['review'],2)
            result=scheduler.compute_schedule({'GPT':{'remaining':.03}}, {'GPT':jobs},now=1800000000)
            self.assertFalse(result['agents']['GPT']['paused'])

    def test_unix_deadline_uses_twenty_minute_urgent_cadence(self):
        now=1800000000
        for deadline in [now,now+3600,now+7200]:
            with self.subTest(deadline=deadline):
                value=scheduler.compute_schedule({}, {'GPT':{'active':1,'deadline_unix':deadline}},now=now)
                self.assertEqual(value['agents']['GPT']['interval_minutes'],20)
        ordinary=scheduler.compute_schedule({}, {'GPT':{'active':1,'deadline_unix':now+7201}},now=now)
        self.assertGreater(ordinary['agents']['GPT']['interval_minutes'],20)

if __name__=='__main__':unittest.main()
