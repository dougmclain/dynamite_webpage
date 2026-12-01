"""Load the "Everything your association gets" list for the quote pages.

The HOA Fiscal tools mirror the what's-included page at hoafiscal.com/plans/ (the
Automate plan for software only; financial and full management add the work Dynamite
does). Edit the list in the admin under Core > What's included (groups).
"""
from django.db import migrations

FINANCIAL, FULL, SOFTWARE = "financial", "full", "software"
EVERY_PLAN = (FINANCIAL, FULL, SOFTWARE)

GROUPS = [
    {
        "name": "Your financial manager at Dynamite",
        "plans": (FINANCIAL, FULL),
        "items": [
            "A named financial manager who joins your board calls",
            "Monthly close and bank reconciliations, done for you",
            "Monthly financial package: balance sheet, revenues and expenses, budget-to-actual, and cash flows",
            "Assessments billed and owner payments processed",
            "Vendor bills coded, routed for board approval, and paid",
            "Collections escalated on a schedule",
            "Annual budget draft",
            "Federal Form 1120-H tax return",
            "Audit and CPA liaison",
            "One board meeting per quarter attended online",
            "Onboarding, with no setup fee",
        ],
    },
    {
        "name": "Full management adds",
        "plans": (FULL,),
        "items": [
            "Owner questions and maintenance requests answered",
            "Vendors and contracts coordinated within your approved budget",
            "Minutes drafted for the quarterly board meetings we attend",
            "Managed remotely, with no on-site visits",
        ],
    },
    {
        "name": "Owner payments and portal",
        "plans": EVERY_PLAN,
        "items": [
            "Owners pay online by bank transfer (ACH) or card",
            "Bank transfer (ACH) payments are free to owners",
            "Autopay for owners",
            "Online payments post straight to your ledger",
            "Owner portal for balances, payment history and documents",
        ],
    },
    {
        "name": "Accounting and reporting",
        "plans": EVERY_PLAN,
        "items": [
            "Full fund accounting: general ledger, per-fund balances and GAAP financial statements",
            "Assessments, special assessments, late fees and interest",
            "Budgets with budget-to-actual reporting",
            "Aging and delinquency tracking",
            "Bills, vendors and a board approval workflow",
            "Vendor checks printed and mailed",
            "Bank reconciliation",
            "Reserve studies and funding projections",
        ],
    },
    {
        "name": "Meetings, voting and governance",
        "plans": EVERY_PLAN,
        "items": [
            "Meetings, agendas, minutes and motions",
            "Elections and voting: proxies, quorum, sealed ballots and certification",
            "Board polls and amendment ballots",
            "Committee portal",
            "Architectural review requests with committee review and status history",
            "Violations, notices, fines and appeals",
            "Compliance and task tracking",
            "Governing documents with revision history",
        ],
    },
    {
        "name": "Maintenance and vendors",
        "plans": EVERY_PLAN,
        "items": [
            "Work orders with vendor bidding",
            "Vendor portal for insurance certificates and W-9s",
            "Rental and insurance tracking by unit",
        ],
    },
    {
        "name": "Notices and communication",
        "plans": EVERY_PLAN,
        "items": [
            "Notices and announcements to owners",
            "Email delivery of notices for owners who consent to it",
            "Letters mailed for you first class, priority or overnight, at postage and printing cost",
            "Association calendar",
            "Owner inbox for questions and requests",
            "Document library for owners and the board",
        ],
    },
    {
        "name": "When a unit sells",
        "plans": EVERY_PLAN,
        "items": [
            "Resale certificates generated from live data",
            "Title and escrow document sharing, transfer fees and payoff figures",
        ],
    },
    {
        "name": "SAM, the built-in AI assistant",
        "plans": EVERY_PLAN,
        "items": [
            "Answers questions from your live books and governing documents",
            "Drafts letters and meeting minutes for a person to review",
            "Reads an uploaded invoice and drafts the bill",
        ],
    },
]


def load(apps, schema_editor):
    QuotePlan = apps.get_model("core", "QuotePlan")
    QuoteIncludedGroup = apps.get_model("core", "QuoteIncludedGroup")
    plans = {plan.slug: plan for plan in QuotePlan.objects.all()}
    for order, spec in enumerate(GROUPS, start=1):
        group, _ = QuoteIncludedGroup.objects.update_or_create(
            name=spec["name"],
            defaults={"items": "\n".join(spec["items"]), "order": order * 10, "active": True},
        )
        group.plans.set([plans[slug] for slug in spec["plans"] if slug in plans])


def unload(apps, schema_editor):
    QuoteIncludedGroup = apps.get_model("core", "QuoteIncludedGroup")
    QuoteIncludedGroup.objects.filter(name__in=[spec["name"] for spec in GROUPS]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0004_quoteincludedgroup"),
    ]

    operations = [
        migrations.RunPython(load, unload),
    ]
