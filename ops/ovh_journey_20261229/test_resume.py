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

class ReviewedFixtures(unittest.TestCase):
    def test_only_exact_fixtures(self):
        import release
        row=[999,'2020-01-01','driver_on_the_way',True,True,True,'12:00:00',True]
        with patch.object(release,'REVIEWED_TESTS',{release.sha(b'999|2020-01-01|12:00:00|True')}):
            self.assertEqual(release.outstanding([row]),[])
            for idx,val in enumerate([1000,'2020-02-01','active',False,False,False,'13:00:00',False]):
                changed=row.copy()
                changed[idx]=val
                self.assertEqual(release.outstanding([row,changed]),[changed[0]])

    def test_owner_reviewed_booking(self):
        from release import outstanding
        row=[38,'2026-12-30','driver_on_the_way',True,True,True,'12:22:00',True]
        self.assertEqual(outstanding([row]),[])
        for index,value in [(0,40),(1,'2026-12-31'),(2,'active'),(3,False),(4,False),(5,False),(6,'12:23:00'),(7,False)]:
            other=row.copy()
            other[index]=value
            self.assertEqual(outstanding([row,other]),[other[0]])

    def test_schema_snapshot(self):
        with patch('release.subprocess.run') as db:
            db.return_value=SimpleNamespace(returncode=0,stdout='on|t|9|t|t|[]|1|t')
            self.assertTrue(schema_check())
            db.return_value.stdout='on|t|9|t|t|[[99,"2026-12-30","active",true,true,true,"12:22:00",true]]|1|t'
            self.assertFalse(schema_check())
