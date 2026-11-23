"""Provision fresh owned PostgreSQL, hydrate fixtures, optionally run one utility.

From backend: venv/Scripts/python.exe -m mock_scripts.disposable_launcher
    [--utility add_mock_data|update_all_mock_data]
No existing-database argument is accepted. PostgreSQL 17 local binaries required.
Cleanup is attempted on exit. Unverifiable live processes require independent
manual verification; they are never force-killed. Retained data is synthetic only.
"""
from contextlib import contextmanager, ExitStack
import argparse
import json


@contextmanager
def owned_database(http_ports=()):
    from backend.settings_login_throttle_test import OwnedCluster, attest, configure, guards
    cluster = OwnedCluster()
    try:
        cluster.start()
        descriptor = cluster.descriptor
        configure(descriptor)
        with ExitStack() as stack:
            guards(stack, descriptor, http_ports)
            from django.db.backends.postgresql.base import DatabaseWrapper
            attest(descriptor)
            raw = DatabaseWrapper.Database.connect(host='127.0.0.1',port=str(descriptor['port']),
                dbname='postgres',user='login_test',password=descriptor['password'],
                sslmode='disable',connect_timeout=3)
            raw.autocommit = True
            try:
                with raw.cursor() as cursor:
                    cursor.execute('CREATE DATABASE "'+descriptor['name']+'"')
            finally:
                raw.close()
            import django
            django.setup()
            from django.core.management import call_command
            # Existing schema only, exclusively inside the attested fresh cluster.
            call_command('migrate',interactive=False,verbosity=0)
            yield cluster
    finally:
        failures = []
        try:
            from django.conf import settings
            if settings.configured:
                from django.db import connections
                connections.close_all()
        except Exception:
            failures.append('connection_close_failed')
        finally:
            try:
                cluster.stop()
            except Exception:
                # stop prints its sanitized status/manual instructions itself.
                failures.append('cluster_cleanup_failed')
        if failures:
            raise RuntimeError('Disposable cleanup reported ' + ','.join(failures)) from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--utility', choices=('add_mock_data','update_all_mock_data'))
    options = parser.parse_args()
    from mock_scripts.disposable_guard import _fresh_scope
    from mock_scripts.sanitation_fixtures import hydrate
    with owned_database() as cluster:
        with _fresh_scope(cluster) as context:
            hydrate(context)
            if options.utility:
                from importlib import import_module
                import_module('mock_scripts.'+options.utility).run(context)
            from api.models import SanitaryEstablishment, SanitaryInspection, SanitaryInspectionChecklistItem
            receipt = {'utility': options.utility or 'fixtures', 'owned_disposable':True,
                'establishments':SanitaryEstablishment.objects.count(),
                'inspections':SanitaryInspection.objects.count(),
                'checklist_items':SanitaryInspectionChecklistItem.objects.count(),
                'production_access':False,'env_reads':0}
        (cluster.root/'b72-fixture-evidence.json').write_text(json.dumps(receipt,indent=2))
        print(json.dumps(receipt),flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
