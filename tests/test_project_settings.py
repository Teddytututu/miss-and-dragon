"""Project settings preserve ongoing work after onboarding."""
from pathlib import Path
import copy,tempfile,unittest
from board import project,storage

class ProjectSettings(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)

    def test_regular_save_preserves_all_overview_state(self):
        project.initialize(self.root,'Example','Original question','Original report')
        overview=storage.read(self.root/'overview.json')
        overview.update(todo=[dict(what='Review results',when='Today')],
                        progress_lines=[dict(line='Experiment',text='Measured results')],
                        tree=[dict(title='Example',status='done',summary='Reviewed',children=[])])
        storage.write(self.root/'overview.json',overview)
        expected=copy.deepcopy(overview)
        result=project.configure(self.root,'Revised question','Revised report','Example name')
        self.assertEqual(result['question'],'Revised question')
        self.assertEqual(result['deliverable'],'Revised report')
        self.assertEqual(result['user_name'],'Example name')
        self.assertEqual(storage.read(self.root/'overview.json'),expected)

    def test_first_configuration_replaces_only_onboarding_placeholders(self):
        project.initialize(self.root,'Example')
        project.configure(self.root,'Research question','Comparison report')
        overview=storage.read(self.root/'overview.json')
        self.assertEqual(overview['todo'],[])
        self.assertEqual(overview['progress_lines'],[dict(line='Example',text='Research question')])
        self.assertEqual(overview['tree'][0]['status'],'doing')
        self.assertEqual(overview['tree'][0]['summary'],'Comparison report')

if __name__=='__main__':unittest.main()
