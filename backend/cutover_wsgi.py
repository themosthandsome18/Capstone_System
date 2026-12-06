"""Explicit Render cutover entrypoint; maintenance imports no Django.

Gunicorn must target cutover_wsgi:application (backend.wsgi bypasses this gate).
No header or URL parameter can select a runtime/build mode.
"""
import json
import os
import re
import sys

APPROVED = (
    '0079_login_admission_bucket',
    '0080_pool_resort_requirements',
    '0081_sanitary_establishment_tourism_link',
    '0082_sanitaryestablishment_tracking_code_encrypted',
    '0083_sanitaryinspection_finalized_at',
    '0084_sanitaryinspection_base_inspection',
    '0085_sanitaryinspection_draft_provenance',
    '0086_userprofile_sanitation_account_type',
    '0087_sanitaryestablishment_archive',
    '0088_resort_starting_price',
    '0089_resort_price_up_to',
)
BASELINE = '0078_apply_client_requirement_list'
HEALTH = '/cutover/health/'
READS = (
    re.compile(r'/api/sanitation/inspections/(?:[1-9][0-9]*/)?\Z'),
    re.compile(r'/api/sanitation/establishments/[1-9][0-9]*/requirement-state/\Z'),
)


class CutoverError(RuntimeError):
    """Only allowlisted reason codes; never include driver/configuration details."""


def reply(start, code, value, head=False):
    body = json.dumps(value).encode('utf-8')
    headers = [('Content-Type', 'application/json'), ('Cache-Control', 'no-store'),
               ('Content-Length', str(len(body)))]
    if code == 503:
        headers.append(('Retry-After', '60'))
    start('200 OK' if code == 200 else '503 Service Unavailable', headers)
    return [b'' if head else body]


def django_context():
    # Refuse local ordinary settings before any import that could read .env.
    if os.environ.get('RENDER') != 'true':
        raise CutoverError('render_context_required')
    import django
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
    django.setup()
    from django.conf import settings
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    from django.core.management import call_command
    if settings.USE_SEED_DATA or getattr(settings, 'DATABASE_ROUTERS', []):
        raise CutoverError('unsafe_runtime_configuration')
    if set(settings.DATABASES) != {'default'} or connection.vendor != 'postgresql':
        raise CutoverError('postgresql_required')
    return connection, MigrationExecutor(connection), call_command


def physical_schema(connection):
    with connection.cursor() as cursor:
        cursor.execute("SELECT table_name,column_name,udt_name,is_nullable,column_default,character_maximum_length FROM information_schema.columns WHERE table_schema='public'")
        columns = {(t, c): (kind, nullable, default, length)
                   for t, c, kind, nullable, default, length in cursor.fetchall()}
        cursor.execute("SELECT t.relname,c.contype,c.convalidated,pg_get_constraintdef(c.oid) FROM pg_constraint c JOIN pg_class t ON t.oid=c.conrelid JOIN pg_namespace n ON n.oid=t.relnamespace WHERE n.nspname='public'")
        constraints = [(t, kind, valid, definition) for t, kind, valid, definition in cursor.fetchall()]
        cursor.execute("SELECT t.relname, i.relname, x.indisvalid, pg_get_indexdef(x.indexrelid) FROM pg_index x JOIN pg_class t ON t.oid=x.indrelid JOIN pg_class i ON i.oid=x.indexrelid JOIN pg_namespace n ON n.oid=t.relnamespace WHERE n.nspname='public'")
        indexes = cursor.fetchall()
    return columns, constraints, indexes


def validate_database(connection, executor, require_complete=False):
    """Read-only guard: canonical suffix only; physical schema must match recorder.

    Never fakes/reconciles migration state. 0080 validates catalogue conflicts
    atomically in its existing migration, after this schema/history preflight.
    """
    if connection.vendor != 'postgresql':
        raise CutoverError('postgresql_required')
    try:
        loader = executor.loader
        loader.check_consistent_history(connection)
        if [node for node in loader.graph.leaf_nodes() if node[0] == 'api'] != [('api', APPROVED[-1])]:
            raise CutoverError('unexpected_migration_target')
        applied = set(loader.applied_migrations)
        if any(app == 'api' and name[:4].isdigit() and int(name[:4]) >= 79
               and name not in APPROVED for app, name in applied):
            raise CutoverError('unexpected_migration_history')
        if ('api', BASELINE) not in applied:
            raise CutoverError('baseline_0078_required')
        flags = [('api', name) in applied for name in APPROVED]
        count = sum(flags)
        if flags != [True] * count + [False] * (len(flags) - count):
            raise CutoverError('inconsistent_migration_history')
        pending = APPROVED[count:]
        plan = [(m.app_label, m.name, backwards) for m, backwards in
                executor.migration_plan(loader.graph.leaf_nodes())]
        if plan != [('api', name, False) for name in pending]:
            raise CutoverError('unapproved_migration_plan')
        columns, constraints, indexes = physical_schema(connection)
        def column(table, name, active, kind, nullable, length=None, default=None):
            value = columns.get((table, name))
            if not active:
                if value is not None:
                    raise CutoverError('recorder_schema_mismatch')
            elif value != (kind, nullable, default, length):
                raise CutoverError('recorder_schema_mismatch')
        admission = 'api_login_admission_bucket'
        for name, kind, nullable, length in [('key','varchar','NO',66),('entries','jsonb','NO',None),('expires_at','timestamptz','NO',None)]:
            column(admission,name,flags[0],kind,nullable,length)
        if not flags[0] and any(t == admission for t, _ in columns):
            raise CutoverError('recorder_schema_mismatch')
        establishment = 'api_sanitaryestablishment'
        for name, kind in [('tourism_linked_at','timestamptz'),('tourism_linked_by_id','int4'),('tourism_resort_id','int4')]:
            column(establishment,name,flags[2],kind,'YES')
        column(establishment,'tracking_code_encrypted',flags[3],'text','YES')
        inspection = 'api_sanitaryinspection'
        column(inspection,'finalized_at',flags[4],'timestamptz','YES')
        column(inspection,'base_inspection_id',flags[5],'int8','YES')
        column(inspection,'base_inspection_known_empty',flags[6],'bool','NO')
        column(inspection,'expected_requirement_catalogue',flags[6],'jsonb','YES')
        # 0086 keeps a real database default ('') so the previous backend can
        # still insert profiles while the deploy replaces it.
        column('api_userprofile','sanitation_account_type',flags[7],'varchar','NO',32,"''::character varying")
        # 0087 archive: real database defaults on the two NOT NULL columns, so the
        # previous backend can still insert establishments while the deploy replaces it.
        column(establishment,'is_archived',flags[8],'bool','NO',None,'false')
        column(establishment,'archived_at',flags[8],'timestamptz','YES')
        column(establishment,'archived_by_id',flags[8],'int4','YES')
        column(establishment,'archive_reason',flags[8],'text','NO',None,"''::text")
        # 0088: one nullable numeric column, no database default (the previous backend never writes it, so it inserts without it).
        column('api_resort','starting_price',flags[9],'numeric','YES')
        # 0089: the same shape for the top of the range.
        column('api_resort','price_up_to',flags[10],'numeric','YES')
        def constraint(table, kind, definition):
            if (table,kind,True,definition) not in constraints:
                raise CutoverError('required_constraint_missing')
        if flags[0]:
            constraint(admission,'p','PRIMARY KEY (key)')
            if not any(t == admission and name == 'login_admit_exp_idx' and valid
                       and definition.endswith('USING btree (expires_at)')
                       for t,name,valid,definition in indexes):
                raise CutoverError('required_index_missing')
        if flags[2]:
            constraint(establishment,'f','FOREIGN KEY (tourism_resort_id) REFERENCES api_resort(resort_id) DEFERRABLE INITIALLY DEFERRED')
            constraint(establishment,'f','FOREIGN KEY (tourism_linked_by_id) REFERENCES auth_user(id) DEFERRABLE INITIALLY DEFERRED')
            constraint(establishment,'u','UNIQUE (tourism_resort_id)')
            constraint(establishment,'c','CHECK (((tourism_resort_id IS NOT NULL) OR ((tourism_linked_at IS NULL) AND (tourism_linked_by_id IS NULL))))')
        if flags[5]:
            constraint(inspection,'f','FOREIGN KEY (base_inspection_id) REFERENCES api_sanitaryinspection(id) DEFERRABLE INITIALLY DEFERRED')
        if flags[8]:
            constraint(establishment,'f','FOREIGN KEY (archived_by_id) REFERENCES auth_user(id) DEFERRABLE INITIALLY DEFERRED')
            if not any(t == establishment and name == 'san_est_archived_idx' and valid
                       and definition.endswith('USING btree (is_archived)')
                       for t,name,valid,definition in indexes):
                raise CutoverError('required_index_missing')
        if require_complete and pending:
            raise CutoverError('schema_upgrade_required')
        return list(pending)
    except CutoverError:
        raise
    except Exception:
        raise CutoverError('schema_validation_failed') from None


def runtime_readiness():
    connection, executor, _ = django_context()
    try:
        validate_database(connection, executor, require_complete=True)
    finally:
        connection.close()


def load_django():
    # django_context verifies the process, settings and schema configuration first.
    django_context()
    from django.core.wsgi import get_wsgi_application
    return get_wsgi_application()


def make_application(mode, loader=None, readiness=None):
    valid = mode in {'maintenance','candidate','open'}
    application_ready = valid and mode != 'maintenance'
    downstream = None
    if application_ready:
        try:
            downstream = (loader or load_django)()
            (readiness or runtime_readiness)()
        except Exception:
            raise CutoverError('application_not_ready') from None

    def application(environ, start_response):
        path, method = environ.get('PATH_INFO',''), environ.get('REQUEST_METHOD','')
        if path == HEALTH and method in {'GET','HEAD'}:
            return reply(start_response,200,{'mode':mode if valid else 'closed',
                         'application_ready':application_ready},method=='HEAD')
        permitted = mode == 'open'
        if mode == 'candidate':
            permitted = ((path == '/api/auth/login/' and method in {'POST','OPTIONS'})
                         or (method in {'GET','HEAD','OPTIONS'} and any(p.fullmatch(path) for p in READS)))
        if not valid or not permitted:
            return reply(start_response,503,{'detail':'Service temporarily unavailable.'},method=='HEAD')
        return downstream(environ,start_response)
    return application


def validate_modes(build_mode, runtime_mode):
    if (build_mode,runtime_mode) not in {('maintenance','maintenance'),('upgrade','candidate'),
                                         ('serve','candidate'),('serve','open')}:
        raise CutoverError('invalid_build_runtime_combination')


def run_build(build_mode, runtime_mode):
    validate_modes(build_mode,runtime_mode)
    if build_mode == 'maintenance':
        return
    connection, executor, command = django_context()
    pending = validate_database(connection,executor,require_complete=build_mode=='serve')
    if build_mode == 'upgrade':
        # No arbitrary target, fake, reverse or unreviewed support migration.
        print(json.dumps({'approved_pending_api_migrations':pending}),flush=True)
        if pending:
            command('migrate','api',APPROVED[-1],interactive=False,verbosity=0)
        from django.db.migrations.executor import MigrationExecutor
        validate_database(connection,MigrationExecutor(connection),require_complete=True)
    command('collectstatic',interactive=False,verbosity=0)
    connection.close()


def main():
    try:
        build = os.environ.get('CAPSTONE_BUILD_MODE','')
        runtime = os.environ.get('CAPSTONE_RUNTIME_MODE','')
        if sys.argv[1:] == ['check-build']:
            validate_modes(build,runtime)
        elif sys.argv[1:] == ['build']:
            run_build(build,runtime)
        else:
            raise CutoverError('invalid_cutover_command')
        return 0
    except Exception:
        # No exception/driver/configuration strings or secrets reach build logs.
        print('Cutover gate refused: configuration, schema or approved plan check failed.',file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
else:
    application = make_application(os.environ.get('CAPSTONE_RUNTIME_MODE',''))
