"""Inspection notes: every note type survives web <-> mobile, exactly; the portal shows
only the per-requirement notes of the current finalized inspection.

Note types: per-requirement ``notes`` (checklist row), ``findings`` ("General Findings")
and ``remarks`` ("Follow-up Instructions"). Real loopback HTTP; synthetic data only.
"""
import json
from datetime import timedelta, timezone as dt_timezone
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from django.contrib.auth.models import User
from django.core.cache import caches
from django.test import LiveServerTestCase, override_settings
from rest_framework.authtoken.models import Token

from api.models import SanitaryInspection, SanitaryRequirement, UserProfile
from api.test_owner_requirement_state import CODE, KEY, PUBLIC, Fixture

WEB = '/api/sanitation/inspections/'
MOBILE = '/api/mobile/sanitation/inspections/'
# Outer spaces, tabs, CRLF and blank lines must all survive.
FINDINGS = '  General finding line 1\n\n\tline 2 with tab  '
REMARKS = ' Follow-up: return in 7 days\r\nBring the permit.  '
NOTE_A = '  Note for A\n  second line  '
NOTE_B = ''
OLD_ITEM_KEYS = {'name', 'submitted'}
# Portal notes show only for inspections finalized at or after this moment (owner decision).
LONG_AGO = '2000-01-01T00:00:00+08:00'


class NotesHTTP(Fixture):
    host = '127.0.0.1'

    def setUp(self):
        super().setUp()
        user = User.objects.create_user('synthetic_notes_staff', first_name='Nora', last_name='Notes')
        UserProfile.objects.update_or_create(user=user, defaults={'role': 'sanitation'})
        self.token = Token.objects.create(user=user).key

    def request(self, path, body=None, method='POST', authenticated=True):
        headers = {'Content-Type': 'application/json'}
        if authenticated:
            headers['Authorization'] = 'Token ' + self.token
        request = Request(self.live_server_url + path, method=method, headers=headers,
                          data=None if body is None else json.dumps(body).encode())
        try:
            response = build_opener(ProxyHandler({})).open(request, timeout=15)
        except HTTPError as error:
            response = error
        with response:
            return response.status, json.loads(response.read())

    def body(self, notes=(NOTE_A, NOTE_B), ticks=(True, False), findings=FINDINGS, remarks=REMARKS, **extra):
        current = (SanitaryInspection.objects.filter(establishment=self.record, is_draft=False)
                   .order_by('-inspection_date', '-id').first())
        return {'establishment': self.record.pk, 'inspection_date': self.today.isoformat(),
                'base_inspection_id': current.pk if current else None, 'is_draft': True,
                'findings': findings, 'remarks': remarks,
                'checklist_items': [{'requirement_name': name, 'is_complied': tick, 'notes': note}
                                    for name, tick, note in zip(['Requirement A', 'Requirement B'], ticks, notes)],
                **extra}

    def draft_then_finalize(self, create_path, **kwargs):
        """Create a draft at ``create_path`` (web or mobile) and finalize it as both clients do."""
        status_code, draft = self.request(create_path, self.body(**kwargs))
        self.assertEqual(status_code, 201, draft)
        patch = {'is_draft': False, 'base_inspection_id': draft['base_inspection_id'],
                 'findings': draft['findings'], 'remarks': draft['remarks'],
                 'checklist_items': [{'id': row['id'], 'requirement_name': row['requirement_name'],
                                      'is_complied': row['is_complied'], 'notes': row['notes']}
                                     for row in draft['checklist_items']]}
        status_code, final = self.request(f"{WEB}{draft['id']}/", patch, 'PATCH')
        self.assertEqual(status_code, 200, final)
        return draft, final

    def assert_exact(self, row):
        self.assertEqual(row['findings'], FINDINGS)
        self.assertEqual(row['remarks'], REMARKS)
        self.assertEqual([(item['requirement_name'], item['notes']) for item in row['checklist_items']],
                         [('Requirement A', NOTE_A), ('Requirement B', NOTE_B)])

    def stored(self, pk):
        row = SanitaryInspection.objects.get(pk=pk)
        return row.findings, row.remarks, list(row.checklist_items.order_by('id').values_list('notes', flat=True))

    def portal(self):
        caches['throttle'].clear()
        status_code, body = self.request(PUBLIC, {'code': CODE}, authenticated=False)
        self.assertEqual(status_code, 200, body)
        return body



@override_settings(USE_SEED_DATA=False, TRACKING_CODE_KEY=KEY, PORTAL_REQUIREMENT_NOTES_FROM=LONG_AGO)
class InspectionNotesHTTPTests(NotesHTTP, LiveServerTestCase):
    # -- web <-> mobile --------------------------------------------------------------------------

    def test_web_entry_reaches_the_staff_mobile_reads_exactly(self):
        draft, final = self.draft_then_finalize(WEB)
        for row in (draft, final):
            self.assert_exact(row)
        self.assertEqual(self.stored(final['id']), (FINDINGS, REMARKS, [NOTE_A, NOTE_B]))
        # What the staff app reads: the list (history) and the detail (View / Resume).
        status_code, rows = self.request(WEB, method='GET')
        self.assertEqual(status_code, 200)
        self.assert_exact(next(row for row in rows if row['id'] == final['id']))
        status_code, row = self.request(f"{WEB}{final['id']}/", method='GET')
        self.assertEqual(status_code, 200)
        self.assert_exact(row)

    def test_mobile_entry_reaches_the_web_reads_exactly(self):
        draft, final = self.draft_then_finalize(MOBILE)
        for row in (draft, final):
            self.assert_exact(row)
        self.assertEqual(self.stored(final['id']), (FINDINGS, REMARKS, [NOTE_A, NOTE_B]))
        status_code, rows = self.request(WEB, method='GET')
        self.assert_exact(next(row for row in rows if row['id'] == final['id']))

    def test_whitespace_only_notes_are_kept(self):
        _draft, final = self.draft_then_finalize(WEB, findings='   ', remarks='\n', notes=('  ', '\t'))
        self.assertEqual(self.stored(final['id']), ('   ', '\n', ['  ', '\t']))

    # -- Establishment Portal ----------------------------------------------------------------------

    def test_portal_shows_each_requirement_note_and_nothing_else(self):
        self.draft_then_finalize(WEB)
        body = self.portal()
        self.assertEqual([(item['name'], item['submitted'], item['note']) for item in body['requirements']],
                         [('Requirement A', True, NOTE_A), ('Requirement B', False, None)])
        text = json.dumps(body)
        for private in ('General finding', 'Follow-up: return', 'Bring the permit', 'Nora', 'synthetic_notes_staff'):
            self.assertNotIn(private, text)
        self.assertNotIn('findings', body)
        self.assertNotIn('remarks', body)

    def test_portal_notes_follow_the_current_finalized_inspection_only(self):
        self.assertTrue(all(item['note'] is None for item in self.portal()['requirements']))
        self.draft_then_finalize(WEB, notes=('First visit A', 'First visit B'))
        self.assertEqual([item['note'] for item in self.portal()['requirements']], ['First visit A', 'First visit B'])
        # A newer draft never shows; a newer finalized inspection replaces the notes.
        status_code, _ = self.request(WEB, self.body(notes=('Draft only', 'Draft only')))
        self.assertEqual(status_code, 201)
        self.assertEqual([item['note'] for item in self.portal()['requirements']], ['First visit A', 'First visit B'])
        SanitaryInspection.objects.filter(is_draft=True).delete()
        # The blank note is a deliberate removal: the client had shown the previous note.
        self.draft_then_finalize(WEB, notes=('', 'Second visit B'), notes_prefilled=True)
        self.assertEqual([item['note'] for item in self.portal()['requirements']], [None, 'Second visit B'])

    def test_portal_note_is_null_for_requirements_not_from_the_inspection(self):
        self.draft_then_finalize(WEB, notes=('A note', 'B note'))
        SanitaryRequirement.objects.filter(pk=self.b.pk).update(requirement_name='Requirement B (reworded)')
        self.requirement('Requirement C')
        self.assertEqual([(item['name'], item['submitted'], item['note']) for item in self.portal()['requirements']],
                         [('Requirement A', True, 'A note'), ('Requirement B (reworded)', None, None),
                          ('Requirement C', None, None)])

    def test_portal_note_keeps_exact_whitespace_and_old_item_shape(self):
        self.draft_then_finalize(WEB, notes=(NOTE_A, '   '))
        items = self.portal()['requirements']
        self.assertEqual([item['note'] for item in items], [NOTE_A, '   '])
        for item in items:
            # Additive only: the old keys keep their names and types.
            self.assertEqual(set(item), OLD_ITEM_KEYS | {'note'})
            self.assertIsInstance(item['name'], str)
            self.assertIn(item['submitted'], (True, False, None))


@override_settings(USE_SEED_DATA=False, TRACKING_CODE_KEY=KEY)
class PortalNotesCutoffHTTPTests(NotesHTTP, LiveServerTestCase):
    """PORTAL_REQUIREMENT_NOTES_FROM: notes reach the portal only for inspections finalized at or
    after it. Unset, empty or invalid hides every note. Staff reads are never affected."""

    def notes(self):
        return [item['note'] for item in self.portal()['requirements']]

    def finalized(self, **kwargs):
        _draft, final = self.draft_then_finalize(WEB, **kwargs)
        return SanitaryInspection.objects.get(pk=final['id'])

    def staff_sees_everything(self, pk):
        status_code, row = self.request(f'{WEB}{pk}/', method='GET')
        self.assertEqual(status_code, 200)
        self.assert_exact(row)

    def test_unset_hides_every_note_but_staff_still_see_them(self):
        inspection = self.finalized()
        self.assertEqual(self.notes(), [None, None])
        self.staff_sees_everything(inspection.pk)

    def test_empty_or_invalid_hides_every_note(self):
        inspection = self.finalized()
        for value in ('', '   ', 'not-a-date', '2026-13-40T00:00:00+08:00',
                      '2026-11-29T10:00:00',  # no timezone: refused, not guessed
                      '2026-11-29'):
            with self.subTest(value=value), self.settings(PORTAL_REQUIREMENT_NOTES_FROM=value):
                self.assertEqual(self.notes(), [None, None])
        self.staff_sees_everything(inspection.pk)

    def test_an_invalid_value_is_logged_without_the_value(self):
        self.finalized()
        secret_like = 'SENTINEL-not-a-date-2026'
        with self.settings(PORTAL_REQUIREMENT_NOTES_FROM=secret_like),                 self.assertLogs('api.services.tracking_codes', 'WARNING') as logs:
            self.assertEqual(self.notes(), [None, None])
        self.assertTrue(logs.output)
        self.assertFalse(any(secret_like in line for line in logs.output))

    def test_finalized_before_the_cutoff_shows_no_note(self):
        inspection = self.finalized()
        later = (inspection.finalized_at + timedelta(seconds=1)).isoformat()
        with self.settings(PORTAL_REQUIREMENT_NOTES_FROM=later):
            self.assertEqual(self.notes(), [None, None])
        self.staff_sees_everything(inspection.pk)

    def test_finalized_at_or_after_the_cutoff_shows_the_note(self):
        inspection = self.finalized()
        for cutoff in (inspection.finalized_at, inspection.finalized_at - timedelta(days=1)):
            with self.subTest(cutoff=cutoff), self.settings(PORTAL_REQUIREMENT_NOTES_FROM=cutoff.isoformat()):
                self.assertEqual(self.notes(), [NOTE_A, None])
        # Another timezone notation of the same moment counts the same.
        utc = inspection.finalized_at.astimezone(dt_timezone.utc).isoformat().replace('+00:00', 'Z')
        with self.settings(PORTAL_REQUIREMENT_NOTES_FROM=utc):
            self.assertEqual(self.notes(), [NOTE_A, None])

    def test_legacy_inspection_without_finalized_at_shows_no_note(self):
        inspection = self.finalized()
        SanitaryInspection.objects.filter(pk=inspection.pk).update(finalized_at=None)
        with self.settings(PORTAL_REQUIREMENT_NOTES_FROM=LONG_AGO):
            self.assertEqual(self.notes(), [None, None])
        self.staff_sees_everything(inspection.pk)

    def test_findings_and_follow_up_never_reach_the_portal_and_shape_is_unchanged(self):
        self.finalized()
        with self.settings(PORTAL_REQUIREMENT_NOTES_FROM=LONG_AGO):
            body = self.portal()
        text = json.dumps(body)
        for private in ('General finding', 'Follow-up: return', 'Bring the permit', 'Nora'):
            self.assertNotIn(private, text)
        for item in body['requirements']:
            self.assertEqual(set(item), OLD_ITEM_KEYS | {'note'})
            self.assertIn(item['submitted'], (True, False, None))
