"""The wrapper authorizes the final parsed operation and identity."""
from pathlib import Path
import json,subprocess,sys,tempfile,unittest
from board import project
ROOT=Path(__file__).resolve().parents[1]

class AgentIdentity(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);project.initialize(self.root,'Example','Question','Report')

    def agent(self,*args):
        p=subprocess.run([sys.executable,str(ROOT/'scripts/agent.py'),'--as','GPT','--data-dir',str(self.root),*args],capture_output=True,text=True,encoding='utf-8')
        return p,json.loads(p.stdout)

    def test_duplicate_actor_is_rejected_before_running_integration(self):
        p,value=self.agent('integrate','current','--actor','GPT','--actor','Claude')
        self.assertEqual(p.returncode,1,value)
        self.assertIn('Repeated --actor',value['error'])

    def test_equals_actor_is_checked_as_the_explicit_identity(self):
        p,value=self.agent('integrate','current','--actor=Claude')
        self.assertEqual(p.returncode,1,value)
        self.assertIn('acting assistant',value['error'])

    def test_abbreviated_and_equals_actor_cannot_repeat_or_change_identity(self):
        p,value=self.agent('integrate','current','--act=Claude')
        self.assertEqual(p.returncode,1,value)
        self.assertIn('acting assistant',value['error'])
        p,value=self.agent('integrate','current','--actor=GPT','--act','GPT')
        self.assertEqual(p.returncode,1,value)
        self.assertIn('Repeated --actor',value['error'])

    def test_packet_review_is_authorized_after_options_are_parsed(self):
        p,value=self.agent('packet','Example','--packet-dir',str(self.root/'other'),'review','--version','unknown','--decision','accepted','--note','Reviewed')
        self.assertEqual(p.returncode,1,value)
        self.assertIn('Lead review',value['error'])

    def test_default_actor_remains_the_acting_assistant(self):
        p,value=self.agent('integrate','current')
        self.assertEqual(p.returncode,0,value)

if __name__=='__main__':unittest.main()
