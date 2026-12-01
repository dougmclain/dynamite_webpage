from decimal import Decimal

from django.core import mail, signing
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import QuoteAddOn, QuotePlan, QuoteRequest
from .quotes import build_quote, pricing_payload
from .views import QUOTE_SALT

# Plain static storage so pages render in tests without running collectstatic first.
TEST_STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    "blog_images": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
}


def started_token(seconds_ago=60):
    """A form start time far enough back that the 'sent too fast' bot check passes."""
    import time
    return signing.dumps(time.time() - seconds_ago, salt=QUOTE_SALT)


class QuotePricingTests(TestCase):
    """The seed migration loads the price list these tests read."""

    def setUp(self):
        self.financial = QuotePlan.objects.get(slug="financial")
        self.full = QuotePlan.objects.get(slug="full")
        self.software = QuotePlan.objects.get(slug="software")

    def test_financial_bands(self):
        self.assertEqual(build_quote(self.financial, 24, {})["monthly"], Decimal("500"))
        self.assertEqual(build_quote(self.financial, 49, {})["monthly"], Decimal("500"))
        self.assertEqual(build_quote(self.financial, 50, {})["monthly"], Decimal("750"))
        self.assertEqual(build_quote(self.financial, 99, {})["monthly"], Decimal("750"))

    def test_large_association_is_a_custom_quote(self):
        result = build_quote(self.financial, 100, {})
        self.assertTrue(result["is_custom"])
        self.assertIsNone(result["monthly"])
        self.assertIsNone(result["annual"])

    def test_full_management_is_custom_until_bands_are_added(self):
        self.assertTrue(build_quote(self.full, 40, {})["is_custom"])
        self.full.bands.create(min_units=1, max_units=None, monthly_price=Decimal("3200"))
        self.full = QuotePlan.objects.get(slug="full")
        self.assertEqual(build_quote(self.full, 40, {})["monthly"], Decimal("3200"))

    def test_software_bands(self):
        self.assertEqual(build_quote(self.software, 44, {})["monthly"], Decimal("179"))
        self.assertEqual(build_quote(self.software, 60, {})["monthly"], Decimal("369"))
        self.assertEqual(build_quote(self.software, 300, {})["monthly"], Decimal("619"))

    def test_addons_are_added_to_the_year(self):
        post = {
            "addon_member-meetings": "on", "qty_member-meetings": "2",   # 2 x $500
            "addon_forms-1099": "on", "qty_forms-1099": "6",             # $25 + 6 x $5
            "addon_state-tax-return": "on",                              # $100
        }
        result = build_quote(self.financial, 44, post)
        self.assertEqual(result["addons_annual"], Decimal("1155"))
        self.assertEqual(result["annual"], Decimal("500") * 12 + Decimal("1155"))
        self.assertEqual(len(result["addons"]), 3)

    def test_quarterly_board_meetings_are_included(self):
        # One online board meeting per quarter is part of the monthly fee.
        post = {"addon_board-meeting-attendance": "on", "qty_board-meeting-attendance": "4"}
        result = build_quote(self.financial, 44, post)
        self.assertEqual(result["addons_annual"], Decimal("0"))
        self.assertEqual(result["annual"], Decimal("6000"))

    def test_board_meetings_beyond_quarterly_are_150_each(self):
        post = {"addon_board-meeting-attendance": "on", "qty_board-meeting-attendance": "12"}
        result = build_quote(self.financial, 44, post)
        self.assertEqual(result["addons_annual"], Decimal("1200"))      # 8 extra x $150
        self.assertEqual(result["addons"][0]["quantity"], 12)
        self.assertEqual(result["addons"][0]["included"], 4)

    def test_board_meeting_quantity_defaults_to_the_included_four(self):
        result = build_quote(self.full, 44, {"addon_board-meeting-attendance": "on"})
        self.assertEqual(result["addons"][0]["quantity"], 4)
        self.assertEqual(result["addons_annual"], Decimal("0"))

    def test_addons_from_another_plan_are_ignored(self):
        # The $175 federal return is an add-on for software only; it is included in financial.
        result = build_quote(self.financial, 44, {"addon_form-1120h": "on"})
        self.assertEqual(result["addons_annual"], Decimal("0"))
        result = build_quote(self.software, 44, {"addon_form-1120h": "on"})
        self.assertEqual(result["addons_annual"], Decimal("175"))

    def test_owner_paid_fees_never_count(self):
        result = build_quote(self.financial, 44, {"addon_resale-certificate": "on"})
        self.assertEqual(result["addons_annual"], Decimal("0"))

    def test_quantity_is_clamped(self):
        result = build_quote(self.financial, 44, {"addon_member-meetings": "on", "qty_member-meetings": "999"})
        limit = QuoteAddOn.objects.get(slug="member-meetings").max_quantity
        self.assertEqual(result["addons_annual"], Decimal("500") * limit)

    def test_page_payload_lists_only_selectable_addons(self):
        payload = pricing_payload(QuotePlan.objects.filter(active=True).prefetch_related("bands", "addons"))
        self.assertIn("board-meeting-attendance", payload["addons"])
        self.assertEqual(payload["addons"]["board-meeting-attendance"]["included"], 4)
        self.assertNotIn("resale-certificate", payload["addons"])


@override_settings(
    STORAGES=TEST_STORAGES,
    TURNSTILE_SECRET_KEY="",
    TURNSTILE_SITE_KEY="",
    QUOTE_NOTIFY_EMAILS=["team@example.com"],
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class QuotePageTests(TestCase):

    def valid_post(self, **changes):
        data = {
            "plan": "financial", "units": "44", "state": "WA",
            "community_type": "condo", "management_now": "self",
            "name": "Pat Treasurer", "email": "pat@example.com", "phone": "360-555-0100",
            "association_name": "Maple Court Condominium", "notes": "",
            "website": "",                      # honeypot stays empty
            "started": started_token(),
            "addon_board-meeting-attendance": "on", "qty_board-meeting-attendance": "6",
        }
        data.update(changes)
        return data

    def test_page_shows_services_and_prices(self):
        response = self.client.get(reverse("core:quote"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Financial management")
        self.assertContains(response, "Full remote management")
        self.assertContains(response, "quote-pricing")
        self.assertContains(response, "Resale certificate")
        self.assertContains(response, "Board meeting attendance, online")
        self.assertContains(response, "4 included, then $150 each")

    def test_links_can_prefill_the_form(self):
        response = self.client.get(reverse("core:quote"), {"units": "60", "plan": "software", "state": "OR"})
        self.assertContains(response, 'value="60"')
        self.assertContains(response, 'value="software" checked')
        self.assertContains(response, '<option value="OR" selected>')

    def test_sending_saves_the_request_and_emails_the_team(self):
        response = self.client.post(reverse("core:quote"), self.valid_post())
        saved = QuoteRequest.objects.get()
        self.assertRedirects(response, reverse("core:quote_sent", args=[signing.dumps(saved.pk, salt=QUOTE_SALT)]),
                             fetch_redirect_response=False)
        self.assertEqual(saved.monthly_estimate, Decimal("500"))
        self.assertEqual(saved.addons_annual, Decimal("300"))
        self.assertEqual(saved.annual_estimate, Decimal("6300"))
        self.assertEqual(saved.status, "new")
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["team@example.com"])
        self.assertEqual(message.reply_to, ["pat@example.com"])
        self.assertIn("QUOTE REQUEST", message.subject)
        self.assertIn("Maple Court Condominium", message.subject)
        self.assertIn("$500/mo", message.subject)

    def test_the_server_ignores_a_price_sent_by_the_browser(self):
        self.client.post(reverse("core:quote"), self.valid_post(monthly="1", monthly_estimate="1"))
        self.assertEqual(QuoteRequest.objects.get().monthly_estimate, Decimal("500"))

    def test_confirmation_page_shows_the_estimate(self):
        response = self.client.post(reverse("core:quote"), self.valid_post(), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Thank you, Pat")
        self.assertContains(response, "$500")
        self.assertContains(response, "$6,300")
        self.assertContains(response, "noindex")

    def test_custom_quote_request_is_saved_without_a_price(self):
        response = self.client.post(reverse("core:quote"), self.valid_post(units="310", plan="full"), follow=True)
        saved = QuoteRequest.objects.get()
        self.assertTrue(saved.is_custom)
        self.assertIsNone(saved.monthly_estimate)
        self.assertContains(response, "Custom quote")
        self.assertIn("CUSTOM QUOTE", mail.outbox[0].subject)

    def test_missing_details_are_reported_and_nothing_is_saved(self):
        response = self.client.post(reverse("core:quote"), self.valid_post(email="", units=""))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Enter your email address.")
        self.assertContains(response, "Enter the number of units or homes.")
        self.assertContains(response, 'value="Pat Treasurer"')     # what they typed is kept
        self.assertEqual(QuoteRequest.objects.count(), 0)
        self.assertEqual(len(mail.outbox), 0)

    def test_filled_honeypot_is_rejected(self):
        response = self.client.post(reverse("core:quote"), self.valid_post(website="http://spam.example"))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(QuoteRequest.objects.count(), 0)

    def test_form_sent_within_seconds_is_rejected(self):
        response = self.client.post(reverse("core:quote"), self.valid_post(started=started_token(seconds_ago=0)))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(QuoteRequest.objects.count(), 0)

    def test_form_without_a_start_time_is_rejected(self):
        response = self.client.post(reverse("core:quote"), self.valid_post(started="forged"))
        self.assertEqual(QuoteRequest.objects.count(), 0)

    def test_bad_confirmation_link_is_not_found(self):
        response = self.client.get(reverse("core:quote_sent", args=["not-a-real-token"]))
        self.assertEqual(response.status_code, 404)

    def test_mail_failure_does_not_lose_the_request(self):
        with override_settings(EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
                               EMAIL_HOST="127.0.0.1", EMAIL_PORT=1):
            with self.assertLogs("core.views", level="ERROR"):
                response = self.client.post(reverse("core:quote"), self.valid_post())
        self.assertEqual(response.status_code, 302)
        self.assertEqual(QuoteRequest.objects.count(), 1)

    def test_quote_page_is_in_the_sitemap(self):
        response = self.client.get("/sitemap.xml")
        self.assertContains(response, "/quote/")
