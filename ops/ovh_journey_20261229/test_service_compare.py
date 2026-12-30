import service_compare as sc
import unittest,json
from unittest.mock import patch,Mock
from io import StringIO
class Compare(unittest.TestCase):
    def test_argv(self):
        with patch.object(sc,'call',return_value=json.dumps({'data':[['/etc/act-web/run',['/etc/act-web/run'],False]]})):
            self.assertEqual(sc.command(),['/etc/act-web/run'])
    def test_fallback(self):
        with patch.object(sc,'call',side_effect=['bad','{ path=/usr/local/bin/act ; argv[]=/usr/local/bin/act ; ignore_errors=no }']):
            self.assertEqual(sc.command(),['/usr/local/bin/act'])
    def test_no_values(self):
        with patch.object(sc,'script',return_value=b'test -L node_modules || exit 1 # secret'),patch('sys.stdout',new_callable=StringIO) as out:
            sc.summary(['/etc/act-web/secret'])
            self.assertNotIn('secret',out.getvalue())
            self.assertIn('link_test',out.getvalue())
        self.assertEqual(sc.errors('private: EADDRINUSE'),['EADDRINUSE'])
    def test_unsafe(self):
        for p in ['/etc/shadow','/root/secret','/etc/act-x/../shadow','--help','/proc/1/environ']:
            self.assertIsNone(sc.script(p))
    def test_ns(self):
        with patch('os.getuid',return_value=101),patch('os.readlink',return_value='net:[1]'),patch('sys.argv',['','net:[1]']),patch('subprocess.Popen') as launch:
            with self.assertRaises(AssertionError):exec(sc.INSIDE,{})
            launch.assert_not_called()
    def test_ro(self):
        with patch('os.getuid',return_value=101),patch('os.readlink',return_value='net:[2]'),patch('sys.argv',['','net:[1]']),patch('os.statvfs',return_value=Mock(f_flag=0)),patch('subprocess.Popen') as launch:
            with self.assertRaises(AssertionError):exec(sc.INSIDE,{})
            launch.assert_not_called()
