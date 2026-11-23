"""B7.2 regressions. Run only using the owned disposable settings runner."""
from contextlib import contextmanager
from datetime import date
from io import StringIO
from pathlib import Path
import runpy
import os
import subprocess
import sys
import tempfile
from unittest.mock import patch

from django.apps import apps
from django.core.management import call_command
from django.db import transaction
from django.test import TestCase, override_settings
from django.utils import timezone
from openpyxl import Workbook

from api import seeders
from api.models import (SanitaryBusinessType, SanitaryEstablishment, SanitaryInspection,
    SanitaryInspectionChecklistItem, SanitaryPermitRenewal)
from api.seed_data import SANITARY_ESTABLISHMENTS, SANITARY_INSPECTIONS


@contextmanager
def workbook(permit='SYN-1001-2025'):
    with tempfile.TemporaryDirectory(prefix='capstone-b72-workbook-') as root:
        path = Path(root) / 'synthetic.xlsx'
        book = Workbook(); sheet = book.active; sheet.title = 'FOOD'
        sheet.append([permit, '', 'Synthetic owner', 'Daungan', date(2025, 1, 1), '', '', 'Synthetic import'])
        book.save(path); book.close()
        yield path


def snapshot():
    return {model._meta.label: list(model._base_manager.order_by('pk').values()) for model in apps.get_models()}


@override_settings(USE_SEED_DATA=False)
class ImportSafetyTests(TestCase):
    def setUp(self):
        kind = SanitaryBusinessType.objects.create(name='Food Establishment')
        self.record = SanitaryEstablishment.objects.create(business_name='Synthetic import',
            business_type=kind, owner_name='Before', address='Synthetic', barangay='Daungan',
            permit_number='SYN-1001-2025', compliance_status='violation')

    def run_import(self, path):
        call_command('import_sanitary_permits', str(path), stdout=StringIO())

    def test_existing_compliance_and_reimport_history_are_preserved(self):
        history = SanitaryInspection.objects.create(establishment=self.record, inspection_date=date(2025,1,1),
            inspector_name='Synthetic', finalized_at=timezone.now(), status_after_inspection='violation')
        SanitaryInspectionChecklistItem.objects.create(inspection=history, requirement_name='Historical', notes='Evidence')
        before = list(SanitaryInspection.objects.values()), list(SanitaryInspectionChecklistItem.objects.values())
        with workbook() as path:
            self.run_import(path); self.run_import(path)
        self.record.refresh_from_db()
        self.assertEqual(self.record.compliance_status, 'violation')
        self.assertEqual(self.record.owner_name, 'Synthetic owner')
        self.assertEqual(SanitaryEstablishment.objects.count(), 1)
        self.assertEqual(SanitaryPermitRenewal.objects.count(), 1)
        self.assertEqual((list(SanitaryInspection.objects.values()), list(SanitaryInspectionChecklistItem.objects.values())), before)

    def test_new_real_record_is_not_yet_inspected(self):
        with workbook('SYN-1002-2025') as path: self.run_import(path)
        self.assertEqual(SanitaryEstablishment.objects.get(permit_number='SYN-1002-2025').compliance_status,'not_yet_inspected')

    def test_whole_batch_rolls_back_after_later_file_failure(self):
        from api.management.commands import import_sanitary_permits as importer
        real = importer.load_workbook
        before = snapshot()
        with workbook() as first, workbook('SYN-1002-2025') as second:
            with patch.object(importer, 'load_workbook', side_effect=[real(first), RuntimeError('Injected')]):
                with self.assertRaisesRegex(RuntimeError, 'Injected'):
                    call_command('import_sanitary_permits',str(first),str(second),stdout=StringIO())
        self.assertEqual(snapshot(), before)

    def test_ambiguous_permit_aborts_without_partial_changes(self):
        SanitaryEstablishment.objects.create(business_name='Synthetic duplicate',business_type=self.record.business_type,
            owner_name='Synthetic',address='Synthetic',permit_number=self.record.permit_number)
        before = snapshot()
        with workbook() as path:
            with self.assertRaises(SanitaryEstablishment.MultipleObjectsReturned): self.run_import(path)
        self.assertEqual(snapshot(), before)


@override_settings(USE_SEED_DATA=True)
class SeederSafetyTests(TestCase):
    def setUp(self):
        self.addCleanup(setattr, seeders, '_SANITATION_DATA_READY', seeders._SANITATION_DATA_READY)
        seeders._SANITATION_DATA_READY = False
        row = SANITARY_INSPECTIONS[0]
        definition = next(x for x in SANITARY_ESTABLISHMENTS if x['business_name'] == row['business_name'])
        kind = SanitaryBusinessType.objects.create(name=definition['business_type'])
        self.record = SanitaryEstablishment.objects.create(business_name=row['business_name'],business_type=kind,
            owner_name='Synthetic',address='Synthetic',compliance_status='violation')
        self.history = SanitaryInspection.objects.create(establishment=self.record,inspection_date=row['inspection_date'],
            inspector_name='Historical inspector',findings='Historical findings',remarks='Historical remarks',
            finalized_at=timezone.now(),status_after_inspection='violation')
        self.item = SanitaryInspectionChecklistItem.objects.create(inspection=self.history,
            requirement_name=row['checklist'][0]['requirement_name'],is_complied=False,notes='Historical evidence')

    def test_rerun_cannot_overwrite_establishment_compliance(self):
        seeders.ensure_initial_sanitation_data();self.record.refresh_from_db()
        self.assertEqual(self.record.compliance_status,'violation')

    def test_rerun_cannot_overwrite_finalized_inspection(self):
        before = SanitaryInspection.objects.values().get(pk=self.history.pk)
        seeders.ensure_initial_sanitation_data()
        self.assertEqual(SanitaryInspection.objects.values().get(pk=self.history.pk),before)

    def test_rerun_cannot_overwrite_checklist_value_or_note(self):
        before = SanitaryInspectionChecklistItem.objects.values().get(pk=self.item.pk)
        seeders.ensure_initial_sanitation_data()
        self.assertEqual(SanitaryInspectionChecklistItem.objects.values().get(pk=self.item.pk),before)

    def test_missing_items_are_not_inserted_into_history(self):
        seeders.ensure_initial_sanitation_data()
        self.assertEqual(list(self.history.checklist_items.values_list('pk',flat=True)),[self.item.pk])

    def test_multiple_same_day_inspections_are_preserved(self):
        SanitaryInspection.objects.create(establishment=self.record,inspection_date=self.history.inspection_date,
            inspector_name='Second inspector',is_draft=False)
        before = list(SanitaryInspection.objects.order_by('pk').values())
        seeders.ensure_initial_sanitation_data()
        self.assertEqual(list(SanitaryInspection.objects.order_by('pk').values()),before)

    def test_no_fictional_history_and_new_records_start_uninspected(self):
        seeders.ensure_initial_sanitation_data()
        self.assertEqual(SanitaryInspection.objects.count(),1)
        self.assertEqual(set(SanitaryEstablishment.objects.exclude(pk=self.record.pk).values_list('compliance_status',flat=True)),{'not_yet_inspected'})

    def test_failure_rolls_back_the_whole_seed(self):
        before = snapshot()
        with patch.object(seeders,'ensure_initial_sanitary_complaints',side_effect=RuntimeError('Injected')):
            with self.assertRaisesRegex(RuntimeError,'Injected'):seeders.ensure_initial_sanitation_data()
        self.assertEqual(snapshot(),before)
        self.assertFalse(seeders._SANITATION_DATA_READY)

    def test_outer_rollback_does_not_publish_ready(self):
        before = snapshot()
        with self.assertRaisesRegex(RuntimeError,'Injected'):
            with transaction.atomic():
                seeders.ensure_initial_sanitation_data()
                raise RuntimeError('Injected')
        self.assertEqual(snapshot(),before)
        self.assertFalse(seeders._SANITATION_DATA_READY)

    def test_repeat_preserves_history_and_logical_identities(self):
        seeders.ensure_initial_sanitation_data()
        before = {model: list(model.objects.order_by('pk').values_list('pk',flat=True)) for model in
                  (SanitaryEstablishment,SanitaryInspection,SanitaryInspectionChecklistItem,SanitaryPermitRenewal)}
        seeders._SANITATION_DATA_READY = False
        seeders.ensure_initial_sanitation_data()
        self.assertEqual({model:list(model.objects.order_by('pk').values_list('pk',flat=True)) for model in before},before)

    def test_readiness_is_published_only_after_commit(self):
        with self.captureOnCommitCallbacks(execute=True):
            seeders.ensure_initial_sanitation_data()
            self.assertFalse(seeders._SANITATION_DATA_READY)
        self.assertTrue(seeders._SANITATION_DATA_READY)
        with self.assertNumQueries(2):seeders.ensure_initial_sanitation_data()


class MockContainmentTests(TestCase):
    def test_real_scripts_and_external_database_arguments_fail_closed(self):
        root=Path(__file__).resolve().parents[1]
        for config in ({'DB_ENGINE':'sqlite','SQLITE_DB_PATH':'existing-unowned.sqlite3'},
                       {'DB_ENGINE':'postgresql','DATABASE_URL':'postgresql://unowned.invalid/unowned'}):
            env={'SystemRoot':os.environ.get('SystemRoot','C:/Windows'),
                 'DJANGO_SETTINGS_MODULE':'backend.settings',**config}
            for name in ('add_mock_data','update_all_mock_data'):
                result=subprocess.run([sys.executable,'-B',str(root/'mock_scripts'/f'{name}.py')],
                    env=env,cwd=root,text=True,capture_output=True,timeout=10)
                self.assertNotEqual(result.returncode,0)
                self.assertIn('Refused:',result.stderr)
                self.assertNotIn('Traceback',result.stderr)
                self.assertEqual(result.stdout,'')
        result=subprocess.run([sys.executable,'-B','-m','mock_scripts.disposable_launcher',
            '--database','existing-unowned.sqlite3'],env=env,cwd=root,text=True,capture_output=True,timeout=10)
        self.assertEqual(result.returncode,2)
        self.assertIn('unrecognized arguments',result.stderr)
        self.assertNotIn('retained_directory',result.stdout)

    def test_missing_or_forged_capability_refuses_without_database_access(self):
        from mock_scripts import add_mock_data, update_all_mock_data, sanitation_fixtures
        from django.db.backends.base.base import BaseDatabaseWrapper
        for context in (None, {}, {'disposable':True,'path':'owned-test.sqlite3'},
                        {'ENGINE':'django.db.backends.postgresql','HOST':'unowned.invalid'}):
            for utility in (add_mock_data.run,update_all_mock_data.run,sanitation_fixtures.hydrate):
                with self.subTest(context=context,utility=utility.__module__), \
                     patch.object(BaseDatabaseWrapper,'ensure_connection',side_effect=AssertionError('Database access forbidden')):
                    with self.assertRaisesRegex(RuntimeError,'launcher'):utility(context)

    def test_import_does_not_initialize_django(self):
        for filename in ('add_mock_data','update_all_mock_data'):
            with self.subTest(filename=filename), patch.dict('os.environ'), patch('django.setup',side_effect=AssertionError('Unsafe setup')) as setup:
                runpy.run_path(str(Path(__file__).resolve().parents[1]/'mock_scripts'/f'{filename}.py'),run_name='harmless_import')
                setup.assert_not_called()

    def test_direct_execution_refuses_before_setup(self):
        for filename in ('add_mock_data','update_all_mock_data'):
            with self.subTest(filename=filename), patch.dict('os.environ'), patch('django.setup',side_effect=AssertionError('Unsafe setup')) as setup:
                with self.assertRaises(SystemExit) as stopped:
                    runpy.run_path(str(Path(__file__).resolve().parents[1]/'mock_scripts'/f'{filename}.py'),run_name='__main__')
                self.assertNotEqual(stopped.exception.code,0)
                setup.assert_not_called()
