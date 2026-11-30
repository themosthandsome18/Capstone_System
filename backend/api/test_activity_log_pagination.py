"""GET /api/activity-logs/ optional server-side pagination (additive).

With `page` and/or `page_size` the answer is {count, page, page_size, results, totals}: the action filter
is applied on the server, `count` is the filtered total, and `totals` counts create/update/delete over
every log the caller may read (its module scope, ignoring the action filter). Without them the answer is
the old capped list, unchanged. Permissions are unchanged. Real loopback HTTP; synthetic data only.
"""
import json
from datetime import timedelta
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from django.contrib.auth.models import User
from django.core.cache import caches
from django.test import LiveServerTestCase, override_settings
from django.utils import timezone
from rest_framework.authtoken.models import Token

from api.models import (
    ACTION_CREATE, ACTION_DELETE, ACTION_UPDATE, MODULE_SANITATION, MODULE_TOURISM, ROLE_ADMIN,
    ROLE_ESTABLISHMENT, ROLE_SANITATION, ROLE_TOURISM, ROLE_TOURIST, ActivityLog, UserProfile,
)

URL = '/api/activity-logs/'
PAGED_KEYS = {'count', 'page', 'page_size', 'results', 'totals'}


@override_settings(USE_SEED_DATA=False)
class ActivityLogPaginationHTTPTests(LiveServerTestCase):
    host = '127.0.0.1'

    def setUp(self):
        caches['throttle'].clear()
        self.tokens = {}
        for role in (ROLE_ADMIN, ROLE_SANITATION, ROLE_TOURISM, ROLE_TOURIST, ROLE_ESTABLISHMENT):
            user = User.objects.create_user(f'syn_log_{role}')
            UserProfile.objects.update_or_create(user=user, defaults={'role': role})
            self.tokens[role] = Token.objects.create(user=user).key
        actor = User.objects.get(username=f'syn_log_{ROLE_SANITATION}')
        base = timezone.now() - timedelta(days=1)
        # 23 sanitation logs: 12 created, 7 updated, 4 deleted; newest = highest number.
        actions = [ACTION_CREATE] * 12 + [ACTION_UPDATE] * 7 + [ACTION_DELETE] * 4
        for number, action in enumerate(actions, start=1):
            log = ActivityLog.objects.create(user=actor, module=MODULE_SANITATION, action=action,
                                             record_type='Household', record_id=str(number),
                                             record_label=f'San {number:02d}')
            ActivityLog.objects.filter(pk=log.pk).update(created_at=base + timedelta(minutes=number))
        # Two logs with the same time: the higher id comes first.
        for label in ('Tie A', 'Tie B'):
            log = ActivityLog.objects.create(user=actor, module=MODULE_SANITATION, action=ACTION_CREATE,
                                             record_type='Household', record_label=label)
            ActivityLog.objects.filter(pk=log.pk).update(created_at=base)
        for number in range(1, 6):
            ActivityLog.objects.create(user=actor, module=MODULE_TOURISM, action=ACTION_UPDATE,
                                       record_type='Resort', record_label=f'Tour {number}')

    def get(self, query='', role=ROLE_SANITATION):
        request = Request(self.live_server_url + URL + query, method='GET',
                          headers={'Authorization': 'Token ' + self.tokens[role]})
        try:
            response = build_opener(ProxyHandler({})).open(request, timeout=15)
        except HTTPError as error:
            response = error
        with response:
            raw = response.read()
            try:
                return response.status, json.loads(raw)
            except ValueError:
                self.fail(f'{query} -> {response.status}, not JSON: {raw[:200]!r}')

    def labels(self, rows):
        return [row['record_label'] for row in rows]

    # -- the default answer is unchanged ---------------------------------------------------

    def test_without_page_parameters_the_answer_is_the_old_list(self):
        status, data = self.get('?module=sanitation&limit=150')
        self.assertEqual(status, 200)
        self.assertIsInstance(data, list)
        self.assertEqual(len(data), 25)
        self.assertEqual(self.labels(data)[:3], ['San 23', 'San 22', 'San 21'])
        status, data = self.get('?module=sanitation&action=delete')
        self.assertEqual(self.labels(data), ['San 23', 'San 22', 'San 21', 'San 20'])
        status, data = self.get('?limit=3')
        self.assertEqual(len(data), 3)

    # -- paging ------------------------------------------------------------------------------

    def test_pages_count_order_and_totals(self):
        status, data = self.get('?module=sanitation&page=1&page_size=10')
        self.assertEqual(status, 200, data)
        self.assertEqual(set(data), PAGED_KEYS)
        self.assertEqual((data['count'], data['page'], data['page_size']), (25, 1, 10))
        self.assertEqual(self.labels(data['results']), [f'San {n:02d}' for n in range(23, 13, -1)])
        self.assertEqual(data['totals'], {'create': 14, 'update': 7, 'delete': 4})
        status, data = self.get('?module=sanitation&page=2&page_size=10')
        self.assertEqual(self.labels(data['results']), [f'San {n:02d}' for n in range(13, 3, -1)])
        status, data = self.get('?module=sanitation&page=3&page_size=10')
        self.assertEqual(self.labels(data['results']), ['San 03', 'San 02', 'San 01', 'Tie B', 'Tie A'])
        status, data = self.get('?module=sanitation&page=1&page_size=50')
        self.assertEqual(len(data['results']), 25)
        # Rows keep the list shape.
        self.assertEqual(set(data['results'][0]), set(self.get('?limit=1')[1][0]))

    def test_the_action_filter_is_applied_on_the_server_and_totals_stay_whole(self):
        status, data = self.get('?module=sanitation&action=update&page=1&page_size=5')
        self.assertEqual(status, 200, data)
        self.assertEqual(data['count'], 7)
        self.assertEqual(self.labels(data['results']), ['San 19', 'San 18', 'San 17', 'San 16', 'San 15'])
        self.assertEqual(data['totals'], {'create': 14, 'update': 7, 'delete': 4})
        status, data = self.get('?module=sanitation&action=update&page=2&page_size=5')
        self.assertEqual(self.labels(data['results']), ['San 14', 'San 13'])

    def test_page_size_alone_means_page_one_and_limit_is_ignored(self):
        status, data = self.get('?module=sanitation&page_size=25&limit=3')
        self.assertEqual(status, 200, data)
        self.assertEqual((data['page'], len(data['results'])), (1, 25))
        status, data = self.get('?module=sanitation&page=2')
        self.assertEqual((data['page'], data['page_size'], len(data['results'])), (2, 10, 10))

    def test_a_page_past_the_end_is_empty_not_an_error(self):
        status, data = self.get('?module=sanitation&page=9&page_size=10')
        self.assertEqual(status, 200, data)
        self.assertEqual((data['count'], data['results']), (25, []))
        status, data = self.get('?module=sanitation&action=delete&page=1&page_size=10')
        self.assertEqual(data['count'], 4)
        ActivityLog.objects.all().delete()
        status, data = self.get('?page=1&page_size=10')
        self.assertEqual((data['count'], data['results'], data['totals']),
                         (0, [], {'create': 0, 'update': 0, 'delete': 0}))

    def test_invalid_page_or_page_size_is_400(self):
        for query in ('page=0', 'page=-1', 'page=abc', 'page=1.5', 'page=', 'page_size=0', 'page_size=101',
                      'page_size=abc', 'page_size=', 'page=1&page_size=-5', 'page=99999999999999999999'):
            with self.subTest(query=query):
                status, data = self.get('?' + query)
                self.assertEqual(status, 400, data)
                self.assertIsInstance(data, dict)
                self.assertNotIn('results', data)

    # -- permissions unchanged ---------------------------------------------------------------

    def test_permissions_are_unchanged_with_paging(self):
        for role in (ROLE_TOURIST, ROLE_ESTABLISHMENT):
            with self.subTest(role=role):
                status, data = self.get('?page=1&page_size=10', role=role)
                self.assertEqual(status, 403)
                self.assertEqual(set(data), {'detail'})
        status, data = self.get('?page=1&page_size=50', role=ROLE_TOURISM)
        self.assertEqual((status, data['count'], data['totals']), (200, 5, {'create': 0, 'update': 5, 'delete': 0}))
        self.assertTrue(all(label.startswith('Tour') for label in self.labels(data['results'])))
        # Sanitation staff never see tourism logs, even when they ask for them.
        status, data = self.get('?module=tourism&page=1&page_size=50', role=ROLE_SANITATION)
        self.assertEqual((status, data['count'], data['results']), (200, 0, []))
        status, data = self.get('?page=1&page_size=50', role=ROLE_SANITATION)
        self.assertEqual(data['count'], 25)
        status, data = self.get('?page=1&page_size=50', role=ROLE_ADMIN)
        self.assertEqual((data['count'], data['totals']), (30, {'create': 14, 'update': 12, 'delete': 4}))
        status, data = self.get('?module=sanitation&page=1&page_size=50', role=ROLE_ADMIN)
        self.assertEqual(data['count'], 25)
