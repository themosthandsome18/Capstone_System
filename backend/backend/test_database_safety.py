"""SEC-NEW-2: connection-free settings probes with synthetic configuration only.

From backend: venv/Scripts/python.exe -m unittest backend.test_database_safety
"""
import json
from pathlib import Path
import subprocess
import sys
import unittest


PROBE = r'''
import builtins
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import importlib
import io
import json
import os
from pathlib import Path
import runpy
import secrets
import socket
import sys
from unittest.mock import patch

import decouple
from django.core.exceptions import ImproperlyConfigured
from django.db.backends.base.base import BaseDatabaseWrapper

request = json.loads(sys.stdin.read())
secret = secrets.token_urlsafe(32)
repository = {
    'SECRET_KEY': secrets.token_urlsafe(32), 'DEBUG': 'false',
    'DB_ENGINE': 'postgresql', 'DATABASE_URL': '',
    'DB_NAME': 'synthetic_database', 'DB_USER': 'synthetic_user',
    'DB_PASSWORD': secret, 'DB_HOST': 'database.invalid', 'DB_PORT': '5432',
}
repository.update(request.get('config', {}))
for key in request.get('remove', []):
    repository.pop(key, None)
if request.get('url'):
    repository['DATABASE_URL'] = 'postgresql://synthetic_user:' + secret + '@database.invalid/synthetic_database'
if request.get('malformed_url'):
    repository['DATABASE_URL'] = secret + '://invalid'
output, errors = io.StringIO(), io.StringIO()
result = {'rejected': False, 'connections': 0, 'env_reads': 0}

def forbidden_connection(*args, **kwargs):
    result['connections'] += 1
    raise AssertionError('Database/network operation forbidden in settings probe')

def protect_open(original):
    def guarded(file, *args, **kwargs):
        if isinstance(file, (str, bytes, os.PathLike)) and Path(os.fsdecode(file)).name.lower().startswith('.env'):
            result['env_reads'] += 1
            raise AssertionError('Environment file read forbidden')
        return original(file, *args, **kwargs)
    return guarded

with ExitStack() as stack, redirect_stdout(output), redirect_stderr(errors):
    stack.enter_context(patch.dict(os.environ, request.get('environment', {}), clear=True))
    os.environ['DJANGO_SETTINGS_MODULE'] = 'backend.settings'
    stack.enter_context(patch('decouple.RepositoryEnv', return_value=repository))
    stack.enter_context(patch('decouple.config', decouple.Config(repository)))
    stack.enter_context(patch.object(builtins, 'open', protect_open(builtins.open)))
    stack.enter_context(patch.object(io, 'open', protect_open(io.open)))
    stack.enter_context(patch.object(BaseDatabaseWrapper, 'cursor', forbidden_connection))
    stack.enter_context(patch.object(BaseDatabaseWrapper, 'ensure_connection', forbidden_connection))
    stack.enter_context(patch.object(socket.socket, 'connect', forbidden_connection))
    stack.enter_context(patch.object(socket.socket, 'connect_ex', forbidden_connection))
    stack.enter_context(patch.object(socket, 'create_connection', forbidden_connection))
    sys.argv = ['manage.py', *request.get('args', ['runserver'])]
    try:
        mode = request.get('mode', 'settings')
        if mode == 'setup':
            import django
            django.setup()
        elif mode == 'django':
            from django.core.management import execute_from_command_line
            execute_from_command_line(['django', 'check'])
        elif mode == 'manage':
            sys.argv = ['manage.py', 'check']
            runpy.run_path('manage.py', run_name='__main__')
        configured = importlib.import_module('backend.settings')
        result['engine'] = configured.DATABASES['default']['ENGINE']
        result['name_is_memory'] = configured.DATABASES['default']['NAME'] == ':memory:'
    except ImproperlyConfigured as error:
        result['rejected'] = True
        result['error'] = str(error)
    except Exception as error:
        # Never echo unexpected exception text or synthetic connection parameters.
        result['unexpected'] = type(error).__name__
captured = output.getvalue() + errors.getvalue() + result.get('error', '')
result['leaked'] = any(value in captured for value in (secret, 'synthetic_user', 'database.invalid'))
print(json.dumps(result))
'''


class SettingsSafetyTests(unittest.TestCase):
    def probe(self, **request):
        completed = subprocess.run(
            [sys.executable, '-c', PROBE], input=json.dumps(request),
            capture_output=True, text=True, timeout=30,
            cwd=Path(__file__).resolve().parents[1],
        )
        self.assertEqual(completed.returncode, 0, 'Isolated probe process failed')
        result = json.loads(completed.stdout)
        self.assertNotIn('unexpected', result, 'Unexpected isolated settings exception')
        self.assertEqual(result['connections'], 0)
        self.assertEqual(result['env_reads'], 0)
        self.assertFalse(result['leaked'], 'Configuration disclosed in errors or output')
        return result

    def test_local_postgresql_is_rejected_with_either_debug_value(self):
        for debug in ['true', 'false']:
            with self.subTest(debug=debug):
                self.assertTrue(self.probe(config={'DEBUG': debug})['rejected'])

    def test_postgresql_url_cannot_be_disguised_as_sqlite(self):
        self.assertTrue(self.probe(config={'DB_ENGINE': 'sqlite'}, url=True)['rejected'])

    def test_direct_django_setup_is_rejected(self):
        self.assertTrue(self.probe(mode='setup')['rejected'])

    def test_alternate_django_cli_is_rejected(self):
        self.assertTrue(self.probe(mode='django')['rejected'])

    def test_manage_entrypoint_is_rejected(self):
        self.assertTrue(self.probe(mode='manage')['rejected'])

    def test_sqlite_allowed_without_render(self):
        result = self.probe(config={'DB_ENGINE': 'sqlite', 'SQLITE_DB_PATH': ':memory:'})
        self.assertFalse(result['rejected'])
        self.assertEqual(result['engine'], 'django.db.backends.sqlite3')
        self.assertTrue(result['name_is_memory'])

    def test_render_postgresql_allowed_without_connection(self):
        for command in ['collectstatic', 'migrate']:
            with self.subTest(command=command):
                result = self.probe(environment={'RENDER': 'true'}, args=[command], url=True)
                self.assertFalse(result['rejected'])
                self.assertEqual(result['engine'], 'django.db.backends.postgresql')

    def test_render_marker_in_repository_is_not_authorization(self):
        self.assertTrue(self.probe(config={'RENDER': 'true'})['rejected'])

    def test_render_marker_requires_exact_process_value(self):
        for value in ['', 'false', 'TRUE', '1', ' true ']:
            with self.subTest(marker=value):
                self.assertTrue(self.probe(environment={'RENDER': value})['rejected'])

    def test_existing_test_overrides_remain_sqlite(self):
        for command in ['test', 'testserver']:
            with self.subTest(command=command):
                result = self.probe(args=[command], url=True)
                self.assertFalse(result['rejected'])
                self.assertEqual(result['engine'], 'django.db.backends.sqlite3')
                self.assertTrue(result['name_is_memory'])

    def test_invalid_database_configuration_is_safely_rejected(self):
        cases = [
            {'config': {'DB_ENGINE': 'unsupported'}},
            {'malformed_url': True},
            {'remove': ['DB_NAME']},
            {'config': {'DB_ENGINE': 'sqlite', 'SQLITE_DB_PATH': ''}},
            {'config': {'DB_PORT': 'invalid'}, 'environment': {'RENDER': 'true'}},
            {'config': {'DB_HOST': ''}, 'environment': {'RENDER': 'true'}},
        ]
        for case in cases:
            with self.subTest(case=list(case)):
                self.assertTrue(self.probe(**case)['rejected'])


class DatabasePolicyTests(unittest.TestCase):
    def test_every_database_alias_is_checked(self):
        from backend.database_safety import validate_database_access
        from django.core.exceptions import ImproperlyConfigured
        databases = {
            'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'},
            'secondary': {'ENGINE': 'django.db.backends.postgresql', 'NAME': 'synthetic'},
        }
        with self.assertRaises(ImproperlyConfigured):
            validate_database_access(databases, {})

    def test_missing_and_invalid_structures_are_rejected(self):
        from backend.database_safety import validate_database_access
        from django.core.exceptions import ImproperlyConfigured
        for config in [None, {}, [], {'other': {}}, {'default': None},
                       {'default': {}}, {'default': {'ENGINE': 'unsupported', 'NAME': 'synthetic'}}]:
            with self.subTest(kind=type(config).__name__), self.assertRaises(ImproperlyConfigured):
                validate_database_access(config, {'RENDER': 'true'})

    def test_render_does_not_allow_other_database_engines(self):
        from backend.database_safety import validate_database_access
        from django.core.exceptions import ImproperlyConfigured
        with self.assertRaises(ImproperlyConfigured):
            validate_database_access(
                {'default': {'ENGINE': 'django.db.backends.mysql', 'NAME': 'synthetic'}},
                {'RENDER': 'true'},
            )


if __name__ == '__main__':
    unittest.main()
