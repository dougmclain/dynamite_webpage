"""
Weekly pipeline report by email.

    python manage.py send_pipeline_report                   # email the report
    python manage.py send_pipeline_report --dry-run         # print the plain text version instead
    python manage.py send_pipeline_report --dry-run --html  # print the HTML version instead

Why this exists: the Monday "Weekly search report" runs as a Claude scheduled task in the cloud,
and that task is not allowed to send the pipeline token to the sites. So instead of Claude calling
/pipeline/api/status/ and /pipeline/api/queue/, each site emails the same data to Doug once a week
and the scheduled task reads it from Gmail. The token never leaves the server.

The email has two parts:
  - HTML (what Doug sees in Gmail): a one-minute read. A headline, leads this week against the week
    before and the 4-week average, drafts waiting for review, Google search highlights in plain
    words, and a short "what to do" list. No JSON.
  - Plain text (what the scheduled task reads): the same summary as text, then the machine-readable
    JSON block between the BEGIN/END markers, unchanged from report_version 1:
      status:  exactly what GET /pipeline/api/status/ returns (brief counts, search_last_week, leads)
      queue:   exactly what GET /pipeline/api/queue/?days=60 returns (target keywords)
      search_snapshots: raw SearchSnapshot rows for the last N weeks (default 5), so the report can
                        rebuild per-page / per-query numbers and backfill missed weeks
The subject line and the JSON block are the contract with the scheduled task: don't change them
without changing the task. Neither part ever contains the pipeline token.

Settings (all optional):
  PIPELINE_REPORT_TO     recipient(s), str or list. Default "dougm@hoafiscal.com"
  PIPELINE_REPORT_HOST   public host name used in the subject, e.g. "hoameeting.com".
                         Default: the host of CONTENT_PIPELINE["SITE_URL"] (without "www."),
                         then the first real entry in ALLOWED_HOSTS
  DEFAULT_FROM_EMAIL     sender (the site's normal outgoing address)

This file is kept identical in hoa_fiscal, dynamite_webpage and hoa_board_minutes: change all three.

Schedule it weekly, Monday morning, AFTER the job that refreshes SearchSnapshot (pipeline_cron
runs gsc_report at 14:xx UTC on Mondays) and BEFORE the Monday 8:52 AM Pacific report, e.g.
cron (server clock in UTC):
  0 15 * * 1  python manage.py send_pipeline_report
"""
import datetime as dt
import html
import inspect
import json
import os
from urllib.parse import urlparse

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.core.management.base import BaseCommand, CommandError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import DatabaseError
from django.test import RequestFactory
from django.utils import timezone

from content_pipeline import api, conf
from content_pipeline.leads import NOT_LEADS
from content_pipeline.models import SearchSnapshot

SUBJECT_TAG = "[pipeline-report]"
JSON_BEGIN = "-----BEGIN PIPELINE REPORT JSON-----"
JSON_END = "-----END PIPELINE REPORT JSON-----"
DEFAULT_TO = "dougm@hoafiscal.com"

FORM_NAMES = {"contact": "contact form", "quote": "quote request", "tax": "tax return request", "demo": "demo request",
              "signup": "sign-up", "register": "registration", "trial": "free trial"}
CHANNEL_NAMES = {"search": "Google or Bing search", "ai": "AI assistant (ChatGPT, Perplexity and so on)",
                 "paid": "Paid ads", "our_sites": "Our other sites", "referral": "Another website",
                 "direct": "Typed the address, or not tracked"}
UNKNOWN_PAGE = "(unknown)"
# Form submissions that are recorded but are not leads (content_pipeline.leads.NOT_LEADS).
SET_ASIDE_NAMES = {"contact_pitch": ("sales pitch", "sales pitches"),
                   "signup_started": ("sign-up not confirmed", "sign-ups not confirmed")}

# Search highlights: what counts as "close to page one", "seen but not clicked" and a real move.
NEAR_PAGE_ONE = (10.5, 20.0)
NEAR_MIN_IMPRESSIONS = 25
NO_CLICK_MIN_IMPRESSIONS = 75
MOVER_MIN_CHANGE = 2


def _site_host():
    host = getattr(settings, "PIPELINE_REPORT_HOST", "")
    if host:
        return host
    site = urlparse(conf.get("SITE_URL") or "").hostname or ""
    if site:
        return site[4:] if site.startswith("www.") else site
    for h in getattr(settings, "ALLOWED_HOSTS", []):
        h = h.lstrip(".")
        if h and h not in ("*", "localhost", "127.0.0.1") and "." in h:
            return h
    return "unknown-host"


def _server_token():
    """The token api._auth compares against (same env var). Only used to scrub the payload."""
    return os.environ.get("PIPELINE_TOKEN", "")


def _call_view(view, path, host):
    """Call an API view in-process and return its JSON. Same output as the HTTP endpoint.

    The view is unwrapped past api._auth (and csrf_exempt), so no token is sent at all.
    """
    req = RequestFactory().get(path, HTTP_HOST=host, secure=True)
    # build_absolute_uri() (review_url) would raise DisallowedHost when the public host isn't in
    # ALLOWED_HOSTS, e.g. locally; this request never comes from outside, so skip that check.
    req.get_host = lambda: host
    resp = inspect.unwrap(view)(req)
    if resp.status_code != 200:
        raise CommandError("%s returned HTTP %s: %s" % (path, resp.status_code, resp.content[:300]))
    return json.loads(resp.content)


def _snapshots(weeks):
    since = timezone.localdate() - dt.timedelta(weeks=weeks)
    qs = SearchSnapshot.objects.filter(week_start__gte=since).order_by("week_start")
    return list(qs.values()[:5000])


def _scrub(obj, secret):
    """Belt and braces: make sure the token can never end up in the email."""
    if not secret:
        return obj
    text = json.dumps(obj, cls=DjangoJSONEncoder)
    if secret in text:
        text = text.replace(secret, "[removed]")
    return json.loads(text)


def _lead_weeks():
    """Leads in the last 7 days and in the 7 days before that, or None if leads aren't tracked."""
    try:
        from content_pipeline.models import Lead
    except ImportError:
        return None
    now = timezone.now()
    week = dt.timedelta(days=7)
    try:
        real = Lead.objects.exclude(form__in=NOT_LEADS)
        return {"this_week": real.filter(created__gte=now - week).count(),
                "week_before": real.filter(created__gte=now - 2 * week, created__lt=now - week).count()}
    except DatabaseError:
        return None


# ---------------------------------------------------------------------------------------------
# Small formatting helpers
# ---------------------------------------------------------------------------------------------

def _date(value):
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    if value:
        try:
            return dt.date.fromisoformat(str(value)[:10])
        except ValueError:
            return None
    return None


def _day(value):
    d = _date(value)
    return "%s %d" % (d.strftime("%b"), d.day) if d else ""


def _span(start, end):
    a, b = _day(start), _day(end)
    return "%s to %s" % (a, b) if a and b else (a or b)


def _plural(n, one, many=None):
    return "%s %s" % (n, one if n == 1 else (many or one + "s"))


def _page_path(url):
    return urlparse(url or "").path or "/"


def _page_label(url):
    path = _page_path(url).strip("/")
    if path.startswith("blog/") and path.count("/") == 1:
        path = path[5:]
    return path if path else "Home page"


def _change(now, before):
    if before is None:
        return "new"
    diff = (now or 0) - before
    if diff > 0:
        return "up %s" % diff
    if diff < 0:
        return "down %s" % -diff
    return "no change"


def _pct_change(now, before):
    if not before:
        return None
    return round(((now or 0) - before) * 100.0 / before)


def _weighted_position(rows):
    """Average position weighted by impressions, the way Search Console averages it."""
    total = sum(r.get("impressions") or 0 for r in rows if (r.get("position") or 0) > 0)
    if not total:
        return None
    return round(sum((r.get("position") or 0) * (r.get("impressions") or 0)
                     for r in rows if (r.get("position") or 0) > 0) / total, 1)


def _number(value):
    """12.0 -> 12, 12.25 -> 12.3"""
    value = round(value, 1)
    return int(value) if float(value).is_integer() else value


def _form_name(form):
    return FORM_NAMES.get(form, (form or "other form").replace("_", " "))


def _channel_name(channel):
    return CHANNEL_NAMES.get(channel, (channel or "unknown").replace("_", " "))


# ---------------------------------------------------------------------------------------------
# Turning the raw data into the few things worth reading
# ---------------------------------------------------------------------------------------------

def search_summary(snapshots):
    """The latest Search Console week against the one before, boiled down to highlights."""
    weeks = {}
    for row in snapshots or []:
        ws = _date(row.get("week_start"))
        if ws:
            weeks.setdefault(ws, []).append(row)
    if not weeks:
        return None

    cur_ws = max(weeks)
    cur = weeks[cur_ws]
    prev_ws = cur_ws - dt.timedelta(days=7)
    if prev_ws not in weeks:
        earlier = [w for w in weeks if w < cur_ws and (_date(weeks[w][0].get("week_end")) or w) < cur_ws]
        prev_ws = max(earlier) if earlier else None
    prev = weeks.get(prev_ws, []) if prev_ws else []
    prev_by_page = {r.get("page"): r for r in prev}

    def item(row, before):
        return {"page": row.get("page") or "", "label": _page_label(row.get("page")),
                "clicks": row.get("clicks") or 0, "impressions": row.get("impressions") or 0,
                "position": round(row.get("position") or 0, 1), "query": row.get("top_query") or "",
                "prev_clicks": (before.get("clicks") or 0) if before else (0 if prev_ws else None),
                "prev_position": round(before.get("position") or 0, 1) if before else None}

    rows = [item(r, prev_by_page.get(r.get("page"))) for r in cur]
    cur_pages = {r["page"] for r in rows}
    # Pages that had clicks the week before and none now drop out of the snapshot entirely.
    gone = [dict(item(p, p), clicks=0, impressions=0, position=0, query="")
            for p in prev if p.get("page") not in cur_pages]

    def delta(r):
        return r["clicks"] - r["prev_clicks"] if r["prev_clicks"] is not None else 0

    movers = rows + gone
    up = sorted([r for r in movers if delta(r) >= MOVER_MIN_CHANGE], key=lambda r: -delta(r))[:3]
    down = sorted([r for r in movers if delta(r) <= -MOVER_MIN_CHANGE], key=delta)[:3]
    near = sorted([r for r in rows if NEAR_PAGE_ONE[0] <= r["position"] <= NEAR_PAGE_ONE[1]
                   and r["impressions"] >= NEAR_MIN_IMPRESSIONS], key=lambda r: -r["impressions"])[:3]
    no_clicks = sorted([r for r in rows if 0 < r["position"] < NEAR_PAGE_ONE[0] and r["clicks"] == 0
                        and r["impressions"] >= NO_CLICK_MIN_IMPRESSIONS], key=lambda r: -r["impressions"])[:3]
    new_queries = []
    if prev_ws:
        seen = {(r.get("top_query") or "").strip().lower() for w, rs in weeks.items() if w < cur_ws for r in rs}
        new_queries = sorted([r for r in rows if r["query"] and r["query"].strip().lower() not in seen],
                             key=lambda r: -r["impressions"])[:3]

    return {
        "week_start": cur_ws, "week_end": _date(cur[0].get("week_end")),
        "prev_week_start": prev_ws, "prev_week_end": _date(prev[0].get("week_end")) if prev else None,
        "clicks": sum(r["clicks"] for r in rows), "impressions": sum(r["impressions"] for r in rows),
        "position": _weighted_position(cur),
        "prev_clicks": sum(r.get("clicks") or 0 for r in prev) if prev else None,
        "prev_impressions": sum(r.get("impressions") or 0 for r in prev) if prev else None,
        "prev_position": _weighted_position(prev) if prev else None,
        "pages": len(rows), "pages_with_clicks": sum(1 for r in rows if r["clicks"]),
        "top": sorted([r for r in rows if r["clicks"]], key=lambda r: (-r["clicks"], -r["impressions"]))[:5],
        "up": up, "down": down, "near_page_one": near, "no_clicks": no_clicks, "new_queries": new_queries,
    }


def _set_aside_text(set_aside):
    """'9 sales pitches, 82 sign-ups not confirmed' for the forms that were not counted as leads."""
    parts = []
    for form, n in set_aside or []:
        one, many = SET_ASIDE_NAMES.get(form, ((form or "other").replace("_", " "),) * 2)
        parts.append("%s %s" % (n, one if n == 1 else many))
    return ", ".join(parts)


def lead_summary(status, lead_weeks):
    leads = status.get("leads")
    if not isinstance(leads, dict):
        return None
    w7 = leads.get("last_7_days") or {}
    w28 = leads.get("last_28_days") or {}
    this_week = w7.get("total") or 0
    total_28 = w28.get("total") or 0
    pages = [[p, n] for p, n in (w7.get("top_landing_pages") or []) if p != UNKNOWN_PAGE]
    untracked = sum(n for p, n in (w7.get("top_landing_pages") or []) if p == UNKNOWN_PAGE)
    return {
        "this_week": this_week,
        "week_before": (lead_weeks or {}).get("week_before"),
        "avg_4wk": _number(total_28 / 4.0),
        "total_28": total_28,
        "by_form": sorted((w7.get("by_form") or {}).items(), key=lambda kv: -kv[1]),
        "by_channel": sorted((w7.get("by_channel") or {}).items(), key=lambda kv: -kv[1]),
        "pages": pages[:5],
        "untracked": untracked,
        "set_aside": sorted((w7.get("set_aside") or {}).items(), key=lambda kv: -kv[1]),
    }


def build_digest(host, payload, lead_weeks=None):
    status = payload.get("status") or {}
    queue = payload.get("queue") or {}
    leads = lead_summary(status, lead_weeks)
    search = search_summary(payload.get("search_snapshots"))
    review = status.get("awaiting_review") or []
    briefs = status.get("briefs") or {}
    upcoming = [b for b in (queue.get("briefs") or []) if b.get("status") != "failed" and not b.get("error")]
    failed = [b for b in (queue.get("briefs") or []) if b.get("status") == "failed" or b.get("error")]

    parts = []
    if leads is not None:
        lead_part = _plural(leads["this_week"], "lead") + " this week"
        if leads["this_week"] and leads["untracked"] * 2 >= leads["this_week"]:
            lead_part += " (%s look like bots or sales pitches)" % leads["untracked"]
        elif leads["week_before"] is not None:
            lead_part += " (%s the week before)" % leads["week_before"]
        parts.append(lead_part)
    if review:
        parts.append("%s waiting on you" % _plural(len(review), "blog draft"))
    if search:
        search_part = "%s from Google" % _plural(search["clicks"], "click")
        pct = _pct_change(search["clicks"], search["prev_clicks"])
        if pct:
            search_part += " (%s %s%%)" % ("up" if pct > 0 else "down", abs(pct))
        parts.append(search_part)
    if not parts:
        headline = "Nothing new to report this week."
    elif len(parts) == 1:
        headline = parts[0][0].upper() + parts[0][1:] + "."
    else:
        headline = ", ".join(parts[:-1]) + " and " + parts[-1] + "."
        headline = headline[0].upper() + headline[1:]

    todo = []
    if review:
        todo.append("Review %s. Nothing publishes until you approve it."
                    % ("the blog draft" if len(review) == 1 else "the %d blog drafts" % len(review)))
    if failed:
        todo.append("%s failed to draft. Check %s in the content pipeline admin."
                    % (_plural(len(failed), "blog topic"), "it" if len(failed) == 1 else "them"))
    if leads and leads["this_week"] and leads["untracked"] * 2 >= leads["this_week"]:
        todo.append("%s of the %s came in without tracking, which usually means a bot or a sales pitch, "
                    "not a prospect. Check the contact emails before counting them."
                    % (leads["untracked"], _plural(leads["this_week"], "lead")))
    if search and search["no_clicks"]:
        r = search["no_clicks"][0]
        todo.append("Rewrite the Google title and description of %s: it showed %s times on page one "
                    "and nobody clicked." % (r["label"], r["impressions"]))
    if search and search["near_page_one"]:
        r = search["near_page_one"][0]
        todo.append("Freshen %s: it sits just off page one (position %s)%s."
                    % (r["label"], r["position"], ' for "%s"' % r["query"] if r["query"] else ""))
    if not todo:
        todo.append("Nothing needs you this week.")

    return {
        "host": host, "headline": headline,
        "week_start": payload.get("week_start"), "week_end": payload.get("week_end"),
        "leads": leads, "review": review, "briefs": briefs,
        "queue": upcoming[:5], "failed": failed[:5], "search": search, "todo": todo[:5],
    }


# ---------------------------------------------------------------------------------------------
# Plain text version (also the top of the part the scheduled task reads)
# ---------------------------------------------------------------------------------------------

def _summary_lines(digest):
    lines = ["Weekly website report for %s" % digest["host"], "", digest["headline"], "", "WHAT TO DO"]
    lines += ["%d. %s" % (i, t) for i, t in enumerate(digest["todo"], 1)]

    leads = digest["leads"]
    lines += ["", "LEADS (form submissions)"]
    if leads is None:
        lines.append("Lead tracking isn't on this site yet.")
    else:
        before = leads["week_before"] if leads["week_before"] is not None else "n/a"
        lines.append("This week %s, the week before %s, weekly average over 4 weeks %s."
                     % (leads["this_week"], before, leads["avg_4wk"]))
        if leads["by_form"]:
            lines.append("Forms: " + ", ".join("%s %s" % (_form_name(f), n) for f, n in leads["by_form"]))
        if leads["by_channel"]:
            lines.append("Came from: " + ", ".join("%s %s" % (_channel_name(c), n) for c, n in leads["by_channel"]))
        if leads["pages"]:
            lines.append("First page they saw: " + ", ".join("%s %s" % (_page_label(p), n) for p, n in leads["pages"]))
        if leads["untracked"]:
            lines.append("No tracking: %s (sent without the page's tracking, most likely bots or sales pitches)"
                         % leads["untracked"])
        if leads["set_aside"]:
            lines.append("Not counted as leads: %s." % _set_aside_text(leads["set_aside"]))

    lines += ["", "BLOG DRAFTS"]
    for b in digest["review"]:
        lines.append("Waiting for your review: %s  %s" % (b.get("title") or "Untitled draft", b.get("review_url") or ""))
    if not digest["review"]:
        lines.append("No drafts waiting for review.")
    briefs = digest["briefs"]
    lines.append("Published %s, queued %s, failed %s." % (briefs.get("published", 0), briefs.get("queued", 0),
                                                         briefs.get("failed", 0)))

    s = digest["search"]
    lines += ["", "GOOGLE SEARCH"]
    if not s:
        lines.append("No Search Console data yet.")
    else:
        lines.append("%s (Search Console runs a few days behind)." % _span(s["week_start"], s["week_end"]))
        lines.append("Clicks %s (%s), times shown {:,} (%s), average position %s.".format(s["impressions"])
                     % (s["clicks"], _change(s["clicks"], s["prev_clicks"]),
                        _change(s["impressions"], s["prev_impressions"]),
                        s["position"] if s["position"] is not None else "n/a"))
        if s["top"]:
            lines.append("Pages people clicked: " + "; ".join(
                "%s %s (%s)" % (r["label"], r["clicks"], _change(r["clicks"], r["prev_clicks"])) for r in s["top"]))
        for title, key in (("Growing", "up"), ("Slipping", "down")):
            if s[key]:
                lines.append("%s: %s" % (title, "; ".join(
                    "%s %s, now %s" % (r["label"], _change(r["clicks"], r["prev_clicks"]), r["clicks"])
                    for r in s[key])))
        for title, key in (("Close to page one", "near_page_one"), ("On page one but nobody clicked", "no_clicks")):
            if s[key]:
                lines.append("%s: %s" % (title, "; ".join(
                    "%s (shown %s times, position %s)" % (r["label"], r["impressions"], r["position"])
                    for r in s[key])))
        if s["new_queries"]:
            lines.append("New searches finding you: " + "; ".join('"%s"' % r["query"] for r in s["new_queries"]))
    lines.append("")
    return lines


# ---------------------------------------------------------------------------------------------
# HTML version (what Doug reads). Inline styles only: Gmail strips <style> blocks in many views.
# ---------------------------------------------------------------------------------------------

_INK, _MUTED, _LINE, _UP, _DOWN, _ACCENT, _SOFT = (
    "#1f2933", "#616e7c", "#e4e7eb", "#1e7b4a", "#b42318", "#1f4e8c", "#f5f7fa")
_FONT = "font-family:-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;"


def _e(value):
    return html.escape("" if value is None else str(value))


def _link(url, text):
    if url and urlparse(url).scheme in ("http", "https"):
        return '<a href="%s" style="color:%s;text-decoration:underline;">%s</a>' % (_e(url), _ACCENT, _e(text))
    return _e(text)


def _change_html(now, before, lower_is_better=False):
    if before is None:
        return '<span style="color:%s;">no earlier week</span>' % _MUTED
    diff = round((now or 0) - before, 1)
    if diff == 0:
        return '<span style="color:%s;">no change</span>' % _MUTED
    good = diff < 0 if lower_is_better else diff > 0
    word = ("better" if good else "worse") if lower_is_better else ("up" if diff > 0 else "down")
    shown = abs(diff) if isinstance(diff, float) and not diff.is_integer() else int(abs(diff))
    return '<span style="color:%s;">%s %s</span>' % (_UP if good else _DOWN, word, shown)


def _h2(text):
    return ('<h2 style="margin:28px 0 8px;font-size:17px;color:%s;border-bottom:1px solid %s;'
            'padding-bottom:6px;">%s</h2>' % (_INK, _LINE, _e(text)))


def _p(inner, muted=False, size=15):
    return '<p style="margin:6px 0;font-size:%dpx;line-height:1.5;color:%s;">%s</p>' % (
        size, _MUTED if muted else _INK, inner)


def _stat(tiles):
    """A row of 2 or 3 big numbers. tiles: [(label, value, note_html)]."""
    cells = "".join(
        '<td style="padding:10px 12px;background:%s;border-radius:6px;width:%d%%;vertical-align:top;">'
        '<div style="font-size:12px;color:%s;">%s</div>'
        '<div style="font-size:24px;font-weight:600;color:%s;margin:2px 0;">%s</div>'
        '<div style="font-size:12px;">%s</div></td>%s'
        % (_SOFT, 100 // len(tiles) - 2, _MUTED, _e(label), _INK, _e(value), note or "&nbsp;",
           '<td style="width:8px;"></td>' if i < len(tiles) - 1 else "")
        for i, (label, value, note) in enumerate(tiles))
    return ('<table role="presentation" cellpadding="0" cellspacing="0" style="width:100%%;margin:8px 0 4px;">'
            '<tr>%s</tr></table>' % cells)


def _table(headers, rows):
    head = "".join('<th style="text-align:%s;font-size:12px;font-weight:600;color:%s;padding:6px 8px;'
                   'border-bottom:1px solid %s;">%s</th>' % ("left" if i == 0 else "right", _MUTED, _LINE, _e(h))
                   for i, h in enumerate(headers))
    body = "".join("<tr>%s</tr>" % "".join(
        '<td style="text-align:%s;font-size:14px;color:%s;padding:6px 8px;border-bottom:1px solid %s;'
        'vertical-align:top;">%s</td>' % ("left" if i == 0 else "right", _INK, _LINE, c)
        for i, c in enumerate(r)) for r in rows)
    return ('<table role="presentation" cellpadding="0" cellspacing="0" style="width:100%%;border-collapse:collapse;'
            'margin:6px 0 10px;"><tr>%s</tr>%s</table>' % (head, body))


def _page_cell(r):
    cell = _link(r["page"], r["label"])
    if r.get("query"):
        cell += '<div style="font-size:12px;color:%s;">top search: &ldquo;%s&rdquo;</div>' % (_MUTED, _e(r["query"]))
    return cell


def _render_html(digest):
    out = []
    week = _span(digest["week_start"], digest["week_end"])
    out.append(_p("Weekly website report for <strong>%s</strong>%s"
                  % (_e(digest["host"]), " &middot; week of %s" % _e(week) if week else ""), muted=True, size=13))
    out.append('<h1 style="margin:6px 0 16px;font-size:22px;line-height:1.35;color:%s;">%s</h1>'
               % (_INK, _e(digest["headline"])))

    items = "".join('<li style="margin:4px 0;">%s</li>' % _e(t) for t in digest["todo"])
    out.append('<div style="background:%s;border-left:4px solid %s;padding:10px 14px;border-radius:4px;">'
               '<div style="font-size:13px;font-weight:600;color:%s;text-transform:uppercase;letter-spacing:.04em;">'
               'What to do</div><ol style="margin:6px 0 2px 18px;padding:0;font-size:15px;line-height:1.5;'
               'color:%s;">%s</ol></div>' % (_SOFT, _ACCENT, _ACCENT, _INK, items))

    # Leads
    leads = digest["leads"]
    out.append(_h2("Leads"))
    if leads is None:
        out.append(_p("Lead tracking isn't on this site yet.", muted=True))
    else:
        out.append(_stat([
            ("This week", leads["this_week"], _change_html(leads["this_week"], leads["week_before"])),
            ("Week before", leads["week_before"] if leads["week_before"] is not None else "n/a", ""),
            ("Weekly average", leads["avg_4wk"], '<span style="color:%s;">last 4 weeks</span>' % _MUTED),
        ]))
        if leads["by_form"]:
            out.append(_p("<strong>Forms:</strong> " + ", ".join(
                "%s %s" % (_e(_form_name(f)), n) for f, n in leads["by_form"])))
        if leads["by_channel"]:
            out.append(_p("<strong>Where they came from:</strong> " + ", ".join(
                "%s %s" % (_e(_channel_name(c)), n) for c, n in leads["by_channel"])))
        if leads["pages"]:
            out.append(_p("<strong>First page they saw:</strong> " + ", ".join(
                "%s %s" % (_e(_page_label(p)), n) for p, n in leads["pages"])))
        if leads["untracked"]:
            out.append(_p("%s arrived without the page's tracking. Real visitors almost always carry it, so "
                          "these are most likely bots or sales pitches." % _e(_plural(leads["untracked"], "lead")),
                          muted=True, size=14))
        if leads["set_aside"]:
            out.append(_p("<strong>Not counted as leads:</strong> %s." % _e(_set_aside_text(leads["set_aside"])),
                          muted=True, size=14))
        out.append(_p("Names and messages are in the contact emails.", muted=True, size=13))

    # Blog drafts
    out.append(_h2("Blog drafts"))
    if digest["review"]:
        for b in digest["review"]:
            note = "" if b.get("quotes_verified") else (
                ' <span style="color:%s;">(quotes not verified yet)</span>' % _DOWN)
            out.append(_p("Waiting for you: %s%s" % (_link(b.get("review_url"), b.get("title") or "Untitled draft"),
                                                    note)))
    else:
        out.append(_p("No drafts waiting for review.", muted=True))
    briefs = digest["briefs"]
    out.append(_p("%s published so far, %s queued, %s failed."
                  % (briefs.get("published", 0), briefs.get("queued", 0), briefs.get("failed", 0)), muted=True, size=14))
    if digest["queue"]:
        out.append(_p("<strong>Next topics:</strong> " + "; ".join(
            _e(b.get("title") or b.get("target_keyword")) for b in digest["queue"])))

    # Google search
    s = digest["search"]
    out.append(_h2("Google search"))
    if not s:
        out.append(_p("No Search Console data yet.", muted=True))
    else:
        out.append(_p("%s. Search Console numbers run a few days behind." % _e(_span(s["week_start"], s["week_end"])),
                      muted=True, size=13))
        out.append(_stat([
            ("Clicks", s["clicks"], _change_html(s["clicks"], s["prev_clicks"])),
            ("Times shown", "{:,}".format(s["impressions"]), _change_html(s["impressions"], s["prev_impressions"])),
            ("Average position", s["position"] if s["position"] is not None else "n/a",
             _change_html(s["position"], s["prev_position"], lower_is_better=True)
             if s["position"] is not None else ""),
        ]))
        if s["top"]:
            out.append(_p("<strong>Pages people clicked</strong>"))
            out.append(_table(["Page", "Clicks", "Change"], [
                [_page_cell(r), r["clicks"], _change_html(r["clicks"], r["prev_clicks"])] for r in s["top"]]))
        for title, key in (("Slipping", "down"), ("Growing", "up")):
            if s[key]:
                out.append(_p("<strong>%s:</strong> " % title + "; ".join(
                    "%s %s (%s now)" % (_link(r["page"], r["label"]),
                                       _change_html(r["clicks"], r["prev_clicks"]), r["clicks"]) for r in s[key])))
        if s["near_page_one"]:
            out.append(_p("<strong>Close to page one</strong> (positions 11 to 20, a small update can lift them)"))
            out.append(_table(["Page", "Shown", "Position"], [
                [_page_cell(r), r["impressions"], r["position"]] for r in s["near_page_one"]]))
        if s["no_clicks"]:
            out.append(_p("<strong>On page one, but nobody clicked</strong> (a better title and description in "
                          "Google usually fixes this)"))
            out.append(_table(["Page", "Shown", "Position"], [
                [_page_cell(r), r["impressions"], r["position"]] for r in s["no_clicks"]]))
        if s["new_queries"]:
            out.append(_p("<strong>New searches finding you:</strong> " + "; ".join(
                "&ldquo;%s&rdquo; (%s)" % (_e(r["query"]), _e(r["label"])) for r in s["new_queries"])))
        out.append(_p("%s of %s pages got at least one click." % (s["pages_with_clicks"], s["pages"]),
                      muted=True, size=13))

    out.append('<div style="margin-top:28px;padding-top:10px;border-top:1px solid %s;font-size:12px;'
               'line-height:1.6;color:%s;">'
               '<strong>Words used here.</strong> Lead: someone sent a form on the site. '
               'Times shown (impressions): how often a page appeared in Google results. '
               'Clicks: how often someone clicked through to the site. '
               'Position: where the page ranked, 1 is the top, 1 to 10 is page one. '
               'Search numbers come from Google Search Console.<br>'
               'The automated Monday search report reads the data part of this email, so please leave the email '
               'as it is.</div>' % (_LINE, _MUTED))

    return ('<!DOCTYPE html><html><body style="margin:0;padding:0;background:#ffffff;">'
            '<div style="%smax-width:640px;margin:0 auto;padding:20px 16px;color:%s;">%s</div></body></html>'
            % (_FONT, _INK, "".join(out)))


# ---------------------------------------------------------------------------------------------
# The email
# ---------------------------------------------------------------------------------------------

def build_message(weeks=5):
    """(host, subject, text, html) for this week's report."""
    host = _site_host()
    status = _call_view(api.status, "/pipeline/api/status/", host)
    queue = _call_view(api.queue, "/pipeline/api/queue/?days=60", host)

    today = timezone.localdate()
    week_start = today - dt.timedelta(days=today.weekday() + 7)  # last full Mon–Sun week
    week_end = week_start + dt.timedelta(days=6)

    payload = {
        "report_version": 1,
        "site": host,
        "generated_at": timezone.now(),
        "week_start": week_start,
        "week_end": week_end,
        "status": status,
        "queue": queue,
        "search_snapshots": _snapshots(weeks),
    }
    secret = _server_token()
    payload = _scrub(payload, secret)
    digest = _scrub(build_digest(host, payload, _lead_weeks()), secret)

    summary = "\n".join(_summary_lines(digest)) + \
        "\nData for the automated Monday search report is below. Please don't edit it.\n"
    page = _render_html(digest)
    if secret:
        summary = summary.replace(secret, "[removed]")
        page = page.replace(secret, "[removed]")
    text = summary + "\n" + JSON_BEGIN + "\n" + \
        json.dumps(payload, cls=DjangoJSONEncoder, indent=1) + "\n" + JSON_END + "\n"
    subject = "%s %s week %s" % (SUBJECT_TAG, host, week_start.isoformat())
    return host, subject, text, page


def build_report(weeks=5):
    """(host, subject, plain text body) for this week's report."""
    host, subject, text, _page = build_message(weeks)
    return host, subject, text


class Command(BaseCommand):
    help = "Email this site's weekly pipeline status, queue and search snapshots to Doug."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Print the email instead of sending it")
        parser.add_argument("--html", action="store_true", help="With --dry-run, print the HTML version")
        parser.add_argument("--weeks", type=int, default=5, help="Weeks of SearchSnapshot rows to include")
        parser.add_argument("--to", default=None, help="Override the recipient")

    def handle(self, *args, **opts):
        _host, subject, text, page = build_message(opts["weeks"])

        to = opts["to"] or getattr(settings, "PIPELINE_REPORT_TO", DEFAULT_TO)
        to = [to] if isinstance(to, str) else list(to)

        if opts["dry_run"]:
            self.stdout.write("To: %s\nSubject: %s\n\n%s" % (", ".join(to), subject, page if opts["html"] else text))
            return

        msg = EmailMultiAlternatives(subject=subject, body=text, to=to,
                                     from_email=getattr(settings, "DEFAULT_FROM_EMAIL", None))
        msg.attach_alternative(page, "text/html")
        msg.send(fail_silently=False)
        self.stdout.write(self.style.SUCCESS("Sent %s to %s" % (subject, ", ".join(to))))
