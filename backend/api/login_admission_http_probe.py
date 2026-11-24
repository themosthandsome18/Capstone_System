"""Owned-runner HTTP probe; intentionally outside ordinary test discovery.

All 16 assertions run explicitly through backend.settings_login_throttle_test.
"""
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone as datetime_timezone
import http.client
import json
import os
from pathlib import Path
import secrets
import time
import unittest

from django.urls import include, path

urlpatterns=[path('api/',include('api.urls'))]
CONTEXT=None


def report_evidence(evidence):
    print(json.dumps(evidence),flush=True)
    path=Path(CONTEXT['descriptor']['root'])/'http-case-evidence.jsonl'
    with path.open('a',encoding='utf-8') as stream:
        stream.write(json.dumps(evidence)+'\n')


class LoginAdmissionHTTPTests(unittest.TestCase):
    def setUp(self):
        if CONTEXT is None:
            self.fail('Run python -m backend.settings_login_throttle_test; external settings refused')
        from django.apps import apps
        from django.contrib.auth.models import User
        from django.db import connections
        connections.close_all()
        try:
            apps.get_model('api','LoginAdmissionBucket').objects.all().delete()
        except LookupError:
            pass  # Required for RED against the implementation without the new model.
        self.prefix='http_' + secrets.token_hex(5)
        self.password=secrets.token_urlsafe(24)
        self.user=User.objects.create_user(self.prefix,password=self.password)
        self.tags=[]
        self.responses=[]

    def tearDown(self):
        report_evidence({'test':self._testMethodName,'http_requests_started':len(self.tags),
                         'statuses':dict(Counter(result['status'] for result in self.responses)),
                         'responses':len(self.responses)})

    def request(self,username=None,valid=False,endpoint=None,headers=None,tag=None,header_pairs=()):
        tag=tag or secrets.token_hex(16)
        self.tags.append(tag)
        endpoint=endpoint or CONTEXT['endpoints'][len(self.tags)%len(CONTEXT['endpoints'])]
        connection=http.client.HTTPConnection('127.0.0.1',endpoint['port'],timeout=12)
        request_headers={'Content-Type':'application/json','X-Test-ID':tag}
        request_headers.update(headers or {})
        body=json.dumps({'username':username or self.prefix,'password':self.password if valid else 'invalid-synthetic-input'})
        try:
            if header_pairs:
                # Send actual duplicate/case-varied wire headers, not a dict that collapses them.
                encoded = body.encode('utf-8')
                connection.putrequest('POST','/api/auth/login/')
                for name,value in request_headers.items():connection.putheader(name,value)
                connection.putheader('Content-Length',str(len(encoded)))
                for name,value in header_pairs:connection.putheader(name,value)
                connection.endheaders(encoded)
            else:
                connection.request('POST','/api/auth/login/',body,request_headers)
            response=connection.getresponse()
            payload=json.loads(response.read())
            self.responses.append({'status':response.status,'tag':tag})
            return {'status':response.status,'retry':response.getheader('Retry-After'),
                    'worker':response.getheader('X-Test-Worker-PID'),'body':payload,'tag':tag}
        finally:
            connection.close()

    def parallel(self,count,usernames=None,valid_indices=()):
        with ThreadPoolExecutor(max_workers=count) as executor:
            futures=[executor.submit(self.request,username=(usernames[i] if usernames else None),
                                     valid=i in valid_indices,endpoint=CONTEXT['endpoints'][i%2])
                     for i in range(count)]
            return [future.result(timeout=20) for future in futures]

    def record(self,label,results):
        counts=Counter(result['status'] for result in results)
        audit=Path(CONTEXT['descriptor']['root'])/'audit'
        admitted=sum(any(audit.glob(result['tag']+'-[0-9]*')) for result in results)
        evidence={'case':label,'statuses':dict(counts),'admitted_requests':admitted,
                  'worker_pids':sorted(set(result['worker'] for result in results))}
        report_evidence(evidence)
        return counts,admitted

    def test_parallel_account_capacity(self):
        results=self.parallel(16)
        counts,admitted=self.record('parallel-account-missing-row',results)
        self.assertEqual(counts[401],5)
        self.assertEqual(counts[429],11)
        self.assertEqual(admitted,5)
        self.assertEqual(len(set(result['worker'] for result in results)),2)
        self.assertTrue(all(result['retry'] and 1<=int(result['retry'])<=900 for result in results if result['status']==429))

    def test_parallel_ip_capacity(self):
        results=self.parallel(42,[self.prefix+'_'+str(i) for i in range(42)])
        counts,admitted=self.record('parallel-shared-ip',results)
        self.assertEqual(counts[401],30)
        self.assertEqual(counts[429],12)
        self.assertEqual(admitted,30)

    def test_aliases_share_capacity(self):
        results=self.parallel(14,['sanitary_admin' if i%2 else 'sanitation_admin' for i in range(14)])
        counts,admitted=self.record('parallel-aliases',results)
        self.assertEqual(counts[401],5)
        self.assertEqual(counts[429],9)
        self.assertEqual(admitted,5)

    def test_successes_do_not_erase_other_failures(self):
        results=[self.request() for _ in range(3)]
        results.extend(self.request(valid=True) for _ in range(3))
        results.extend(self.request() for _ in range(3))
        counts,_=self.record('mixed-accounting',results)
        self.assertEqual(counts[200],3)
        self.assertEqual(counts[401],5)
        self.assertEqual(counts[429],1)
        self.assertTrue(all('token' in result['body'] for result in results if result['status']==200))

    def test_parallel_mixed_logins_respect_admission(self):
        results=self.parallel(18,valid_indices=(0,2,5,7,11,15))
        counts,admitted=self.record('parallel-mixed',results)
        self.assertEqual(sum(counts.values()),18)
        self.assertEqual(counts[401]+counts[200],admitted)
        self.assertLessEqual(counts[401],5)
        self.assertGreater(counts[429],0)
        self.assertEqual(counts[503],0)

    def test_forged_forwarding_does_not_rotate_ip(self):
        results=[self.request(username=self.prefix+'_'+str(i),headers={
            'X-Forwarded-For':'203.0.113.'+str(i+1),'CF-Connecting-IP':'198.51.100.'+str(i+1)})
            for i in range(31)]
        counts,admitted=self.record('forged-forwarding-ignored',results)
        self.assertEqual(counts[401],30)
        self.assertEqual(counts[429],1)
        self.assertEqual(admitted,30)

    def test_expired_failed_state_allows_new_attempt(self):
        from api.models import LoginAdmissionBucket
        from django.db import connection
        from django.utils import timezone
        results=[self.request() for _ in range(5)]
        self.assertEqual(self.request()['status'],429)
        with connection.cursor() as cursor:
            cursor.execute('SELECT EXTRACT(EPOCH FROM clock_timestamp())')
            expired=int(float(cursor.fetchone()[0])*1000000)-1
        for bucket in LoginAdmissionBucket.objects.all():
            for entry in bucket.entries:entry['expires']=expired
            bucket.expires_at=datetime(1970,1,1,tzinfo=datetime_timezone.utc)+timedelta(microseconds=expired)
            bucket.save()
        result=self.request()
        self.assertEqual(result['status'],401)
        self.record('expired-failures',results+[result])

    def test_cleanup_races_do_not_remove_active_state(self):
        from api.services.login_admission import cleanup_expired
        results=[]
        with ThreadPoolExecutor(max_workers=18) as executor:
            calls=[executor.submit(self.request) for _ in range(12)]
            cleanups=[executor.submit(cleanup_expired) for _ in range(4)]
            results=[future.result(timeout=20) for future in calls]
            for future in cleanups:future.result(timeout=20)
        counts,admitted=self.record('cleanup-admission-race',results)
        self.assertEqual(counts[401],5)
        self.assertEqual(counts[429],7)
        self.assertEqual(admitted,5)

    def test_corrupt_storage_fails_closed(self):
        from api.models import LoginAdmissionBucket
        self.assertEqual(self.request()['status'],401)
        LoginAdmissionBucket.objects.all().update(entries={'corrupt':True})
        result=self.request(valid=True)
        self.assertEqual(result['status'],503)
        self.record('corrupt-store',[result])

    def test_missing_storage_fails_closed(self):
        from django.db import connection
        table=connection.ops.quote_name('api_login_admission_bucket')
        with connection.cursor() as cursor:cursor.execute('ALTER TABLE '+table+' RENAME TO login_test_temporarily_missing')
        try:
            result=self.request(valid=True)
            self.assertEqual(result['status'],503)
            self.record('missing-store',[result])
        finally:
            with connection.cursor() as cursor:cursor.execute('ALTER TABLE login_test_temporarily_missing RENAME TO '+table)

    def test_lock_conflict_is_bounded(self):
        from api.models import LoginAdmissionBucket
        from django.db import transaction,connection
        self.assertEqual(self.request()['status'],401)
        executor=ThreadPoolExecutor(max_workers=1)
        started=time.monotonic()
        observed=False
        try:
            with transaction.atomic():
                list(LoginAdmissionBucket.objects.select_for_update().order_by('key'))
                future=executor.submit(self.request,valid=True)
                deadline=time.monotonic()+3
                while time.monotonic()<deadline:
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT pg_stat_clear_snapshot()")
                        cursor.execute("SELECT COUNT(*) FROM pg_stat_activity WHERE datname=current_database() AND pid<>pg_backend_pid() AND wait_event_type='Lock' AND query LIKE '%api_login_admission_bucket%'")
                        if cursor.fetchone()[0]:observed=True;break
                    time.sleep(.02)
                result=future.result(timeout=8)
                self.assertEqual(result['status'],503)
            self.assertLess(time.monotonic()-started,9)
            self.assertTrue(observed,'No PostgreSQL lock waiter observed')
            attempts=len(list((Path(CONTEXT['descriptor']['root'])/'audit').glob(result['tag']+'-sqlstate-55P03-*')))
            self.assertEqual(attempts,2,'Bounded retry count differs')
            report_evidence({'case':'lock-conflict','postgres_lock_wait_observed':observed,'status':result['status'],
                              'elapsed_seconds':round(time.monotonic()-started,3),'lock_timeout_errors':attempts})
            self.assertEqual(self.request(valid=True)['status'],200)
        finally:
            executor.shutdown(wait=True)

    def test_z_worker_interruption_preserves_reservation(self):
        audit=Path(CONTEXT['descriptor']['root'])/'audit'
        tag=secrets.token_hex(16)
        worker=CONTEXT['workers'][0]
        executor=ThreadPoolExecutor(max_workers=1)
        future=executor.submit(self.request,endpoint=CONTEXT['endpoints'][0],tag=tag,headers={'X-Test-Hold':'yes'})
        deadline=time.monotonic()+8
        while not (audit/(tag+'-'+str(worker.pid))).exists() and time.monotonic()<deadline:time.sleep(.02)
        self.assertTrue((audit/(tag+'-'+str(worker.pid))).exists(),'Worker did not reach admitted authentication')
        worker.terminate();worker.join(timeout=8)
        try:
            future.result(timeout=5)
        except (ConnectionError,OSError,http.client.HTTPException):
            pass
        finally:
            executor.shutdown(wait=True)
        results=[self.request(endpoint=CONTEXT['endpoints'][1]) for _ in range(5)]
        counts,admitted=self.record('interrupted-worker-pending',results)
        self.assertEqual(counts[401],4)
        self.assertEqual(counts[429],1)
        self.assertEqual(admitted,4)

    def test_exact_900_second_http_boundary(self):
        from django.db import connection
        flag=Path(CONTEXT['descriptor']['root'])/'fixed-clock'
        with connection.cursor() as cursor:
            cursor.execute('UPDATE login_http_clock SET instant=clock_timestamp()')
        flag.write_text('test-only database clock')
        try:
            results=[self.request() for _ in range(5)]
            blocked=self.request()
            self.assertEqual(blocked['status'],429)
            self.assertEqual(blocked['retry'],'900')
            with connection.cursor() as cursor:
                cursor.execute("UPDATE login_http_clock SET instant=instant+INTERVAL '899.999999 seconds'")
            before=self.request()
            self.assertEqual(before['status'],429)
            self.assertEqual(before['retry'],'1')
            with connection.cursor() as cursor:
                cursor.execute("UPDATE login_http_clock SET instant=instant+INTERVAL '1 microsecond'")
            at_boundary=self.request()
            self.assertEqual(at_boundary['status'],401)
            self.record('exact-900-second-http-boundary',results+[blocked,before,at_boundary])
        finally:
            flag.unlink(missing_ok=True)

    def test_lost_final_commit_ack_does_not_return_token(self):
        from rest_framework.authtoken.models import Token
        result=self.request(valid=True,headers={'X-Test-Fault':'finalize-ack'})
        self.assertEqual(result['status'],503)
        self.assertNotIn('token',result['body'])
        # A lost acknowledgement cannot prove rollback: the DB commit really occurred.
        self.assertEqual(Token.objects.filter(user=self.user).count(),1)
        self.record('lost-finalization-commit-ack',[result])

    def test_lost_admission_commit_ack_never_authenticates(self):
        result=self.request(valid=True,headers={'X-Test-Fault':'reserve-ack'})
        self.assertEqual(result['status'],503)
        self.assertNotIn('token',result['body'])
        counts,admitted=self.record('lost-admission-commit-ack',[result])
        self.assertEqual(admitted,0)
        results=[self.request() for _ in range(5)]
        counts,_=self.record('uncertain-admission-retains-capacity',results)
        self.assertEqual(counts[401],4)
        self.assertEqual(counts[429],1)

    def test_postgresql_aborted_transaction_retries_once(self):
        result=self.request(valid=True,headers={'X-Test-Fault':'retry40P01'})
        self.assertEqual(result['status'],200)
        events=list((Path(CONTEXT['descriptor']['root'])/'audit').glob(result['tag']+'-sqlstate-40P01-*'))
        self.assertEqual(len(events),1)
        self.record('injected-pg-40P01-retry',[result])


class RenderAggregateHTTPTests(LoginAdmissionHTTPTests):
    """Reuse all storage/fault/concurrency cases under the real Render source policy."""

    def tearDown(self):
        from api.models import LoginAdmissionBucket
        self.assertFalse(LoginAdmissionBucket.objects.filter(key__startswith='i:').exists())
        self.assertLessEqual(LoginAdmissionBucket.objects.filter(key__startswith='g:').count(),1)
        super().tearDown()

    def test_render_valid_login_and_wire_header_variants(self):
        cases = [(), (('CF-Connecting-IP',''),), (('CF-Connecting-IP','malformed'),),
            (('CF-Connecting-IP','203.0.113.1'),('cf-connecting-ip','2001:db8::1')),
            (('X-Forwarded-For','203.0.113.2'),('X-Forwarded-For','2001:db8::2')),
            (('CF_Connecting_IP','203.0.113.3'),('X_Real_IP','2001:db8::3')),
            (('CF-Connecting-IP','2001:db8::4'),('X-Real-IP','203.0.113.4'),('X-Forwarded-For','forged'))]
        results=[self.request(valid=True,header_pairs=case) for case in cases]
        self.assertTrue(all(result['status']==200 and 'token' in result['body'] for result in results))
        from api.models import LoginAdmissionBucket
        self.assertEqual(LoginAdmissionBucket.objects.filter(key__startswith='g:').count(),1)
        self.record('render-valid-wire-header-variants',results)

    def test_render_pending_aggregate_mixed_workers(self):
        from django.contrib.auth.models import User
        from api.models import LoginAdmissionBucket
        audit=Path(CONTEXT['descriptor']['root'])/'audit'
        tags=[secrets.token_hex(16) for _ in range(30)]
        names=[self.prefix+'_held_'+str(i) for i in range(30)]
        for name in names[:10]:User.objects.create_user(name,password=self.password)
        results=[]
        with ThreadPoolExecutor(max_workers=30) as executor:
            futures=[executor.submit(self.request,username=names[i],valid=i<10,
                endpoint=CONTEXT['endpoints'][i%2],tag=tags[i],headers={'X-Test-Hold':'yes'}) for i in range(30)]
            try:
                deadline=time.monotonic()+8
                while time.monotonic()<deadline and not all(any(audit.glob(tag+'-[0-9]*')) for tag in tags):
                    time.sleep(.02)
                self.assertTrue(all(any(audit.glob(tag+'-[0-9]*')) for tag in tags),'All 30 requests must reserve before outcomes')
                bucket=LoginAdmissionBucket.objects.get(key__startswith='g:')
                self.assertEqual(len(bucket.entries),30)
                self.assertTrue(all(entry['state']=='pending' for entry in bucket.entries))
                overflow=self.request(username=self.prefix+'_over_capacity')
                self.assertEqual(overflow['status'],429)
            finally:
                for tag in tags:(audit/(tag+'-release')).write_text('release owned request')
            results=[future.result(timeout=15) for future in futures]
        counts,_=self.record('render-held-global-mixed',results+[overflow])
        self.assertEqual(counts[200],10)
        self.assertEqual(counts[401],20)
        self.assertEqual(counts[429],1)
        self.assertEqual(len(set(result['worker'] for result in results)),2)
        bucket=LoginAdmissionBucket.objects.get(key__startswith='g:')
        self.assertEqual(len(bucket.entries),20)
        self.assertTrue(all(entry['state']=='failed' for entry in bucket.entries))
        self.assertEqual(self.request(valid=True)['status'],200)
        self.assertEqual(len(LoginAdmissionBucket.objects.get(key__startswith='g:').entries),20)
        for i in range(10):self.assertEqual(self.request(username=self.prefix+'_fill_'+str(i))['status'],401)
        self.assertEqual(self.request(username=self.prefix+'_last')['status'],429)

    def test_render_token_expiry_and_password_revocation(self):
        from django.utils import timezone
        from rest_framework.authtoken.models import Token
        result=self.request(valid=True)
        self.assertEqual(result['status'],200)
        token=result['body']['token']
        def identity(key):
            endpoint=CONTEXT['endpoints'][0]
            connection=http.client.HTTPConnection('127.0.0.1',endpoint['port'],timeout=12)
            try:
                connection.request('GET','/api/auth/me/',headers={'Authorization':'Token '+key})
                response=connection.getresponse();response.read();return response.status
            finally:connection.close()
        self.assertEqual(identity(token),200)
        Token.objects.filter(user=self.user).update(created=timezone.now()-timedelta(hours=24,seconds=1))
        self.assertEqual(identity(token),401)
        replacement=self.request(valid=True)['body']['token']
        self.assertTrue(replacement!=token,'Expired token was not replaced')
        self.assertEqual(identity(replacement),200)
        self.user.set_password(secrets.token_urlsafe(32));self.user.save(update_fields=['password'])
        self.assertEqual(identity(replacement),401)
        self.assertFalse(Token.objects.filter(user=self.user).exists())
        report_evidence({'case':'render-token-expiry-and-password-revocation','authenticated_http_reads':4,
                         'statuses':[200,401,200,401]})


def load_tests(loader, tests, pattern):
    if CONTEXT is None:
        from django.core.exceptions import ImproperlyConfigured
        raise ImproperlyConfigured('Real HTTP suite requires the owned standalone login runner')
    return tests
