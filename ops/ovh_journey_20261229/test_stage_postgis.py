import tempfile
import unittest
from pathlib import Path
from stage import install_control, postgis_link, verify_pair, PROBE


ERROR = """django.db.utils.NotSupportedError: extension "postgis" is not available
DETAIL: Could not open extension control file "/usr/share/postgresql/15/extension/postgis.control": No such file or directory"""


class PostgisTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ext = self.root/'extensions'
        self.alt = self.root/'alternatives'
        self.jail = self.root/'staging'
        (self.jail/'etc/alternatives').mkdir(parents=True)
        self.ext.mkdir()
        self.alt.mkdir()
        self.target = self.ext/'postgis-3.control'
        self.target.touch()
        self.link = self.alt/'postgresql-15-postgis.control'
        self.link.symlink_to(self.target)
        (self.ext/'postgis.control').symlink_to(self.link)
        for name in ('baseline','journey'):
            (self.root/(name+'.log')).write_text(ERROR)

    def test_matching_logs(self):
        verify_pair(self.root)

    def test_other_failure(self):
        (self.root/'journey.log').write_text(ERROR.replace('postgis','hstore'))
        with self.assertRaises(SystemExit):
            verify_pair(self.root)

    def test_log_link(self):
        (self.root/'baseline.log').unlink()
        (self.root/'baseline.log').symlink_to(self.root/'journey.log')
        with self.assertRaises(SystemExit):
            verify_pair(self.root)

    def test_private_link(self):
        install_control(self.jail,postgis_link(self.ext,self.alt))
        self.assertEqual((self.jail/'etc/alternatives'/self.link.name).resolve(),self.target)
        self.assertEqual(self.link.readlink(),self.target)

    def test_outside_target(self):
        self.link.unlink()
        self.link.symlink_to(self.root/'baseline.log')
        with self.assertRaises(SystemExit):
            postgis_link(self.ext,self.alt)

    def test_transaction_guard(self):
        self.assertLess(PROBE.index('data_directory'),PROBE.index('CREATE EXTENSION'))
        self.assertTrue(PROBE.endswith('ROLLBACK;'))


if __name__ == '__main__':
    unittest.main()
