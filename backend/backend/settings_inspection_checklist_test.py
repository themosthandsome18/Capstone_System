"""Owned disposable SQLite + loopback HTTP tests; no normal settings or .env.

From backend: venv/Scripts/python.exe -m backend.settings_inspection_checklist_test [labels]
"""
from pathlib import Path
import sys

from backend.settings_default_users_test import *  # noqa: F403


ROOT_URLCONF = 'backend.settings_inspection_checklist_test'
DATABASE_ROUTERS = []
EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'


def main():
    import builtins
    from contextlib import ExitStack
    import importlib.abc
    import io
    import json
    import os
    import socket
    import tempfile
    from unittest.mock import patch

    root = Path(tempfile.mkdtemp(prefix='capstone-checklist-tests-')).resolve()
    database_files = {root / 'base.sqlite3', root / 'test.sqlite3'}
    globals()['DATABASES'] = {'default': {'ENGINE': 'django.db.backends.sqlite3',
        'NAME': str(root / 'base.sqlite3'), 'TEST': {'NAME': str(root / 'test.sqlite3')},
        'OPTIONS': {'timeout': 20}}}
    sys.modules[ROOT_URLCONF] = sys.modules[__name__]
    os.environ['DJANGO_SETTINGS_MODULE'] = ROOT_URLCONF

    class NoNormalSettings(importlib.abc.MetaPathFinder):
        def find_spec(self, fullname, path=None, target=None):
            if fullname == 'backend.settings':
                raise AssertionError('Normal project settings forbidden')

    def guarded_open(original):
        def checked(file, *args, **kwargs):
            if isinstance(file, (str, bytes, os.PathLike)) and Path(os.fsdecode(file)).name.lower().startswith('.env'):
                raise AssertionError('Environment files forbidden')
            return original(file, *args, **kwargs)
        return checked

    sys.meta_path.insert(0, NoNormalSettings())
    listeners = set()
    original_bind, original_listen = socket.socket.bind, socket.socket.listen
    original_connect, original_connect_ex = socket.socket.connect, socket.socket.connect_ex

    def bind(sock, address):
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            assert address[0] in ('127.0.0.1', '::1'), 'Non-loopback bind forbidden'
        return original_bind(sock, address)

    def listen(sock, *args):
        result = original_listen(sock, *args)
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            listeners.add(sock.getsockname()[1])
        return result

    def permitted(address):
        return isinstance(address, tuple) and address[0] in ('127.0.0.1', '::1') and address[1] in listeners

    def connect(sock, address):
        assert permitted(address), 'Unowned network connection forbidden'
        return original_connect(sock, address)

    def connect_ex(sock, address):
        assert permitted(address), 'Unowned network connection forbidden'
        return original_connect_ex(sock, address)

    with ExitStack() as guards:
        for owner, name, replacement in (
            (builtins, 'open', guarded_open(builtins.open)), (io, 'open', guarded_open(io.open)),
            (socket.socket, 'bind', bind), (socket.socket, 'listen', listen),
            (socket.socket, 'connect', connect), (socket.socket, 'connect_ex', connect_ex),
        ):
            guards.enter_context(patch.object(owner, name, replacement))
        import django
        django.setup()
        from django.db import connections
        from django.db.backends.base.base import BaseDatabaseWrapper
        original_ensure = BaseDatabaseWrapper.ensure_connection

        def ensure(connection):
            assert connection.settings_dict['ENGINE'] == 'django.db.backends.sqlite3'
            assert Path(connection.settings_dict['NAME']).resolve() in database_files, 'Unowned database forbidden'
            return original_ensure(connection)

        guards.enter_context(patch.object(BaseDatabaseWrapper, 'ensure_connection', ensure))
        from django.urls import include, path
        globals()['urlpatterns'] = [path('api/', include('api.urls'))]
        from django.core.management import call_command
        from django.test.runner import DiscoverRunner
        call_command('makemigrations', 'api', check=True, dry_run=True, verbosity=0)
        labels = sys.argv[1:] or [
            'api.test_historical_draft_preservation', 'api.test_pool_resort_requirements',
            'api.test_client_requirement_list', 'api.test_sp_requirements_match_large',
            'api.test_inspection_evidence_integrity', 'api.test_sanitation_inspection_permit',
            'api.test_web_inspection_attribution', 'api.test_mobile_inspection_attribution',
        ]
        try:
            result = DiscoverRunner(verbosity=1, interactive=False).run_tests(labels)
            assert 'backend.settings' not in sys.modules
            (root / 'receipt.json').write_text(json.dumps({'result': result, 'labels': labels,
                'isolated_sqlite': True, 'normal_settings_absent': True,
                'env_reads_blocked': True, 'outbound_network': 'owned loopback listeners only'}, indent=2))
            print('Checklist isolation receipt:', root / 'receipt.json')
        finally:
            connections.close_all()
    return int(bool(result))


if __name__ == '__main__':
    raise SystemExit(main())
