"""Connection-free cleanup fault injection; no normal settings or real processes."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from backend import settings_login_throttle_test as helper


class ClusterCleanupTests(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory(prefix='capstone-cleanup-fake-')
        self.addCleanup(self.directory.cleanup)
        self.cluster=object.__new__(helper.OwnedCluster)
        c=self.cluster;c.root=Path(self.directory.name);(c.root/'data').mkdir()
        c.binary=c.root/'postgres.exe';c._created_root=c.root
        c.process=Mock(pid=12345,_handle=12346);c.process.poll.return_value=None
        c.log=Mock();c.log.closed=False
        c.descriptor={'root':str(c.root),'pg_pid':12345,'port':12347,'owner_pid':__import__('os').getpid()}
        # This models evidence captured by start(), never caller authorization.
        c._launch={'process':c.process,'handle':12346,'descriptor':c.descriptor.copy(),
            'root':c.root,'root_identity':(c.root.stat().st_dev,c.root.stat().st_ino),
            'data_identity':((c.root/'data').stat().st_dev,(c.root/'data').stat().st_ino),
            'binary':c.binary}
        self.attest=self.enterContext(patch.object(helper,'attest'))
        self.enterContext(patch.object(helper,'_process_handle_pid',return_value=12345,create=True))
        self.run=self.enterContext(patch.object(helper.subprocess,'run',side_effect=self.shutdown))
        self.enterContext(redirect_stdout(StringIO()))

    def shutdown(self,*args,**kwargs):
        self.cluster.process.poll.return_value=0

    def test_normal_stop_reaps_and_closes(self):
        self.cluster.stop()
        self.cluster.process.wait.assert_called()
        self.cluster.log.close.assert_called_once()

    def test_transient_attestation_failure_recovers_but_reports_failure(self):
        self.attest.side_effect=[OSError('Synthetic'),None]
        with self.assertRaises(RuntimeError):self.cluster.stop()
        self.run.assert_called_once()
        self.cluster.process.wait.assert_called()
        self.cluster.log.close.assert_called_once()
        self.assertIsNotNone(self.cluster.process.poll())

    def test_persistent_unverifiable_identity_never_stops_or_kills(self):
        self.attest.side_effect=OSError('Synthetic sensitive diagnostic')
        with self.assertRaises(RuntimeError) as error:self.cluster.stop()
        self.assertIn('manual',str(error.exception).lower())
        self.assertNotIn('sensitive diagnostic',str(error.exception))
        self.run.assert_not_called()
        self.cluster.process.terminate.assert_not_called();self.cluster.process.kill.assert_not_called()
        self.cluster.log.close.assert_called_once()

    def test_missing_startup_receipt_refuses_even_if_attestation_would_pass(self):
        self.cluster._launch=None
        with self.assertRaises(RuntimeError):self.cluster.stop()
        self.run.assert_not_called();self.cluster.process.terminate.assert_not_called()
        self.cluster.log.close.assert_called_once()

    def test_replaced_process_is_never_targeted(self):
        self.cluster.process=Mock(pid=12345,_handle=12346)
        self.cluster.process.poll.return_value=None
        with self.assertRaises(RuntimeError):self.cluster.stop()
        self.run.assert_not_called();self.cluster.process.kill.assert_not_called()
        self.cluster.log.close.assert_called_once()

    def test_native_handle_identity_mismatch_is_never_targeted(self):
        with patch.object(helper,'_process_handle_pid',return_value=54321):
            with self.assertRaisesRegex(RuntimeError,'manual cleanup required'):self.cluster.stop()
        self.run.assert_not_called();self.cluster.process.terminate.assert_not_called()
        self.cluster.log.close.assert_called_once()

    def test_changed_descriptor_or_directory_is_never_targeted(self):
        for field in ('descriptor','root'):
            with self.subTest(field=field):
                if field=='descriptor':self.cluster.descriptor={**self.cluster.descriptor,'port':12348}
                else:self.cluster.root=self.cluster.root/'external'
                with self.assertRaises(RuntimeError):self.cluster.stop()
                self.run.assert_not_called()

    def test_graceful_error_or_timeout_recovers_with_attested_immediate_shutdown(self):
        for failure in (RuntimeError('Synthetic'),subprocess.TimeoutExpired('synthetic',1)):
            with self.subTest(failure=type(failure).__name__):
                self.cluster.process.poll.return_value=None;self.run.reset_mock()
                self.cluster.process.wait.side_effect=lambda **kw: self.wait_or_timeout()
                def run(*args,**kwargs):
                    if self.run.call_count==1:raise failure
                    self.shutdown()
                self.run.side_effect=run
                with self.assertRaises(RuntimeError):self.cluster.stop()
                self.assertEqual(self.run.call_count,2)
                self.assertIn('immediate',self.run.call_args.args[0])
                self.assertIsNotNone(self.cluster.process.poll())

    def wait_or_timeout(self):
        if self.cluster.process.poll() is None:raise subprocess.TimeoutExpired('synthetic',1)
        return 0

    def test_log_close_error_does_not_skip_process_cleanup(self):
        self.cluster.log.close.side_effect=OSError('Synthetic secret diagnostic')
        with self.assertRaises(RuntimeError) as error:self.cluster.stop()
        self.assertNotIn('secret diagnostic',str(error.exception))
        self.cluster.process.wait.assert_called();self.assertIsNotNone(self.cluster.process.poll())

    def test_repeated_cleanup_is_safe(self):
        self.cluster.stop();self.cluster.stop()
        self.run.assert_called_once()

    def test_failed_shutdown_still_closes_log_and_reports_manual_cleanup(self):
        self.run.side_effect=RuntimeError('Synthetic')
        self.cluster.process.wait.side_effect=subprocess.TimeoutExpired('synthetic',1)
        with self.assertRaises(RuntimeError) as error:self.cluster.stop()
        self.assertIn('manual',str(error.exception).lower())
        self.cluster.log.close.assert_called_once()
        self.cluster.process.terminate.assert_not_called();self.cluster.process.kill.assert_not_called()


class LauncherCleanupTests(unittest.TestCase):
    def test_bootstrap_timeout_reports_unverified_children_without_guessing_targets(self):
        c=object.__new__(helper.OwnedCluster)
        with tempfile.TemporaryDirectory(prefix='capstone-cleanup-bootstrap-') as root:
            c.root=Path(root);c._created_root=c.root;c.binary=c.root/'postgres.exe';c.password='synthetic'
            c.process=None;c.log=None;c.descriptor=None;c._launch=None;c._bootstrap_uncertain=False
            output=StringIO()
            with patch.object(helper.subprocess,'run',side_effect=subprocess.TimeoutExpired('synthetic',1)),redirect_stdout(output):
                with self.assertRaises(RuntimeError):c.start()
            import json
            status=json.loads(output.getvalue().splitlines()[-1])
            self.assertTrue(status['manual_cleanup_required'])
            self.assertIn('bootstrap_children_unverified',status['cleanup_failures'])
            self.assertEqual((c.root/'init-password').read_text(),'')

    def test_connection_close_error_cannot_skip_stop(self):
        from mock_scripts.disposable_launcher import owned_database
        import django.conf
        import django.db
        fake=Mock();fake.start.side_effect=RuntimeError('Synthetic startup failure')
        with patch.object(helper,'OwnedCluster',return_value=fake), \
             patch.object(django.conf,'settings',Mock(configured=True)), \
             patch.object(django.db,'connections',Mock(close_all=Mock(side_effect=RuntimeError('Synthetic close failure')))):
            with self.assertRaises(RuntimeError):
                with owned_database():pass
            fake.stop.assert_called_once()

    def test_partial_start_failure_calls_cleanup(self):
        c=object.__new__(helper.OwnedCluster)
        # A failed initdb is enough to exercise start's exception boundary.
        with tempfile.TemporaryDirectory(prefix='capstone-cleanup-start-') as root:
            c.root=Path(root);c._created_root=c.root;c.binary=c.root/'postgres.exe';c.password='synthetic'
            c.process=None;c.log=None;c.descriptor=None;c._launch=None
            c.stop=Mock()
            with patch.object(helper.subprocess,'run',side_effect=RuntimeError('Synthetic startup failure')):
                with self.assertRaises(RuntimeError):c.start()
            c.stop.assert_called_once()
            self.assertEqual((c.root/'init-password').read_text(),'')


def real_main():
    """Opt-in Windows acceptance; fresh clusters only, no normal settings/.env."""
    import ctypes
    from ctypes import wintypes
    import json
    import sys
    import time

    root=Path(tempfile.mkdtemp(prefix='capstone-cleanup-real-'))
    evidence=[]
    kernel=ctypes.windll.kernel32
    kernel.CreateToolhelp32Snapshot.argtypes=[wintypes.DWORD,wintypes.DWORD]
    kernel.CreateToolhelp32Snapshot.restype=wintypes.HANDLE
    kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
    kernel.OpenProcess.restype=wintypes.HANDLE
    kernel.CloseHandle.argtypes=[wintypes.HANDLE]
    kernel.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD]
    class Entry(ctypes.Structure):
        _fields_=[('size',wintypes.DWORD),('usage',wintypes.DWORD),('pid',wintypes.DWORD),
            ('heap',ctypes.c_size_t),('module',wintypes.DWORD),('threads',wintypes.DWORD),
            ('parent',wintypes.DWORD),('priority',wintypes.LONG),('flags',wintypes.DWORD),
            ('name',wintypes.WCHAR*260)]
    kernel.Process32FirstW.argtypes=[wintypes.HANDLE,ctypes.POINTER(Entry)]
    kernel.Process32NextW.argtypes=[wintypes.HANDLE,ctypes.POINTER(Entry)]

    def children(cluster):
        # Read-only OS inventory. Retain observation handles so PID reuse cannot
        # make the later exit check refer to another process. Never terminate them.
        assert helper._process_handle_pid(int(cluster.process._handle))==cluster.process.pid
        handle=kernel.CreateToolhelp32Snapshot(2,0)
        if handle==wintypes.HANDLE(-1).value:raise RuntimeError('Cannot inventory owned children')
        pairs=[]
        try:
            entry=Entry();entry.size=ctypes.sizeof(entry)
            more=kernel.Process32FirstW(handle,ctypes.byref(entry))
            while more:
                pairs.append((entry.pid,entry.parent));more=kernel.Process32NextW(handle,ctypes.byref(entry))
        finally:kernel.CloseHandle(handle)
        owned={cluster.process.pid}
        while True:
            expanded=owned|{pid for pid,parent in pairs if parent in owned}
            if expanded==owned:break
            owned=expanded
        result=[]
        for pid in owned:
            h=kernel.OpenProcess(0x100000|0x1000,False,pid)
            if not h:raise RuntimeError('Cannot retain owned observation handle')
            result.append((pid,h))
        return result

    class RealCleanupTests(unittest.TestCase):
        def setUp(self):self.clusters=[];self.handles=[]
        def new(self):
            c=helper.OwnedCluster();self.clusters.append(c);return c
        def observe(self,c):
            handles=children(c);self.handles.extend(handles)
            self.assertGreater(len(handles),1,'Must observe actual PostgreSQL children')
            return handles
        def exited(self,c,handles):
            deadline=time.monotonic()+6
            while time.monotonic()<deadline and any(kernel.WaitForSingleObject(h,0)==258 for _,h in handles):time.sleep(.02)
            self.assertTrue(all(kernel.WaitForSingleObject(h,0)==0 for _,h in handles),'Owned process/child survived')
            self.assertIsNotNone(c.process.poll());self.assertTrue(c.log.closed)
            self.assertFalse(helper.listeners(c.descriptor['port']))
            evidence.append({'case':self._testMethodName,'root':str(c.root),'owned_observed_pids':[pid for pid,_ in handles],
                             'all_observed_processes_exited':True,'log_closed':True})
        def tearDown(self):
            try:
                for c in self.clusters:c.stop()
            finally:
                for _,handle in self.handles:kernel.CloseHandle(handle)

        def test_normal_and_repeated(self):
            c=self.new();c.start();handles=self.observe(c)
            c.stop();c.stop();self.exited(c,handles)

        def test_partial_startup_failure(self):
            c=self.new();start=c._start;observed=[]
            def fail_after_launch():
                start();observed.extend(self.observe(c));raise RuntimeError('Injected startup failure')
            with patch.object(c,'_start',side_effect=fail_after_launch):
                with self.assertRaisesRegex(RuntimeError,'Injected startup failure'):c.start()
            self.exited(c,observed)

        def graceful_fault(self,timeout):
            c=self.new();c.start();handles=self.observe(c);run=helper.subprocess.run
            def controlled(command,*args,**kwargs):
                if Path(command[0]).name=='pg_ctl.exe' and 'fast' in command:
                    if timeout:raise subprocess.TimeoutExpired('owned shutdown',1)
                    raise subprocess.CalledProcessError(1,'owned shutdown')
                return run(command,*args,**kwargs)
            with patch.object(helper.subprocess,'run',side_effect=controlled):
                with self.assertRaisesRegex(RuntimeError,'shutdown_control_failed'):c.stop()
            self.exited(c,handles)
        def test_graceful_error(self):self.graceful_fault(False)
        def test_graceful_timeout(self):self.graceful_fault(True)

        def test_transient_attestation(self):
            c=self.new();c.start();handles=self.observe(c);attest=helper.attest;calls=0
            def transient(d):
                nonlocal calls
                calls+=1
                if calls==1:raise OSError('Injected identity read failure')
                return attest(d)
            with patch.object(helper,'attest',side_effect=transient):
                with self.assertRaisesRegex(RuntimeError,'ownership_verification_failed'):c.stop()
            self.exited(c,handles)

        def test_unverifiable_identity_is_untouched_then_recovers(self):
            c=self.new();c.start();handles=self.observe(c)
            with patch.object(helper,'attest',side_effect=OSError('Injected identity unavailable')), \
                 patch.object(helper.subprocess,'run',wraps=helper.subprocess.run) as control:
                with self.assertRaisesRegex(RuntimeError,'manual cleanup required'):c.stop()
                control.assert_not_called();self.assertIsNone(c.process.poll());self.assertTrue(c.log.closed)
            c.stop();self.exited(c,handles)

        def test_missing_launch_evidence_is_untouched(self):
            c=self.new();c.start();handles=self.observe(c);receipt=c._launch;c._launch=None
            try:
                with patch.object(helper.subprocess,'run',wraps=helper.subprocess.run) as control:
                    with self.assertRaisesRegex(RuntimeError,'manual cleanup required'):c.stop()
                    control.assert_not_called();self.assertIsNone(c.process.poll())
            finally:c._launch=receipt
            c.stop();self.exited(c,handles)

        def test_log_failure_can_be_retried_after_process_exit(self):
            c=self.new();c.start();handles=self.observe(c);real=c.log
            class FaultyLog:
                closed=False
                def close(self):raise OSError('Injected log close failure')
            c.log=FaultyLog()
            try:
                with self.assertRaisesRegex(RuntimeError,'log_close_failed'):c.stop()
                self.assertIsNotNone(c.process.poll())
            finally:c.log=real
            c.stop();self.exited(c,handles)

        def test_z_connection_close_failure_cannot_skip_cluster(self):
            from mock_scripts.disposable_launcher import owned_database
            from django.db import connections
            c=None
            try:
                with self.assertRaisesRegex(RuntimeError,'connection_close_failed'):
                    with owned_database() as c:
                        self.clusters.append(c);handles=self.observe(c)
                        # Patch only after real owned schema provisioning. Leave
                        # a real connection open to exercise fast shutdown too.
                        # Keep this patch active across context-manager exit.
                        c._test_close_patch=patch.object(connections,'close_all',side_effect=RuntimeError('Injected close failure'))
                        c._test_close_patch.start()
            finally:
                if c is not None and hasattr(c,'_test_close_patch'):c._test_close_patch.stop()
                connections.close_all()
            self.exited(c,handles)

    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(RealCleanupTests))
    receipt={'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),'cases':evidence,
             'production_access':False,'normal_settings_imported':'backend.settings' in sys.modules}
    (root/'cleanup-evidence.json').write_text(json.dumps(receipt,indent=2))
    print(json.dumps({'receipt':str(root/'cleanup-evidence.json'),'tests':result.testsRun,
                      'failures':len(result.failures),'errors':len(result.errors)}))
    return int(not result.wasSuccessful())


if __name__=='__main__':
    import sys
    if '--real' in sys.argv:raise SystemExit(real_main())
    unittest.main()
