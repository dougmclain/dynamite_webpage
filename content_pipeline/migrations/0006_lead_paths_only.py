"""Tidy the lead rows recorded before December 2026.

* Pages were stored with their query string. A query string can carry a sign-in token or an
  email address, so only the path is kept from now on (content_pipeline/leads.py) and the
  query strings already stored are removed here. The campaign tags they held are untouched:
  those have always been stored in utm_source / utm_medium / utm_campaign.
* A part of a path can be a secret too (a signed link, a saved item's id, a password-reset
  key, an email address). Those parts become "*", as they do for new rows.
* A visit that an AI assistant tagged (utm_source=chatgpt.com) but sent without a referrer was
  filed as "direct". Those rows move to "ai", where new ones now go.

Going back does nothing: what was removed is not kept anywhere.
"""
import re
from urllib.parse import unquote, urlsplit

from django.db import migrations

AI_HOSTS = ("chatgpt.com", "chat.openai.com", "perplexity.ai", "claude.ai", "gemini.google.com",
            "copilot.microsoft.com", "you.com", "phind.com")
AI_SOURCES = ("chatgpt", "openai", "perplexity", "claude", "gemini", "copilot")

# The same rule as content_pipeline/leads.py, copied so this migration keeps meaning what it
# meant on the day it ran.
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE)
_LONG_RUN = re.compile(r"[A-Za-z0-9]{20,}")
_DIGIT_OR_CAPITAL = re.compile(r"[0-9A-Z]")


def _is_secret(part):
    part = unquote(part)
    if ":" in part or "@" in part or _UUID.fullmatch(part):
        return True
    return any(_DIGIT_OR_CAPITAL.search(run) for run in _LONG_RUN.findall(part))


def _without_secrets(path):
    return "/".join("*" if _is_secret(part) else part for part in path.split("/"))


def _without_query(value):
    return (value or "").split("?", 1)[0].split("#", 1)[0]


def _tidy(value):
    """A stored page: a path, or scheme://host/path for a referrer, with or without a query string."""
    value = _without_query(value)
    if "://" not in value:
        return _without_secrets(value)
    try:
        p = urlsplit(value)
    except ValueError:
        return ""
    return f"{p.scheme}://{p.netloc.rsplit('@', 1)[-1]}{_without_secrets(p.path)}"


def _is_ai(source):
    source = (source or "").strip().lower().removeprefix("www.")
    return source in AI_SOURCES or any(source == h or source.endswith("." + h) for h in AI_HOSTS)


def tidy(apps, schema_editor):
    Lead = apps.get_model("content_pipeline", "Lead")
    for lead in Lead.objects.iterator():
        changed = []
        for field in ("landing_page", "form_page", "referrer"):
            before = getattr(lead, field) or ""
            after = _tidy(before)
            if after != before:
                setattr(lead, field, after)
                changed.append(field)
        if lead.channel == "direct" and _is_ai(lead.utm_source):
            lead.channel = "ai"
            changed.append("channel")
        if changed:
            lead.save(update_fields=changed)


class Migration(migrations.Migration):

    dependencies = [
        ("content_pipeline", "0005_lead"),
    ]

    operations = [
        migrations.RunPython(tidy, migrations.RunPython.noop),
    ]
