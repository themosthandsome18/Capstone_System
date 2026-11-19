"""Isolated SQLite security tests; never import normal settings or read .env.

From backend: venv/Scripts/python.exe -m backend.settings_default_users_test [labels]
"""
import sys
from unittest.mock import patch

SECRET_KEY = "disposable-security-test-key"
TRACKING_CODE_KEY = "disposable-security-test-tracking-key"
DEBUG = True
USE_SEED_DATA = False
USE_S3_STORAGE = False
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
INSTALLED_APPS = [
    "django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions",
    "rest_framework", "rest_framework.authtoken", "api",
]
MIDDLEWARE = []
ROOT_URLCONF = "backend.settings_default_users_test"
ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
TIME_ZONE = "Asia/Manila"
STATIC_URL = "/static/"
MEDIA_URL = "/media/"
CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    "throttle": {"BACKEND": "django.core.cache.backends.db.DatabaseCache",
                 "LOCATION": "api_throttle_cache"},
}
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
REST_FRAMEWORK = {"DEFAULT_AUTHENTICATION_CLASSES": [
    "rest_framework.authentication.TokenAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "NUM_PROXIES": 1,
    "DEFAULT_THROTTLE_RATES": {
        "community_report_contact": "5/day", "community_report_ip": "20/hour",
        "owner_status_ip": "20/hour", "pass_status_ip": "30/hour",
        "feedback_reply_ip": "30/hour", "review_visit_ip": "10/hour",
    },
}


def main():
    import builtins
    import io
    import importlib.abc
    from pathlib import Path
    import os
    import socket

    class NoProductionSettings(importlib.abc.MetaPathFinder):
        def find_spec(self, fullname, path=None, target=None):
            if fullname == "backend.settings":
                raise AssertionError("Normal project settings forbidden in isolated tests")

    def guard_file_open(original):
        def guarded(file, *args, **kwargs):
            if isinstance(file, (str, bytes, os.PathLike)):
                name = os.fsdecode(file)
                if Path(name).name.lower().startswith(".env"):
                    raise AssertionError("Environment files forbidden in isolated tests")
            return original(file, *args, **kwargs)
        return guarded

    sys.meta_path.insert(0, NoProductionSettings())
    sys.modules["backend.settings_default_users_test"] = sys.modules[__name__]
    os.environ["DJANGO_SETTINGS_MODULE"] = "backend.settings_default_users_test"
    with patch.object(builtins, "open", guard_file_open(builtins.open)), \
            patch.object(io, "open", guard_file_open(io.open)), \
            patch.object(socket.socket, "connect", side_effect=AssertionError("Network forbidden")), \
            patch.object(socket.socket, "connect_ex", side_effect=AssertionError("Network forbidden")), \
            patch.object(socket, "create_connection", side_effect=AssertionError("Network forbidden")):
        import django
        django.setup()
        from django.urls import include, path
        globals()["urlpatterns"] = [path("api/", include("api.urls"))]
        from django.test.runner import DiscoverRunner
        labels = sys.argv[1:] or ["api.test_create_default_users"]
        result = DiscoverRunner(verbosity=1, interactive=False).run_tests(labels)
        assert "backend.settings" not in sys.modules
        print("Isolation: in-memory SQLite; normal settings absent; .env reads and network blocked.")
        return int(bool(result))


if __name__ == "__main__":
    raise SystemExit(main())
