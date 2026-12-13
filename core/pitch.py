"""Tell a sales pitch from an inquiry on the contact form.

Most weeks more people use the contact form to sell something (website traffic, link
placement, map listings, video ads, "investment") than to ask about managing an association.
Each one used to be counted as a lead, which made the weekly lead number meaningless.

Nothing is thrown away here. A message that looks like a pitch is still emailed and still
filed in HOA Fiscal, with "[Possible sales pitch]" in front so it can be skipped at a glance;
it is only kept out of the lead count (the lead tracker records it as "contact_pitch").

The rule leans towards calling a message real:

* two or more things an association would say (HOA, condo, board, 48 units, budget, 1120-H...)
  make it an inquiry, whatever else it says;
* otherwise two or more things a seller would say make it a pitch;
* otherwise it is a pitch only if it has one such thing, nothing an association would say,
  and it arrived without the page's visit tracking. Real visitors almost always carry the
  tracking; a script that posts the form does not.

Checked on 2026-12-11 against the 46 messages the form had sent in the month before: none of
the 9 real inquiries is marked and all 31 sales pitches are. The other 6 were scripts testing
the form or vague "tell us about your products" lures; 2 to 4 of those are marked, depending
on whether they came with tracking.
"""
import re

MARK = "[Possible sales pitch]"

# What a seller says. Each line counts once, however often it appears.
PITCH_SIGNS = [
    r"\bseo\b",
    r"\bback-?links?\b",
    r"\bdo-?follow\b",
    r"\bguest posts?\b",
    r"\b(contextual|sponsored|permanent) (links?|posts?|articles?)\b",
    r"\blink (placements?|insertions?|building|exchange)\b",
    r"\b(targeted|more|real|quality|guaranteed) (visitors|traffic|clicks)\b",
    r"\b(website|web|organic) traffic\b",
    r"\bgoogle maps?\b",
    r"\b(chatgpt|gemini|perplexity|ai search)\b",
    r"\breply (with |back )?[\"'“‘]?(yes|stop)\b",
    r"\bunsubscribe\b|\bopt[- ]?out\b|\b(off|from) (my|our|this|the) (mailing )?list\b",
    r"\bfree (trial|test|audit|sample|demo|consultation)\b|\btry it free\b|\bfree for \d+ days\b|\bcancel any ?time\b",
    r"\b(marketing|advertising|ad|email) campaigns?\b",
    r"\bpitch deck\b|\bbusiness plan\b",
    r"\binvest(ors?|ments?)\b|\bfunding\b",
    r"\b(explainer|promo|promotional|animated|engaging|marketing) videos?\b"
    r"|\bvideos? (ads?|to (advertise|explain|promote|showcase))\b|\bvoice-?overs?\b",
    r"\bprices? start|\bstarting (at|from) \$|\b(costs?|priced at) (just|only) \$",
    r"\b(your products|product range)\b",
    r"\bcommercial terms\b",
    r"\bpotential (partners?|suppliers?|business relationship)\b",
    r"https?://|\bwww\.|\b(bit\.ly|tinyurl\.com|t\.co|goo\.gl|rb\.gy)/",
    r"^\S{15,}$",   # the whole message is one long run of characters: a script testing the form
]

# Counts towards "two or more", but is never enough alone: a real visitor says it too
# ("I found your website and...").
WEAK_PITCH_SIGNS = [
    r"\byour (website|web site|site|webpage|business online)\b",
]

# What a board member, an owner or a manager says.
INQUIRY_SIGNS = [
    r"\bhoa\b",
    r"\bhome ?owners?\b",
    r"\bassociations?\b",
    r"\bcondo(s|minium|miniums)?\b",
    r"\btown ?(homes?|houses?)\b",
    r"\bboard\b",
    r"\b\d+[- ]?(units?|homes?|lots?|doors?|townhomes?|condos?)\b",
    r"\b1120\b",
    r"\btax (returns?|filings?)\b",
    r"\bbudgets?\b",
    r"\breserves?\b",
    r"\bassessments?\b",
    r"\bdues\b",
    r"\btreasurer\b",
    r"\bbook-?keep(ing|er)\b",
    r"\bfinancial (statements?|reports?)\b",
    r"(?<!free )(?<!seo )(?<!site )(?<!website )\baudit\b",   # not "free audit", "SEO audit"
    r"\bself[- ]manag(ed|ing)\b",
    r"\bcpa\b",
    r"\b(our|my) (community|building|neighborhood)\b",
    r"\bmanagement (company|fees?|proposal|services)\b",
]


def _signs(text, patterns):
    return sum(1 for pattern in patterns if re.search(pattern, text))


def _mostly_another_alphabet(text):
    """True when most of the letters are not Latin ones (Cyrillic, Georgian, Chinese...)."""
    letters = [c for c in text if c.isalpha()]
    return len(letters) >= 10 and sum(1 for c in letters if ord(c) > 0x24F) * 2 > len(letters)


def looks_like_pitch(message, tracked, site_host=""):
    """True when a contact-form message reads as someone selling something.

    ``tracked`` says whether the form arrived with the page's visit tracking (the hidden
    ``lead_landing`` field). ``site_host`` is this site's own address: a seller writes it out
    ("I was on dynamitemanagement.com and..."), a visitor has no reason to.
    """
    text = " ".join((message or "").lower().split())
    if not text:
        return False
    inquiry = _signs(text, INQUIRY_SIGNS)
    if inquiry >= 2:
        return False
    strong = 0
    host = (site_host or "").lower().split(":")[0].removeprefix("www.")
    if host and "." in host and host in text:
        # Counted once, as the site being named, not a second time as a web address.
        strong += 1
        text = re.sub(r"(https?://)?(www\.)?" + re.escape(host) + r"\S*", " ", text)
    strong += _signs(text, PITCH_SIGNS)
    if _mostly_another_alphabet(text):
        strong += 1          # this site serves associations in the United States
    if strong + _signs(text, WEAK_PITCH_SIGNS) >= 2:
        return True
    return strong == 1 and not tracked and inquiry == 0
