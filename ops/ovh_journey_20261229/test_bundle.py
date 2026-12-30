from pathlib import Path
import tempfile
import unittest
from bundle import snapshot,verify,UNITS,NAME
from routes import preview


class BundleTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        unit=self.root/'sample.service'
        unit.write_text('[Service]\nExecStart=/usr/bin/true\n')
        self.settings={'WorkingDirectory':'/previous','NeedDaemonReload':'no',
                       'FragmentPath':str(unit),'ActiveState':'active'}

    def render(self,unit='full-api'):
        def show(name,key):
            if key=='Environment':
                return 'HIDDEN=private'+(' PYTHONPATH=/config:/previous:/other' if unit!='dev-web' else '')
            return self.settings.get(key,'')
        return snapshot(unit,'/previous','/new',show,preview)

    def test_roundtrip_and_systemd(self):
        new,old={},{}
        for unit in UNITS:
            new[unit],old[unit],info=self.render(unit)
            self.assertNotIn('HIDDEN',str((new[unit],old[unit],info)))
            self.assertEqual(new[unit].replace('/new','/previous'),old[unit])
        self.assertIn('/config:/new:/other',new['schedule'])
        self.assertNotIn('Environment',new['dev-web'])
        verify(self.root/'draft',new)
        verify(self.root/'old',old)

    def test_stop_on_drift(self):
        for key,value in [('ExecStartPre','/previous/bin/tool'),('NeedDaemonReload','yes'),
                          ('DropInPaths','/test/'+NAME),('EnvironmentFiles','secret'),
                          ('WorkingDirectory','/different')]:
            with self.subTest(key=key):
                self.settings[key]=value
                with self.assertRaises(SystemExit):
                    self.render()
                self.settings.pop(key)
                self.settings.update(WorkingDirectory='/previous',NeedDaemonReload='no')
