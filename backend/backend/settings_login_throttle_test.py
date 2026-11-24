"""Owned disposable PostgreSQL + two independent HTTP workers for SEC-NEW-3.

From backend: venv/Scripts/python.exe -m backend.settings_login_throttle_test [--red]
Never imports backend.settings or opens .env. Retains its owned temporary folder.
"""
import ctypes
from contextlib import ExitStack
import importlib.abc
import json
import multiprocessing
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch


def _process_handle_pid(handle):
    """Query the retained Windows process handle, never reopen a supplied PID."""
    from ctypes import wintypes
    query = ctypes.windll.kernel32.GetProcessId
    query.argtypes = [wintypes.HANDLE]
    query.restype = wintypes.DWORD
    pid = query(handle)
    if not pid:
        raise RuntimeError('Launch handle identity unavailable')
    return pid


def listeners(port):
    size = ctypes.c_ulong()
    api = ctypes.windll.iphlpapi.GetExtendedTcpTable
    if api(None, ctypes.byref(size), False, socket.AF_INET, 3, 0) != 122:
        raise RuntimeError("Cannot inspect owned listener")
    data = ctypes.create_string_buffer(size.value)
    if api(data, ctypes.byref(size), False, socket.AF_INET, 3, 0):
        raise RuntimeError("Cannot inspect owned listener")
    rows = []
    for index in range(ctypes.c_ulong.from_buffer(data).value):
        row = (ctypes.c_ulong * 6).from_buffer(data, 4 + index * 24)
        if socket.ntohs(row[2] & 0xffff) == port:
            rows.append((socket.inet_ntoa(int(row[1]).to_bytes(4, "little")), row[5]))
    return rows


def attest(descriptor):
    root = Path(descriptor['root']).resolve()
    data = root / 'data'
    lines = (data / 'postmaster.pid').read_text().splitlines()
    if (int(lines[0]) != descriptor['pg_pid'] or Path(lines[1]).resolve() != data
            or int(lines[3]) != descriptor['port'] or lines[5] != '127.0.0.1'
            or lines[7].strip() != 'ready'
            or listeners(descriptor['port']) != [('127.0.0.1', descriptor['pg_pid'])]):
        raise RuntimeError("Owned PostgreSQL identity changed")


class OwnedCluster:
    def __init__(self):
        self.root = Path(tempfile.mkdtemp(prefix='capstone-login-owned-')).resolve()
        self.binary = Path('C:/Program Files/PostgreSQL/17/bin/postgres.exe').resolve(strict=True)
        self.password = secrets.token_urlsafe(32)
        self.name = 'login_' + secrets.token_hex(6)
        self.process = None
        self.log = None
        self.descriptor = None
        self._created_root = self.root
        self._launch = None
        self._bootstrap_uncertain = False

    def start(self):
        try:
            self._start()
        except BaseException:
            try:
                self.stop()
            except Exception:
                # stop prints sanitized diagnostics; never forward raw exceptions.
                raise RuntimeError('Owned PostgreSQL startup failed; cleanup also reported a failure; '
                                   'see the sanitized cleanup status') from None
            raise

    def _start(self):
        if self.root != self._created_root or self.process is not None:
            raise RuntimeError('Fresh launcher-owned cluster required')
        password_file = self.root / 'init-password'
        password_file.write_text(self.password)
        try:
            subprocess.run([str(self.binary.with_name('initdb.exe')), '-D', str(self.root / 'data'),
                            '-U', 'login_test', '--auth=scram-sha-256', '--encoding=UTF8',
                            '--no-locale', '--pwfile=' + str(password_file)],
                           check=True, timeout=60, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        except subprocess.TimeoutExpired:
            # subprocess.run reaps initdb itself, but we have no retained proof
            # for any bootstrap children it may have launched. Never guess/kill.
            self._bootstrap_uncertain = True
            raise
        finally:
            password_file.write_text('')
        with socket.socket() as reservation:
            reservation.bind(('127.0.0.1', 0))
            port = reservation.getsockname()[1]
        self.log = (self.root / 'postgres.log').open('wb')
        self.process = subprocess.Popen([str(self.binary), '-D', str(self.root / 'data'),
            '-h', '127.0.0.1', '-p', str(port)], stdout=self.log, stderr=self.log,
            creationflags=subprocess.CREATE_NO_WINDOW)
        self.descriptor = dict(root=str(self.root), pg_pid=self.process.pid, port=port,
                               password=self.password, name=self.name, owner_pid=os.getpid())
        self._launch = dict(process=self.process, handle=int(self.process._handle),
            descriptor=self.descriptor.copy(), root=self.root, binary=self.binary,
            root_identity=self._directory_identity(self.root),
            data_identity=self._directory_identity(self.root / 'data'))
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError('Owned PostgreSQL startup failed')
            try:
                attest(self.descriptor)
                return
            except (OSError, RuntimeError, ValueError, IndexError):
                time.sleep(.05)
        raise RuntimeError('Owned PostgreSQL attestation timeout')

    @staticmethod
    def _directory_identity(path):
        info = path.stat()
        return info.st_dev, info.st_ino

    def _verify_launch(self):
        """Creation evidence AND current attestation are required before pg_ctl.

        A name/PID/path or a previous successful attestation alone is insufficient.
        A missing/unreadable live identity is not proof that a process is external;
        it is a refusal to target it until ownership can be verified again.
        """
        launch = self._launch
        if (not launch or self.process is not launch['process']
                or int(self.process._handle) != launch['handle']
                or self.descriptor != launch['descriptor']
                or self.descriptor['owner_pid'] != os.getpid()
                or self.root != launch['root'] or self.binary != launch['binary']
                or self._directory_identity(self.root) != launch['root_identity']
                or self._directory_identity(self.root / 'data') != launch['data_identity']):
            raise RuntimeError('Launch ownership evidence mismatch')
        if _process_handle_pid(launch['handle']) != self.process.pid:
            raise RuntimeError('Launch process identity mismatch')
        attest(launch['descriptor'])

    def stop(self):
        failures = []
        try:
            if self.process:
                # Retry a transient verification/control failure once. Immediate
                # is PostgreSQL's own shutdown mode, not a PID-based force kill.
                for mode in ('fast', 'immediate'):
                    if self.process.poll() is not None:
                        break
                    try:
                        self._verify_launch()
                    except Exception:
                        failures.append('ownership_verification_failed')
                        continue
                    try:
                        subprocess.run([str(self._launch['binary'].with_name('pg_ctl.exe')),
                            '-D', str(self._launch['root'] / 'data'), '-m', mode, '-w', 'stop'],
                            check=True, timeout=25, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
                    except Exception:
                        failures.append('shutdown_control_failed')
                    # Even a failed pg_ctl can have initiated shutdown. Reap it
                    # independently before considering another verified attempt.
                    try:
                        self.process.wait(timeout=2)
                    except Exception:
                        failures.append('process_wait_failed')
                if self._launch and self.process is self._launch['process']:
                    try:
                        self.process.wait(timeout=2 if self.process.poll() is None else 0)
                    except Exception:
                        failures.append('process_wait_failed')
        finally:
            try:
                if self.log:
                    self.log.close()
            except Exception:
                failures.append('log_close_failed')
        stopped = self.process is None or self.process.poll() is not None
        bootstrap_uncertain = getattr(self, '_bootstrap_uncertain', False)
        if bootstrap_uncertain:
            failures.append('bootstrap_children_unverified')
        # No DROP, directory deletion, terminate(), kill(), taskkill or lookup
        # by name/PID. Unknown targets remain untouched for manual verification.
        result = {'cluster_stopped': stopped, 'retained_directory': str(self._created_root),
                  'cleanup_failures': sorted(set(failures)),
                  'manual_cleanup_required': not stopped or bootstrap_uncertain}
        if result['manual_cleanup_required']:
            result['candidate_pid'] = (self.process.pid if self.process is not None
                and isinstance(self.process.pid, int) else 'unknown')
            result['manual_instructions'] = ('Verify the original launcher process and retained directory '
                'independently before PostgreSQL shutdown; never kill by PID/name alone.')
        print(json.dumps(result), flush=True)
        if failures or result['manual_cleanup_required']:
            detail = ','.join(sorted(set(failures))) or 'process_still_running'
            instruction = ('; manual cleanup required: verify the original launcher process and retained '
                           'directory before shutdown; never kill by PID/name alone') if result['manual_cleanup_required'] else ''
            raise RuntimeError('Owned PostgreSQL cleanup reported ' + detail + instruction) from None


class NoNormalSettings(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == 'backend.settings':
            raise RuntimeError('Normal settings forbidden in login tests')


def configure(descriptor, aggregate=False):
    for key in list(os.environ):
        if key.upper().startswith('PG') or key in ('DJANGO_SETTINGS_MODULE', 'RENDER'):
            os.environ.pop(key, None)
    sys.meta_path.insert(0, NoNormalSettings())
    from django.conf import settings
    settings.configure(
        SECRET_KEY='disposable-login-http-test-key', TRACKING_CODE_KEY='disposable-login-test-hmac',
        DEBUG=False, USE_SEED_DATA=False, USE_S3_STORAGE=False,
        LOGIN_CLIENT_IP_MODE='unverified' if aggregate else 'direct', LOGIN_LOCAL_TEST_MODE=not aggregate,
        DATABASES={'default': {'ENGINE': 'django.db.backends.postgresql', 'HOST': '127.0.0.1',
            'PORT': str(descriptor['port']), 'NAME': descriptor['name'], 'USER': 'login_test',
            'PASSWORD': descriptor['password'], 'CONN_MAX_AGE': 0,
            'OPTIONS': {'connect_timeout': 3, 'sslmode': 'disable'}}},
        INSTALLED_APPS=['django.contrib.auth', 'django.contrib.contenttypes', 'django.contrib.sessions',
            'rest_framework', 'rest_framework.authtoken', 'api'],
        ROOT_URLCONF='api.login_admission_http_probe', MIDDLEWARE=[],
        ALLOWED_HOSTS=['127.0.0.1','localhost','testserver'], DEFAULT_AUTO_FIELD='django.db.models.BigAutoField',
        USE_TZ=True, TIME_ZONE='Asia/Manila', STATIC_URL='/static/', MEDIA_URL='/media/',
        PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
        CACHES={'default': {'BACKEND':'django.core.cache.backends.locmem.LocMemCache'},
            'throttle':{'BACKEND':'django.core.cache.backends.db.DatabaseCache','LOCATION':'api_throttle_cache'}},
        REST_FRAMEWORK={'DEFAULT_AUTHENTICATION_CLASSES':['api.authentication.ExpiringTokenAuthentication'],
            'DEFAULT_PERMISSION_CLASSES':['rest_framework.permissions.IsAuthenticated'],
            'NUM_PROXIES':0,'DEFAULT_THROTTLE_RATES':{'review_visit_ip':'10/hour'}})
    if aggregate:
        os.environ['RENDER'] = 'true'  # Owned test process only; normal settings are forbidden.


def guards(stack, descriptor, allowed_http_ports=()):
    import builtins
    import io
    from django.db.backends.postgresql.base import DatabaseWrapper
    from django.db.backends.utils import CursorWrapper
    original_connect = DatabaseWrapper.get_new_connection
    original_execute, original_many = CursorWrapper.execute, CursorWrapper.executemany
    certified_connections = set()
    def authorize(params, verify_listener=True):
        if verify_listener:
            attest(descriptor)
        if (params.get('host') != '127.0.0.1' or str(params.get('port')) != str(descriptor['port'])
                or params.get('dbname') not in ('postgres', descriptor['name'])
                or params.get('user') != 'login_test' or params.get('password') != descriptor['password']
                or params.get('hostaddr') or params.get('service')):
            raise RuntimeError('Connection outside owned PostgreSQL refused')
    def connect(wrapper, params):
        authorize(params)
        raw = original_connect(wrapper, params)
        certified_connections.add(raw)
        return raw
    def execute(cursor, sql, params=None):
        authorize(cursor.db.get_connection_params(), verify_listener=False)
        if cursor.db.connection not in certified_connections:
            raise RuntimeError("Cursor connection was not ownership-attested")
        return original_execute(cursor, sql, params)
    def many(cursor, sql, params):
        authorize(cursor.db.get_connection_params(), verify_listener=False)
        if cursor.db.connection not in certified_connections:
            raise RuntimeError("Cursor connection was not ownership-attested")
        return original_many(cursor, sql, params)
    def file_guard(original):
        def opening(file, *args, **kwargs):
            if isinstance(file, (str, bytes, os.PathLike)) and Path(os.fsdecode(file)).name.lower().startswith('.env'):
                raise RuntimeError('Environment files forbidden')
            return original(file, *args, **kwargs)
        return opening
    original_socket_connect = socket.socket.connect
    def socket_connect(sock, address):
        if not isinstance(address, tuple) or address[0] != '127.0.0.1' or address[1] not in allowed_http_ports:
            raise RuntimeError('Network outside owned HTTP workers forbidden')
        return original_socket_connect(sock, address)
    stack.enter_context(patch.object(DatabaseWrapper,'get_new_connection',connect))
    stack.enter_context(patch.object(CursorWrapper,'execute',execute))
    stack.enter_context(patch.object(CursorWrapper,'executemany',many))
    stack.enter_context(patch.object(builtins,'open',file_guard(builtins.open)))
    stack.enter_context(patch.object(io,'open',file_guard(io.open)))
    stack.enter_context(patch.object(socket.socket,'connect',socket_connect))
    stack.enter_context(patch.object(socket.socket,'connect_ex',side_effect=RuntimeError('Network forbidden')))


def http_worker(descriptor, pipe, aggregate=False):
    configure(descriptor, aggregate=aggregate)
    from wsgiref.simple_server import make_server, WSGIRequestHandler, WSGIServer
    from socketserver import ThreadingMixIn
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
        from api.services import login_admission
        from contextvars import ContextVar
        from django.db.backends.postgresql.base import DatabaseWrapper
        from django.db import OperationalError
        fault_state = ContextVar('isolated_http_fault', default=None)
        from django.db.backends.utils import CursorWrapper
        guarded_execute = CursorWrapper.execute
        def observed_execute(cursor, sql, params=None):
            state = fault_state.get()
            try:
                if (state and state['fault']=='retry40P01' and not state['injected']
                        and str(sql).startswith('INSERT INTO') and 'api_login_admission_bucket' in str(sql)):
                    state['injected']=True
                    return guarded_execute(cursor, "DO $$ BEGIN RAISE EXCEPTION USING ERRCODE='40P01', MESSAGE='Synthetic transaction abort'; END $$")
                return guarded_execute(cursor, sql, params)
            except Exception as error:
                code=login_admission._sqlstate(error)
                if state and code in ('55P03','40P01'):
                    audit=Path(descriptor['root'])/'audit'
                    audit.mkdir(exist_ok=True)
                    (audit/(state['tag']+'-sqlstate-'+code+'-'+secrets.token_hex(5))).write_text(code)
                raise
        stack.enter_context(patch.object(CursorWrapper,'execute',observed_execute))
        original_commit = DatabaseWrapper.commit
        def test_commit(wrapper):
            state = fault_state.get()
            if state is not None:
                state['commits'] += 1
            result = original_commit(wrapper)
            lose_reserve_ack = state and state['fault']=='reserve-ack' and state['commits']==2
            lose_final_ack = state and state['fault']=='finalize-ack' and state['authenticated']
            if state and not state['injected'] and (lose_reserve_ack or lose_final_ack):
                state['injected']=True
                raise OperationalError('Synthetic committed transaction acknowledgement loss')
            return result
        stack.enter_context(patch.object(DatabaseWrapper,'commit',test_commit))
        real_now = login_admission._database_now
        def test_now(connection):
            if (Path(descriptor['root'])/'fixed-clock').exists():
                with connection.cursor() as cursor:
                    cursor.execute('SELECT instant FROM login_http_clock WHERE singleton=true')
                    return cursor.fetchone()[0]
            return real_now(connection)
        login_admission._database_now=test_now
        real_authenticate = auth_views.authenticate
        audit = Path(descriptor['root']) / 'audit'
        audit.mkdir(exist_ok=True)
        def observed_authenticate(request, **kwargs):
            tag = request.META.get('HTTP_X_TEST_ID', '')
            if len(tag)==32 and all(c in '0123456789abcdef' for c in tag):
                (audit / (tag + '-' + str(os.getpid()))).write_text('admitted')
                if request.META.get('HTTP_X_TEST_HOLD') == 'yes':
                    deadline = time.monotonic() + 20
                    while not (audit / (tag + '-release')).exists() and time.monotonic() < deadline:
                        time.sleep(.01)
            user = real_authenticate(request, **kwargs)
            state = fault_state.get()
            if state is not None and user is not None and user.is_active:
                state['authenticated']=True
            return user
        auth_views.authenticate = observed_authenticate
        app = get_wsgi_application()
        def application(environ, start_response):
            def tagged(status, headers, exc_info=None):
                return start_response(status, headers + [('X-Test-Worker-PID',str(os.getpid()))], exc_info)
            token=fault_state.set({'fault':environ.get('HTTP_X_TEST_FAULT',''),
                                   'commits':0,'authenticated':False,'injected':False,
                                   'tag':environ.get('HTTP_X_TEST_ID','untagged')})
            try:
                return app(environ, tagged)
            finally:
                fault_state.reset(token)
        server = make_server('127.0.0.1',0,application,server_class=ThreadedServer,handler_class=QuietHandler)
        pipe.send({'port':server.server_port,'pid':os.getpid()})
        pipe.close()
        server.serve_forever(poll_interval=.05)


def main():
    aggregate = '--aggregate' in sys.argv
    cluster = OwnedCluster()
    workers=[]
    try:
        cluster.start()
        descriptor=cluster.descriptor
        print(json.dumps({'owned_postgres_pid':descriptor['pg_pid'],'port':descriptor['port'],
                          'creator_pid':descriptor['owner_pid'],'stage':'isolated schema setup'}),flush=True)
        configure(descriptor, aggregate=aggregate)
        with ExitStack() as stack:
            # Database creation is restricted to this attested process/cluster.
            guards(stack, descriptor)
            from django.db.backends.postgresql.base import DatabaseWrapper
            params=dict(host='127.0.0.1',port=str(descriptor['port']),dbname='postgres',
                        user='login_test',password=descriptor['password'],sslmode='disable',connect_timeout=3)
            attest(descriptor)
            raw=DatabaseWrapper.Database.connect(**params)
            raw.autocommit=True
            with raw.cursor() as cursor:
                cursor.execute('CREATE DATABASE "' + descriptor['name'] + '"')
            raw.close()
            import django
            django.setup()
            from django.core.management import call_command
            call_command('migrate',interactive=False,verbosity=0)
            call_command('makemigrations','api',check=True,dry_run=True,verbosity=0)
            from django.db import connection
            with connection.cursor() as cursor:
                cursor.execute('CREATE TABLE login_http_clock (singleton boolean PRIMARY KEY, instant timestamptz NOT NULL)')
                cursor.execute('INSERT INTO login_http_clock VALUES (true, clock_timestamp())')
        context=multiprocessing.get_context('spawn')
        endpoints=[]
        for _ in range(2):
            parent,child=context.Pipe(duplex=False)
            process=context.Process(target=http_worker,args=(descriptor,child,aggregate))
            process.start()
            workers.append(process)
            child.close()
            if not parent.poll(40):
                raise RuntimeError('Owned HTTP worker startup timeout')
            endpoint=parent.recv();parent.close()
            if listeners(endpoint['port']) != [('127.0.0.1',process.pid)]:
                raise RuntimeError('HTTP listener ownership mismatch')
            endpoints.append(endpoint)
        print(json.dumps({'postgres_pid':descriptor['pg_pid'],'postgres_port':descriptor['port'],
                          'workers':endpoints}),flush=True)
        with ExitStack() as stack:
            guards(stack,descriptor,[endpoint['port'] for endpoint in endpoints])
            import unittest
            from api import login_admission_http_probe as tests
            tests.CONTEXT={'descriptor':descriptor,'endpoints':endpoints,'workers':workers,'aggregate':aggregate}
            names=['test_parallel_account_capacity','test_parallel_ip_capacity'] if '--red' in sys.argv else None
            case = tests.RenderAggregateHTTPTests if aggregate else tests.LoginAdmissionHTTPTests
            suite=unittest.TestSuite(case(name) for name in names) if names else unittest.defaultTestLoader.loadTestsFromTestCase(case)
            result=unittest.TextTestRunner(verbosity=2).run(suite)
            assert 'backend.settings' not in sys.modules
            return int(not result.wasSuccessful())
    finally:
        for worker in workers:
            if worker.is_alive():worker.terminate()
            worker.join(timeout=10)
        try:
            from django.db import connections
            connections.close_all()
        finally:
            cluster.stop()


if __name__=='__main__':
    raise SystemExit(main())
