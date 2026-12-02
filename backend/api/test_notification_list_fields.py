"""N2 (additive): every item of GET /api/notifications/ (and the mark-read answer) also carries
related_model and related_object_id, so the web bell can choose the icon and the link without reading
the title. Every key the clients read before is still there with the same value. Real loopback HTTP,
synthetic data only.
"""
import json
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from django.contrib.auth.models import User
from django.core.cache import caches
from django.test import LiveServerTestCase, override_settings
from rest_framework.authtoken.models import Token

from api.models import Barangay, Notification, SanitaryBusinessType, UserProfile
from api.services.notifications import notify_staff_users

OLD_KEYS = {"id", "title", "message", "notification_type", "severity", "module", "is_read", "read_at",
            "action_url", "created_at"}
NEW_KEYS = {"related_model", "related_object_id"}


@override_settings(USE_SEED_DATA=False)
class NotificationListFieldsHTTPTests(LiveServerTestCase):
    host = "127.0.0.1"

    def setUp(self):
        caches["throttle"].clear()
        Barangay.objects.get_or_create(name="Daungan")
        self.kind = SanitaryBusinessType.objects.create(name="Synthetic list type", inspection_frequency="Annual")
        self.tokens = {}
        for name, role, kind in (("admin", "admin", ""), ("office", "sanitation", "office"), ("tourism", "tourism", "")):
            user = User.objects.create_user(f"syn_list_{name}", first_name=name.title(), last_name="Synthetic")
            UserProfile.objects.update_or_create(user=user, defaults={"role": role, "sanitation_account_type": kind})
            self.tokens[name] = Token.objects.create(user=user).key

    def http(self, method, path, body=None, user=None):
        headers = {"Content-Type": "application/json"}
        if user:
            headers["Authorization"] = "Token " + self.tokens[user]
        request = Request(self.live_server_url + path, method=method, headers=headers,
                          data=None if body is None else json.dumps(body).encode())
        try:
            response = build_opener(ProxyHandler({})).open(request, timeout=15)
        except HTTPError as error:
            response = error
        with response:
            raw = response.read()
            return response.status, (json.loads(raw) if raw else None)

    def test_items_carry_related_model_and_id_and_keep_every_old_key(self):
        status, body = self.http("POST", "/api/sanitation/establishments/", {
            "business_name": "Synthetic List Cafe", "owner_name": "Owner", "business_type": self.kind.pk,
            "address": "Synthetic", "barangay": "Daungan"}, user="admin")
        self.assertEqual(status, 201, body)
        establishment_id = body["id"]
        status, body = self.http("GET", "/api/notifications/?module=sanitation&limit=30", user="office")
        self.assertEqual(status, 200, body)
        [item] = body["results"]
        self.assertEqual(set(item), OLD_KEYS | NEW_KEYS)
        stored = Notification.objects.get(pk=item["id"])
        for key in OLD_KEYS - {"read_at", "created_at"}:
            self.assertEqual(item[key], getattr(stored, key), key)
        self.assertEqual((item["related_model"], item["related_object_id"]),
                         ("SanitaryEstablishment", str(establishment_id)))
        self.assertEqual(set(body), {"unread_count", "results", "module_unread_count"})

        status, read = self.http("PATCH", f"/api/notifications/{item['id']}/read/", user="office")
        self.assertEqual(status, 200, read)
        self.assertEqual(set(read), OLD_KEYS | NEW_KEYS)
        self.assertEqual((read["is_read"], read["related_model"]), (True, "SanitaryEstablishment"))

    def test_the_tourism_list_shape_is_the_same_plus_the_two_keys(self):
        notify_staff_users(title="New tourist registration", message="A visit was registered (survey S-1).",
                           notification_type="new_registration", severity="info", module="tourism",
                           related_model="TouristRecord", related_object_id="S-1",
                           action_url="/tourist-data?openSurveyId=S-1", roles=("admin", "tourism"))
        status, body = self.http("GET", "/api/notifications/?module=tourism&limit=30", user="tourism")
        self.assertEqual(status, 200, body)
        [item] = body["results"]
        self.assertEqual(set(item), OLD_KEYS | NEW_KEYS)
        self.assertEqual((item["title"], item["action_url"], item["related_object_id"]),
                         ("New tourist registration", "/tourist-data?openSurveyId=S-1", "S-1"))
        self.assertEqual(self.http("GET", "/api/notifications/?module=tourism", user="office")[0], 403)
