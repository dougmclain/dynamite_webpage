"""Lead tracking: where a form's visitor came from, and what counts as a lead.

This file is the same on all three sites (hoameeting.com, hoafiscal.com, dynamitemanagement.com),
like content_pipeline/leads.py itself.
"""
import datetime as dt
import importlib

from django.apps import apps
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from content_pipeline import leads
from content_pipeline.management.commands import send_pipeline_report as cmd
from content_pipeline.models import Lead

tidy_migration = importlib.import_module("content_pipeline.migrations.0006_lead_paths_only")


@override_settings(ALLOWED_HOSTS=["*"])
class LeadTrackingTests(TestCase):
    def _post(self, landing="", referrer="", form_page="", host="www.hoafiscal.com"):
        extra = {"HTTP_HOST": host}
        if form_page:
            extra["HTTP_REFERER"] = form_page
        return RequestFactory().post("/contact/", {"lead_landing": landing, "lead_referrer": referrer}, **extra)

    # --- which channel a visit is filed under -------------------------------------------------

    def test_an_ai_assistant_tag_counts_even_without_a_referrer(self):
        # ChatGPT opens links with no referrer but adds utm_source=chatgpt.com.
        landing = "https://www.hoafiscal.com/blog/reserve-study/?utm_source=chatgpt.com"
        self.assertEqual(leads.classify("", landing, "www.hoafiscal.com"), "ai")
        self.assertEqual(leads.classify("https://www.hoafiscal.com/pricing/", landing, "hoafiscal.com"), "ai")
        self.assertEqual(leads.classify("https://chatgpt.com/", "https://www.hoafiscal.com/", "hoafiscal.com"), "ai")
        self.assertEqual(leads.classify("", "https://www.hoafiscal.com/?utm_source=perplexity", "hoafiscal.com"), "ai")

    def test_a_link_from_one_of_our_other_sites_counts_by_its_tag(self):
        landing = "https://www.hoafiscal.com/signup/elections/?utm_source=hoameeting&utm_medium=referral"
        self.assertEqual(leads.classify("", landing, "www.hoafiscal.com"), "our_sites")
        self.assertEqual(leads.classify("https://www.hoameeting.com/x/", "https://www.hoafiscal.com/", "hoafiscal.com"),
                         "our_sites")
        # A site's own tag on its own pages is not another site.
        self.assertEqual(leads.classify("", "https://www.hoameeting.com/?utm_source=hoameeting", "hoameeting.com"),
                         "direct")

    def test_the_other_channels_are_unchanged(self):
        site = "https://www.hoafiscal.com/"
        self.assertEqual(leads.classify("", site, "hoafiscal.com"), "direct")
        self.assertEqual(leads.classify("https://www.google.com/", site, "hoafiscal.com"), "search")
        self.assertEqual(leads.classify("https://example.org/links/", site, "hoafiscal.com"), "referral")
        self.assertEqual(leads.classify("", site + "?gclid=abc", "hoafiscal.com"), "paid")
        self.assertEqual(leads.classify("https://www.google.com/", site + "?utm_medium=cpc", "hoafiscal.com"), "paid")

    # --- what is stored -----------------------------------------------------------------------

    def test_only_the_path_of_a_page_is_stored(self):
        # The hand-off link from hoameeting carries a sign-in token; a referrer can carry an email.
        request = self._post(
            landing="https://www.hoafiscal.com/signup/elections/?t=SIGNED-TOKEN&utm_source=hoameeting"
                    "&utm_medium=referral&utm_campaign=online-voting",
            referrer="https://mail.example.com/inbox?user=someone%40example.com#top",
            form_page="https://www.hoafiscal.com/signup/elections/?t=SIGNED-TOKEN",
        )
        lead = Lead.objects.get(pk=leads.record_lead(request, "elections_signup"))
        self.assertEqual(lead.landing_page, "/signup/elections/")
        self.assertEqual(lead.form_page, "/signup/elections/")
        self.assertEqual(lead.referrer, "https://mail.example.com/inbox")
        self.assertEqual((lead.utm_source, lead.utm_medium, lead.utm_campaign),
                         ("hoameeting", "referral", "online-voting"))
        stored = " ".join(str(v) for v in Lead.objects.values().get(pk=lead.pk).values())
        self.assertNotIn("SIGNED-TOKEN", stored)
        self.assertNotIn("someone", stored)

    def test_a_secret_in_the_path_is_not_stored(self):
        # A signed link, a saved item's id, a reset key and an email address can all sit in a path.
        signed = "eyJzYXZlIjoxLCJlbWFpbCI6ImJvYXJkQGV4YW1wbGUuY29tIn0:1vAbCd:Zm9vYmFyYmF6cXV4"
        request = self._post(
            landing=f"https://www.hoameeting.com/hoa-compliance-checklist/account/{signed}/",
            referrer="https://user:pw@mail.example.com/u/someone%40example.com/inbox",
            form_page="https://www.hoameeting.com/hoa-compliance-checklist/saved/"
                      "0b9823fe-27e9-4abb-9c2c-59026b94502b/",
        )
        lead = Lead.objects.get(pk=leads.record_lead(request, "checklist_signup"))
        self.assertEqual(lead.landing_page, "/hoa-compliance-checklist/account/*/")
        self.assertEqual(lead.form_page, "/hoa-compliance-checklist/saved/*/")
        self.assertEqual(lead.referrer, "https://mail.example.com/u/*/inbox")
        self.assertEqual(leads._path("/reset/MQ/c8x-0123456789abcdef0123456789abcdef/"), "/reset/MQ/*/")
        self.assertEqual(leads._path("/activate/abc%3A1vAbCd%3Axyz/"), "/activate/*/")

    def test_ordinary_pages_are_stored_as_they_are(self):
        for path in ("/", "/register/", "/blog/how-to-run-an-hoa-budget-ratification-vote-online/",
                     "/blog/ars-33-1813-open-meeting-notice-requirements/", "/locations/city/vancouver/wa/",
                     "/associations/1234/meetings/2026/", "/hoa-taxes/"):
            self.assertEqual(leads._path("https://www.example.com" + path + "?x=1"), path)

    def test_a_view_can_name_the_channel(self):
        request = self._post(landing="https://www.hoafiscal.com/signup/elections/")
        lead = Lead.objects.get(pk=leads.record_lead(request, "elections_signup", channel="our_sites"))
        self.assertEqual(lead.channel, "our_sites")
        # A channel the tracker does not know falls back to the guess.
        lead = Lead.objects.get(pk=leads.record_lead(request, "contact", channel="made-up"))
        self.assertEqual(lead.channel, "direct")

    def test_a_form_without_tracking_is_still_recorded(self):
        lead = Lead.objects.get(pk=leads.record_lead(self._post(), "contact"))
        self.assertEqual((lead.channel, lead.landing_page, lead.referrer), ("direct", "", ""))

    # --- what counts as a lead ----------------------------------------------------------------

    def _make(self, form, n=1, **fields):
        for _ in range(n):
            Lead.objects.create(form=form, **fields)

    def test_pitches_and_unconfirmed_sign_ups_are_counted_apart(self):
        self._make("contact", 2, channel="search", landing_page="/pricing/")
        self._make("signup", 1, landing_page="/")
        self._make("contact_pitch", 3)
        self._make("signup_started", 4, landing_page="/register/")

        week = leads.summary(7)
        self.assertEqual(week["total"], 3)
        self.assertEqual(week["by_form"], {"contact": 2, "signup": 1})
        self.assertEqual(week["by_channel"], {"search": 2, "direct": 1})
        self.assertEqual(sorted(week["top_landing_pages"]), [["/", 1], ["/pricing/", 2]])
        self.assertEqual(week["set_aside"], {"contact_pitch": 3, "signup_started": 4})
        self.assertEqual(cmd._lead_weeks(), {"this_week": 3, "week_before": 0})

    def test_the_weekly_email_says_what_was_not_counted(self):
        status = {"leads": {"last_7_days": {"total": 2, "by_form": {"signup": 2}, "by_channel": {"search": 2},
                                            "top_landing_pages": [["/", 2]],
                                            "set_aside": {"contact_pitch": 1, "signup_started": 82}},
                            "last_28_days": {"total": 9}}}
        digest = cmd.build_digest("example.com", {"status": status, "queue": {}, "search_snapshots": []},
                                  {"this_week": 2, "week_before": 3})
        self.assertTrue(digest["headline"].startswith("2 leads this week"))
        line = "Not counted as leads: 82 sign-ups not confirmed, 1 sales pitch."
        self.assertIn(line, cmd._summary_lines(digest))
        self.assertIn("82 sign-ups not confirmed, 1 sales pitch.", cmd._render_html(digest))

    def test_a_week_with_nothing_set_aside_says_nothing_about_it(self):
        status = {"leads": {"last_7_days": {"total": 1, "by_form": {"contact": 1}, "by_channel": {"search": 1},
                                            "top_landing_pages": [["/", 1]]},
                            "last_28_days": {"total": 4}}}
        digest = cmd.build_digest("example.com", {"status": status, "queue": {}, "search_snapshots": []})
        self.assertFalse(any("Not counted" in line for line in cmd._summary_lines(digest)))
        self.assertNotIn("Not counted as leads", cmd._render_html(digest))

    # --- rows recorded before this change -------------------------------------------------------

    def test_stored_query_strings_and_secrets_are_removed_and_ai_visits_refiled(self):
        token_row = Lead.objects.create(
            form="elections_signup", landing_page="/signup/elections/?t=SIGNED-TOKEN&utm_source=hoameeting",
            form_page="/signup/elections/?t=SIGNED-TOKEN", referrer="https://www.hoameeting.com/vote/?x=1#top",
            utm_source="hoameeting")
        ai_row = Lead.objects.create(form="contact", channel="direct", landing_page="/blog/x/",
                                     utm_source="chatgpt.com")
        plain = Lead.objects.create(form="contact", channel="direct", landing_page="/pricing/",
                                    referrer="https://www.google.com/", utm_source="newsletter")
        signed = Lead.objects.create(
            form="checklist_signup", landing_page="/hoa-compliance-checklist/account/eyJlbWFpbCI6ImIifQ:1vAbCd:c2ln/",
            form_page="/hoa-compliance-checklist/saved/0b9823fe-27e9-4abb-9c2c-59026b94502b/?x=1",
            referrer="https://mail.example.com/u/someone%40example.com/inbox")
        when = timezone.now() - dt.timedelta(days=20)
        Lead.objects.update(created=when)

        tidy_migration.tidy(apps, None)

        signed.refresh_from_db()
        self.assertEqual(signed.landing_page, "/hoa-compliance-checklist/account/*/")
        self.assertEqual(signed.form_page, "/hoa-compliance-checklist/saved/*/")
        self.assertEqual(signed.referrer, "https://mail.example.com/u/*/inbox")
        self.assertEqual(signed.created, when)

        token_row.refresh_from_db()
        self.assertEqual(token_row.landing_page, "/signup/elections/")
        self.assertEqual(token_row.form_page, "/signup/elections/")
        self.assertEqual(token_row.referrer, "https://www.hoameeting.com/vote/")
        self.assertEqual(token_row.utm_source, "hoameeting")
        self.assertEqual(token_row.created, when)
        ai_row.refresh_from_db()
        self.assertEqual(ai_row.channel, "ai")
        plain.refresh_from_db()
        self.assertEqual((plain.channel, plain.landing_page, plain.referrer),
                         ("direct", "/pricing/", "https://www.google.com/"))
