"""Fail closed on unsafe effective database settings, without connecting."""
import os

from django.core.exceptions import ImproperlyConfigured


DATABASE_CONFIGURATION_ERROR = (
    "Database configuration is invalid or unsafe. Local use requires SQLite: "
    "set DB_ENGINE=sqlite, SQLITE_DB_PATH to a local database, and DATABASE_URL empty. "
    "PostgreSQL is supported only in a Render process; there is no local bypass."
)


def validate_database_access(databases, process_environment):
    """Validate every alias. Deployment authorization must not come from .env."""
    if not isinstance(databases, dict) or 'default' not in databases:
        raise ImproperlyConfigured(DATABASE_CONFIGURATION_ERROR)

    on_render = process_environment.get('RENDER') == 'true'
    for alias, database in databases.items():
        if not isinstance(alias, str) or not alias or not isinstance(database, dict):
            raise ImproperlyConfigured(DATABASE_CONFIGURATION_ERROR)
        engine = database.get('ENGINE')
        name = database.get('NAME')
        if engine == 'django.db.backends.sqlite3':
            if isinstance(name, os.PathLike):
                name = os.fspath(name)
            if not isinstance(name, str) or not name.strip():
                raise ImproperlyConfigured(DATABASE_CONFIGURATION_ERROR)
        elif engine == 'django.db.backends.postgresql' and on_render:
            for field in ('NAME', 'HOST', 'USER', 'PASSWORD'):
                value = database.get(field)
                if not isinstance(value, str) or not value:
                    raise ImproperlyConfigured(DATABASE_CONFIGURATION_ERROR)
            port = database.get('PORT', '')
            if port != '':
                try:
                    valid_port = not isinstance(port, bool) and 1 <= int(port) <= 65535
                except (TypeError, ValueError, OverflowError):
                    valid_port = False
                if not valid_port:
                    raise ImproperlyConfigured(DATABASE_CONFIGURATION_ERROR)
        else:
            raise ImproperlyConfigured(DATABASE_CONFIGURATION_ERROR)
        if not isinstance(database.get('OPTIONS', {}), dict):
            raise ImproperlyConfigured(DATABASE_CONFIGURATION_ERROR)
