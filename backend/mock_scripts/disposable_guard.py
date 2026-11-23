"""Process-local capability for a fresh launcher-owned database; no Django on import.

Not a sandbox against arbitrary Python code. There is deliberately no flag,
path, environment-variable or existing-database authorization interface.
"""
from contextlib import contextmanager
import os

_active = None


def require_owned(context):
    if context is None or context is not _active or context['pid'] != os.getpid():
        raise RuntimeError('Use the fresh disposable-data launcher; existing databases are forbidden')
    from backend.settings_login_throttle_test import attest
    attest(context['cluster'].descriptor)
    from django.conf import settings
    d = context['cluster'].descriptor
    db = settings.DATABASES
    if len(db) != 1 or settings.DATABASE_ROUTERS:
        raise RuntimeError('Disposable database configuration changed')
    actual = db['default']
    if (actual['ENGINE'] != 'django.db.backends.postgresql' or actual['HOST'] != '127.0.0.1'
            or str(actual['PORT']) != str(d['port']) or actual['NAME'] != d['name']
            or actual['USER'] != 'login_test' or actual['PASSWORD'] != d['password']
            or actual.get('OPTIONS', {}).get('service') or actual.get('OPTIONS', {}).get('hostaddr')):
        raise RuntimeError('Disposable database configuration changed')


@contextmanager
def _fresh_scope(cluster):
    """Only the launcher calls this, after creating its own cluster/database/schema.

    Ownership includes the exact live PostgreSQL process/listener/data directory;
    a pre-existing application database is never adopted. All callers also run
    inside the launcher's connection, file and network guards.
    """
    global _active
    from backend.settings_login_throttle_test import OwnedCluster, attest
    if type(cluster) is not OwnedCluster or _active is not None or getattr(cluster, '_b72_used', False):
        raise RuntimeError('A fresh owned cluster is required')
    if not cluster.descriptor or cluster.descriptor['owner_pid'] != os.getpid():
        raise RuntimeError('Disposable owner process mismatch')
    attest(cluster.descriptor)
    context = {'pid': os.getpid(), 'cluster': cluster}
    _active = context
    try:
        require_owned(context)
        from api.models import (SanitaryEstablishment, SanitaryInspection, HouseholdSanitationRecord,
                                TouristRecord, FeedbackEntry)
        if any(model.objects.exists() for model in (SanitaryEstablishment,SanitaryInspection,
                    HouseholdSanitationRecord,TouristRecord,FeedbackEntry)):
            raise RuntimeError('Disposable application database must be empty')
        cluster._b72_used = True
        yield context
    finally:
        _active = None
