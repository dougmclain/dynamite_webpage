from decimal import Decimal
from io import StringIO
from unittest import mock

from django.core import mail, signing
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import resolve, reverse

from content_pipeline import leads
from content_pipeline.models import Lead

from . import crm
from .models import QuoteAddOn, QuotePlan, QuoteRequest
from .pitch import MARK, looks_like_pitch
from .proposal_views import PROPOSAL_SALT
from .quotes import build_quote, pricing_payload
from .views import CONTACT_SALT, QUOTE_SALT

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

    def test_quantity_is_read_the_way_the_page_reads_it(self):
        addon = QuoteAddOn.objects.get(slug="board-meeting-attendance")
        self.assertEqual(addon.clamp_quantity(None), addon.default_quantity)   # nothing sent
        for sent, expected in (("6", 6), ("2.0", 2), ("2.9", 2), (" 7 ", 7), (5, 5),
                               ("", 1), ("abc", 1), ("0", 1), ("-3", 1)):
            self.assertEqual(addon.clamp_quantity(sent), expected, repr(sent))
        # "6.0" extra-meeting requests are priced as six, the figure the page showed.
        post = {"addon_board-meeting-attendance": "on", "qty_board-meeting-attendance": "6.0"}
        self.assertEqual(build_quote(self.financial, 44, post)["annual"], Decimal("6300"))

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
        # The link is signed with the time it was made, so read the one that came back
        # instead of signing another.
        self.assertEqual(response.status_code, 302)
        match = resolve(response.url.split("?")[0])
        self.assertEqual(match.view_name, "core:proposal")
        self.assertEqual(signing.loads(match.kwargs["token"], salt=PROPOSAL_SALT), ["service", saved.pk])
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
        self.assertContains(response, "Prepared for Pat Treasurer")
        self.assertContains(response, "$500")
        self.assertContains(response, "$6,300")
        self.assertContains(response, "noindex")

    def test_custom_quote_request_is_saved_without_a_price(self):
        response = self.client.post(reverse("core:quote"), self.valid_post(units="310", plan="full"), follow=True)
        saved = QuoteRequest.objects.get()
        self.assertTrue(saved.is_custom)
        self.assertIsNone(saved.monthly_estimate)
        self.assertContains(response, "Custom price")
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


# --- Leads pipeline in HOA Fiscal (core/crm.py) ------------------------------

LEADS_ON = override_settings(
    LEADS_API_URL="https://hoafiscal.example/api/leads/v1/intake/",
    LEADS_API_KEY="hfl_test-key",
)


class FakeResponse:
    def __init__(self, status_code=201, text='{"created": true}'):
        self.status_code = status_code
        self.text = text


def contact_token(seconds_ago=60):
    import time
    return signing.dumps(time.time() - seconds_ago, salt=CONTACT_SALT)


@override_settings(STORAGES=TEST_STORAGES, QUOTE_NOTIFY_EMAILS=["team@example.com"],
                   TURNSTILE_SECRET_KEY="", TURNSTILE_SITE_KEY="")
class QuoteToCrmTests(TestCase):

    def valid_post(self, **changes):
        data = {
            "plan": "financial", "units": "44", "state": "WA",
            "community_type": "condo", "management_now": "self",
            "name": "Pat Treasurer", "email": "pat@example.com", "phone": "360-555-0100",
            "association_name": "Maple Court Condominium", "notes": "Treasurer is stepping down.",
            "website": "", "started": started_token(),
            "addon_board-meeting-attendance": "on", "qty_board-meeting-attendance": "6",
            "lead_landing": "https://dynamitemanagement.com/hoa-management-company/?utm_source=google&utm_medium=cpc",
            "lead_referrer": "https://www.google.com/",
        }
        data.update(changes)
        return data

    @mock.patch("core.crm.requests.post")
    def test_nothing_is_sent_until_the_connection_is_set_up(self, post):
        response = self.client.post(reverse("core:quote"), self.valid_post())
        self.assertEqual(response.status_code, 302)
        post.assert_not_called()
        self.assertIsNone(QuoteRequest.objects.get().crm_sent_at)

    @LEADS_ON
    @mock.patch("core.crm.requests.post", return_value=FakeResponse())
    def test_a_quote_request_is_filed_in_hoa_fiscal(self, post):
        response = self.client.post(reverse("core:quote"), self.valid_post())
        self.assertEqual(response.status_code, 302)
        saved = QuoteRequest.objects.get()
        self.assertIsNotNone(saved.crm_sent_at)

        post.assert_called_once()
        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://hoafiscal.example/api/leads/v1/intake/")
        self.assertEqual(kwargs["headers"], {"Authorization": "Bearer hfl_test-key"})
        self.assertEqual(kwargs["timeout"], crm.TIMEOUT)
        sent = kwargs["json"]
        self.assertEqual(sent["external_id"], f"quote:{saved.pk}")
        self.assertEqual(sent["source"], "quote")
        self.assertEqual(sent["association_name"], "Maple Court Condominium")
        self.assertEqual((sent["units"], sent["state"]), (44, "WA"))
        self.assertEqual(sent["community_type"], saved.get_community_type_display())
        self.assertEqual(sent["current_management"], saved.get_management_now_display())
        self.assertEqual((sent["contact_name"], sent["contact_email"], sent["contact_phone"]),
                         ("Pat Treasurer", "pat@example.com", "360-555-0100"))
        self.assertEqual(sent["service"], saved.plan_name)
        self.assertEqual((sent["monthly_estimate"], sent["annual_estimate"]), ("500.00", "6300.00"))
        self.assertFalse(sent["is_custom_quote"])
        self.assertEqual(sent["quote_reference"], saved.reference)
        self.assertEqual(sent["quote_lines"], [
            {"name": "Board meeting attendance, online", "quantity": 6, "annual": "300.00",
             "note": "4 included"},
        ])
        self.assertEqual(sent["message"], "Treasurer is stepping down.")
        self.assertEqual(sent["channel"], "paid")
        self.assertEqual(sent["landing_page"], "/hoa-management-company/?utm_source=google&utm_medium=cpc")
        self.assertEqual((sent["utm_source"], sent["utm_medium"]), ("google", "cpc"))
        self.assertEqual(sent["referrer"], "https://www.google.com/")

    @LEADS_ON
    @mock.patch("core.crm.requests.post", return_value=FakeResponse())
    def test_a_custom_quote_is_sent_without_a_price(self, post):
        self.client.post(reverse("core:quote"), self.valid_post(units="310"))
        sent = post.call_args.kwargs["json"]
        self.assertTrue(sent["is_custom_quote"])
        self.assertIsNone(sent["monthly_estimate"])
        self.assertIsNone(sent["annual_estimate"])

    @LEADS_ON
    def test_hoa_fiscal_being_down_never_breaks_the_quote_page(self):
        import requests
        for failure in (mock.patch("core.crm.requests.post", side_effect=requests.ConnectionError("down")),
                        mock.patch("core.crm.requests.post", return_value=FakeResponse(500, "oops")),
                        mock.patch("core.crm.requests.post", return_value=FakeResponse(401, "bad key"))):
            QuoteRequest.objects.all().delete()
            mail.outbox.clear()
            with failure, self.assertLogs("core.crm", level="ERROR"):
                response = self.client.post(reverse("core:quote"), self.valid_post())
            self.assertEqual(response.status_code, 302)
            self.assertEqual(len(mail.outbox), 1)                       # the team was still emailed
            self.assertIsNone(QuoteRequest.objects.get().crm_sent_at)   # and it can be sent again

    @LEADS_ON
    def test_the_key_is_never_logged(self):
        with mock.patch("core.crm.requests.post", return_value=FakeResponse(401, "bad key")), \
                self.assertLogs("core.crm", level="ERROR") as logs:
            self.client.post(reverse("core:quote"), self.valid_post())
        self.assertNotIn("hfl_test-key", "\n".join(logs.output))

    @LEADS_ON
    def test_command_sends_what_did_not_get_through(self):
        with mock.patch("core.crm.requests.post", return_value=FakeResponse(500)), \
                self.assertLogs("core.crm", level="ERROR"):
            self.client.post(reverse("core:quote"), self.valid_post())
            self.client.post(reverse("core:quote"), self.valid_post(association_name="Second HOA"))
        with mock.patch("core.crm.requests.post", return_value=FakeResponse(200)) as post:
            out = StringIO()
            call_command("send_leads_to_crm", stdout=out)
        self.assertEqual(post.call_count, 2)
        self.assertIn("2 sent, 0 failed", out.getvalue())
        self.assertFalse(QuoteRequest.objects.filter(crm_sent_at__isnull=True).exists())
        # Nothing left to send; --all sends everything again.
        with mock.patch("core.crm.requests.post", return_value=FakeResponse(200)) as post:
            call_command("send_leads_to_crm", stdout=StringIO())
            self.assertEqual(post.call_count, 0)
            call_command("send_leads_to_crm", "--all", stdout=StringIO())
            self.assertEqual(post.call_count, 2)

    def test_command_says_so_when_the_connection_is_not_set_up(self):
        with self.assertRaises(CommandError):
            call_command("send_leads_to_crm", stdout=StringIO())

    @LEADS_ON
    def test_command_fails_loudly_when_a_request_does_not_get_through(self):
        with mock.patch("core.crm.requests.post", return_value=FakeResponse()):
            self.client.post(reverse("core:quote"), self.valid_post())
        QuoteRequest.objects.update(crm_sent_at=None)
        with mock.patch("core.crm.requests.post", return_value=FakeResponse(500)), \
                self.assertLogs("core.crm", level="ERROR"), self.assertRaises(CommandError):
            call_command("send_leads_to_crm", stdout=StringIO(), stderr=StringIO())


@override_settings(STORAGES=TEST_STORAGES, TURNSTILE_SECRET_KEY="", TURNSTILE_SITE_KEY="",
                   EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class ContactFormTests(TestCase):

    def valid_post(self, **changes):
        data = {
            "first_name": "Robin", "last_name": "Vale", "email": "robin@example.com",
            "phone": "503-555-0111", "comments": "Do you handle Oregon associations?",
            "website": "", "started": contact_token(),
            "lead_landing": "https://dynamitemanagement.com/", "lead_referrer": "https://chatgpt.com/",
        }
        data.update(changes)
        return data

    def test_page_carries_a_signed_start_time(self):
        response = self.client.get(reverse("core:contact"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="started"')
        started = signing.loads(response.context["started"], salt=CONTACT_SALT)
        self.assertIsInstance(started, float)

    def test_a_message_is_emailed(self):
        response = self.client.post(reverse("core:contact"), self.valid_post())
        self.assertRedirects(response, reverse("core:contact"), fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Robin Vale", mail.outbox[0].subject)

    def test_a_message_sent_within_seconds_or_without_a_start_time_is_rejected(self):
        for started in (contact_token(seconds_ago=0), "", "forged", started_token()):   # last: the quote form's token
            response = self.client.post(reverse("core:contact"), self.valid_post(started=started))
            self.assertEqual(response.status_code, 200, started)
        self.assertEqual(len(mail.outbox), 0)

    @LEADS_ON
    @mock.patch("core.crm.requests.post", return_value=FakeResponse())
    def test_a_message_is_filed_in_hoa_fiscal(self, post):
        self.client.post(reverse("core:contact"), self.valid_post())
        post.assert_called_once()
        sent = post.call_args.kwargs["json"]
        self.assertEqual(sent["source"], "contact")
        self.assertEqual((sent["contact_name"], sent["contact_email"], sent["contact_phone"]),
                         ("Robin Vale", "robin@example.com", "503-555-0111"))
        self.assertEqual(sent["message"], "Do you handle Oregon associations?")
        self.assertEqual(sent["channel"], "ai")
        self.assertNotIn("external_id", sent)

    @LEADS_ON
    @mock.patch("core.crm.requests.post")
    def test_a_rejected_message_is_not_filed(self, post):
        self.client.post(reverse("core:contact"), self.valid_post(started=""))
        self.client.post(reverse("core:contact"), self.valid_post(website="spam"))
        self.client.post(reverse("core:contact"), self.valid_post(email="not an email"))
        post.assert_not_called()

    @LEADS_ON
    def test_hoa_fiscal_being_down_never_breaks_the_contact_form(self):
        import requests
        with mock.patch("core.crm.requests.post", side_effect=requests.Timeout("slow")), \
                self.assertLogs("core.crm", level="ERROR"):
            response = self.client.post(reverse("core:contact"), self.valid_post())
        self.assertRedirects(response, reverse("core:contact"), fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)

    # --- sales pitches are passed on but not counted as leads -------------------------------

    PITCH = ("Hi, I can send 5,000 targeted visitors to your website this month. "
             "Prices start at $49. Reply YES for a free trial.")

    def test_an_inquiry_is_counted_as_a_lead(self):
        self.client.post(reverse("core:contact"), self.valid_post())
        self.assertNotIn(MARK, mail.outbox[0].subject)
        self.assertEqual(Lead.objects.get().form, "contact")
        self.assertEqual(leads.summary(7)["total"], 1)

    def test_a_sales_pitch_is_still_emailed_but_marked_and_not_counted(self):
        response = self.client.post(reverse("core:contact"), self.valid_post(comments=self.PITCH))
        self.assertRedirects(response, reverse("core:contact"), fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)
        self.assertTrue(mail.outbox[0].subject.startswith(MARK + " New Contact Form Submission from Robin Vale"))
        self.assertIn("targeted visitors", mail.outbox[0].body)
        self.assertEqual(Lead.objects.get().form, "contact_pitch")
        week = leads.summary(7)
        self.assertEqual((week["total"], week["set_aside"]), (0, {"contact_pitch": 1}))

    @LEADS_ON
    @mock.patch("core.crm.requests.post", return_value=FakeResponse())
    def test_a_sales_pitch_is_filed_in_hoa_fiscal_with_the_mark(self, post):
        self.client.post(reverse("core:contact"), self.valid_post(comments=self.PITCH))
        post.assert_called_once()
        self.assertTrue(post.call_args.kwargs["json"]["message"].startswith(MARK + " Hi, I can send"))


class PitchRuleTests(SimpleTestCase):
    """core/pitch.py: what reads as someone selling something. All text here is made up."""

    SITE = "www.dynamitemanagement.com"

    def is_pitch(self, message, tracked=True):
        return looks_like_pitch(message, tracked=tracked, site_host=self.SITE)

    def test_pitches(self):
        for message in (
            "I can send 5,000 targeted visitors to your website this month. Prices start at $49.",
            "We sell permanent do-follow backlinks and guest posts on high authority sites. Interested?",
            "Is dynamitemanagement.com showing up on Google Maps? We can fix that this week.",
            "Your business is not being recommended by ChatGPT. Reply YES and I will show you why.",
            "I am looking for an investment opportunity and can offer funding. Send me your pitch deck.",
            "I made a short promo video to advertise your services, see it at https://video.example/v/123",
            "Want more traffic? To stop these messages reply STOP and I will take you off my list.",
            "We make an engaging video to explain what you do. Videos cost just $150, voice-over included.",
            "Get more traffic from our partner sites. Try it free for 7 days, cancel anytime.",
            "We would like to know your product range and commercial terms for potential partners.",
            "Get a free audit of how you rank. Our SEO audit shows what to fix.",
            "Лечение зависимостей в нашей клинике, запись на сайте https://clinic.example/",
        ):
            for tracked in (True, False):
                self.assertTrue(self.is_pitch(message, tracked), message)

    def test_inquiries(self):
        for message in (
            "Do you handle Oregon associations?",
            "Please call me.",
            "We are a 16-home townhome HOA going self-managed and need our 1120-H filed. Can you help?",
            "Our condo board would like a management proposal for 48 units in Vancouver.",
            "I found your website while looking for a new manager for our building.",
            "What do you charge for monthly financial statements and the annual budget?",
            # An association that happens to use a seller's words is still an association.
            "Our HOA board wants a new website and better SEO, plus bookkeeping. See https://ourhoa.example",
            "We need help investing our reserve funds; the board is reviewing the reserve funding plan.",
            "Can you do a free audit of our association books before we sign up?",
            "Nuestra asociación de propietarios necesita ayuda con el presupuesto y la declaración de impuestos.",
        ):
            for tracked in (True, False):
                self.assertFalse(self.is_pitch(message, tracked), message)

    def test_one_sign_only_counts_when_the_form_came_without_tracking(self):
        for message in (
            "Take a look: https://offers.example/now",
            "Xk29fjq8Lmz01pQw7Rt4vB",                               # a script testing the form
            "მინდოდა გამეგო თქვენი ფასი.",                          # not a language our boards write in
        ):
            self.assertFalse(self.is_pitch(message, tracked=True), message)
            self.assertTrue(self.is_pitch(message, tracked=False), message)

    def test_your_website_alone_is_never_enough(self):
        message = "I found your website and would like a call back."
        self.assertFalse(self.is_pitch(message, tracked=True))
        self.assertFalse(self.is_pitch(message, tracked=False))

    def test_naming_this_site_is_one_sign_not_two(self):
        message = "I saw the pricing on https://www.dynamitemanagement.com/pricing/ and want to talk."
        self.assertFalse(self.is_pitch(message, tracked=True))

    def test_an_empty_message_is_not_a_pitch(self):
        self.assertFalse(self.is_pitch("", tracked=False))


def tax_token(seconds_ago=60):
    import time
    from .views import TAX_SALT
    return signing.dumps(time.time() - seconds_ago, salt=TAX_SALT)


@override_settings(STORAGES=TEST_STORAGES, TURNSTILE_SECRET_KEY="", TURNSTILE_SITE_KEY="",
                   QUOTE_NOTIFY_EMAILS=["team@example.com"])
class TaxRequestFormTests(TestCase):

    def valid_post(self, **changes):
        data = {
            "who": "manager", "organization": "Lakeside Community Management", "state": "WI",
            "associations": "170", "units": "", "return_type": "unsure", "year_end": "calendar",
            "behind": "no", "state_return": "1",
            "name": "Jordan Manager", "email": "jordan@example.com", "phone": "608-555-0100",
            "notes": "Mostly 1120-H, a few on 1120.",
            "website": "", "started": tax_token(),
        }
        data.update(changes)
        return data

    def test_page_shows_the_season_and_the_form(self):
        response = self.client.get(reverse("core:hoa_taxes"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="tax-request"')
        self.assertContains(response, 'id="portfolio"')
        self.assertContains(response, "April 15, 2027")
        self.assertContains(response, "$450")
        self.assertContains(response, "Trade HOA Stress for Success")
        self.assertContains(response, "hoataxhelp.com")
        self.assertContains(response, 'name="started"')
        self.assertContains(response, 'id="taxRequestForm"')
        self.assertContains(response, 'id="taxStickyCta"')
        self.assertContains(response, 'id="pricing"')

    def test_a_request_is_saved_emailed_and_counted(self):
        from content_pipeline.models import Lead
        from .models import TaxInquiry
        response = self.client.post(reverse("core:hoa_taxes"), self.valid_post())
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.endswith("?sent=1#tax-request"))
        saved = TaxInquiry.objects.get()
        self.assertEqual(saved.associations, 170)
        self.assertTrue(saved.state_return)
        self.assertEqual(saved.status, "new")
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertIn("TAX RETURN REQUEST T-", message.subject)
        self.assertIn("170 associations", message.subject)
        self.assertEqual(message.reply_to, ["jordan@example.com"])
        self.assertEqual(Lead.objects.filter(form="tax").count(), 1)
        followed = self.client.get(response.url)
        self.assertContains(followed, "Your request is in")
        # Once a request is in, the form gives way to the thank-you note.
        self.assertNotContains(followed, 'id="taxRequestForm"')

    def test_one_association_defaults_and_missing_fields(self):
        from .models import TaxInquiry
        response = self.client.post(reverse("core:hoa_taxes"),
                                    self.valid_post(email="", organization="", who="board", associations=""))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Enter your email address.")
        self.assertContains(response, "Enter the association&#x27;s or company&#x27;s name.")
        self.assertContains(response, 'value="Jordan Manager"')
        self.assertEqual(TaxInquiry.objects.count(), 0)
        self.client.post(reverse("core:hoa_taxes"), self.valid_post(who="board", associations="", units="16"))
        self.assertEqual(TaxInquiry.objects.get().associations, 1)

    def test_bots_are_turned_away(self):
        from .models import TaxInquiry
        self.assertEqual(self.client.post(reverse("core:hoa_taxes"),
                                          self.valid_post(website="spam")).status_code, 400)
        for started in (tax_token(seconds_ago=0), "", "forged", contact_token()):
            self.client.post(reverse("core:hoa_taxes"), self.valid_post(started=started))
        self.assertEqual(TaxInquiry.objects.count(), 0)
        self.assertEqual(len(mail.outbox), 0)

    def test_mail_failure_does_not_lose_the_request(self):
        from .models import TaxInquiry
        with override_settings(EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
                               EMAIL_HOST="127.0.0.1", EMAIL_PORT=1):
            with self.assertLogs("core.views", level="ERROR"):
                response = self.client.post(reverse("core:hoa_taxes"), self.valid_post())
        self.assertEqual(response.status_code, 302)
        self.assertEqual(TaxInquiry.objects.count(), 1)


@override_settings(STORAGES=TEST_STORAGES)
class HoaTaxesPageTests(TestCase):

    def page(self):
        response = self.client.get(reverse("core:hoa_taxes"))
        self.assertEqual(response.status_code, 200)
        return response

    def test_page_targets_hoa_tax_return_searches(self):
        response = self.page()
        self.assertContains(response, "<title>HOA Tax Return Preparation, 2027 Season")
        self.assertContains(response, "Looking for 1120-H software or a preparation tool?")
        self.assertContains(response, "April 15, 2027")

    def test_structured_data_is_valid_and_matches_the_faq(self):
        import json
        import re
        html = self.page().content.decode()
        blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        data = next(json.loads(b) for b in blocks if '"@type": "Service"' in b)
        service, faq = data
        self.assertEqual([o["price"] for o in service["offers"]], ["175", "450", "100"])
        questions = [q["name"] for q in faq["mainEntity"]]
        self.assertEqual(len(questions), 15)
        body = html.split("<body", 1)[1]
        for question in questions:
            self.assertIn(question, body)

    def test_page_says_the_association_signs_and_mails_its_own_return(self):
        response = self.page()
        self.assertNotContains(response, "We file")
        self.assertNotContains(response, "filed copy")
        self.assertContains(response, "the association mails it")
        self.assertContains(response, "$450 per year")


@override_settings(STORAGES=TEST_STORAGES, TURNSTILE_SECRET_KEY="", TURNSTILE_SITE_KEY="")
class SharedLayoutTests(TestCase):
    """Things every page gets from the base template."""

    def test_bot_trap_is_hidden_from_keyboards_and_screen_readers(self):
        for name in ("core:contact", "core:quote", "core:hoa_taxes"):
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertContains(response, 'name="website" value="" autocomplete="off" tabindex="-1"')
                self.assertContains(response, 'z-index: -1;" aria-hidden="true"')

    def test_phone_header_and_menu_button_are_labelled(self):
        response = self.client.get(reverse("core:home"))
        self.assertContains(response, 'aria-label="Call (888) 575-0563"')
        self.assertContains(response, 'aria-label="Open the menu"')


@override_settings(STORAGES=TEST_STORAGES)
class StateTaxPageTests(TestCase):
    """The /hoa-taxes/<state>/ pages built from core/state_taxes.py."""

    def test_every_state_and_dc_has_one_entry(self):
        from .quotes import US_STATES
        from .state_taxes import STATE_TAXES
        codes = [s["code"] for s in STATE_TAXES]
        self.assertEqual(len(codes), 51)
        self.assertEqual(sorted(codes), sorted(code for code, _ in US_STATES))
        self.assertEqual(len({s["slug"] for s in STATE_TAXES}), 51)

    def test_copy_cites_no_statutes(self):
        import re
        from .state_taxes import STATE_TAXES
        for state in STATE_TAXES:
            text = " ".join([state["answer"], state["summary"], state["extra"]]
                            + [when for _, when in state["forms"]])
            with self.subTest(state=state["code"]):
                self.assertNotRegex(text, re.compile(r"\b(IRC|R&TC|RCW|ORS|statute|section \d|§)", re.I))

    def test_every_state_page_renders(self):
        from .state_taxes import STATE_TAXES
        for state in STATE_TAXES:
            with self.subTest(state=state["code"]):
                response = self.client.get(reverse("core:hoa_taxes_state", args=[state["slug"]]))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, f"{state['name']} HOA Tax Returns")
                self.assertContains(response, f"?state={state['code']}")

    def test_unknown_state_is_a_404(self):
        response = self.client.get("/hoa-taxes/atlantis/")
        self.assertEqual(response.status_code, 404)

    def test_state_with_a_return_offers_the_state_price(self):
        response = self.client.get(reverse("core:hoa_taxes_state", args=["arizona"]))
        self.assertContains(response, "Form 120A")
        self.assertContains(response, "the Arizona return for $100")
        self.assertContains(response, "/tax-proposal/?state=AZ")

    def test_state_without_a_return_says_175_is_the_whole_bill(self):
        response = self.client.get(reverse("core:hoa_taxes_state", args=["florida"]))
        self.assertContains(response, "nothing more for Florida")
        self.assertContains(response, "$175 is the whole bill")
        self.assertNotContains(response, "state_return=1")

    def test_structured_data_matches_the_faq(self):
        import json
        import re
        html = self.client.get(reverse("core:hoa_taxes_state", args=["new-york"])).content.decode()
        blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        data = next(json.loads(b) for b in blocks if '"FAQPage"' in b)
        service, faq = data
        self.assertEqual(service["areaServed"]["name"], "New York")
        self.assertEqual([o["price"] for o in service["offers"]], ["175", "100"])
        self.assertEqual(len(faq["mainEntity"]), 4)
        self.assertIn("Form CT-3", faq["mainEntity"][0]["acceptedAnswer"]["text"])

    def test_request_link_preselects_the_state(self):
        response = self.client.get(reverse("core:hoa_taxes") + "?state=AZ&state_return=1")
        self.assertContains(response, '<option value="AZ" selected')
        self.assertContains(response, 'id="taxStateReturn" value="1" checked')

    def test_main_tax_page_links_every_state(self):
        response = self.client.get(reverse("core:hoa_taxes"))
        self.assertContains(response, 'href="/hoa-taxes/north-carolina/"')
        self.assertContains(response, 'href="/hoa-taxes/district-of-columbia/"')

    def test_state_finder_sits_near_the_price(self):
        html = self.client.get(reverse("core:hoa_taxes")).content.decode()
        finder = html.index('id="taxStateFinder"')
        self.assertLess(html.index('class="tax-price-figure"'), finder)
        self.assertLess(finder, html.index("Who this is for"))
        self.assertIn('<option value="texas">Texas</option>', html)
        self.assertIn('href="#state-returns"', html)
        self.assertIn('id="state-returns"', html)

    def test_state_finder_without_javascript_goes_to_the_state_page(self):
        response = self.client.get(reverse("core:hoa_taxes"), {"state_page": "oregon"})
        self.assertRedirects(response, "/hoa-taxes/oregon/")

    def test_state_finder_ignores_an_unknown_state(self):
        response = self.client.get(reverse("core:hoa_taxes"), {"state_page": "atlantis"})
        self.assertEqual(response.status_code, 200)

    def test_state_pages_are_in_the_sitemap(self):
        response = self.client.get("/sitemap.xml")
        self.assertContains(response, "/hoa-taxes/wyoming/")
