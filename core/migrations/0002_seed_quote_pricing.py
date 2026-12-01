"""Starting price list for the instant quote page.

Sources (December 2026):
  - Monthly fees by size: the Managed and Automate plans published on hoafiscal.com.
  - Add-ons and owner-paid fees: the fee schedule in Dynamite's November 2026 proposals.
Full remote management starts with no price band, so the page offers a same-day custom
quote for it until bands are added in the admin.

Everything here can be changed in the Django admin afterwards; this only fills an empty table.
"""
from decimal import Decimal

from django.db import migrations

PLANS = [
    {
        "slug": "financial",
        "name": "Financial management",
        "tagline": "We keep the books and pay the bills. Your board keeps control of every decision.",
        "included": "\n".join([
            "Monthly financial package: balance sheet, revenues and expenses, budget-to-actual, and cash flows",
            "Assessments billed and owner payments processed by bank transfer, lockbox check, or card",
            "Vendor bills recorded, approved by your board member, and paid",
            "General ledger and bank reconciliations",
            "Annual budget draft and federal Form 1120-H tax return",
            "One board meeting per quarter attended online",
            "Board and owner access to HOA Fiscal, our accounting system and owner portal",
            "Onboarding included, with no setup fee",
        ]),
        "custom_note": "For 100 or more units we price the work once we have seen your budget, usually the same day.",
        "is_default": True,
        "order": 1,
        "bands": [(1, 49, "500"), (50, 99, "750"), (100, None, None)],
    },
    {
        "slug": "full",
        "name": "Full remote management",
        "tagline": "Everything in financial management, plus owner questions, vendors, and board meetings.",
        "included": "\n".join([
            "Everything in Financial management",
            "Owner questions and maintenance requests answered",
            "Vendors and contracts coordinated within your approved budget",
            "Four quarterly board meetings attended online, with minutes drafted",
            "Electronic voting and association records",
            "Managed remotely, with no on-site visits",
        ]),
        "custom_note": "Full management depends on your community, so we price it for you, usually the same day, instead of guessing here.",
        "is_default": False,
        "order": 2,
        "bands": [],
    },
    {
        "slug": "software",
        "name": "Software only: HOA Fiscal",
        "tagline": "Your board runs the association in our software, with SAM, the built-in assistant, to help.",
        "included": "\n".join([
            "Accounting, assessments, bill payment, and bank reconciliation",
            "Owner portal with online payments; bank transfers are free to owners",
            "SAM, the built-in assistant, for questions about your books and documents",
            "Elections, meetings and minutes, documents, and architectural requests",
            "No setup fee and month-to-month billing",
        ]),
        "custom_note": "",
        "link_url": "https://www.hoafiscal.com/plans/",
        "link_label": "See the software plans at hoafiscal.com",
        "is_default": False,
        "order": 3,
        "bands": [(1, 49, "179"), (50, 99, "369"), (100, None, "619")],
    },
]

MANAGED = ["financial", "full"]

FEE_LINES = [
    # Optional add-ons the association pays for
    {
        "slug": "board-meeting-attendance", "kind": "addon", "order": 1,
        "name": "Board meeting attendance, online",
        "description": "We join your board meetings by video. One per quarter is included; tell us how many you hold a year.",
        "unit_price": "150", "quantity_label": "meetings a year", "max_quantity": 24,
        "included_quantity": 4,
        "plans": MANAGED,
    },
    {
        "slug": "member-meetings", "kind": "addon", "order": 2,
        "name": "Annual or special member meeting",
        "description": "Support and attendance, whether in person, by ballot, or electronic.",
        "unit_price": "500", "quantity_label": "meetings a year", "max_quantity": 6,
        "plans": MANAGED,
    },
    {
        "slug": "all-owner-mailings", "kind": "addon", "order": 3,
        "name": "Mailings to all owners",
        "description": "Email delivery is free.",
        "unit_price": "100", "quantity_label": "mailings a year", "max_quantity": 24,
        "price_note": "plus postage and printing at cost",
        "plans": MANAGED,
    },
    {
        "slug": "forms-1099", "kind": "addon", "order": 4,
        "name": "1099 preparation and IRS filing",
        "description": "For the vendors your association pays.",
        "base_price": "25", "unit_price": "5", "quantity_label": "1099s", "max_quantity": 200,
        "plans": MANAGED,
    },
    {
        "slug": "form-1120h", "kind": "addon", "order": 5,
        "name": "Federal Form 1120-H tax return",
        "description": "Prepared for you by Dynamite Management.",
        "base_price": "175",
        "plans": ["software"],
    },
    {
        "slug": "state-tax-return", "kind": "addon", "order": 6,
        "name": "State tax return",
        "description": "Only where your state requires one.",
        "base_price": "100",
        "plans": MANAGED + ["software"],
    },
    {
        "slug": "gaap-statements", "kind": "addon", "order": 7,
        "name": "GAAP financial statements",
        "description": "Prepared on request.",
        "base_price": "2500",
        "plans": ["financial"],
    },
    # Paid by the individual owner who creates the work: listed, never added to the quote
    {
        "slug": "resale-certificate", "kind": "owner", "order": 20,
        "name": "Resale certificate",
        "description": "Paid by the selling owner. Prepared and certified within 3 business days.",
        "price_text": "$250 per sale", "plans": MANAGED,
    },
    {
        "slug": "resale-certificate-update", "kind": "owner", "order": 21,
        "name": "Resale certificate update",
        "description": "Within 6 months of the original certificate.",
        "price_text": "$100", "plans": MANAGED,
    },
    {
        "slug": "delinquency-notice", "kind": "owner", "order": 22,
        "name": "30-day notice of delinquency",
        "description": "Charged to the delinquent owner.",
        "price_text": "$25 per notice", "plans": MANAGED,
    },
    {
        "slug": "collection-schedule", "kind": "owner", "order": 23,
        "name": "Schedule for attorney collection",
        "description": "Your board decides when an account goes to the attorney.",
        "price_text": "$150 per account", "plans": MANAGED,
    },
    {
        "slug": "owner-notices", "kind": "owner", "order": 24,
        "name": "Late-fee, fine, and violation notices",
        "description": "Charged to the owner at the board's request. The association keeps 100% of fines and late fees.",
        "price_text": "$25 each, plus postage", "plans": MANAGED,
    },
    {
        "slug": "mailed-statement", "kind": "owner", "order": 25,
        "name": "Mailed account statement",
        "description": "Electronic statements are free.",
        "price_text": "$5 each", "plans": MANAGED,
    },
    {
        "slug": "card-payments", "kind": "owner", "order": 26,
        "name": "Owner payments by credit card",
        "description": "Paid by the owner who chooses a card. Bank transfers and lockbox checks are free.",
        "price_text": "2.90%", "plans": MANAGED,
    },
]


def seed(apps, schema_editor):
    QuotePlan = apps.get_model("core", "QuotePlan")
    QuotePriceBand = apps.get_model("core", "QuotePriceBand")
    QuoteAddOn = apps.get_model("core", "QuoteAddOn")
    if QuotePlan.objects.exists():
        return  # never overwrite prices someone has already set

    plans = {}
    for spec in PLANS:
        plan = QuotePlan.objects.create(
            slug=spec["slug"], name=spec["name"], tagline=spec["tagline"],
            included=spec["included"], custom_note=spec["custom_note"],
            link_url=spec.get("link_url", ""), link_label=spec.get("link_label", ""),
            is_default=spec["is_default"], order=spec["order"],
        )
        plans[plan.slug] = plan
        for low, high, price in spec["bands"]:
            QuotePriceBand.objects.create(
                plan=plan, min_units=low, max_units=high,
                monthly_price=Decimal(price) if price is not None else None,
            )

    for spec in FEE_LINES:
        line = QuoteAddOn.objects.create(
            slug=spec["slug"], kind=spec["kind"], name=spec["name"],
            description=spec.get("description", ""),
            base_price=Decimal(spec.get("base_price", "0")),
            unit_price=Decimal(spec.get("unit_price", "0")),
            quantity_label=spec.get("quantity_label", ""),
            max_quantity=spec.get("max_quantity", 24),
            included_quantity=spec.get("included_quantity", 0),
            price_text=spec.get("price_text", ""),
            price_note=spec.get("price_note", ""),
            order=spec["order"],
        )
        line.plans.set([plans[slug] for slug in spec["plans"]])


def unseed(apps, schema_editor):
    apps.get_model("core", "QuoteAddOn").objects.all().delete()
    apps.get_model("core", "QuotePlan").objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [("core", "0001_initial")]

    operations = [migrations.RunPython(seed, unseed)]
