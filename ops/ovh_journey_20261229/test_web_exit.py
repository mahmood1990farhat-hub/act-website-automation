import unittest,web_exit as w
from unittest.mock import patch,Mock
from io import StringIO
class TestWeb(unittest.TestCase):
    def test_events(self):
        self.assertEqual(w.events('secret: Main process exited, code=exited, status=200/CHDIR'),['code=exited','status=200','CHDIR'])
        self.assertEqual(w.events('status=15/TERM'),['status=15','TERM'])
    def test_labels(self):
        self.assertEqual(w.classify('EACCES secret.next.config'),['EACCES','next.config'])
    def test_namespace_guard(self):
        with patch('os.getuid',return_value=101),patch('os.readlink',return_value='net:[1]'),patch('sys.argv',['','net:[1]']),patch('subprocess.Popen') as launch:
            with self.assertRaises(AssertionError):exec(w.INSIDE,{})
            launch.assert_not_called()
    def test_readonly_guard(self):
        with patch('os.getuid',return_value=101),patch('os.readlink',return_value='net:[2]'),patch('sys.argv',['','net:[1]']),patch('os.statvfs',return_value=Mock(f_flag=0)),patch('subprocess.Popen') as launch:
            with self.assertRaises(AssertionError):exec(w.INSIDE,{})
            launch.assert_not_called()
    def test_child_failure(self):
        with patch('os.getuid',return_value=101),patch('os.readlink',return_value='net:[2]'),patch('sys.argv',['','net:[1]','node']),patch('os.statvfs',return_value=Mock(f_flag=1)),patch('pathlib.Path.read_text',return_value='one\ntwo\nlo: 0'),patch('subprocess.Popen') as launch,patch('sys.stdout',new_callable=StringIO) as out:
            launch.return_value.poll.return_value=1
            launch.return_value.returncode=1
            with self.assertRaises(SystemExit):exec(w.INSIDE,{})
            self.assertIn('EXIT 1',out.getvalue())
