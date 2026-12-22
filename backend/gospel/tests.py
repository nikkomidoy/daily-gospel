from datetime import date, timedelta
from unittest.mock import Mock, patch

import requests
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from .models import Delivery, Destination, Message
from .readings import (
    QUESTION_BLANK,
    REFLECTION_BLANK,
    ReadingError,
    fetch_reading,
    prepare_week,
    week_dates,
)
from .sending import SendError, split_text

MONDAY = date(2026, 12, 21)
FEED = {
    "reading_lt": 'Holy Gospel of Jesus Christ according to Saint Luke <font dir="ltr">1,39-45.56.</font>',
    "reading": "Mary set out<br />\nto Elizabeth&#039;s house.\n<br /><br />\n<br />Copyright © CCD"
    '<br />To receive the Gospel: <a href="https://dailygospel.org">x</a>',
    "liturgic_t": "Readings for 21 December",
}
META = {"WHATSAPP_PHONE_NUMBER_ID": "1", "WHATSAPP_ACCESS_TOKEN": "t"}


def feed(url, params, timeout):
    return Mock(text=FEED[params["type"]])


class ReadingTests(TestCase):
    @patch("gospel.readings.requests.get", side_effect=feed)
    def test_draft_order(self, _):
        prepare_week(MONDAY)
        self.assertEqual(
            Message.objects.get(date=MONDAY).body.split("\n\n"),
            [
                QUESTION_BLANK,
                "This is our reflection for today",
                "Holy Gospel of Jesus Christ according to Saint Luke 1:39-45, 56",
                "Mary set out\nto Elizabeth's house.",
                REFLECTION_BLANK,
                "Copyright © CCD\nSource: dailygospel.org",
            ],
        )

    @patch("gospel.readings.requests.get", side_effect=feed)
    def test_parses_feed(self, _):
        reading = fetch_reading(MONDAY)
        self.assertEqual(reading.reference, "Luke 1:39-45, 56")
        self.assertEqual(reading.text, "Mary set out\nto Elizabeth's house.")
        self.assertEqual(reading.copyright, "Copyright © CCD")
        self.assertEqual(reading.day_name, "")

    @patch("gospel.readings.requests.get")
    def test_error_page_with_status_200_is_an_error(self, get):
        get.return_value = Mock(text="<html>Must be less than 30 days from today</html>")
        with self.assertRaisesMessage(ReadingError, "30 days"):
            fetch_reading(MONDAY)

    def test_week_runs_monday_to_sunday(self):
        self.assertEqual(week_dates(date(2026, 12, 27))[0], MONDAY)
        self.assertEqual(week_dates(MONDAY)[-1], date(2026, 12, 27))

    @patch("gospel.readings.requests.get", side_effect=feed)
    def test_preparing_again_keeps_edits(self, _):
        self.assertEqual(prepare_week(MONDAY), {})
        Message.objects.filter(date=MONDAY).update(body="edited")
        prepare_week(MONDAY)
        self.assertEqual(Message.objects.count(), 7)
        self.assertEqual(Message.objects.get(date=MONDAY).body, "edited")

    def test_one_bad_day_does_not_stop_the_others(self):
        def flaky(url, params, timeout):
            if params["date"] == "20261223":
                raise requests.ConnectionError
            return feed(url, params, timeout)

        with patch("gospel.readings.requests.get", side_effect=flaky):
            errors = prepare_week(MONDAY)
        self.assertEqual(list(errors), [date(2026, 12, 23)])
        self.assertEqual(Message.objects.count(), 6)


class SplitTests(TestCase):
    def test_parts_fit_and_lose_nothing(self):
        text = "\n\n".join("word " * 50 for _ in range(20)).strip()
        parts = split_text(text, 300)
        self.assertTrue(all(0 < len(p) <= 300 for p in parts))
        self.assertEqual(" ".join(parts).split(), text.split())

    def test_unbroken_text(self):
        self.assertEqual([len(p) for p in split_text("x" * 25, 10)], [10, 10, 5])


class ApiTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("ana", password="pw-for-tests")
        self.client.force_login(self.user)
        self.message = Message.objects.create(kind="gospel", date=MONDAY, title="T", body="Hello")
        self.api_chat = Destination.objects.create(
            name="Ben", channel="whatsapp", kind="personal", mode="api", address="15550100123"
        )
        self.group = Destination.objects.create(name="Parish", channel="whatsapp", kind="group")

    def post(self, path, data=None):
        return self.client.post(f"/api/{path}", data or {}, content_type="application/json")

    def approve(self):
        return self.post(f"messages/{self.message.pk}/approve", {"body": "Hello"})

    def send(self, destination):
        return self.post(f"messages/{self.message.pk}/send", {"destination": destination.pk})

    def test_everything_needs_a_login(self):
        self.client.logout()
        for path in ("messages", "destinations", "week?start=2026-12-21", "whatsapp-groups"):
            self.assertEqual(self.client.get(f"/api/{path}").status_code, 403)
        self.assertEqual(self.approve().status_code, 403)

    def test_login_checks_csrf_and_is_throttled(self):
        cache.clear()
        strict = Client(enforce_csrf_checks=True)
        self.assertEqual(strict.post("/api/login", {}).status_code, 403)
        codes = [self.post("login", {"username": "ana", "password": "no"}) for _ in range(11)]
        self.assertEqual([c.status_code for c in codes], [400] * 10 + [429])
        cache.clear()

    @patch("gospel.sending.requests.post")
    def test_drafts_cannot_be_sent(self, post):
        self.assertEqual(self.send(self.api_chat).status_code, 409)
        post.assert_not_called()

    def test_approval_must_match_the_current_text(self):
        response = self.post(f"messages/{self.message.pk}/approve", {"body": "older text"})
        self.assertEqual(response.status_code, 409)

    def test_blanks_must_be_filled_in_before_approval(self):
        for blank in (QUESTION_BLANK, REFLECTION_BLANK):
            Message.objects.update(body=blank)
            response = self.post(f"messages/{self.message.pk}/approve", {"body": blank})
            self.assertEqual(response.status_code, 409)
            self.assertIn("[brackets]", response.json()["detail"])

    def test_editing_withdraws_approval(self):
        self.assertEqual(self.approve().json()["approved_by"], "ana")
        url = f"/api/messages/{self.message.pk}"
        response = self.client.patch(url, {"body": "New"}, content_type="application/json")
        self.assertEqual(response.json()["status"], "draft")

    @override_settings(**META)
    @patch("gospel.sending.requests.post")
    def test_api_send_happens_once_then_locks_the_text(self, post):
        self.approve()
        self.assertEqual(self.send(self.api_chat).json()["deliveries"][0]["status"], "sent")
        self.send(self.api_chat)
        self.assertEqual(post.call_count, 1)
        url = f"/api/messages/{self.message.pk}"
        edit = self.client.patch(url, {"body": "New"}, content_type="application/json")
        self.assertEqual(edit.status_code, 409)
        self.assertEqual(self.client.delete(url).status_code, 409)

    @override_settings(**META)
    def test_retry_resumes_after_the_last_part_that_worked(self):
        Message.objects.update(body="a" * 4096 + "b" * 10, status="approved")
        with patch("gospel.sending._post_part", side_effect=[None, SendError("down")]):
            failed = self.send(self.api_chat).json()["deliveries"][0]
        self.assertEqual((failed["status"], failed["error"]), ("failed", "down"))
        with patch("gospel.sending._post_part") as part:
            self.send(self.api_chat)
        part.assert_called_once_with(self.api_chat, "b" * 10)

    @patch("gospel.sending._post_part")
    def test_a_send_in_progress_is_not_repeated_until_it_goes_stale(self, part):
        self.approve()
        d = Delivery.objects.create(
            message=self.message, destination=self.api_chat, status="sending"
        )
        self.send(self.api_chat)
        part.assert_not_called()
        Delivery.objects.filter(pk=d.pk).update(updated_at=timezone.now() - timedelta(minutes=3))
        self.send(self.api_chat)
        part.assert_called_once()

    def test_missing_credentials_are_reported(self):
        self.approve()
        self.assertIn("not set up", self.send(self.api_chat).json()["deliveries"][0]["error"])

    def test_share_waits_for_the_user_to_confirm(self):
        self.approve()
        delivery = self.send(self.group).json()["deliveries"][0]
        self.assertEqual(delivery["status"], "pending")
        self.assertEqual(delivery["share_url"], "https://wa.me/?text=Hello")
        done = self.post(f"deliveries/{delivery['id']}/mark-sent").json()["deliveries"][0]
        self.assertEqual((done["status"], done["share_url"]), ("sent", None))

    def test_destination_rules(self):
        def create(**data):
            return self.post("destinations", {"name": "X", "mode": "share", "address": "", **data})

        phone = create(channel="whatsapp", kind="personal", address="+1 (555) 010-0123")
        self.assertEqual(phone.json()["address"], "15550100123")
        bad = [
            {"channel": "whatsapp", "kind": "personal", "address": "call me"},
            {"channel": "facebook", "kind": "group", "mode": "api", "address": "123"},
            {"channel": "facebook", "kind": "group", "address": "javascript:alert(1)"},
            {"channel": "facebook", "kind": "group", "address": "https://facebook.com.evil.io/t"},
        ]
        for data in bad:
            self.assertEqual(create(**data).status_code, 400, data)

    @override_settings(**META)
    @patch("gospel.sending.requests.get")
    def test_whatsapp_groups_follow_every_page(self, get):
        def page(groups, after=None):
            paging = {"cursors": {"after": after}, "next": "https://x"} if after else {}
            return Mock(ok=True, json=lambda: {"data": {"groups": groups}, "paging": paging})

        get.side_effect = [
            page([{"id": "g1", "subject": "Parish"}], after="c1"),
            page([{"id": "g2", "subject": "Choir", "created_at": "1"}]),
        ]
        response = self.client.get("/api/whatsapp-groups")
        self.assertEqual(response.json()["groups"],
                         [{"id": "g1", "subject": "Parish"}, {"id": "g2", "subject": "Choir"}])  # fmt: skip
        self.assertEqual(get.call_args.kwargs["params"], {"limit": 1024, "after": "c1"})

    @patch("gospel.sending.requests.get")
    def test_whatsapp_groups_report_problems(self, get):
        self.assertIn("not set up", self.client.get("/api/whatsapp-groups").json()["detail"])
        with override_settings(**META):
            get.return_value = Mock(ok=False, status_code=400, json=lambda: {"error": {"message": "No OBA"}})
            response = self.client.get("/api/whatsapp-groups")
        self.assertEqual((response.status_code, response.json()["detail"]),
                         (502, "Meta would not list the groups: No OBA"))  # fmt: skip

    def test_removed_destination_keeps_history(self):
        Delivery.objects.create(message=self.message, destination=self.group, status="sent")
        self.assertEqual(self.client.delete(f"/api/destinations/{self.group.pk}").status_code, 204)
        self.assertEqual(Delivery.objects.count(), 1)
        self.assertEqual(self.send(self.group).status_code, 400)


class HealthTests(TestCase):
    def test_probes_ignore_the_host_header(self):
        for path in ("/healthz", "/readyz"):
            self.assertEqual(self.client.get(path, headers={"host": "10.0.0.9"}).status_code, 200)
