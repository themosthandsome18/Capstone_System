"""Direct identity only where already permitted; Render uses aggregate admission."""
import ipaddress
import os

from django.conf import settings

from .login_admission import RENDER_AGGREGATE, StorageUnavailable


def login_source(request):
    # No header or socket address establishes client provenance on Render.
    # This explicit shared scope preserves admission without inventing an IP.
    # Check before settings: DEBUG/direct/test overrides cannot enable IP trust.
    if os.environ.get("RENDER") == "true":
        return RENDER_AGGREGATE
    return client_ip(request)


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
