from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from stage import stage_python


class RuntimeCopy(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root/'original'
        self.dest = self.root/'copy'
        self.version = subprocess.check_output(
            ['/usr/bin/python3','-c','import sys;print("%s.%s"%sys.version_info[:2])'],
            text=True).strip()
        self.rel = Path('lib', 'python'+self.version, 'site-packages')
        self.package = self.source/self.rel/'django'
        self.package.mkdir(parents=True)
        self.fixture = self.package/'__init__.py'
        self.fixture.write_text('isolated_fixture = True')
        self.fixture.chmod(0o600)

    def test_relocated_interpreter(self):
        (self.source/'bin').mkdir()
        (self.source/'bin/python').symlink_to('/missing/runtime')
        self.assertEqual(stage_python(self.source,self.dest,self.version),0)
        executable = self.dest/'bin/python'
        result = subprocess.check_output([executable,'-IB','-c',
            'import sys,django;assert django.isolated_fixture;print(sys.prefix)'],text=True)
        self.assertEqual(result.strip(),str(self.dest))
        self.assertEqual(self.fixture.stat().st_mode & 0o777,0o600)
        self.assertFalse(self.fixture.samefile(self.dest/self.rel/'django/__init__.py'))

    def test_excludes_link_and_env(self):
        (self.package/'external').symlink_to(self.root)
        (self.package/'.env').write_text('fixture')
        self.assertEqual(stage_python(self.source,self.dest,self.version),1)
        self.assertEqual([p.name for p in (self.dest/self.rel/'django').iterdir()],['__init__.py'])

    def test_missing_package(self):
        self.fixture.unlink()
        with self.assertRaises(SystemExit):
            stage_python(self.source,self.dest,self.version)

    def test_wrong_source(self):
        outside = self.root/'other'
        (self.source/self.rel).rename(outside)
        (self.source/self.rel).symlink_to(outside)
        with self.assertRaises(SystemExit):
            stage_python(self.source,self.dest,self.version)


if __name__ == '__main__':
    unittest.main()
