import tempfile, unittest
from pathlib import Path
from release import reuse,build_digest,record_candidate,schema_check
from unittest.mock import patch
from types import SimpleNamespace

class ResumeTest(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.p=Path(t.name)

    def test_open_trips_block(self):
        with patch('release.subprocess.run',return_value=SimpleNamespace(returncode=0,stdout='on|t|9|t|t|6|1|t')):
            with self.assertRaises(SystemExit):
                record_candidate(self.p,{'build':'123'},schema_check())
        self.assertTrue((self.p/'candidate-only.json').exists())
        self.assertFalse((self.p/'receipt.json').exists())

    def test_changes(self):
        (self.p/'file').write_text('a')
        d=build_digest(self.p)
        (self.p/'file').write_text('b')
        self.assertNotEqual(d,build_digest(self.p))
        (self.p/'link').symlink_to('file')
        with self.assertRaises(SystemExit):
            build_digest(self.p)

    def test_path_guard(self):
        with self.assertRaises(SystemExit):
            reuse(str(self.p))

    def test_previous_record(self):
        for build in ['one','two']:
            with self.assertRaises(SystemExit):
                record_candidate(self.p,{'build':build},False)
        self.assertIn('one',(self.p/'candidate-only.json').read_text())
