"""Environment-selected ports and local initialization are real entry contracts."""
import contextlib,importlib.util,io,json,os,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from board import __main__ as cli
ROOT=Path(__file__).resolve().parents[1]
TEST_ROOT=ROOT/'work/tests';TEST_ROOT.mkdir(parents=True,exist_ok=True);tempfile.tempdir=str(TEST_ROOT)
spec=importlib.util.spec_from_file_location('board_bootstrap_under_test',ROOT/'scripts/bootstrap.py')
bootstrap=importlib.util.module_from_spec(spec);spec.loader.exec_module(bootstrap)

class StartupDefaults(unittest.TestCase):
    def parse_both(self,extra=()):
        return [cli.parse_args(['start','Fictional project',*extra]),bootstrap.parse_args(['Fictional project',*extra])]
    def test_regular_default_stays_8780(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(bootstrap,'ROOT',Path(folder)),patch.dict(os.environ,{},clear=True):
            self.assertEqual([a.port for a in self.parse_both()],[8780,8780])
    def test_opening_it_again_keeps_the_address(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(bootstrap,'ROOT',Path(folder)),patch.dict(os.environ,{},clear=True):
            record=Path(folder)/'data/service.json';record.parent.mkdir()
            record.write_text(json.dumps(dict(pid=1,port=8785)),encoding='utf-8')
            self.assertEqual([bootstrap.parse_args(extra).port for extra in ([],['--port','8790'])],[8785,8790])
            record.write_text('{"pid": 1',encoding='utf-8')
            self.assertEqual(bootstrap.parse_args([]).port,8780)
    def test_starting_asks_nothing_even_in_front_of_a_terminal(self):
        # Assistants give their commands a console nobody types into; a question there would wait for ever.
        def start(folder,*said):
            if os.name=='nt':keyboard,other=subprocess.DEVNULL,None                   # NUL counts as a terminal on Windows.
            else:
                import pty
                other,keyboard=pty.openpty()
            try:
                return subprocess.run([sys.executable,'-B','-m','board','start',*said,'--data-dir',folder,'--init-only'],
                                      cwd=ROOT,stdin=keyboard,capture_output=True,text=True,encoding='utf-8',timeout=30)
            finally:
                if other is not None:os.close(other),os.close(keyboard)
        with tempfile.TemporaryDirectory() as folder:
            first=start(folder);self.assertEqual(first.returncode,0,first.stderr)
            kept=lambda:json.loads((Path(folder)/'project.json').read_text(encoding='utf-8'))
            self.assertIn(kept()['name'],cli.project.UNNAMED)
            later=start(folder,'Do cats know their names','--question','Do they turn round?','--deliverable','One table','--user-name','Robin')
            self.assertEqual(later.returncode,0,later.stderr)
            self.assertEqual([kept()[key] for key in ('name','question','deliverable','user_name','onboarding_complete')],
                             ['Do cats know their names','Do they turn round?','One table','Robin',True])
            other=start(folder,'Something else')                                      # A named project is not renamed by accident.
            self.assertEqual((other.returncode,kept()['name']),(2,'Do cats know their names'))
            self.assertIn('Do cats know their names',other.stderr)
    def test_environment_port_is_used_by_both_entries(self):
        with patch.dict(os.environ,{'RESEARCH_BOARD_PORT':'8790'}):self.assertEqual([a.port for a in self.parse_both()],[8790,8790])
    def test_explicit_port_overrides_environment(self):
        with patch.dict(os.environ,{'RESEARCH_BOARD_PORT':'8790'}):self.assertEqual([a.port for a in self.parse_both(['--port','8782'])],[8782,8782])
    def test_invalid_environment_port_is_rejected_before_initialization(self):
        for value in ['wrong','80','65536']:
            with patch.dict(os.environ,{'RESEARCH_BOARD_PORT':value}),contextlib.redirect_stderr(io.StringIO()):
                for parse,args in [(cli.parse_args,['start','Fictional project']),(bootstrap.parse_args,['Fictional project'])]:
                    with self.assertRaises(SystemExit):parse(args)
    def test_cli_initialization_creates_the_local_project(self):
        with tempfile.TemporaryDirectory() as folder:
            args=['board','start','Fictional local project','--data-dir',folder,'--init-only',
                  '--question','Does the local project initialize?','--deliverable','A small local check']
            output=io.StringIO()
            with patch.object(sys,'argv',args),contextlib.redirect_stdout(output):
                cli.main()
            self.assertTrue(json.loads(output.getvalue())['initialized'])
            self.assertTrue((Path(folder)/'project.json').is_file())

if __name__=='__main__':unittest.main()
