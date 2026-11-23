"""SAN-28 B7.1: only finalized inspections may change establishment compliance."""
from datetime import timedelta
from unittest import skipUnless

from django.apps import apps
from django.contrib.auth.models import User
from django.contrib import admin
from django.db import connection
from django.test import TestCase, RequestFactory, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from api.models import (SanitaryBusinessType, SanitaryEstablishment, SanitaryPermitRenewal,
    SanitaryRequirement, UserProfile)
from api.services.sanitation import resolve_overdue_renewal, sync_establishment_after_renewal_release

WEB = '/api/sanitation/establishments/'


class Fixture:
    def setUp(self):
        self.kind = SanitaryBusinessType.objects.create(name='Synthetic authority type')
        for name in ('A', 'B'):
            SanitaryRequirement.objects.create(business_type=self.kind, permit_size='sp', requirement_name=name)
        self.record = SanitaryEstablishment.objects.create(business_name='Synthetic authority shop',
            owner_name='Synthetic', address='Synthetic', business_type=self.kind, permit_size='sp',
            barangay='Daungan', compliance_status='for_completion', permit_status='renewal_due', remarks='Original')
        self.user = User.objects.create_user('synthetic_authority_staff')
        UserProfile.objects.update_or_create(user=self.user, defaults={'role': 'sanitation'})
        self.client = APIClient(); self.client.force_authenticate(self.user)
        self.url = WEB + str(self.record.pk) + '/'

    def body(self, **extra):
        return dict(business_name='Synthetic added shop', owner_name='Synthetic', address='Synthetic',
            business_type=self.kind.pk, permit_size='sp', barangay='Daungan', **extra)

    def stored(self):
        return SanitaryEstablishment.objects.values().get(pk=self.record.pk)

    def snapshot(self):
        return {m._meta.label: list(m._base_manager.order_by('pk').values()) for m in apps.get_models()}

    def inspection(self, ticks=(False, False)):
        response = self.client.post('/api/sanitation/inspections/', {
            'establishment': self.record.pk, 'inspection_date': timezone.localdate().isoformat(),
            'checklist_items': [{'requirement_name': name, 'is_complied': tick} for name,tick in zip(('A','B'),ticks)]
        }, format='json')
        self.assertEqual(response.status_code,201,response.data)
        return response.data

    def renewal(self):
        return SanitaryPermitRenewal.objects.create(renewal_id='SYNTHETIC-' + str(SanitaryPermitRenewal.objects.count()),
            establishment=SanitaryEstablishment.objects.get(pk=self.record.pk), permit_number='SYNTHETIC-PERMIT',
            expiration_date=timezone.localdate() + timedelta(days=5), stage='released')


@override_settings(USE_SEED_DATA=False)
class EstablishmentAuthorityTests(Fixture, TestCase):
    def test_create_ignores_client_compliance_and_uses_not_yet_inspected(self):
        for supplied in ('good_standing','violation','invented'):
            with self.subTest(supplied=supplied):
                response = self.client.post(WEB,self.body(compliance_status=supplied),format='json')
                self.assertEqual(response.status_code,201,response.data)
                self.assertEqual(response.data['compliance_status'],'not_yet_inspected')

    def test_patch_and_put_ignore_compliance_but_keep_legitimate_edits(self):
        self.inspection()
        for method in ('patch','put'):
            with self.subTest(method=method):
                response = getattr(self.client,method)(self.url,
                    self.body(compliance_status='good_standing',remarks='Approved edit'),format='json')
                self.assertEqual(response.status_code,200,response.data)
                self.assertEqual(self.stored()['compliance_status'],'violation')
                self.assertEqual(self.stored()['remarks'],'Approved edit')

    def test_invalid_and_unauthorized_requests_have_zero_model_writes(self):
        for role in ('anonymous','tourism'):
            client=APIClient()
            if role=='tourism':
                user=User.objects.create_user('synthetic_authority_tourism')
                UserProfile.objects.update_or_create(user=user,defaults={'role':'tourism'})
                client.force_authenticate(user)
            before=self.snapshot()
            self.assertEqual(client.patch(self.url,{'compliance_status':'good_standing'},format='json').status_code,
                             401 if role=='anonymous' else 403)
            self.assertEqual(self.snapshot(),before)
        before=self.snapshot()
        self.assertEqual(self.client.patch(self.url,{'business_type':999999},format='json').status_code,400)
        self.assertEqual(self.snapshot(),before)


@skipUnless(apps.is_installed('django.contrib.admin'),'Requires Django admin')
@override_settings(USE_SEED_DATA=False)
class AdminAuthorityTests(Fixture, TestCase):
    def admin_context(self):
        model_admin=admin.site._registry[SanitaryEstablishment]
        request=RequestFactory().post('/admin/api/sanitaryestablishment/')
        request.user=self.user
        return model_admin,request

    def test_admin_field_is_read_only(self):
        model_admin,request=self.admin_context()
        self.assertIn('compliance_status',model_admin.get_readonly_fields(request,self.record))

    def test_admin_manual_value_cannot_change_compliance(self):
        model_admin,request=self.admin_context()
        self.record.compliance_status='good_standing';self.record.remarks='Legitimate admin edit'
        model_admin.save_model(request,self.record,None,True)
        self.assertEqual(self.stored()['compliance_status'],'for_completion')
        self.assertEqual(self.stored()['remarks'],'Legitimate admin edit')

    def test_admin_creation_cannot_assign_compliance(self):
        model_admin,request=self.admin_context()
        obj=SanitaryEstablishment(business_name='Synthetic admin new',owner_name='Synthetic',address='Synthetic',
            barangay='Daungan',business_type=self.kind,compliance_status='good_standing')
        model_admin.save_model(request,obj,None,False)
        obj.refresh_from_db()
        self.assertEqual(obj.compliance_status,'not_yet_inspected')

    def test_admin_earlier_loaded_instance_cannot_restore_stale_compliance(self):
        model_admin,request=self.admin_context()
        earlier=SanitaryEstablishment.objects.get(pk=self.record.pk)
        final=self.inspection()
        earlier.remarks='Later admin edit'
        model_admin.save_model(request,earlier,None,True)
        self.assertEqual(self.stored()['compliance_status'],final['status_after_inspection'])
        self.assertEqual(self.stored()['remarks'],'Later admin edit')


@override_settings(USE_SEED_DATA=False)
class RenewalAuthorityTests(Fixture, TestCase):
    def test_overdue_resolution_preserves_every_compliance_value(self):
        for status in ('not_yet_inspected','good_standing','upcoming','for_completion','violation','no_permit'):
            with self.subTest(status=status):
                SanitaryEstablishment.objects.filter(pk=self.record.pk).update(compliance_status=status)
                resolve_overdue_renewal(self.renewal())
                self.assertEqual(self.stored()['compliance_status'],status)
                self.assertEqual(self.stored()['permit_status'],'active')

    def test_release_preserves_every_compliance_value(self):
        for status in ('not_yet_inspected','good_standing','upcoming','for_completion','violation','no_permit'):
            with self.subTest(status=status):
                SanitaryEstablishment.objects.filter(pk=self.record.pk).update(compliance_status=status)
                sync_establishment_after_renewal_release(self.renewal())
                self.assertEqual(self.stored()['compliance_status'],status)
                self.assertEqual(self.stored()['permit_status'],'active')
                self.assertEqual(self.stored()['permit_number'],'SYNTHETIC-PERMIT')

    def test_stale_renewal_instances_cannot_revert_a_new_finalized_result(self):
        for work in (resolve_overdue_renewal,sync_establishment_after_renewal_release):
            with self.subTest(work=work.__name__):
                SanitaryEstablishment.objects.filter(pk=self.record.pk).update(compliance_status='good_standing')
                renewal=self.renewal();_ = renewal.establishment
                final=self.inspection()
                work(renewal)
                self.assertEqual(self.stored()['compliance_status'],final['status_after_inspection'])

    def test_renewal_sql_never_includes_compliance_or_unowned_columns(self):
        for work in (resolve_overdue_renewal,sync_establishment_after_renewal_release):
            with self.subTest(work=work.__name__):
                renewal=self.renewal()
                with CaptureQueriesContext(connection) as queries:work(renewal)
                updates=[q['sql'].split(' WHERE ')[0] for q in queries if q['sql'].startswith('UPDATE "api_sanitaryestablishment"')]
                self.assertEqual(len(updates),1)
                self.assertNotIn('"compliance_status"',updates[0])
                self.assertNotIn('"remarks"',updates[0])
                self.assertNotIn('"business_type_id"',updates[0])

    def test_suspension_and_other_establishment_edits_survive_stale_renewal(self):
        for work in (resolve_overdue_renewal,sync_establishment_after_renewal_release):
            renewal=self.renewal();_ = renewal.establishment
            SanitaryEstablishment.objects.filter(pk=self.record.pk).update(enforcement_stage='suspension',
                permit_status='suspended',remarks='Concurrent record edit')
            work(renewal)
            self.assertEqual(self.stored()['permit_status'],'suspended')
            self.assertEqual(self.stored()['remarks'],'Concurrent record edit')
