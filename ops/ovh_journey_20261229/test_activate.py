import tempfile,unittest
from pathlib import Path
from unittest.mock import patch,Mock
import activate as a
import release

class Activation(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name)
        self.record={k:{'working_directory':'old','proposed':'new'} for k in (*a.SERVICE,'schedule')}
        self.files={k:b'[Service]\nWorkingDirectory=/new\n' for k in self.record}
        self.start=Mock()
        self.db=Mock(return_value=True)
        self.routes=Mock()
        for p in [patch.object(a,'ROOT',self.root),patch.object(a,'rel',release,create=True),
                  patch.object(release,'schema_check',self.db),patch.object(a,'ctl'),
                  patch.object(a,'stop'),patch.object(a,'start',self.start)]:
            p.start()
            self.addCleanup(p.stop)

    def switch(self,undo=False):
        a.switch(self.record,self.files,self.routes,None if undo else (1,2,3),undo)

    def test_both_directions(self):
        self.switch()
        self.assertEqual(4,len(list(self.root.rglob('*.conf'))))
        self.switch(True)
        self.db.assert_called_once_with(after=True)
        self.assertEqual([],list(self.root.rglob('*.conf')))
        self.assertEqual([x.args[0]['full-api'] for x in self.start.call_args_list],['new','old'])

    def test_database_check_failure(self):
        self.db.side_effect=RuntimeError()
        with self.assertRaises(RuntimeError): self.switch()
        self.assertEqual([],list(self.root.rglob('*.conf')))
        self.assertEqual(self.start.call_args.args[0]['dev-web'],'old')

    def test_health_failure(self):
        self.start.side_effect=[RuntimeError(),None]
        with self.assertRaises(RuntimeError): self.switch()
        self.assertEqual(self.start.call_args.args[0]['dev-web'],'old')
        self.assertEqual([],list(self.root.rglob('*.conf')))
        self.db.assert_called_once_with(after=True)

    def test_late_trip(self):
        release.schema_check.return_value=False
        with self.assertRaises(RuntimeError): self.switch()
        self.db.assert_called_once_with(after=True)

    def test_django_syntax(self):
        compile(a.DJANGO,'migration-check','exec')

    def test_probe(self):
        self.routes.endpoints.return_value={'unix:/sample':{'full-api'},'3000':{'dev-web'}}
        def run(args,**kwargs):
            if 'driver' in args[-1]: return b'{}\n401'
            if 'static' in args[-1]: return b'js\n200'
            return b'<script src="/_next/static/chunk.js"></script>\n200'
        with patch.object(a,'runner',side_effect=run):
            self.assertTrue(a.probe(self.routes))
        with patch.object(a,'runner',return_value=b'{}\n200'):
            self.assertFalse(a.probe(self.routes))

class MigrationBoundary(unittest.TestCase):
    def test_existing_only(self):
        with patch.object(a,'rel',release,create=True),patch.object(a,'django_read',return_value=(1,2,3)) as read:
            env={'PYTHONPATH':'cfg:'+str(release.OLD['backend'])}
            paths={'full-api':'new'}
            self.assertEqual(a.read_installed_schema(env,paths),(1,2,3))
            read.assert_called_once_with({'PYTHONPATH':'cfg:new'},paths,True)
            self.assertNotIn('new',env['PYTHONPATH'])
            with self.assertRaises(RuntimeError):a.read_installed_schema({},paths)
        self.assertNotIn('executor.migrate(',a.DJANGO)
        self.assertFalse(hasattr(a,'database_step'))

    def test_after_schema(self):
        with patch('release.subprocess.run') as db:
            db.return_value=Mock(returncode=0,stdout='on|t|10|t|t|[]|1|t')
            self.assertTrue(release.schema_check(after=True))
            query=db.call_args.args[0][-1]
            self.assertIn('BEGIN READ ONLY',query)
            self.assertIn('0010_pickup_approach',query)
            self.assertFalse(release.schema_check())
            for bad in ['on|t|9|t|t|[]|1|t','on|t|10|t|f|[]|1|t','on|t|10|t|t|[]|0|t']:
                db.return_value.stdout=bad
                self.assertFalse(release.schema_check(after=True))

    def test_private_probe(self):
        import web_exit
        ok=b'ISOLATED\nen 200\nasset 200\nar 200\nasset 200\n'
        self.assertTrue(web_exit.probe_passed(Mock(returncode=0,stdout=ok)))
        for data in (ok[:-10],ok.replace(b'200',b'500'),b''):
            self.assertFalse(web_exit.probe_passed(Mock(returncode=0,stdout=data)))
        self.assertFalse(web_exit.probe_passed(Mock(returncode=1,stdout=ok)))

    def test_linked_modules(self):
        import stage
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            src=root/'src'
            dst=root/'dst'
            src.mkdir()
            deps=root/'deps'
            for pkg,version in [('next','16.5.2'),('react','19.3.1'),('react-dom','19.3.1'),('typescript','5.8.3')]:
                (deps/pkg).mkdir(parents=True)
                (deps/pkg/'package.json').write_text('{"version":"'+version+'"}')
            cli=deps/'next/dist/bin/next'
            cli.parent.mkdir(parents=True)
            cli.write_text('fixture')
            (deps/'.bin').mkdir()
            (deps/'.bin/next').symlink_to(cli)
            (src/'node_modules').symlink_to(deps)
            with self.assertRaises(RuntimeError):a.check_local_modules(stage,src)
            self.assertEqual(stage.copy_sources(src,dst,False,stage.dependency_root(src,root)),0)
            a.check_local_modules(stage,dst)
            self.assertEqual((dst/'node_modules/.bin/next').resolve(),dst/'node_modules/next/dist/bin/next')
            (dst/'external').symlink_to(cli)
            with self.assertRaises(RuntimeError):a.check_local_modules(stage,dst)

    def test_post_check(self):
        with patch.object(a,'django_read',return_value=(1,2,4)) as read,patch.object(a,'process_env',return_value={'fresh':'yes'}):
            with self.assertRaisesRegex(RuntimeError,'identity'):
                a.verify_restart({},(1,2,3))
            read.assert_called_once_with({'fresh':'yes'},{},True)

    def test_check_before_timer(self):
        with patch.object(a,'prop',return_value='active'),patch.object(a,'verify_paths'),patch.object(a,'health',return_value=True),patch.object(a.time,'sleep'),patch.object(a,'ctl') as ctl,patch.object(a,'verify_restart',side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                a.start({},None,(1,2,3))
            self.assertEqual(ctl.call_count,1)
            self.assertNotIn(a.TIMER,ctl.call_args.args)

    def test_v5_log(self):
        with patch.object(a,'Path') as cls:
            log=cls.return_value
            log.resolve.return_value=log
            log.stat.return_value.st_uid=0
            log.read_bytes.return_value=b'EXISTING_0010_VERIFIED\nFAILED_SERVICE dev-web STATUS 1\nINTERRUPTED_AT VERIFY_SERVICES\nRECOVERY\nPREVIOUS_SERVICE_PATHS_RESTORED\nSTOP PREVIOUS_SERVICE_PATHS_RESTORED RuntimeError startup failed dev-web\n'
            a.v5_state()
            log.read_bytes.return_value+=b'R1_ACTIVATED_HEALTHY\n'
            with self.assertRaises(RuntimeError):a.v5_state()

class OriginRecovery(unittest.TestCase):
    def test_stopped_origin(self):
        routes=Mock()
        routes.endpoints.return_value={'443':{'cf-origin'}}
        with patch.object(a,'active',side_effect=[False,True]),patch.object(a,'ctl') as ctl:
            a.ensure_origin(routes)
            ctl.assert_called_once_with('start','act-cf-origin.service')

    def test_existing_origin(self):
        routes=Mock()
        routes.endpoints.return_value={'443':{'cf-origin'}}
        with patch.object(a,'active',return_value=True),patch.object(a,'ctl') as ctl:
            a.ensure_origin(routes)
            ctl.assert_not_called()
            for peers in ({},{'443':{'dev-edge'}},{'443':{'cf-origin','dev-edge'}}):
                routes.endpoints.return_value=peers
                self.assertFalse(a.origin_ready(routes))

    def test_rollback_checks_origin(self):
        with patch.object(a,'prop',return_value='active'),patch.object(a,'verify_paths'),patch.object(a,'health',return_value=True),patch.object(a.time,'sleep'),patch.object(a,'ctl') as ctl,patch.object(a,'ensure_origin',side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                a.start({},None)
            self.assertEqual(ctl.call_args.args,('start',a.TIMER))

    def test_activation_and_recovery(self):
        for ids in ((1,2,3),None):
            with patch.object(a,'prop',return_value='active'),patch.object(a,'verify_paths'),patch.object(a,'health',return_value=True),patch.object(a.time,'sleep'),patch.object(a,'ctl'),patch.object(a,'active',return_value=True),patch.object(a,'verify_restart'),patch.object(a,'mounted_access'),patch.object(a,'ensure_origin') as restore,patch.object(a,'origin_ready',return_value=False):
                with self.assertRaisesRegex(RuntimeError,'final health'):
                    a.start({},None,ids)
                restore.assert_called_once()

class CacheGate(unittest.TestCase):
    def test_exact_override(self):
        path=str(a.WEB_ROOT)
        draft=('[Service]\nWorkingDirectory='+path+'\n').encode()
        extended=a.web_override(draft,path)
        self.assertEqual(extended,draft+b'ReadWritePaths='+path.encode()+b'/.next/cache\n')
        for data,key in [(draft,path+'2'),(extended,path),(draft+b'ReadWritePaths=/\n',path)]:
            with self.assertRaises(RuntimeError):a.web_override(data,key)

    def test_access_pair(self):
        with patch.object(a,'cache_contract'),patch.object(a,'runner',side_effect=[b'0 0 0 0\n',b'1 0 0 0\n']) as run:
            a.test_access()
            before,after=[c.args[0] for c in run.call_args_list]
            self.assertIn('--property=ProtectSystem=strict',before)
            after.remove('--property='+a.CACHE_RULE)
            self.assertEqual(before,after)
            compile(a.ACCESS_TEST,'access','exec')

    def test_no_switch_on_uncertainty(self):
        for outputs in [[b'1 0 0 0'],[b'0 0 0 0',b'0 0 0 0'],[b'0 0 0 0',b'1 1 0 0'],[b'']]:
            with patch.object(a,'cache_contract'),patch.object(a,'runner',side_effect=outputs):
                with self.assertRaises(RuntimeError):a.test_access()
    def test_namespace(self):
        for wanted,flags in [(False,[1,1,1,1]),(True,[1,1,1,0])]:
            with patch.object(a,'prop',return_value='123'),patch.object(Path,'samefile',return_value=True),patch.object(a.os,'statvfs',side_effect=[Mock(f_flag=f) for f in flags]):
                a.mounted_access(wanted)
        with patch.object(a,'prop',return_value='123'),patch.object(Path,'samefile',return_value=True),patch.object(a.os,'statvfs',return_value=Mock(f_flag=0)):
            with self.assertRaises(RuntimeError):a.mounted_access(True)

    def test_real_draft_roundtrip(self):
        import routes
        with tempfile.TemporaryDirectory() as d:
            path=str(a.WEB_ROOT)
            draft=routes.preview('dev-web',str(release.OLD['web']),path,'').encode()
            drafts={key:b'[Service]\n' for key in (*a.SERVICE,'schedule')}
            drafts['dev-web']=a.web_override(draft,path)
            release.switch_files(Path(d),drafts)
            override=Path(d)/'act-dev-web.service.d/zz-act-journey.conf'
            self.assertEqual(override.read_bytes(),drafts['dev-web'])
            release.switch_files(Path(d),drafts,True)
            self.assertFalse(override.exists())
