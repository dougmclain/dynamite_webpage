"""Lead attribution: which pages and channels bring contact / demo / sign-up submissions.

Every public page loads {% lead_attribution_script %} (pipeline_tags). It remembers the first page of
the visit and the referrer in sessionStorage and adds them as hidden fields to any POST form.
The form's success path calls record_lead(request, "contact"). Tracking must never break a form,
so record_lead swallows its own errors.

Only the path of a page is stored, never its query string. A query string can carry a sign-in
token or an email address (the hoameeting hand-off link does), and the campaign tags in it are
kept in their own columns. A part of the path that is itself a secret (a signed link, a saved
item's id, a password-reset key, an email address) is stored as "*".
"""
import logging
import re
from urllib.parse import parse_qs, unquote, urlsplit

logger = logging.getLogger(__name__)

SEARCH_HOSTS = ("google.", "bing.", "duckduckgo.", "yahoo.", "ecosia.", "search.brave.", "yandex.", "baidu.")
AI_HOSTS = ("chatgpt.com", "chat.openai.com", "perplexity.ai", "claude.ai", "gemini.google.com",
            "copilot.microsoft.com", "you.com", "phind.com")
# AI assistants often open a link without a referrer but tag it (ChatGPT adds utm_source=chatgpt.com).
AI_SOURCES = ("chatgpt", "openai", "perplexity", "claude", "gemini", "copilot")
OUR_SITES = ("dynamitemanagement.com", "hoafiscal.com", "hoameeting.com")

# Recorded so they can be seen, but not leads: summary() and the weekly report count them apart.
#   contact_pitch   a sales pitch sent through a contact form
#   signup_started  a sign-up form sent in; the row is renamed "signup" once the email is confirmed
NOT_LEADS = ("contact_pitch", "signup_started")


def _host(url):
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def _named(value, names):
    return any(value == n or value.endswith("." + n) for n in names)


def classify(referrer, landing, own_host=""):
    q = parse_qs(urlsplit(landing).query) if landing else {}
    medium = (q.get("utm_medium") or [""])[0].lower()
    if "gclid" in q or "msclkid" in q or medium in ("cpc", "ppc", "paid", "paidsearch", "paid_search"):
        return "paid"
    host = _host(referrer)
    source = (q.get("utm_source") or [""])[0].strip().lower().removeprefix("www.")
    if _named(host, AI_HOSTS) or _named(source, AI_HOSTS) or source in AI_SOURCES:
        return "ai"
    if any(h in host for h in SEARCH_HOSTS):
        return "search"
    own = (own_host or "").lower().removeprefix("www.")
    if not host or (own and host.removeprefix("www.") == own):
        # No outside referrer (a new tab, an app, or a link that hides where it came from).
        # A link from one of our other sites still says so in its tag (utm_source=hoameeting).
        site = next((s for s in OUR_SITES if source in (s, s.split(".")[0])), "")
        return "our_sites" if site and site != own else "direct"
    if _named(host, OUR_SITES):
        return "our_sites"
    return "referral"


# Parts of a path that are secrets, not page names (see the module docstring). A slug is short
# words joined by hyphens; a signed value has colons, and a key is a long run of letters and digits.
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


def _path(url):
    """The path of a page, without its query string or any secret in it (see the module docstring)."""
    if not url:
        return ""
    try:
        return _without_secrets(urlsplit(url).path or "/")
    except ValueError:
        return ""


def _page(url):
    """A referring page as scheme://host/path, without query string, fragment or secrets."""
    if not url:
        return ""
    try:
        p = urlsplit(url)
    except ValueError:
        return ""
    if not p.hostname:
        return ""
    host = p.netloc.rsplit("@", 1)[-1]  # never a user name or password
    return f"{p.scheme}://{host}{_without_secrets(p.path)}"


def record_lead(request, form, channel=None):
    """Record one form submission. Never raises: a tracking problem must not block an inquiry.

    ``channel`` overrides the guess when the view knows better (a signed hand-off from one of
    our other sites, for example). Returns the new row's id, or None when it could not be
    saved, so a view can give the row its final form name later (see NOT_LEADS).
    """
    try:
        from .models import Lead
        landing = (request.POST.get("lead_landing") or "")[:500]
        referrer = (request.POST.get("lead_referrer") or "")[:500]
        q = parse_qs(urlsplit(landing).query)
        if channel not in {c for c, _ in Lead.CHANNELS}:
            channel = classify(referrer, landing, request.get_host().split(":")[0])
        return Lead.objects.create(
            form=form[:40],
            channel=channel,
            landing_page=_path(landing)[:500],
            referrer=_page(referrer)[:500],
            form_page=_path(request.META.get("HTTP_REFERER", ""))[:500],
            utm_source=(q.get("utm_source") or [""])[0][:100],
            utm_medium=(q.get("utm_medium") or [""])[0][:100],
            utm_campaign=(q.get("utm_campaign") or [""])[0][:150],
        ).pk
    except Exception:  # noqa: BLE001 — a tracking problem must never block an inquiry
        logger.exception("record_lead failed")
        return None


def summary(days):
    from datetime import timedelta

    from django.db.models import Count
    from django.utils import timezone

    from .models import Lead
    recent = Lead.objects.filter(created__gte=timezone.now() - timedelta(days=days))
    qs = recent.exclude(form__in=NOT_LEADS)
    return {
        "total": qs.count(),
        "by_form": dict(qs.values_list("form").annotate(n=Count("id")).order_by()),
        "by_channel": dict(qs.values_list("channel").annotate(n=Count("id")).order_by()),
        "top_landing_pages": [[p or "(unknown)", n] for p, n in
                              qs.values_list("landing_page").annotate(n=Count("id")).order_by("-n")[:10]],
        # Seen but not counted as leads (see NOT_LEADS).
        "set_aside": dict(recent.filter(form__in=NOT_LEADS).values_list("form")
                          .annotate(n=Count("id")).order_by()),
    }
