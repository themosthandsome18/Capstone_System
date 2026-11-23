"""B7.1: --unit delegates to guarded SQLite; default owns PG and two HTTP workers."""
from contextlib import ExitStack
import json
import multiprocessing
import os
from pathlib import Path
import sys
import time


def configure(descriptor):
    from backend.settings_login_throttle_test import configure as base
    base(descriptor)
    from django.conf import settings
    settings.ROOT_URLCONF = 'api.compliance_write_authority_http_probe'
    settings.INSTALLED_APPS += ['django.contrib.admin','django.contrib.messages','django.contrib.staticfiles']
    settings.MIDDLEWARE = ['django.contrib.sessions.middleware.SessionMiddleware',
        'django.middleware.csrf.CsrfViewMiddleware','django.contrib.auth.middleware.AuthenticationMiddleware',
        'django.contrib.messages.middleware.MessageMiddleware']
    settings.TEMPLATES = [{'BACKEND':'django.template.backends.django.DjangoTemplates','APP_DIRS':True,
        'OPTIONS':{'context_processors':['django.template.context_processors.request',
            'django.contrib.auth.context_processors.auth','django.contrib.messages.context_processors.messages']}}]


def worker(descriptor,pipe):
    from contextvars import ContextVar
    from socketserver import ThreadingMixIn
    from unittest.mock import patch
    from wsgiref.simple_server import make_server,WSGIServer,WSGIRequestHandler
    from backend.settings_login_throttle_test import guards
    configure(descriptor)
    class Server(ThreadingMixIn,WSGIServer):daemon_threads=True
    class Quiet(WSGIRequestHandler):
        def log_message(self,*args):pass
    with ExitStack() as stack:
        guards(stack,descriptor)
        import django
        django.setup()
        from django.core.wsgi import get_wsgi_application
        from django.db import connection
        from api import admin,serializers
        from api.models import SanitaryEstablishment
        from api.services import sanitation
        from api.views import sanitation as views
        state=ContextVar('owned_b71_request',default={})
        audit=Path(descriptor['root'])/'b71-audit';audit.mkdir(exist_ok=True)
        def hold(stage):
            request=state.get();tag=request.get('tag','')
            if request.get('hold')!=stage or len(tag)!=32 or any(c not in '0123456789abcdef' for c in tag):return
            with connection.cursor() as cursor:
                cursor.execute('SELECT pg_backend_pid()');pid=cursor.fetchone()[0]
            (audit/(tag+'-entered')).write_text(str(pid))
            deadline=time.monotonic()+20
            while not(audit/(tag+'-release')).exists():
                if time.monotonic()>deadline:raise RuntimeError('Owned B7.1 barrier expired')
                time.sleep(.01)
        real_get=admin.SanitaryEstablishmentAdmin.get_object
        def get_object(self,*args,**kwargs):
            obj=real_get(self,*args,**kwargs);hold('admin-loaded');return obj
        stack.enter_context(patch.object(admin.SanitaryEstablishmentAdmin,'get_object',get_object))
        for name in ('resolve_overdue_renewal','sync_establishment_after_renewal_release'):
            real=getattr(sanitation,name)
            def observed(renewal,_real=real):
                _=renewal.establishment;hold('renewal-loaded');return _real(renewal)
            stack.enter_context(patch.object(sanitation,name,observed))
            if hasattr(views,name):stack.enter_context(patch.object(views,name,observed))
        real_save=SanitaryEstablishment.save
        def save(self,*args,**kwargs):
            hold('establishment-saving');return real_save(self,*args,**kwargs)
        stack.enter_context(patch.object(SanitaryEstablishment,'save',save))
        for name in ('create','update'):
            real=getattr(serializers.SanitaryInspectionCreateSerializer,name)
            def inspected(self,*args,_real=real,**kwargs):
                hold('inspection-validated');return _real(self,*args,**kwargs)
            stack.enter_context(patch.object(serializers.SanitaryInspectionCreateSerializer,name,inspected))
        app=get_wsgi_application()
        def application(environ,start_response):
            token=state.set({'hold':environ.get('HTTP_X_B71_HOLD',''),'tag':environ.get('HTTP_X_B71_TAG','')})
            def tagged(status,headers,exc_info=None):
                return start_response(status,headers+[('X-B71-Worker',str(os.getpid()))],exc_info)
            try:return app(environ,tagged)
            finally:state.reset(token)
        server=make_server('127.0.0.1',0,application,server_class=Server,handler_class=Quiet)
        pipe.send({'port':server.server_port,'pid':os.getpid()});pipe.close()
        server.serve_forever(poll_interval=.05)


def http_main():
    from backend.settings_login_throttle_test import OwnedCluster,attest,guards,listeners
    cluster=OwnedCluster();workers=[];evidence={'production_access':False,'normal_settings_imported':False,'env_reads':0}
    try:
        cluster.start();d=cluster.descriptor;configure(d)
        with ExitStack() as stack:
            guards(stack,d)
            from django.db.backends.postgresql.base import DatabaseWrapper
            attest(d)
            raw=DatabaseWrapper.Database.connect(host='127.0.0.1',port=str(d['port']),dbname='postgres',
                user='login_test',password=d['password'],sslmode='disable',connect_timeout=3)
            raw.autocommit=True
            with raw.cursor() as cursor:cursor.execute('CREATE DATABASE "'+d['name']+'"')
            raw.close()
            import django
            django.setup()
            from django.core.management import call_command
            call_command('migrate',interactive=False,verbosity=0)
            call_command('makemigrations','api',check=True,dry_run=True,verbosity=0)
            from django.db import connections
            connections.close_all()
        context=multiprocessing.get_context('spawn');endpoints=[]
        for _ in range(2):
            parent,child=context.Pipe(duplex=False);process=context.Process(target=worker,args=(d,child))
            process.start();workers.append(process);child.close()
            if not parent.poll(40):raise RuntimeError('Owned B7.1 HTTP worker startup failed')
            endpoint=parent.recv();parent.close()
            if listeners(endpoint['port'])!=[('127.0.0.1',process.pid)]:raise RuntimeError('HTTP ownership mismatch')
            endpoints.append(endpoint)
        with ExitStack() as stack:
            guards(stack,d,[endpoint['port'] for endpoint in endpoints])
            import unittest
            from api import compliance_write_authority_http_probe as tests
            tests.CONTEXT={'descriptor':d,'endpoints':endpoints,'cases':[],'http_requests':0}
            result=unittest.TextTestRunner(verbosity=2).run(
                unittest.defaultTestLoader.loadTestsFromTestCase(tests.ComplianceHTTPTests))
            evidence.update(tests=result.testsRun,failures=len(result.failures),errors=len(result.errors),
                workers=endpoints,cases=tests.CONTEXT['cases'],http_requests=tests.CONTEXT['http_requests'],
                migration_model_dry_run_check_passed=True)
            assert 'backend.settings' not in sys.modules
            return int(not result.wasSuccessful())
    finally:
        for process in workers:
            if process.is_alive():process.terminate()
            process.join(timeout=10)
        from django.db import connections
        connections.close_all();cluster.stop()
        evidence['cluster_stopped']=cluster.process is None or cluster.process.poll() is not None
        receipt=cluster.root/'b71-verification-evidence.json';receipt.write_text(json.dumps(evidence,indent=2))
        print(json.dumps({'receipt':str(receipt),'tests':evidence.get('tests'),
            'failures':evidence.get('failures'),'errors':evidence.get('errors')}),flush=True)


def main():
    if '--unit' in sys.argv:
        if len(sys.argv)==2:sys.argv.append('api.test_compliance_write_authority')
        from backend.settings_inspection_write_safety_test import unit_main
        return unit_main()
    return http_main()


if __name__=='__main__':raise SystemExit(main())
