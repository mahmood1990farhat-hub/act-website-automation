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

    def test_v4_log(self):
        with patch.object(a,'Path') as cls:
            log=cls.return_value
            log.resolve.return_value=log
            log.stat.return_value.st_uid=0
            log.read_bytes.return_value=b'0010_COMMITTED\nINTERRUPTED_AT VERIFY_SERVICES\nRECOVERY\nPREVIOUS_SERVICE_PATHS_RESTORED\nSTOP PREVIOUS_SERVICE_PATHS_RESTORED RuntimeError health\n'
            a.v4_state()
            log.read_bytes.return_value+=b'R1_ACTIVATED_HEALTHY\n'
            with self.assertRaises(RuntimeError):a.v4_state()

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
            with patch.object(a,'prop',return_value='active'),patch.object(a,'verify_paths'),patch.object(a,'health',return_value=True),patch.object(a.time,'sleep'),patch.object(a,'ctl'),patch.object(a,'active',return_value=True),patch.object(a,'verify_restart'),patch.object(a,'ensure_origin') as restore,patch.object(a,'origin_ready',return_value=False):
                with self.assertRaisesRegex(RuntimeError,'final health'):
                    a.start({},None,ids)
                restore.assert_called_once()
