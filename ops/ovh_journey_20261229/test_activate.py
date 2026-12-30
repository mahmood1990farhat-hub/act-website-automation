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
        self.db=Mock()
        self.routes=Mock()
        for p in [patch.object(a,'ROOT',self.root),patch.object(a,'rel',release,create=True),
                  patch.object(release,'schema_check',return_value=True),patch.object(a,'ctl'),
                  patch.object(a,'stop'),patch.object(a,'start',self.start),patch.object(a,'database_step',self.db)]:
            p.start()
            self.addCleanup(p.stop)

    def switch(self,undo=False):
        a.switch(self.record,self.files,self.routes,None if undo else (1,2,3),undo)

    def test_both_directions(self):
        self.switch()
        self.assertEqual(4,len(list(self.root.rglob('*.conf'))))
        self.switch(True)
        self.db.assert_called_once()
        self.assertEqual([],list(self.root.rglob('*.conf')))
        self.assertEqual([x.args[0]['full-api'] for x in self.start.call_args_list],['new','old'])

    def test_migration_failure(self):
        self.db.side_effect=RuntimeError()
        with self.assertRaises(RuntimeError): self.switch()
        self.assertEqual([],list(self.root.rglob('*.conf')))
        self.assertEqual(self.start.call_args.args[0]['dev-web'],'old')

    def test_health_failure(self):
        self.start.side_effect=[RuntimeError(),None]
        with self.assertRaises(RuntimeError): self.switch()
        self.assertEqual(self.start.call_args.args[0]['dev-web'],'old')
        self.assertEqual([],list(self.root.rglob('*.conf')))
        self.db.assert_called_once()

    def test_late_trip(self):
        release.schema_check.return_value=False
        with self.assertRaises(RuntimeError): self.switch()
        self.db.assert_not_called()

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
    def test_read_only_plan(self):
        sql=a.migration_sql((10,20,30),False)
        self.assertIn('BEGIN READ ONLY',sql)
        for text in ('LOCK TABLE','CREATE TABLE','GRANT ','INSERT INTO'):
            self.assertNotIn(text,sql)
        self.assertNotIn('executor.migrate(',a.DJANGO)

    def test_atomic_table_only(self):
        sql=a.migration_sql((10,20,30),True)
        self.assertTrue(sql.strip().startswith('BEGIN;'))
        self.assertTrue(sql.strip().endswith('COMMIT;'))
        self.assertEqual(sql.count('CREATE TABLE'),1)
        self.assertEqual(sql.count('GRANT '),1)
        self.assertIn('GRANT SELECT, INSERT ON TABLE public.trips_pickupapproach TO %I',sql)
        self.assertLess(sql.index('CREATE TABLE'),sql.index('INSERT INTO public.django_migrations'))

    def test_numeric_ids_only(self):
        for value in ('1;','1',True,-1,0,2**32):
            with self.assertRaises(RuntimeError):
                a.migration_sql((value,20,30),True)

    def test_post_check(self):
        with patch.object(a,'django_read',return_value=(1,2,4)) as read,patch.object(a,'process_env',return_value={'fresh':'yes'}):
            with self.assertRaisesRegex(RuntimeError,'identity'):
                a.verify_restart({},(1,2,3))
            read.assert_called_once_with({'fresh':'yes'},{},True)

    def test_no_django_in_drain(self):
        with patch.object(a,'django_read',side_effect=AssertionError),patch.object(a,'runner') as run:
            a.database_step((1,2,3),True)
            self.assertIn('15/act',run.call_args.args[0])
            self.assertIn(b'CREATE TABLE',run.call_args.kwargs['input'])

    def test_check_before_timer(self):
        with patch.object(a,'verify_paths'),patch.object(a,'health',return_value=True),patch.object(a.time,'sleep'),patch.object(a,'ctl') as ctl,patch.object(a,'verify_restart',side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                a.start({},None,(1,2,3))
            self.assertEqual(ctl.call_count,1)
            self.assertNotIn(a.TIMER,ctl.call_args.args)

    def test_v2_log(self):
        log=Mock()
        log.resolve.return_value=log
        log.stat.return_value.st_uid=0
        log.read_bytes.return_value=b'DJANGO_ERROR RuntimeError\nINTERRUPTED_AT APPLY_0010\nRECOVERY\nPREVIOUS_SERVICE_PATHS_RESTORED\nSTOP PREVIOUS_SERVICE_PATHS_RESTORED RuntimeError migration refused\n'
        a.check_v2_log(log)
        log.read_bytes.return_value+=b'R1_ACTIVATED_HEALTHY\n'
        with self.assertRaises(RuntimeError):
            a.check_v2_log(log)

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
        with patch.object(a,'verify_paths'),patch.object(a,'health',return_value=True),patch.object(a.time,'sleep'),patch.object(a,'ctl') as ctl,patch.object(a,'ensure_origin',side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                a.start({},None)
            self.assertEqual(ctl.call_args.args,('start',a.TIMER))

    def test_activation_and_recovery(self):
        for ids in ((1,2,3),None):
            with patch.object(a,'verify_paths'),patch.object(a,'health',return_value=True),patch.object(a.time,'sleep'),patch.object(a,'ctl'),patch.object(a,'active',return_value=True),patch.object(a,'verify_restart'),patch.object(a,'ensure_origin') as restore,patch.object(a,'origin_ready',return_value=False):
                with self.assertRaisesRegex(RuntimeError,'final health'):
                    a.start({},None,ids)
                restore.assert_called_once()
