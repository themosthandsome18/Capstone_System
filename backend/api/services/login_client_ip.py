"""Only socket identity in isolated/local mode. Production trust is unresolved."""
import ipaddress
import os

from django.conf import settings

from .login_admission import StorageUnavailable


def client_ip(request):
    mode = getattr(settings, "LOGIN_CLIENT_IP_MODE", "direct")
    databases = settings.DATABASES
    sqlite_only = bool(databases) and all(
        database.get("ENGINE") == "django.db.backends.sqlite3"
        for database in databases.values()
    )
    isolated = (
        getattr(settings, "LOGIN_LOCAL_TEST_MODE", False) is True
        and getattr(settings, "SETTINGS_MODULE", "") != "backend.settings"
    )
    if (mode != "direct" or os.environ.get("RENDER") == "true"
            or not (sqlite_only or isolated)):
        # Neither forwarded headers nor a process marker prove ingress trust.
        raise StorageUnavailable()
    try:
        address = ipaddress.ip_address(request.META.get("REMOTE_ADDR", ""))
        if getattr(address, "scope_id", None):
            raise ValueError("Scoped address unsupported")
        address = getattr(address, "ipv4_mapped", None) or address
        return str(address)
    except (ValueError, TypeError):
        raise StorageUnavailable() from None
