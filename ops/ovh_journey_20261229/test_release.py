import tempfile, unittest, shutil
from pathlib import Path
from release import helper,public_config,public_parity,overlay,switch_files,TOOLS

class R1(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.drafts={u:b'[Service]\nWorkingDirectory=/new\n' for u in ('full-api','full-confirm','schedule','dev-web')}

    def test_preserve_and_reverse(self):
        p=self.root/'act-full-api.service.d'
        p.mkdir()
        existing=p/'99-existing.conf'
        existing.write_bytes(b'unchanged')
        switch_files(self.root,self.drafts)
        with self.assertRaises(SystemExit):
            switch_files(self.root,self.drafts)
        switch_files(self.root,self.drafts,True)
        self.assertEqual(list(self.root.rglob('*.conf')),[existing])
        self.assertEqual(existing.read_bytes(),b'unchanged')

    def test_refuse_drift(self):
        switch_files(self.root,self.drafts)
        next(self.root.rglob('*.conf')).write_bytes(b'newer')
        with self.assertRaises(SystemExit):
            switch_files(self.root,self.drafts,True)
        self.assertEqual(len(list(self.root.rglob('*.conf'))),4)

    def test_public_only(self):
        (self.root/'.env.production').write_text('NEXT_PUBLIC_TEST=someexample\nSECRET=ignored\n')
        cfg=public_config(self.root,{'SECRET':'private'})
        self.assertEqual(cfg,{'NEXT_PUBLIC_TEST':'someexample'})
        d=self.root/'.next/static'
        d.mkdir(parents=True)
        (d/'x.js').write_bytes(b'pk_test_example someexample')
        self.assertEqual(public_parity(self.root,cfg),({b'pk_test_example'},set(cfg)))
        for val in ['pk_live_synthetic','sk_test_synthetic']:
            with self.assertRaises(SystemExit):
                public_config(self.root,{'NEXT_PUBLIC_TEST':val})

    def test_pins(self):
        for name in TOOLS:
            helper(name,Path(__file__).parent,True)

    def test_overlay(self):
        fixture=Path(__file__).resolve().parent.parent
        if not (fixture/'check.tar').is_file():
            self.skipTest('supply pinned baseline directories and check.tar')
        b=helper('bundle',Path(__file__).parent,True)
        shutil.copytree(fixture/'old',self.root/'candidate')
        roots={a:self.root/'candidate'/a for a in ('backend','web')}
        shutil.copyfile(fixture/'check.tar',self.root/'journey.tar')
        shutil.copyfile(Path(__file__).with_name('files.json'),self.root/'files.json')
        raw,manifest=b.validated(self.root,roots)
        entries=b.json.loads(manifest)
        overlay(raw,entries,roots)
        for key in entries:
            self.assertEqual((self.root/'candidate'/key).read_bytes(),(fixture/'next'/key).read_bytes())
        with self.assertRaises(SystemExit):
            overlay(raw,entries,roots)
