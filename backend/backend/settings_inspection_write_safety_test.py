"""SAN-28 B5 owned verification. --unit uses disposable SQLite; otherwise owned PG HTTP."""
import sys
import json
import multiprocessing
import os
import time
from contextlib import ExitStack
from pathlib import Path


def unit_main():
    from unittest.mock import patch
    from backend import settings_inspection_checklist_test as isolated
    isolated.INSTALLED_APPS = [*isolated.INSTALLED_APPS,
        "django.contrib.admin", "django.contrib.messages", "django.contrib.staticfiles"]
    isolated.MIDDLEWARE = ["django.contrib.sessions.middleware.SessionMiddleware",
        "django.contrib.auth.middleware.AuthenticationMiddleware",
        "django.contrib.messages.middleware.MessageMiddleware"]
    isolated.TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True, "OPTIONS": {"context_processors": [
            "django.template.context_processors.request", "django.contrib.auth.context_processors.auth",
            "django.contrib.messages.context_processors.messages"]}}]
    from django.test.runner import DiscoverRunner

    class AdminRunner(DiscoverRunner):
        def setup_test_environment(self, **kwargs):
            from django.contrib import admin
            from django.urls import path
            isolated.urlpatterns.append(path("admin/", admin.site.urls))
            return super().setup_test_environment(**kwargs)

    sys.argv = [sys.argv[0], *[arg for arg in sys.argv[1:] if arg != "--unit"]]
    if len(sys.argv) == 1:
        sys.argv += ["api.test_inspection_write_safety", "api.test_inspection_finalized_immutable",
            "api.test_current_inspection", "api.test_requirement_state", "api.test_requirement_matcher",
            "api.test_zero_requirement_finalization", "api.test_automatic_inspection_status",
            "api.test_inspection_never_changes_permit", "api.test_historical_draft_preservation",
            "api.test_inspection_evidence_integrity"]
    with patch("django.test.runner.DiscoverRunner", AdminRunner):
        return isolated.main()


def configure(descriptor):
    from backend.settings_login_throttle_test import configure as base
    base(descriptor)
    from django.conf import settings
    settings.ROOT_URLCONF = 'api.inspection_write_safety_http_probe'


def http_worker(descriptor, pipe):
    from contextvars import ContextVar
    from socketserver import ThreadingMixIn
    from unittest.mock import patch
    from wsgiref.simple_server import make_server, WSGIRequestHandler, WSGIServer
    from backend.settings_login_throttle_test import guards
    configure(descriptor)

    class Server(ThreadingMixIn, WSGIServer):
        daemon_threads = True

    class Quiet(WSGIRequestHandler):
        def log_message(self, *args):
            pass

    with ExitStack() as stack:
        guards(stack, descriptor)
        import django
        django.setup()
        from django.core.wsgi import get_wsgi_application
        from django.db import connection
        from api import serializers
        from api import inspection_write_safety_http_probe as probe
        state = ContextVar('owned_b5_request', default={})
        audit = Path(descriptor['root']) / 'b5-audit'
        audit.mkdir(exist_ok=True)

        def hold(stage):
            request = state.get()
            tag = request.get('tag', '')
            if request.get('hold') != stage or len(tag) != 32 or any(c not in '0123456789abcdef' for c in tag):
                return
            with connection.cursor() as cursor:
                cursor.execute('SELECT pg_backend_pid()')
                pid = cursor.fetchone()[0]
            (audit / (tag + '-entered')).write_text(str(pid))
            deadline = time.monotonic() + 15
            while not (audit / (tag + '-release')).exists():
                if time.monotonic() > deadline:
                    raise RuntimeError('Owned B5 barrier timed out')
                time.sleep(.01)

        probe.HOLD = hold
        for method in ('create', 'update'):
            original = getattr(serializers.SanitaryInspectionCreateSerializer, method)
            def observed(self, *args, _original=original, **kwargs):
                hold('validated')
                return _original(self, *args, **kwargs)
            stack.enter_context(patch.object(serializers.SanitaryInspectionCreateSerializer, method, observed))

        original_timezone = serializers.timezone
        class Clock:
            def __getattr__(self, name):
                return getattr(original_timezone, name)
            def now(self):
                if state.get().get('tie') == 'yes':
                    from datetime import datetime, timezone
                    return datetime(2026, 3, 10, 4, tzinfo=timezone.utc)
                return original_timezone.now()
        stack.enter_context(patch.object(serializers, 'timezone', Clock()))
        from api.views import mobile
        def fake_upload(*args, **kwargs):
            # Owned synthetic object only: deliberately outside DB rollback.
            (audit / 'synthetic-upload').write_bytes(b'owned synthetic object')
            hold('uploaded')
            return '/media/owned-synthetic-upload.jpg'
        stack.enter_context(patch.object(mobile, 'save_image_file', fake_upload))
        app = get_wsgi_application()
        def application(environ, start_response):
            token = state.set({'hold': environ.get('HTTP_X_B5_HOLD', ''),
                'tag': environ.get('HTTP_X_B5_TAG', ''), 'tie': environ.get('HTTP_X_B5_TIE', '')})
            def tagged(status, headers, exc_info=None):
                return start_response(status, headers + [('X-B5-Worker', str(os.getpid()))], exc_info)
            try:
                return app(environ, tagged)
            finally:
                state.reset(token)
        server = make_server('127.0.0.1', 0, application, server_class=Server, handler_class=Quiet)
        pipe.send({'port': server.server_port, 'pid': os.getpid()})
        pipe.close()
        server.serve_forever(poll_interval=.05)


def http_main():
    from backend.settings_login_throttle_test import OwnedCluster, attest, guards, listeners
    cluster = OwnedCluster()
    workers = []
    evidence = {'production_access': False, 'normal_settings_imported': False, 'env_reads': 0}
    try:
        cluster.start()
        descriptor = cluster.descriptor
        configure(descriptor)
        with ExitStack() as stack:
            guards(stack, descriptor)
            from django.db.backends.postgresql.base import DatabaseWrapper
            attest(descriptor)
            raw = DatabaseWrapper.Database.connect(host='127.0.0.1', port=str(descriptor['port']),
                dbname='postgres', user='login_test', password=descriptor['password'],
                sslmode='disable', connect_timeout=3)
            raw.autocommit = True
            with raw.cursor() as cursor:
                cursor.execute('CREATE DATABASE "' + descriptor['name'] + '"')
            raw.close()
            import django
            django.setup()
            from django.core.management import call_command
            call_command('migrate', interactive=False, verbosity=0)
            call_command('makemigrations', 'api', check=True, dry_run=True, verbosity=0)
            from django.db import connections
            connections.close_all()  # Next guard independently certifies its connections.
        context = multiprocessing.get_context('spawn')
        endpoints = []
        for _ in range(2):
            parent, child = context.Pipe(duplex=False)
            worker = context.Process(target=http_worker, args=(descriptor, child))
            worker.start()
            workers.append(worker)
            child.close()
            if not parent.poll(40):
                raise RuntimeError('Owned B5 HTTP worker did not start')
            endpoint = parent.recv()
            parent.close()
            if listeners(endpoint['port']) != [('127.0.0.1', worker.pid)]:
                raise RuntimeError('HTTP ownership mismatch')
            endpoints.append(endpoint)
        with ExitStack() as stack:
            guards(stack, descriptor, [endpoint['port'] for endpoint in endpoints])
            import unittest
            from api import inspection_write_safety_http_probe as tests
            tests.CONTEXT = {'descriptor': descriptor, 'endpoints': endpoints, 'cases': [], 'http_requests': 0}
            suite = unittest.defaultTestLoader.loadTestsFromTestCase(tests.InspectionHTTPTests)
            result = unittest.TextTestRunner(verbosity=2).run(suite)
            evidence.update(tests=result.testsRun, failures=len(result.failures), errors=len(result.errors),
                workers=endpoints, cases=tests.CONTEXT['cases'], http_requests=tests.CONTEXT['http_requests'],
                migration_model_dry_run_check_passed=True)
            # Exercise the pre-existing thread races and actual migration
            # forward/reverse preservation on this same attested disposable PG.
            # They run after HTTP cases because TransactionTestCase flushes it.
            call_command('flush', interactive=False, verbosity=0)
            from api import test_inspection_write_safety as database_tests
            database_suite = unittest.TestSuite(
                unittest.defaultTestLoader.loadTestsFromTestCase(case) for case in (
                    database_tests.InspectionWriteSafetyPostgresTests,
                    database_tests.Migration0084Tests, database_tests.Migration0085Tests))
            database_result = unittest.TextTestRunner(verbosity=2).run(database_suite)
            evidence.update(postgres_database_tests=database_result.testsRun,
                postgres_database_failures=len(database_result.failures),
                postgres_database_errors=len(database_result.errors))
            assert 'backend.settings' not in sys.modules
            return int(not (result.wasSuccessful() and database_result.wasSuccessful()))
    finally:
        for worker in workers:
            if worker.is_alive():
                worker.terminate()
            worker.join(timeout=10)
        from django.db import connections
        connections.close_all()
        cluster.stop()
        evidence['cluster_stopped'] = cluster.process is None or cluster.process.poll() is not None
        receipt = cluster.root / 'b5-verification-evidence.json'
        receipt.write_text(json.dumps(evidence, indent=2), encoding='utf-8')
        print(json.dumps({'receipt': str(receipt), 'tests': evidence.get('tests'),
                          'failures': evidence.get('failures'), 'errors': evidence.get('errors')}), flush=True)


def main():
    if "--unit" in sys.argv:
        return unit_main()
    return http_main()


if __name__ == "__main__":
    raise SystemExit(main())
