import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from stage import copy_sources, dependency_root, verify_network


class Sandbox(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.live = self.base/'website'
        self.web = self.live/'build'
        self.web.mkdir(parents=True)
        self.deps = self.live/'shared/node_modules'
        for pkg, version in [('next','16.5.2'),('react','19.3.1'),('react-dom','19.3.1'),('typescript','5.8.3')]:
            path = self.deps/pkg
            path.mkdir(parents=True)
            (path/'package.json').write_text(json.dumps(dict(version=version)))
        cli = self.deps/'next/dist/bin/next'
        cli.parent.mkdir(parents=True)
        cli.write_text('test')
        (self.deps/'.bin').mkdir()
        (self.deps/'.bin/next').symlink_to('../next/dist/bin/next')
        (self.web/'node_modules').symlink_to(self.deps)

    def test_separate_copy(self):
        dest = self.base/'copy'
        deps = dependency_root(self.web,self.live)
        self.assertEqual(copy_sources(self.web,dest,False,deps),0)
        root = dependency_root(dest,dest)
        self.assertEqual(root,dest/'node_modules')
        self.assertFalse(root.is_symlink())
        (root/'.bin/next').write_text('changed')
        self.assertEqual((deps/'.bin/next').read_text(),'test')

    def test_wrong_location(self):
        with self.assertRaises(SystemExit):
            dependency_root(self.web,self.web)

    def test_drift(self):
        (self.deps/'react/package.json').write_text('{"version":"other"}')
        with self.assertRaises(SystemExit):
            dependency_root(self.web,self.live)

    @patch('stage.os.readlink',return_value='net:[1]')
    def test_same_network(self, _):
        with self.assertRaises(SystemExit):
            verify_network('net:[1]')

    @patch('stage.os.readlink',return_value='net:[2]')
    def test_interfaces(self, _):
        with patch.object(Path,'read_text',return_value='header\nheader\n lo: 0'):
            verify_network('net:[1]')
        for tail in ['', 'lo: 0\neth0: 0']:
            with patch.object(Path,'read_text',return_value='header\nheader\n'+tail):
                with self.assertRaises(SystemExit):
                    verify_network('net:[1]')


if __name__ == '__main__':
    unittest.main()
