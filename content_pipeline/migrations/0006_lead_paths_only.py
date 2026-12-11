"""Tidy the lead rows recorded before December 2026.

* Pages were stored with their query string. A query string can carry a sign-in token or an
  email address, so only the path is kept from now on (content_pipeline/leads.py) and the
  query strings already stored are removed here. The campaign tags they held are untouched:
  those have always been stored in utm_source / utm_medium / utm_campaign.
* A visit that an AI assistant tagged (utm_source=chatgpt.com) but sent without a referrer was
  filed as "direct". Those rows move to "ai", where new ones now go.

Going back does nothing: the removed query strings are not kept anywhere.
"""
from django.db import migrations
from django.db.models import Q

AI_HOSTS = ("chatgpt.com", "chat.openai.com", "perplexity.ai", "claude.ai", "gemini.google.com",
            "copilot.microsoft.com", "you.com", "phind.com")
AI_SOURCES = ("chatgpt", "openai", "perplexity", "claude", "gemini", "copilot")


def _without_query(value):
    return (value or "").split("?", 1)[0].split("#", 1)[0]


def _is_ai(source):
    source = (source or "").strip().lower().removeprefix("www.")
    return source in AI_SOURCES or any(source == h or source.endswith("." + h) for h in AI_HOSTS)


def tidy(apps, schema_editor):
    Lead = apps.get_model("content_pipeline", "Lead")
    with_query = (Q(landing_page__contains="?") | Q(form_page__contains="?") | Q(referrer__contains="?")
                  | Q(landing_page__contains="#") | Q(form_page__contains="#") | Q(referrer__contains="#"))
    for lead in Lead.objects.filter(with_query).iterator():
        lead.landing_page = _without_query(lead.landing_page)
        lead.form_page = _without_query(lead.form_page)
        lead.referrer = _without_query(lead.referrer)
        lead.save(update_fields=["landing_page", "form_page", "referrer"])
    for lead in Lead.objects.filter(channel="direct").exclude(utm_source="").iterator():
        if _is_ai(lead.utm_source):
            lead.channel = "ai"
            lead.save(update_fields=["channel"])


class Migration(migrations.Migration):

    dependencies = [
        ("content_pipeline", "0005_lead"),
    ]

    operations = [
        migrations.RunPython(tidy, migrations.RunPython.noop),
    ]
