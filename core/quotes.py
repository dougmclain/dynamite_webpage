"""Pricing for the instant quote page.

The page shows a live estimate in the browser, but the browser's number is never trusted:
`build_quote` recomputes everything from the database when the form is submitted, and that
result is what gets saved, emailed and shown on the confirmation page.
"""
from decimal import Decimal

from .models import QuotePlan

US_STATES = [
    ("AL", "Alabama"), ("AK", "Alaska"), ("AZ", "Arizona"), ("AR", "Arkansas"), ("CA", "California"),
    ("CO", "Colorado"), ("CT", "Connecticut"), ("DE", "Delaware"), ("DC", "District of Columbia"),
    ("FL", "Florida"), ("GA", "Georgia"), ("HI", "Hawaii"), ("ID", "Idaho"), ("IL", "Illinois"),
    ("IN", "Indiana"), ("IA", "Iowa"), ("KS", "Kansas"), ("KY", "Kentucky"), ("LA", "Louisiana"),
    ("ME", "Maine"), ("MD", "Maryland"), ("MA", "Massachusetts"), ("MI", "Michigan"), ("MN", "Minnesota"),
    ("MS", "Mississippi"), ("MO", "Missouri"), ("MT", "Montana"), ("NE", "Nebraska"), ("NV", "Nevada"),
    ("NH", "New Hampshire"), ("NJ", "New Jersey"), ("NM", "New Mexico"), ("NY", "New York"),
    ("NC", "North Carolina"), ("ND", "North Dakota"), ("OH", "Ohio"), ("OK", "Oklahoma"), ("OR", "Oregon"),
    ("PA", "Pennsylvania"), ("RI", "Rhode Island"), ("SC", "South Carolina"), ("SD", "South Dakota"),
    ("TN", "Tennessee"), ("TX", "Texas"), ("UT", "Utah"), ("VT", "Vermont"), ("VA", "Virginia"),
    ("WA", "Washington"), ("WV", "West Virginia"), ("WI", "Wisconsin"), ("WY", "Wyoming"),
]


def active_plans():
    return QuotePlan.objects.filter(active=True).prefetch_related("bands", "addons", "included_groups")


def included_rows(plans):
    """The "Everything your association gets" groups for these plans, in order.

    Each row carries the plans it applies to (``plan_list``, space-separated slugs) so the
    quote page's script can show the ones for the chosen service.
    """
    rows = {}
    for plan in plans:
        for group in plan.included_groups.all():
            if not group.active or not group.item_list():
                continue
            row = rows.setdefault(group.pk, {"group": group, "plans": []})
            row["plans"].append(plan.slug)
    ordered = sorted(rows.values(), key=lambda r: (r["group"].order, r["group"].pk))
    for row in ordered:
        row["plan_list"] = " ".join(row["plans"])
    return ordered


def pricing_payload(plans):
    """Everything the page's script needs to price a quote, as plain JSON-safe data."""
    addons = {}
    payload_plans = []
    for plan in plans:
        plan_addons = [a for a in plan.addons.all() if a.selectable]
        for addon in plan_addons:
            addons.setdefault(addon.slug, {
                "name": addon.name,
                "base": float(addon.base_price),
                "unit": float(addon.unit_price),
                "takesQuantity": addon.takes_quantity,
                "max": addon.max_quantity,
                "included": addon.included_quantity,
            })
        payload_plans.append({
            "slug": plan.slug,
            "name": plan.name,
            "customNote": plan.custom_note,
            "bands": [
                {
                    "min": band.min_units,
                    "max": band.max_units,
                    "price": float(band.monthly_price) if band.monthly_price is not None else None,
                }
                for band in plan.bands.all()
            ],
            "addons": [a.slug for a in plan_addons],
        })
    return {"plans": payload_plans, "addons": addons}


def build_quote(plan, units, post):
    """Price `plan` for `units`, reading add-on choices from a POST-like mapping.

    Add-on fields are `addon_<slug>` (checkbox) and `qty_<slug>` (how many a year).
    Returns a dict with Decimal amounts; `monthly` and `annual` are None for a custom quote.
    """
    band = plan.band_for(units)
    monthly = band.monthly_price if band is not None else None

    chosen = []
    addons_annual = Decimal("0")
    for addon in plan.addons.all():
        if not addon.selectable or not post.get(f"addon_{addon.slug}"):
            continue
        quantity = addon.clamp_quantity(post.get(f"qty_{addon.slug}"))
        cost = addon.annual_cost(quantity)
        addons_annual += cost
        chosen.append({
            "slug": addon.slug,
            "name": addon.name,
            "quantity": quantity if addon.takes_quantity else None,
            "quantity_label": addon.quantity_label,
            "included": addon.included_quantity,
            "annual": str(cost),
            "price_note": addon.price_note,
        })

    annual = monthly * 12 + addons_annual if monthly is not None else None
    return {
        "monthly": monthly,
        "addons": chosen,
        "addons_annual": addons_annual,
        "annual": annual,
        "is_custom": monthly is None,
    }
