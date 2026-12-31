"""What an instant tax proposal says: which returns, at what price, and why.

The board answers a few questions on /tax-proposal/ and gets its proposal at once. Everything
here is worked out from those answers; nobody is asked which form they need, because most
boards that are behind don't know.

The federal rule that drives the price (Instructions for Form 1120-H, "When to make the
election"): the return is due on the 15th day of the 4th month after the tax year ends (3rd
month for a June 30 year), six months later with an extension. An association that missed that
can still choose Form 1120-H if it acts within 12 months of the due date, extension included.
A year older than that goes on Form 1120, which is a much longer return and costs more.

Every price is "pending our review": the review can move a year from one form to the other,
and the proposal says so.
"""
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal

from . import state_taxes

PRICE_1120H = Decimal(state_taxes.FEDERAL_PRICE)
PRICE_1120 = Decimal("450")
PRICE_STATE = Decimal(state_taxes.STATE_PRICE)
PRICE_LOCAL = Decimal("100")
# California's Form 100 for a year that goes on federal Form 1120 (see the California page).
PRICE_CA_FORM_100 = Decimal("200")

#: A tax year this close to its end can be proposed already.
UPCOMING_DAYS = 90
#: Unfiled years priced one by one. Older ones are talked through first.
MAX_YEARS = 6

FILED_NEVER = "never"
FILED_UNSURE = "unsure"

STATE_YES = "included"      # expected every year: in the total
STATE_MAYBE = "if_needed"   # only some years or some associations: shown, not in the total
STATE_NO = "none"


def _add_months(day, months):
    index = day.month - 1 + months
    year, month = day.year + index // 12, index % 12 + 1
    return date(year, month, min(day.day, monthrange(year, month)[1]))


def year_end(year, month):
    """The last day of the tax year that ends in ``month`` of ``year``."""
    return date(year, month, monthrange(year, month)[1])


def due_date(end, extended=False):
    """When the federal return for a tax year ending on ``end`` is due."""
    months = 3 if end.month == 6 else 4
    due = _add_months(end.replace(day=15), months)
    return _add_months(due, 6) if extended else due


def latest_year(month, today):
    """The most recent tax year to propose: ended, or ending within UPCOMING_DAYS."""
    year = today.year + 1
    while year_end(year, month) > today + timedelta(days=UPCOMING_DAYS):
        year -= 1
    return year


def form_for(end, extended, today):
    """("1120-H" or "1120", why) for a year ending on ``end``."""
    due = due_date(end, extended)
    if today <= due:
        return "1120-H", f"Due {_day(due)}."
    last_chance = _add_months(due, 12)
    if today <= last_chance:
        return "1120-H", f"Late, but Form 1120-H can still be chosen until {_day(last_chance)}."
    return "1120", f"The last day to choose Form 1120-H was {_day(last_chance)}."


def _day(day):
    return f"{day:%B} {day.day}, {day.year}"


def state_rule(state):
    """(STATE_YES / STATE_MAYBE / STATE_NO, one sentence for the board)."""
    if state["group"] == "every_year":
        return STATE_YES, state["answer"]
    if state_taxes.may_owe_state_return(state):
        return STATE_MAYBE, state["answer"]
    return STATE_NO, state["answer"]


def build_tax_proposal(state_code, month, last_filed, extended, today):
    """Price an association's returns.

    ``last_filed`` is the year its last filed tax year ended in, or FILED_NEVER / FILED_UNSURE.
    Returns a JSON-safe dict (amounts as strings).
    """
    state = state_taxes.BY_CODE[state_code]
    need, state_text = state_rule(state)
    newest = latest_year(month, today)
    more_years = False
    if last_filed in (FILED_NEVER, FILED_UNSURE):
        years, more_years = [newest], True
    elif last_filed >= newest:
        years = [last_filed + 1]
    else:
        years = list(range(last_filed + 1, newest + 1))
        if len(years) > MAX_YEARS:
            years, more_years = years[-MAX_YEARS:], True

    lines, total, needs_1120 = [], Decimal("0"), False
    for year in reversed(years):
        end = year_end(year, month)
        form, why = form_for(end, extended and end <= today, today)
        price = PRICE_1120H if form == "1120-H" else PRICE_1120
        needs_1120 = needs_1120 or form == "1120"
        label = f"{year}" if month == 12 else f"year ending {_day(end)}"
        lines.append({"kind": "federal", "name": f"Federal Form {form}, {label}", "note": why, "form": form,
                      "year": year, "amount": str(price)})
        total += price
        if need == STATE_YES:
            price = PRICE_CA_FORM_100 if state_code == "CA" and form == "1120" else PRICE_STATE
            lines.append({"kind": "state", "name": f"{state['name']} return, {label}", "note": "Likely needed.",
                          "year": year, "amount": str(price)})
            total += price
    return {
        "lines": lines,
        "total": str(total),
        "state_need": need,
        "state_name": state["name"],
        "state_text": state_text,
        "needs_1120": needs_1120,
        "more_years": more_years,
        "last_filed": last_filed,
    }
