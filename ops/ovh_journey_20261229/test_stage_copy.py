"""Focused copy tests with synthetic trees only."""
from pathlib import Path
import tempfile
import unittest
from stage import copy_sources


class CopyTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src = Path(tmp.name)/'input'
        self.dest = Path(tmp.name)/'output'
        self.bin = self.src/'node_modules/.bin'
        self.bin.mkdir(parents=True)
        self.exe = self.src/'node_modules/tool'
        self.exe.write_text('fixture')

    def test_external_source(self):
        (self.src/'config').symlink_to(self.src.parent)
        self.assertEqual(copy_sources(self.src,self.dest,False),1)
        self.assertFalse((self.dest/'config').is_symlink())

    def test_backend(self):
        (self.src/'settings.py').symlink_to(self.exe)
        (self.src/'manage.py').write_text('fixture')
        (self.src/'.env').write_text('private')
        self.assertEqual(copy_sources(self.src,self.dest,True),1)
        self.assertEqual([p.name for p in self.dest.rglob('*') if not p.is_dir()],['manage.py'])

    def test_internal(self):
        (self.bin/'absolute').symlink_to(self.exe)
        (self.bin/'relative').symlink_to('../tool')
        self.assertEqual(copy_sources(self.src,self.dest,False),0)
        for name in ['absolute','relative']:
            link = self.dest/'node_modules/.bin'/name
            self.assertFalse(link.readlink().is_absolute())
            self.assertEqual(link.resolve(),self.dest/'node_modules/tool')

    def test_escape_and_missing(self):
        for name, dest in [('up','../../outside'),('broken','../missing'),
                           ('absolute',self.src.parent),('cycle','cycle')]:
            (self.bin/name).symlink_to(dest)
        self.assertEqual(copy_sources(self.src,self.dest,False),4)
        self.assertFalse(list((self.dest/'node_modules/.bin').iterdir()))

    def test_no_overwrite(self):
        self.dest.mkdir()
        with self.assertRaises(FileExistsError):
            copy_sources(self.src,self.dest,False)


if __name__ == '__main__':
    unittest.main()
