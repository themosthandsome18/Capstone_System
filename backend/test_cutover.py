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

    def full_schema(self, applied):
        """The physical schema the gate expects after the given APPROVED migrations."""
        gate, done = self.gate, set(applied)
        cols, cons, idx = {}, [], []
        if gate.APPROVED[0] in done:
            cols.update({('api_login_admission_bucket','key'):('varchar','NO',None,66),
                         ('api_login_admission_bucket','entries'):('jsonb','NO',None,None),
                         ('api_login_admission_bucket','expires_at'):('timestamptz','NO',None,None)})
            cons.append(('api_login_admission_bucket','p',True,'PRIMARY KEY (key)'))
            idx.append(('api_login_admission_bucket','login_admit_exp_idx',True,'CREATE INDEX login_admit_exp_idx ON public.api_login_admission_bucket USING btree (expires_at)'))
        if gate.APPROVED[2] in done:
            est = 'api_sanitaryestablishment'
            cols.update({(est,'tourism_linked_at'):('timestamptz','YES',None,None),(est,'tourism_linked_by_id'):('int4','YES',None,None),
                         (est,'tourism_resort_id'):('int4','YES',None,None)})
            cons += [(est,'f',True,'FOREIGN KEY (tourism_resort_id) REFERENCES api_resort(resort_id) DEFERRABLE INITIALLY DEFERRED'),
                     (est,'f',True,'FOREIGN KEY (tourism_linked_by_id) REFERENCES auth_user(id) DEFERRABLE INITIALLY DEFERRED'),
                     (est,'u',True,'UNIQUE (tourism_resort_id)'),
                     (est,'c',True,'CHECK (((tourism_resort_id IS NOT NULL) OR ((tourism_linked_at IS NULL) AND (tourism_linked_by_id IS NULL))))')]
        if gate.APPROVED[3] in done:
            cols[('api_sanitaryestablishment','tracking_code_encrypted')] = ('text','YES',None,None)
        if gate.APPROVED[4] in done:
            cols[('api_sanitaryinspection','finalized_at')] = ('timestamptz','YES',None,None)
        if gate.APPROVED[5] in done:
            cols[('api_sanitaryinspection','base_inspection_id')] = ('int8','YES',None,None)
            cons.append(('api_sanitaryinspection','f',True,'FOREIGN KEY (base_inspection_id) REFERENCES api_sanitaryinspection(id) DEFERRABLE INITIALLY DEFERRED'))
        if gate.APPROVED[6] in done:
            cols[('api_sanitaryinspection','base_inspection_known_empty')] = ('bool','NO',None,None)
            cols[('api_sanitaryinspection','expected_requirement_catalogue')] = ('jsonb','YES',None,None)
        if gate.APPROVED[7] in done:
            cols[('api_userprofile','sanitation_account_type')] = ('varchar','NO',"''::character varying",32)
        if gate.APPROVED[8] in done:
            est = 'api_sanitaryestablishment'
            cols.update({(est,'is_archived'):('bool','NO','false',None),(est,'archived_at'):('timestamptz','YES',None,None),
                         (est,'archived_by_id'):('int4','YES',None,None),(est,'archive_reason'):('text','NO',"''::text",None)})
            cons.append((est,'f',True,'FOREIGN KEY (archived_by_id) REFERENCES auth_user(id) DEFERRABLE INITIALLY DEFERRED'))
            idx.append((est,'san_est_archived_idx',True,'CREATE INDEX san_est_archived_idx ON public.api_sanitaryestablishment USING btree (is_archived)'))
        if len(gate.APPROVED) > 9 and gate.APPROVED[9] in done:
            cols[('api_resort','starting_price')] = ('numeric','YES',None,None)
        if len(gate.APPROVED) > 10 and gate.APPROVED[10] in done:
            cols[('api_resort','price_up_to')] = ('numeric','YES',None,None)
        return cols, cons, idx

    def test_0086_is_approved_after_0085_and_pending_with_0087_to_0089(self):
        self.assertEqual(self.gate.APPROVED[7], '0086_userprofile_sanitation_account_type')
        self.assertEqual(self.gate.APPROVED[6], '0085_sanitaryinspection_draft_provenance')
        through_0085 = self.gate.APPROVED[:7]
        conn,executor=self.database(applied=through_0085)
        with patch.object(self.gate,'physical_schema',return_value=self.full_schema(through_0085)):
            self.assertEqual(self.gate.validate_database(conn,executor),
                             ['0086_userprofile_sanitation_account_type', '0087_sanitaryestablishment_archive',
                              '0088_resort_starting_price', '0089_resort_price_up_to'])
            with self.assertRaises(self.gate.CutoverError): self.gate.validate_database(conn,executor,True)

    def test_0087_is_approved_after_0086_and_a_pending_suffix_to_0089(self):
        self.assertEqual(self.gate.APPROVED[8], '0087_sanitaryestablishment_archive')
        self.assertEqual(self.gate.APPROVED[7], '0086_userprofile_sanitation_account_type')
        through_0086 = self.gate.APPROVED[:8]
        conn,executor=self.database(applied=through_0086)
        with patch.object(self.gate,'physical_schema',return_value=self.full_schema(through_0086)):
            self.assertEqual(self.gate.validate_database(conn,executor),
                             ['0087_sanitaryestablishment_archive', '0088_resort_starting_price', '0089_resort_price_up_to'])
            with self.assertRaises(self.gate.CutoverError): self.gate.validate_database(conn,executor,True)

    def test_0087_recorded_requires_columns_defaults_foreign_key_and_index(self):
        conn,executor=self.database(applied=self.gate.APPROVED)
        schema = self.full_schema(self.gate.APPROVED)
        with patch.object(self.gate,'physical_schema',return_value=schema):
            self.assertEqual(self.gate.validate_database(conn,executor,True), [])
        est = 'api_sanitaryestablishment'
        for key, wrong in (((est,'is_archived'),('bool','NO',None,None)), ((est,'is_archived'),('bool','YES','false',None)),
                           ((est,'archive_reason'),('text','NO',None,None)), ((est,'archive_reason'),('varchar','NO',"''::text",None)),
                           ((est,'archived_at'),('timestamptz','NO',None,None)), ((est,'archived_by_id'),('int8','YES',None,None))):
            with self.subTest(column=key[1], value=wrong):
                cols = dict(schema[0]); cols[key] = wrong
                with patch.object(self.gate,'physical_schema',return_value=(cols, schema[1], schema[2])):
                    with self.assertRaises(self.gate.CutoverError): self.gate.validate_database(conn,executor,True)
        for name in ('is_archived','archived_at','archived_by_id','archive_reason'):
            with self.subTest(missing=name):
                cols = dict(schema[0]); del cols[(est,name)]
                with patch.object(self.gate,'physical_schema',return_value=(cols, schema[1], schema[2])):
                    with self.assertRaises(self.gate.CutoverError): self.gate.validate_database(conn,executor,True)
        cons = [c for c in schema[1] if 'archived_by_id' not in c[3]]
        with patch.object(self.gate,'physical_schema',return_value=(schema[0], cons, schema[2])):
            with self.assertRaises(self.gate.CutoverError) as error: self.gate.validate_database(conn,executor,True)
        self.assertEqual(str(error.exception), 'required_constraint_missing')
        for bad_index in ([], [(est,'san_est_archived_idx',False,'CREATE INDEX san_est_archived_idx ON public.api_sanitaryestablishment USING btree (is_archived)')]):
            idx = [i for i in schema[2] if i[1] != 'san_est_archived_idx'] + bad_index
            with patch.object(self.gate,'physical_schema',return_value=(schema[0], schema[1], idx)):
                with self.assertRaises(self.gate.CutoverError) as error: self.gate.validate_database(conn,executor,True)
            self.assertEqual(str(error.exception), 'required_index_missing')

    def test_0087_columns_without_their_record_are_rejected(self):
        through_0086 = self.gate.APPROVED[:8]
        conn,executor=self.database(applied=through_0086)
        cols, cons, idx = self.full_schema(through_0086)
        cols[('api_sanitaryestablishment','is_archived')] = ('bool','NO','false',None)
        with patch.object(self.gate,'physical_schema',return_value=(cols, cons, idx)):
            with self.assertRaises(self.gate.CutoverError): self.gate.validate_database(conn,executor)

    def test_0086_recorded_requires_the_column_with_its_database_default(self):
        conn,executor=self.database(applied=self.gate.APPROVED)
        schema = self.full_schema(self.gate.APPROVED)
        with patch.object(self.gate,'physical_schema',return_value=schema):
            self.assertEqual(self.gate.validate_database(conn,executor,True), [])
        for wrong in (('varchar','NO',None,32), ('varchar','YES',"''::character varying",32), ('varchar','NO',"''::character varying",20)):
            cols = dict(schema[0]); cols[('api_userprofile','sanitation_account_type')] = wrong
            with patch.object(self.gate,'physical_schema',return_value=(cols, schema[1], schema[2])):
                with self.assertRaises(self.gate.CutoverError): self.gate.validate_database(conn,executor,True)
        cols = dict(schema[0]); del cols[('api_userprofile','sanitation_account_type')]
        with patch.object(self.gate,'physical_schema',return_value=(cols, schema[1], schema[2])):
            with self.assertRaises(self.gate.CutoverError): self.gate.validate_database(conn,executor,True)

    def test_0086_column_without_its_record_is_rejected(self):
        through_0085 = self.gate.APPROVED[:7]
        conn,executor=self.database(applied=through_0085)
        cols, cons, idx = self.full_schema(through_0085)
        cols[('api_userprofile','sanitation_account_type')] = ('varchar','NO',"''::character varying",32)
        with patch.object(self.gate,'physical_schema',return_value=(cols, cons, idx)):
            with self.assertRaises(self.gate.CutoverError): self.gate.validate_database(conn,executor)

    def test_0088_is_approved_after_0087_and_pending_with_0089(self):
        self.assertEqual(self.gate.APPROVED[9], '0088_resort_starting_price')
        self.assertEqual(self.gate.APPROVED[8], '0087_sanitaryestablishment_archive')
        through_0087 = self.gate.APPROVED[:9]
        conn,executor=self.database(applied=through_0087)
        with patch.object(self.gate,'physical_schema',return_value=self.full_schema(through_0087)):
            self.assertEqual(self.gate.validate_database(conn,executor), ['0088_resort_starting_price', '0089_resort_price_up_to'])
            with self.assertRaises(self.gate.CutoverError): self.gate.validate_database(conn,executor,True)

    def test_0088_recorded_requires_a_nullable_numeric_column(self):
        conn,executor=self.database(applied=self.gate.APPROVED)
        schema = self.full_schema(self.gate.APPROVED)
        self.assertIn(('api_resort','starting_price'), schema[0])
        with patch.object(self.gate,'physical_schema',return_value=schema):
            self.assertEqual(self.gate.validate_database(conn,executor,True), [])
        key = ('api_resort','starting_price')
        for wrong in (('numeric','NO',None,None), ('float8','YES',None,None), ('varchar','YES',None,None),
                      ('numeric','YES','0',None)):
            with self.subTest(value=wrong):
                cols = dict(schema[0]); cols[key] = wrong
                with patch.object(self.gate,'physical_schema',return_value=(cols, schema[1], schema[2])):
                    with self.assertRaises(self.gate.CutoverError): self.gate.validate_database(conn,executor,True)
        cols = dict(schema[0]); del cols[key]
        with patch.object(self.gate,'physical_schema',return_value=(cols, schema[1], schema[2])):
            with self.assertRaises(self.gate.CutoverError): self.gate.validate_database(conn,executor,True)

    def test_0088_column_without_its_record_is_rejected(self):
        through_0087 = self.gate.APPROVED[:9]
        conn,executor=self.database(applied=through_0087)
        cols, cons, idx = self.full_schema(through_0087)
        cols[('api_resort','starting_price')] = ('numeric','YES',None,None)
        with patch.object(self.gate,'physical_schema',return_value=(cols, cons, idx)):
            with self.assertRaises(self.gate.CutoverError): self.gate.validate_database(conn,executor)

    def test_0089_is_the_approved_leaf_and_the_only_pending_step_after_0088(self):
        self.assertEqual(self.gate.APPROVED[-1], '0089_resort_price_up_to')
        self.assertEqual(self.gate.APPROVED[-2], '0088_resort_starting_price')
        through_0088 = self.gate.APPROVED[:10]
        conn,executor=self.database(applied=through_0088)
        with patch.object(self.gate,'physical_schema',return_value=self.full_schema(through_0088)):
            self.assertEqual(self.gate.validate_database(conn,executor), ['0089_resort_price_up_to'])
            with self.assertRaises(self.gate.CutoverError): self.gate.validate_database(conn,executor,True)

    def test_0089_recorded_requires_a_nullable_numeric_column(self):
        conn,executor=self.database(applied=self.gate.APPROVED)
        schema = self.full_schema(self.gate.APPROVED)
        key = ('api_resort','price_up_to')
        self.assertIn(key, schema[0])
        with patch.object(self.gate,'physical_schema',return_value=schema):
            self.assertEqual(self.gate.validate_database(conn,executor,True), [])
        for wrong in (('numeric','NO',None,None), ('float8','YES',None,None), ('varchar','YES',None,None), ('numeric','YES','0',None)):
            with self.subTest(value=wrong):
                cols = dict(schema[0]); cols[key] = wrong
                with patch.object(self.gate,'physical_schema',return_value=(cols, schema[1], schema[2])):
                    with self.assertRaises(self.gate.CutoverError): self.gate.validate_database(conn,executor,True)
        cols = dict(schema[0]); del cols[key]
        with patch.object(self.gate,'physical_schema',return_value=(cols, schema[1], schema[2])):
            with self.assertRaises(self.gate.CutoverError): self.gate.validate_database(conn,executor,True)

    def test_0089_column_without_its_record_is_rejected(self):
        through_0088 = self.gate.APPROVED[:10]
        conn,executor=self.database(applied=through_0088)
        cols, cons, idx = self.full_schema(through_0088)
        cols[('api_resort','price_up_to')] = ('numeric','YES',None,None)
        with patch.object(self.gate,'physical_schema',return_value=(cols, cons, idx)):
            with self.assertRaises(self.gate.CutoverError): self.gate.validate_database(conn,executor)

if __name__=='__main__': unittest.main()
