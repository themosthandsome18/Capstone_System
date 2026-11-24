"""Connection-free cutover contracts; PostgreSQL/HTTP receipts are separate."""
import importlib.util
import io
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

MODULE = Path(__file__).with_name('cutover_wsgi.py')


class CutoverTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(MODULE.exists(), 'Cutover gate is missing')
        spec = importlib.util.spec_from_file_location('isolated_cutover', MODULE)
        self.gate = importlib.util.module_from_spec(spec)
        with patch.dict('os.environ', {'CAPSTONE_RUNTIME_MODE': 'maintenance'}):
            spec.loader.exec_module(self.gate)

    def request(self, application, path, method='GET', body=None):
        response = {}
        def start(status, headers):
            response.update(status=int(status.split()[0]), headers=dict(headers))
        response['body'] = b''.join(application({'PATH_INFO':path, 'REQUEST_METHOD':method,
                                                'wsgi.input':body or io.BytesIO()}, start))
        return response

    def app(self, mode):
        downstream = Mock(side_effect=lambda environ, start: (start('204 No Content', []), [b''])[1])
        loader = Mock(return_value=downstream)
        ready = Mock()
        return self.gate.make_application(mode, loader=loader, readiness=ready), downstream, loader, ready

    def test_maintenance_never_initializes_django_or_reads_upload(self):
        application, downstream, loader, ready = self.app('maintenance')
        body = Mock()
        response = self.request(application, '/api/mobile/sanitation/inspections/', 'POST', body)
        self.assertEqual(response['status'],503)
        self.assertIn('Retry-After', response['headers'])
        loader.assert_not_called(); ready.assert_not_called(); downstream.assert_not_called(); body.read.assert_not_called()

    def test_missing_and_invalid_modes_fail_closed(self):
        for mode in ['', 'OPEN', 'unknown', None]:
            with self.subTest(mode=mode):
                application, downstream, loader, ready = self.app(mode)
                self.assertEqual(self.request(application,'/api/auth/login/','POST')['status'],503)
                loader.assert_not_called(); ready.assert_not_called()

    def test_maintenance_liveness_is_explicit_not_application_ready(self):
        app, *_ = self.app('maintenance')
        result=self.request(app,'/cutover/health/')
        self.assertEqual(result['status'],200)
        self.assertIn(b'"application_ready": false',result['body'])
        self.assertEqual(self.request(app,'/api/health/')['status'],503)

    def test_candidate_default_denies_every_business_path(self):
        app, downstream, *_ = self.app('candidate')
        for method,path in [('POST','/api/sanitation/inspections/'),('PATCH','/api/sanitation/inspections/1/'),('DELETE','/api/sanitation/inspections/1/'),('GET','/admin/'),('POST','/api/auth/register/'),('GET','/api/bootstrap/'),('POST','/api/mobile/sanitation/inspections/'),('OPTIONS','/api/notifications/evaluate-due/')]:
            self.assertEqual(self.request(app,path,method)['status'],503)
        downstream.assert_not_called()

    def test_candidate_only_reviewed_routes_and_methods(self):
        app, downstream, loader, ready = self.app('candidate')
        for method,path in [('POST','/api/auth/login/'),('GET','/api/sanitation/inspections/'),('GET','/api/sanitation/inspections/1/'),('GET','/api/sanitation/establishments/1/requirement-state/')]:
            self.assertEqual(self.request(app,path,method)['status'],204)
        self.assertEqual(downstream.call_count,4)
        loader.assert_called_once(); ready.assert_called_once()
        for path in ['/api/auth/login//','/api/auth/Login/','/api/sanitation/inspections/../inspections/','/api/sanitation/inspections/1/%2f']:
            self.assertEqual(self.request(app,path,'POST')['status'],503)
        self.assertEqual(self.request(app,'/api/sanitation/inspections/','POST')['status'],503)

    def test_schema_readiness_failure_never_serves_candidate_or_open(self):
        for mode in ['candidate','open']:
            with self.assertRaises(self.gate.CutoverError):
                self.gate.make_application(mode, loader=Mock(), readiness=Mock(side_effect=RuntimeError('secret sentinel')))

    def test_open_preserves_downstream_and_checks_readiness(self):
        app, downstream, loader, ready = self.app('open')
        self.assertEqual(self.request(app,'/api/sanitation/inspections/','POST')['status'],204)
        ready.assert_called_once(); loader.assert_called_once(); downstream.assert_called_once()

    def test_build_runtime_combinations_reject_before_django(self):
        for build, runtime in [('upgrade','open'),('upgrade','maintenance'),('maintenance','open'),('serve','maintenance'),('','candidate'),('other','candidate')]:
            with self.assertRaises(self.gate.CutoverError): self.gate.validate_modes(build,runtime)
        for build,runtime in [('maintenance','maintenance'),('upgrade','candidate'),('serve','candidate'),('serve','open')]:
            self.gate.validate_modes(build,runtime)

    def test_maintenance_build_has_no_django_commands(self):
        with patch.object(self.gate,'django_context') as setup:
            self.gate.run_build('maintenance','maintenance')
        setup.assert_not_called()

    def test_serve_never_runs_migrations(self):
        command=Mock()
        with patch.object(self.gate,'django_context',return_value=(Mock(),Mock(),command)), patch.object(self.gate,'validate_database',return_value=[]):
            self.gate.run_build('serve','candidate')
        self.assertEqual([c.args[0] for c in command.call_args_list],['collectstatic'])

    def test_upgrade_checks_plan_before_migrating_and_rechecks(self):
        command=Mock()
        with patch.object(self.gate,'django_context',return_value=(Mock(),Mock(),command)), patch('django.db.migrations.executor.MigrationExecutor'), patch.object(self.gate,'validate_database',side_effect=[['0085_sanitaryinspection_draft_provenance'],[]]) as validation:
            self.gate.run_build('upgrade','candidate')
        self.assertEqual(validation.call_count,2)
        self.assertEqual([c.args[0] for c in command.call_args_list],['migrate','collectstatic'])

    def test_invalid_history_prevents_any_migration_command(self):
        command=Mock()
        with patch.object(self.gate,'django_context',return_value=(Mock(),Mock(),command)), patch.object(self.gate,'validate_database',side_effect=self.gate.CutoverError('inconsistent_schema')):
            with self.assertRaises(self.gate.CutoverError): self.gate.run_build('upgrade','candidate')
        command.assert_not_called()

    def test_cutover_responses_never_echo_input(self):
        app,*_=self.app('candidate')
        result=self.request(app,'/private-sensitive-sentinel','POST',io.BytesIO(b'password=secret-sentinel'))
        self.assertNotIn(b'sentinel',result['body'])
        self.assertEqual(result['headers']['Cache-Control'],'no-store')


    def database(self, applied=(), plan=None):
        connection=Mock(vendor='postgresql')
        executor=Mock()
        executor.loader.graph.leaf_nodes.return_value=[('api',self.gate.APPROVED[-1])]
        executor.loader.applied_migrations={('api',self.gate.BASELINE):None, **{('api',n):None for n in applied}}
        if plan is None: plan=[(SimpleNamespace(app_label='api',name=n),False) for n in self.gate.APPROVED[len(applied):]]
        executor.migration_plan.return_value=plan
        return connection,executor

    def test_only_approved_forward_suffix_is_allowed(self):
        conn,executor=self.database()
        with patch.object(self.gate,'physical_schema',return_value=({},[],[])):
            self.assertEqual(self.gate.validate_database(conn,executor),list(self.gate.APPROVED))
        executor.migration_plan.return_value=[(SimpleNamespace(app_label='api',name='0086_unreviewed'),False)]
        with self.assertRaises(self.gate.CutoverError): self.gate.validate_database(conn,executor)

    def test_inconsistent_recorder_history_rejected(self):
        conn,executor=self.database(applied=[self.gate.APPROVED[5]])
        with self.assertRaises(self.gate.CutoverError): self.gate.validate_database(conn,executor)

    def test_unrecorded_schema_column_rejected(self):
        conn,executor=self.database()
        columns={('api_sanitaryinspection','base_inspection_id'):('int8','YES',None,None)}
        with patch.object(self.gate,'physical_schema',return_value=(columns,[],[])):
            with self.assertRaises(self.gate.CutoverError): self.gate.validate_database(conn,executor)

    def test_recorded_missing_schema_rejected(self):
        conn,executor=self.database(applied=self.gate.APPROVED)
        with patch.object(self.gate,'physical_schema',return_value=({},[],[])):
            with self.assertRaises(self.gate.CutoverError): self.gate.validate_database(conn,executor,True)

    def test_pending_schema_cannot_be_application_ready(self):
        conn,executor=self.database()
        with patch.object(self.gate,'physical_schema',return_value=({},[],[])):
            with self.assertRaises(self.gate.CutoverError): self.gate.validate_database(conn,executor,True)

    def test_driver_errors_are_sanitized(self):
        conn,executor=self.database()
        executor.loader.check_consistent_history.side_effect=RuntimeError('password-secret-sentinel')
        with self.assertRaises(self.gate.CutoverError) as error: self.gate.validate_database(conn,executor)
        self.assertEqual(str(error.exception),'schema_validation_failed')

if __name__=='__main__': unittest.main()
