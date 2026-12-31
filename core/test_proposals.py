"""Instant proposals: the pricing rules, /tax-proposal/, and the proposal page."""
import time
from datetime import date
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail, signing
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from .models import QuotePlan, QuoteRequest, TaxProposal
from .proposal_views import PROPOSAL_SALT, TAX_PROPOSAL_SALT, proposal_url
from .proposals import build_tax_proposal, due_date, latest_year
from .tests import TEST_STORAGES

TODAY = date(2026, 12, 30)


def priced(state="WA", month=12, filed=2025, extended=False, today=TODAY):
    result = build_tax_proposal(state, month, filed, extended, today)
    return result, [(line["name"], line["amount"]) for line in result["lines"]]


class PricingTests(SimpleTestCase):

    def test_an_association_that_is_current_pays_175(self):
        result, lines = priced("FL")
        self.assertEqual(lines, [("Federal Form 1120-H, 2026", "175")])
        self.assertEqual((result["total"], result["needs_1120"]), ("175", False))

    def test_due_dates(self):
        self.assertEqual(due_date(date(2026, 12, 31)), date(2027, 4, 15))
        self.assertEqual(due_date(date(2026, 12, 31), True), date(2027, 10, 15))
        self.assertEqual(due_date(date(2026, 6, 30)), date(2026, 9, 15))
        self.assertEqual(due_date(date(2026, 9, 30)), date(2027, 1, 15))

    def test_a_year_late_by_less_than_twelve_months_stays_on_1120h(self):
        _, lines = priced(filed=2024)
        self.assertEqual([amount for _, amount in lines], ["175", "175"])

    def test_the_last_day_to_choose_1120h(self):
        _, lines = priced(filed=2023, today=date(2026, 4, 15))
        self.assertIn(("Federal Form 1120-H, 2024", "175"), lines)
        _, lines = priced(filed=2023, today=date(2026, 4, 16))
        self.assertIn(("Federal Form 1120, 2024", "450"), lines)

    def test_an_extension_moves_that_day_six_months(self):
        _, lines = priced(filed=2023, extended=True, today=date(2026, 10, 15))
        self.assertIn(("Federal Form 1120-H, 2024", "175"), lines)

    def test_older_years_go_on_1120_and_add_up(self):
        result, _ = priced(filed=2022)
        self.assertEqual(result["total"], str(175 + 175 + 450 + 450))
        self.assertTrue(result["needs_1120"])

    def test_a_state_that_wants_a_return_every_year_is_in_the_total(self):
        result, lines = priced("IL")
        self.assertEqual(lines[1], ("Illinois return, 2026", "100"))
        self.assertEqual(result["total"], "275")

    def test_a_state_that_wants_one_only_sometimes_is_not(self):
        for code in ("OR", "WI", "NH"):
            result, _ = priced(code)
            self.assertEqual((result["total"], result["state_need"]), ("175", "if_needed"), code)

    def test_never_filed_or_unsure_prices_one_year_and_says_so(self):
        for answer in ("never", "unsure"):
            result, _ = priced(filed=answer)
            self.assertEqual((result["total"], result["more_years"]), ("175", True))

    def test_a_long_gap_is_capped(self):
        result, lines = priced(filed=2010)
        self.assertEqual(len(lines), 6)
        self.assertTrue(result["more_years"])

    def test_latest_year_for_other_year_ends(self):
        self.assertEqual(latest_year(12, date(2026, 8, 1)), 2025)
        self.assertEqual(latest_year(12, date(2026, 10, 15)), 2026)
        self.assertEqual(latest_year(6, TODAY), 2026)
        self.assertEqual(latest_year(3, date(2027, 1, 5)), 2027)


@override_settings(STORAGES=TEST_STORAGES, TURNSTILE_SECRET_KEY="", TURNSTILE_SITE_KEY="", LEADS_API_URL="",
                   LEADS_API_KEY="")
class ProposalPageTests(TestCase):

    def post(self, **changes):
        data = {"association_name": "Maple Court <b>HOA</b>", "state": "IL", "year_end_month": "12",
                "last_filed": "unsure", "extension": "unsure", "name": "Pat Treasurer", "email": "pat@example.com",
                "phone": "", "notes": "Two buildings", "website": "",
                "started": signing.dumps(time.time() - 60, salt=TAX_PROPOSAL_SALT)}
        data.update(changes)
        return self.client.post(reverse("core:tax_proposal"), data)

    def reply(self, record, **data):
        kind = "tax" if isinstance(record, TaxProposal) else "service"
        token = proposal_url(record).rstrip("/").split("/")[-1]
        return self.client.post(reverse("core:proposal_reply", args=[kind, token]), {
            "website": "", "started": signing.dumps(time.time() - 60, salt=PROPOSAL_SALT), **data})

    def test_the_proposal_opens_at_once_and_the_team_hears(self):
        response = self.post()
        record = TaxProposal.objects.get()
        self.assertRedirects(response, proposal_url(record) + "?new=1", fetch_redirect_response=False)
        page = self.client.get(response.url)
        self.assertContains(page, "$275")
        self.assertContains(page, "Illinois return")
        self.assertContains(page, "Pending our review")
        self.assertContains(page, "noindex")
        self.assertNotContains(page, "<b>HOA</b>")
        self.assertIn("TAX PROPOSAL TP-", mail.outbox[0].subject)
        self.assertEqual(mail.outbox[0].reply_to, ["pat@example.com"])

    def test_form_opens_with_the_state_from_a_link(self):
        page = self.client.get(reverse("core:tax_proposal") + "?state=or")
        self.assertContains(page, '<option value="OR" selected>')
        self.assertContains(page, "$450")

    def test_missing_answers_and_bots_make_nothing(self):
        self.assertContains(self.post(last_filed=""), "last year the association filed")
        self.post(started=signing.dumps(time.time(), salt=TAX_PROPOSAL_SALT))
        self.post(website="spam")
        self.assertFalse(TaxProposal.objects.exists())

    def test_opens_are_counted_but_not_ours(self):
        self.post()
        record = TaxProposal.objects.get()
        self.client.get(proposal_url(record))
        self.client.get(proposal_url(record))
        staff = get_user_model().objects.create_user("doug", password="x", is_staff=True)
        self.client.force_login(staff)
        self.client.get(proposal_url(record))
        record.refresh_from_db()
        self.assertEqual(record.view_count, 2)
        self.assertIsNotNone(record.first_viewed_at)

    def test_going_ahead_is_recorded_once(self):
        self.post()
        record = TaxProposal.objects.get()
        for _ in range(2):
            response = self.reply(record, action="accept", accepted_by="Pat Treasurer")
            self.assertEqual(response.status_code, 302)
        record.refresh_from_db()
        self.assertEqual(record.accepted_by, "Pat Treasurer")
        self.assertEqual(len([m for m in mail.outbox if m.subject.startswith("GO AHEAD")]), 1)
        self.assertContains(self.client.get(proposal_url(record)), "You're going ahead", html=False)

    def test_a_question_is_kept_and_emailed(self):
        self.post()
        record = TaxProposal.objects.get()
        self.reply(record, action="ask", question="Do you do 1099s?")
        record.refresh_from_db()
        self.assertEqual(record.questions[0]["text"], "Do you do 1099s?")
        self.assertIn("Do you do 1099s?", mail.outbox[-1].body)

    def test_a_link_opens_only_its_own_proposal(self):
        self.post()
        token = proposal_url(TaxProposal.objects.get()).rstrip("/").split("/")[-1]
        self.assertEqual(self.client.get(reverse("core:proposal", args=["service", token])).status_code, 404)
        self.assertEqual(self.client.get(reverse("core:proposal", args=["tax", token + "x"])).status_code, 404)
        self.assertEqual(self.client.get(reverse("core:proposal", args=["nope", token])).status_code, 404)

    def test_the_lead_goes_to_hoa_fiscal(self):
        with override_settings(LEADS_API_URL="https://x.test/", LEADS_API_KEY="k"), \
                mock.patch("core.crm.requests.post", return_value=mock.Mock(status_code=201)) as sent:
            self.post()
        payload = sent.call_args.kwargs["json"]
        self.assertEqual((payload["service"], payload["annual_estimate"]), ("HOA tax return preparation", "275"))
        self.assertIsNotNone(TaxProposal.objects.get().crm_sent_at)

    def quote(self, **extra):
        plan = QuotePlan.objects.get(slug="financial")
        values = dict(plan=plan, plan_name=plan.name, units=44, state="WA", monthly_estimate=Decimal("500"),
                      annual_estimate=Decimal("6300"), addons_annual=Decimal("300"), name="Pat", email="p@example.com",
                      association_name="Oak HOA", addons=[{
                          "slug": "board", "name": "Board meeting attendance, online", "quantity": 6,
                          "included": 4, "annual": "300", "price_note": ""}])
        values.update(extra)
        return QuoteRequest.objects.create(**values)

    def test_a_management_proposal(self):
        page = self.client.get(proposal_url(self.quote()))
        for text in ("Oak HOA", "$500", "a month", "$6,300", "Board meeting attendance, online x 6",
                     "Onboarding included", "Resale certificate"):
            self.assertContains(page, text)

    def test_a_custom_priced_management_proposal(self):
        page = self.client.get(proposal_url(self.quote(units=180, monthly_estimate=None, annual_estimate=None,
                                                       is_custom=True, addons=[])))
        self.assertContains(page, "Custom price")
        self.assertNotContains(page, "line by line")

    def test_old_confirmation_links_still_work(self):
        from .views import QUOTE_SALT
        quote = self.quote()
        response = self.client.get(reverse("core:quote_sent", args=[signing.dumps(quote.pk, salt=QUOTE_SALT)]))
        self.assertRedirects(response, proposal_url(quote), fetch_redirect_response=False)
