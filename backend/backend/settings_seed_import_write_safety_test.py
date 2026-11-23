"""B7.2: --unit delegates to guarded SQLite; default owns PG and two HTTP workers."""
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
    settings.ROOT_URLCONF='api.seed_import_write_safety_http_probe'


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
        from api import serializers
        from api.models import SanitaryEstablishment
        state=ContextVar('owned_b72_request',default={})
        audit=Path(descriptor['root'])/'b72-audit';audit.mkdir(exist_ok=True)
        def hold(stage):
            request=state.get();tag=request.get('tag','')
            if request.get('hold')!=stage or len(tag)!=32 or any(c not in '0123456789abcdef' for c in tag):return
            with connection.cursor() as cursor:
                cursor.execute('SELECT pg_backend_pid()');pid=cursor.fetchone()[0]
            (audit/(tag+'-entered')).write_text(str(pid))
            deadline=time.monotonic()+20
            while not(audit/(tag+'-release')).exists():
                if time.monotonic()>deadline:raise RuntimeError('Owned B7.2 barrier expired')
                time.sleep(.01)
        from django.db.backends.utils import CursorWrapper
        real_execute=CursorWrapper.execute
        def execute(cursor,sql,params=None):
            result=real_execute(cursor,sql,params)
            if str(sql).startswith('LOCK TABLE') and 'SHARE ROW EXCLUSIVE' in str(sql):
                hold('seeder-locked')
            return result
        stack.enter_context(patch.object(CursorWrapper,'execute',execute))
        real_save=SanitaryEstablishment.save
        def save(self,*args,**kwargs):
            result=real_save(self,*args,**kwargs)
            hold('importer-locked')
            return result
        stack.enter_context(patch.object(SanitaryEstablishment,'save',save))
        for name in ('create','update'):
            real=getattr(serializers.SanitaryInspectionCreateSerializer,name)
            def inspected(self,*args,_real=real,**kwargs):
                hold('inspection-validated');return _real(self,*args,**kwargs)
            stack.enter_context(patch.object(serializers.SanitaryInspectionCreateSerializer,name,inspected))
        from api import seed_import_write_safety_http_probe as probe
        probe.ROOT=Path(descriptor['root'])
        app=get_wsgi_application()
        def application(environ,start_response):
            token=state.set({'hold':environ.get('HTTP_X_B72_HOLD',''),'tag':environ.get('HTTP_X_B72_TAG','')})
            def tagged(status,headers,exc_info=None):
                return start_response(status,headers+[('X-B72-Worker',str(os.getpid()))],exc_info)
            try:
                from django.conf import settings
                from api import seeders
                settings.USE_SEED_DATA=environ.get('PATH_INFO')=='/api/sanitation/bootstrap/'
                if settings.USE_SEED_DATA:seeders._SANITATION_DATA_READY=False
                return app(environ,tagged)
            finally:state.reset(token)
        server=make_server('127.0.0.1',0,application,server_class=Server,handler_class=Quiet)
        pipe.send({'port':server.server_port,'pid':os.getpid()});pipe.close()
        server.serve_forever(poll_interval=.05)


def http_main():
    from mock_scripts.disposable_launcher import owned_database
    from backend.settings_login_throttle_test import listeners
    workers=[];ports=[]
    evidence={'production_access':False,'normal_settings_imported':False,'env_reads':0}
    with owned_database(ports) as cluster:
        try:
            d=cluster.descriptor
            from django.conf import settings
            settings.ROOT_URLCONF='api.seed_import_write_safety_http_probe'
            context=multiprocessing.get_context('spawn');endpoints=[]
            for _ in range(2):
                parent,child=context.Pipe(duplex=False);process=context.Process(target=worker,args=(d,child))
                process.start();workers.append(process);child.close()
                if not parent.poll(40):raise RuntimeError('Owned B7.2 HTTP worker startup failed')
                endpoint=parent.recv();parent.close()
                if listeners(endpoint['port'])!=[('127.0.0.1',process.pid)]:raise RuntimeError('HTTP ownership mismatch')
                endpoints.append(endpoint);ports.append(endpoint['port'])
            import unittest
            from api import seed_import_write_safety_http_probe as tests
            tests.CONTEXT={'cluster':cluster,'descriptor':d,'endpoints':endpoints,'cases':[],'http_requests':0}
            result=unittest.TextTestRunner(verbosity=2).run(
                unittest.defaultTestLoader.loadTestsFromTestCase(tests.SeedImportHTTPTests))
            evidence.update(tests=result.testsRun,failures=len(result.failures),errors=len(result.errors),
                workers=endpoints,cases=tests.CONTEXT['cases'],http_requests=tests.CONTEXT['http_requests'])
            assert 'backend.settings' not in sys.modules
            return int(not result.wasSuccessful())
        finally:
            for process in workers:
                if process.is_alive():process.terminate()
                process.join(timeout=10)
            receipt=cluster.root/'b72-verification-evidence.json'
            receipt.write_text(json.dumps(evidence,indent=2))
            print(json.dumps({'receipt':str(receipt),'tests':evidence.get('tests'),
                'failures':evidence.get('failures'),'errors':evidence.get('errors')}),flush=True)


def main():
    if '--unit' in sys.argv:
        if len(sys.argv)==2:sys.argv.append('api.test_seed_import_write_safety')
        from backend.settings_inspection_write_safety_test import unit_main
        return unit_main()
    return http_main()


if __name__=='__main__':raise SystemExit(main())
