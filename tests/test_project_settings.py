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

    def test_a_project_described_from_the_start_opens_without_the_opening_note(self):
        project.initialize(self.root,'Example','Research question','Comparison report')
        self.assertEqual(storage.read(self.root/'overview.json')['todo'],[])

    def test_the_facts_may_come_one_at_a_time(self):
        project.initialize(self.root,'New project',language='en')
        todo=lambda:[row['what'] for row in storage.read(self.root/'overview.json')['todo']]
        self.assertFalse(project.about(self.root,question='Research question')['onboarding_complete'])
        self.assertEqual(todo(),[project.FIRST_STEP['what']])
        done=project.about(self.root,deliverable='Comparison report',user_name='Captain')
        self.assertEqual((done['onboarding_complete'],done['question'],done['user_name']),(True,'Research question','Captain'))
        self.assertEqual(todo(),[])

    def test_a_new_name_shows_everywhere_and_the_work_stays(self):
        project.initialize(self.root,'New project',language='en')
        table=self.root/'board.md';table.write_text(table.read_text(encoding='utf-8')+'| T001 | Record meows | running | GPT |\n',encoding='utf-8')
        storage.update_json(self.root,'overview.json',lambda o:o['progress_lines'].append(dict(line='Course',text='week 2')))
        before=storage.read(self.root/'project.json')
        after=project.about(self.root,name='Do cats know their names')
        self.assertEqual({**before,'name':'Do cats know their names'},after)
        overview=storage.read(self.root/'overview.json')
        self.assertEqual([row['line'] for row in overview['progress_lines']],['Do cats know their names','Course'])
        self.assertEqual(overview['tree'][0]['title'],'Do cats know their names')
        lines=table.read_text(encoding='utf-8').splitlines()
        self.assertEqual((lines[0],lines[-1]),('# Do cats know their names','| T001 | Record meows | running | GPT |'))
        for wrong in ['',' ','x'*121,7]:
            with self.assertRaises(ValueError):project.about(self.root,name=wrong)

if __name__=='__main__':unittest.main()
