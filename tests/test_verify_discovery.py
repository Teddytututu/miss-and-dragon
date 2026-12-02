"""The verify entry discovers all test modules without recursively running them."""
import importlib.util,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]

class VerifyDiscovery(unittest.TestCase):
    def test_release_contains_every_discovered_test_module(self):
        spec=importlib.util.spec_from_file_location('release_entry',ROOT/'scripts/release.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        included=set(module.files())
        expected={p.relative_to(ROOT).as_posix() for p in (ROOT/'tests').glob('test_*.py')}
        self.assertEqual(expected-included,set())

    def test_non_versioned_regressions_are_in_the_discovered_suite(self):
        spec=importlib.util.spec_from_file_location('verify_entry',ROOT/'scripts/verify.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        real_discover=unittest.defaultTestLoader.discover
        observed=[]
        def capture(*args,**kwargs):
            suite=real_discover(*args,**kwargs)
            def walk(s):
                for item in s:
                    if isinstance(item,unittest.TestSuite):walk(item)
                    else:observed.append(item.id())
            walk(suite)
            return unittest.TestSuite()
        with patch.object(module,'check_eol',return_value=0),patch.object(module.sys,'prefix',str(ROOT/'.venv')),patch.object(unittest.defaultTestLoader,'discover',side_effect=capture):
            self.assertEqual(module.main(),0)
        for name in ['test_portfolio_demo','test_report_kit_privacy','test_project_settings']:
            self.assertTrue(any(name in value for value in observed),name)

if __name__=='__main__':unittest.main()
