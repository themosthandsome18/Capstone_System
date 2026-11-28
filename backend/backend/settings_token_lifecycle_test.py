"""Standalone SEC-NEW-4 runner; no normal settings/.env or external targets.

From backend: venv/Scripts/python.exe -m backend.settings_token_lifecycle_test --unit [labels]
Owned PostgreSQL HTTP mode: omit --unit. No production settings are imported.
"""
import ast
from contextlib import ExitStack
import json
import multiprocessing
import os
from pathlib import Path
import secrets
import sys
import time


def actual_authentication_classes():
    # Read source syntax, not settings or environment/connection values.
    source = Path(__file__).with_name('settings.py').read_text(encoding='utf-8')
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Assign) and any(isinstance(name, ast.Name) and name.id == 'REST_FRAMEWORK'
                                                for name in node.targets):
            return ast.literal_eval(node.value)['DEFAULT_AUTHENTICATION_CLASSES']
    raise RuntimeError('Actual authentication configuration not found')


def unit_main():
    from collections import deque
    import ipaddress
    import socket
    from unittest.mock import patch
    from backend import settings_default_users_test as isolated
    isolated.REST_FRAMEWORK = dict(isolated.REST_FRAMEWORK,
                                  DEFAULT_AUTHENTICATION_CLASSES=actual_authentication_classes())
    labels = [value for value in sys.argv[1:] if value != '--unit'] or ['api.test_token_lifecycle']
    sys.argv = [sys.argv[0], *labels]
    # Windows asyncio creates a self-pipe using socketpair's loopback fallback.
    # Allocate only bounded, attested local IPC before the existing runner blocks
    # every new connection; never weaken that network guard for async ORM tests.
    pairs = [socket.socketpair() for _ in range(8)]
    available = deque(pairs)
    try:
        for pair in pairs:
            for endpoint in pair:
                if endpoint.family in (socket.AF_INET, socket.AF_INET6):
                    assert ipaddress.ip_address(endpoint.getsockname()[0]).is_loopback
                    assert ipaddress.ip_address(endpoint.getpeername()[0]).is_loopback
                else:
                    assert endpoint.family == socket.AF_UNIX

        def event_loop_pair(*args, **kwargs):
            if not available:
                raise AssertionError('Bounded async test IPC exhausted')
            return available.popleft()

        with patch.object(socket, 'socketpair', event_loop_pair):
            return isolated.main()
    finally:
        for pair in pairs:
            for endpoint in pair:
                endpoint.close()


def main():
    if '--unit' in sys.argv:
        return unit_main()
    return http_main()


def configure(descriptor):
    from backend.settings_login_throttle_test import configure as base_configure
    base_configure(descriptor)
    from django.conf import settings
    settings.ROOT_URLCONF = 'api.token_lifecycle_http_probe'
    settings.REST_FRAMEWORK = dict(settings.REST_FRAMEWORK,
                                  DEFAULT_AUTHENTICATION_CLASSES=actual_authentication_classes())


def http_worker(descriptor, pipe):
    from contextvars import ContextVar
    from socketserver import ThreadingMixIn
    from unittest.mock import patch
    from wsgiref.simple_server import make_server, WSGIRequestHandler, WSGIServer
    from backend.settings_login_throttle_test import guards
    configure(descriptor)

    class ThreadedServer(ThreadingMixIn, WSGIServer):
        daemon_threads = True

    class QuietHandler(WSGIRequestHandler):
        def log_message(self, *args):
            pass

    with ExitStack() as stack:
        guards(stack, descriptor)
        import django
        django.setup()
        from django.core.wsgi import get_wsgi_application
        from api import auth_views
        audit = Path(descriptor['root']) / 'token-audit'
        audit.mkdir(exist_ok=True)
        request_state = ContextVar('owned_token_request', default=None)

        def hold(stage):
            state = request_state.get()
            if not state or state['stage'] != stage:
                return
            tag = state['tag']
            if len(tag) != 32 or any(c not in '0123456789abcdef' for c in tag):
                return
            (audit / (tag + '-' + stage)).write_text(str(os.getpid()))
            deadline = time.monotonic() + 15
            while not (audit / (tag + '-release')).exists() and time.monotonic() < deadline:
                time.sleep(.01)

        real_authenticate = auth_views.authenticate

        def observed_authenticate(request, **kwargs):
            user = real_authenticate(request, **kwargs)
            if user is not None:
                hold('credential-checked')
            return user

        stack.enter_context(patch.object(auth_views, 'authenticate', observed_authenticate))
        try:
            from api.services import token_lifecycle
        except ImportError:
            token_lifecycle = None
        if token_lifecycle is not None:
            original_clock = token_lifecycle.token_now

            def test_clock():
                if (Path(descriptor['root']) / 'token-fixed-clock').exists():
                    from django.db import connection
                    with connection.cursor() as cursor:
                        cursor.execute('SELECT instant FROM token_http_clock WHERE singleton=true')
                        return cursor.fetchone()[0]
                return original_clock()

            stack.enter_context(patch.object(token_lifecycle, 'token_now', test_clock))
            real_issue = token_lifecycle.issue_token_for

            def observed_issue(*args, **kwargs):
                result = real_issue(*args, **kwargs)
                hold('token-issued')
                return result

            stack.enter_context(patch.object(token_lifecycle, 'issue_token_for', observed_issue))
            if hasattr(auth_views, 'issue_token_for'):
                stack.enter_context(patch.object(auth_views, 'issue_token_for', observed_issue))

        app = get_wsgi_application()

        def application(environ, start_response):
            state = request_state.set({'stage': environ.get('HTTP_X_TEST_TOKEN_HOLD', ''),
                                       'tag': environ.get('HTTP_X_TEST_ID', '')})
            def tagged(status, headers, exc_info=None):
                return start_response(status, headers + [('X-Test-Worker-PID', str(os.getpid()))], exc_info)
            try:
                return app(environ, tagged)
            finally:
                request_state.reset(state)

        server = make_server('127.0.0.1', 0, application,
                             server_class=ThreadedServer, handler_class=QuietHandler)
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
            from django.db import connection
            with connection.cursor() as cursor:
                cursor.execute('CREATE TABLE token_http_clock (singleton boolean PRIMARY KEY, instant timestamptz NOT NULL)')
                cursor.execute('INSERT INTO token_http_clock VALUES (true, clock_timestamp())')

        context = multiprocessing.get_context('spawn')
        endpoints = []
        for _ in range(2):
            parent, child = context.Pipe(duplex=False)
            worker = context.Process(target=http_worker, args=(descriptor, child))
            worker.start()
            workers.append(worker)
            child.close()
            if not parent.poll(40):
                raise RuntimeError('Owned token HTTP worker did not start')
            endpoint = parent.recv()
            parent.close()
            if listeners(endpoint['port']) != [('127.0.0.1', worker.pid)]:
                raise RuntimeError('HTTP worker ownership mismatch')
            endpoints.append(endpoint)

        with ExitStack() as stack:
            guards(stack, descriptor, [endpoint['port'] for endpoint in endpoints])
            import unittest
            from api import token_lifecycle_http_probe as tests
            tests.CONTEXT = {'descriptor': descriptor, 'endpoints': endpoints, 'workers': workers,
                             'cases': []}
            suite = unittest.defaultTestLoader.loadTestsFromTestCase(tests.TokenLifecycleHTTPTests)
            started = time.monotonic()
            result = unittest.TextTestRunner(verbosity=2).run(suite)
            # 0086 forward/reverse preservation on this same attested disposable PG
            # (after the HTTP cases, because TransactionTestCase flushes it).
            from django.core.management import call_command
            call_command('flush', interactive=False, verbosity=0)
            from api import test_staff_account_management as staff_tests
            migration_result = unittest.TextTestRunner(verbosity=2).run(
                unittest.defaultTestLoader.loadTestsFromTestCase(staff_tests.SanitationAccountTypeMigrationTests))
            evidence.update(postgres_migration_tests=migration_result.testsRun,
                            postgres_migration_failures=len(migration_result.failures) + len(migration_result.errors))
            evidence.update(tests=result.testsRun, failures=len(result.failures), errors=len(result.errors),
                seconds=round(time.monotonic() - started, 3), postgres_pid=descriptor['pg_pid'],
                postgres_port=descriptor['port'], workers=endpoints, cases=tests.CONTEXT['cases'],
                migration_model_dry_run_check_passed=True)
            assert 'backend.settings' not in sys.modules
            return int(not (result.wasSuccessful() and migration_result.wasSuccessful()))
    finally:
        for worker in workers:
            if worker.is_alive():
                worker.terminate()
            worker.join(timeout=10)
        try:
            from django.db import connections
            connections.close_all()
        finally:
            cluster.stop()
            evidence['cluster_stopped'] = cluster.process is None or cluster.process.poll() is not None
            evidence['bootstrap_password_file_empty'] = (cluster.root / 'init-password').read_text() == ''
            path = cluster.root / 'token-verification-evidence.json'
            path.write_text(json.dumps(evidence, indent=2), encoding='utf-8')
            print(json.dumps({'evidence': str(path), 'tests': evidence.get('tests'),
                              'failures': evidence.get('failures'), 'errors': evidence.get('errors'),
                              'cluster_stopped': evidence['cluster_stopped']}), flush=True)


if __name__ == '__main__':
    raise SystemExit(main())
