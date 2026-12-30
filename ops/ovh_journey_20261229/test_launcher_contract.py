import unittest, tempfile, pwd, os
from pathlib import Path
from unittest.mock import patch
import launcher_contract as lc
class Rules(unittest.TestCase):
    def test_secret(self):
        s=lc.structure(b'privateVariable=os.environ["CREDENTIALS_DIRECTORY"] # confidential\napi_key="password"\n')
        self.assertIn('CREDENTIALS_DIRECTORY',s[1])
        for x in ('privateVariable','confidential','api_key','password'):self.assertNotIn(x,str(s))
    def test_check(self):
        self.assertEqual(lc.structure(b'if Path(".next/cache").stat().st_uid != 0: raise RuntimeError("stop")')[1],"if Path ( '.next/cache' ) . stat ( ) . st_uid != 0 : raise RuntimeError ( <text> )")
    def test_host(self):
        with patch('socket.gethostname',return_value='wrong'),self.assertRaisesRegex(SystemExit,'host'):lc.main()
    def test_source(self):
        with patch.object(Path,'is_file',return_value=True),patch.object(Path,'resolve',lambda s:s),patch.object(Path,'stat') as st,patch.object(Path,'read_bytes',return_value=b'test'),patch.object(lc,'PIN',lc.hashlib.sha256(b'test').hexdigest()):
            st.return_value.st_uid=0;st.return_value.st_mode=0o550;st.return_value.st_size=4
            self.assertEqual(lc.source('{ path=/usr/bin/python3 ; argv[]=/usr/bin/python3 -I /etc/act-development-boot/start.py ; }'),b'test')
    def test_meta(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/'alias').symlink_to(p)
            self.assertTrue(lc.meta(p/'alias',pwd.getpwuid(os.getuid())).startswith('link'))
    def test_main(self):
        from io import StringIO
        with tempfile.TemporaryDirectory() as d:
            props={'User':'act-web','WorkingDirectory':str(Path.cwd()),'MainPID':str(os.getpid())}
            with patch('socket.gethostname',return_value='vps-746cb6a8'),patch('os.getuid',return_value=0),patch.object(lc,'OLD',Path.cwd()),patch.object(lc,'NEW',Path(d)),patch.object(lc,'prop',side_effect=props.get),patch.object(lc,'source',return_value=b'pass'),patch.object(lc.subprocess,'check_output',return_value=b'{"data":[["exec",["exec"]]]}'),patch.object(lc.subprocess,'run'),patch.object(lc.pwd,'getpwnam',return_value=pwd.getpwuid(os.geteuid())),patch('sys.stdout',new_callable=StringIO) as out:
                lc.main()
                self.assertIn('READ_ONLY_COMPLETE',out.getvalue())
