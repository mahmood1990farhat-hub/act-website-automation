import sysconfig
import tempfile
import unittest
from pathlib import Path
from stage import stage_math_links, missing_sonames, MATH_LIBS


class NativeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.arch = sysconfig.get_config_var('MULTIARCH')
        self.lib = base/'usr/lib'
        self.alt = base/'etc/alternatives'
        self.jail = base/'sandbox'
        self.alt.mkdir(parents=True)
        (self.jail/'etc').mkdir(parents=True)
        (self.lib/self.arch/'impl').mkdir(parents=True)
        for name in MATH_LIBS:
            real = self.lib/self.arch/'impl'/name
            real.touch()
            link = self.alt/(name+'-'+self.arch)
            link.symlink_to(real)
            (self.lib/self.arch/name).symlink_to(link)

    def test_only_math(self):
        (self.alt/'unrelated').touch()
        self.assertEqual(stage_math_links(self.jail,self.lib,self.alt),list(MATH_LIBS))
        copies = list((self.jail/'etc/alternatives').iterdir())
        self.assertEqual(len(copies),2)
        for link in copies:
            self.assertEqual(link.readlink(),(self.alt/link.name).resolve())

    def test_reject_escape(self):
        link = self.alt/(MATH_LIBS[0]+'-'+self.arch)
        link.unlink()
        link.symlink_to(Path(__file__).resolve())
        with self.assertRaises(SystemExit):
            stage_math_links(self.jail,self.lib,self.alt)

    def test_missing(self):
        for name in MATH_LIBS:
            log = f'OSError: {name}: cannot open shared object file: No such file or directory'
            self.assertEqual(missing_sonames(log),[name])

    def test_other_error(self):
        self.assertEqual(missing_sonames('OSError: [Errno 2] No such file or directory'),[])


if __name__ == '__main__':
    unittest.main()
