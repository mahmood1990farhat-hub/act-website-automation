import unittest
from unittest.mock import patch
from types import SimpleNamespace
from io import StringIO
import inspect_v4 as v

class Evidence(unittest.TestCase):
    def test_redaction(self):
        self.assertEqual(v.classify(['EACCES: permission denied /srv/private/node_modules/secret',None]),
                         {'denied':1,'location_node_modules':1,'location_/srv/':1})
    def test_paths(self):
        self.assertEqual(v.classify(['GET /en HTTP/1.1" 200','GET /api/driver/trips/ 401','GET /_next/static/example.js 404']),
                         {'/en_200':1,'/api/driver/trips/_401':1,'asset_404':1})
    def test_database(self):
        with patch.object(v,'run',return_value=SimpleNamespace(returncode=0,stdout='secret')) as run,patch('sys.stdout',new_callable=StringIO) as out:
            v.check_db()
            self.assertIn('BEGIN READ ONLY',run.call_args.args[0][-1])
            self.assertNotIn('secret',out.getvalue())
    def test_group(self):
        with patch.object(v,'run',return_value=SimpleNamespace(returncode=0,stdout='{"_SYSTEMD_INVOCATION_ID":"secret","MESSAGE":"secret failed to start"}')),patch('sys.stdout',new_callable=StringIO) as out:
            v.journal('test',1,2)
            self.assertNotIn('secret',out.getvalue())
            self.assertIn('exit',out.getvalue())
