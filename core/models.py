"""Instant quote: the price list a board sees on /quote/ and the requests it sends.

Prices live in the database so they can be changed in the Django admin without a deploy:

    QuotePlan       a service level (financial management, full management, software)
    QuotePriceBand  that plan's monthly fee for a range of units; no price = custom quote
    QuoteAddOn      a fee schedule line: an optional add-on, or a fee paid by an owner
    QuoteRequest    one board's request, with the estimate it was shown and its sales status
"""
import re
from decimal import Decimal

from django.db import models


class QuotePlan(models.Model):
    slug = models.SlugField(unique=True)
    name = models.CharField(max_length=80)
    tagline = models.CharField(max_length=200, help_text="One line under the plan name.")
    included = models.TextField(help_text="What the monthly fee covers. One item per line.")
    custom_note = models.CharField(
        max_length=250,
        blank=True,
        help_text="Shown in place of a price when no band has one for the board's size.",
    )
    link_url = models.URLField(blank=True, help_text="Optional 'learn more' link shown with the plan.")
    link_label = models.CharField(max_length=60, blank=True)
    is_default = models.BooleanField(default=False, help_text="Selected when the page opens.")
    active = models.BooleanField(default=True)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.name

    def included_items(self):
        return [line.strip() for line in self.included.splitlines() if line.strip()]

    def band_for(self, units):
        """The price band that covers `units`, or None."""
        for band in self.bands.all():
            if units >= band.min_units and (band.max_units is None or units <= band.max_units):
                return band
        return None


class QuotePriceBand(models.Model):
    plan = models.ForeignKey(QuotePlan, on_delete=models.CASCADE, related_name="bands")
    min_units = models.PositiveIntegerField(default=1)
    max_units = models.PositiveIntegerField(null=True, blank=True, help_text="Leave empty for 'and up'.")
    monthly_price = models.DecimalField(
        max_digits=9,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Leave empty to show 'custom quote' for this size instead of a price.",
    )

    class Meta:
        ordering = ["plan", "min_units"]

    def __str__(self):
        top = self.max_units if self.max_units is not None else "up"
        price = f"${self.monthly_price:,.0f}/mo" if self.monthly_price is not None else "custom"
        return f"{self.plan}: {self.min_units}-{top} units, {price}"


class QuoteAddOn(models.Model):
    """A line of the fee schedule beyond the monthly fee.

    kind "addon": the association can add it to the quote, and it counts in the yearly total.
    kind "owner": paid by the individual owner who causes the work (resale certificate, late
    notice). Listed on the page for transparency; never part of the association's total.
    """
    KIND_CHOICES = [
        ("addon", "Optional add-on, paid by the association"),
        ("owner", "Paid by the individual owner (listed only)"),
    ]

    slug = models.SlugField(unique=True)
    kind = models.CharField(max_length=10, choices=KIND_CHOICES, default="addon")
    name = models.CharField(max_length=120)
    description = models.CharField(max_length=250, blank=True)
    base_price = models.DecimalField(
        max_digits=9, decimal_places=2, default=Decimal("0"),
        help_text="Charged once a year when the add-on is chosen.",
    )
    unit_price = models.DecimalField(
        max_digits=9, decimal_places=2, default=Decimal("0"),
        help_text="Charged for each one (meeting, mailing, form) in a year.",
    )
    quantity_label = models.CharField(
        max_length=60, blank=True,
        help_text="e.g. 'meetings a year'. Leave empty for a simple yes/no add-on.",
    )
    max_quantity = models.PositiveSmallIntegerField(default=24)
    included_quantity = models.PositiveSmallIntegerField(
        default=0,
        help_text="How many are already covered by the monthly fee. Only the ones beyond this are charged.",
    )
    price_text = models.CharField(
        max_length=60, blank=True,
        help_text="Price as shown on the page, e.g. '$250 per sale'. Leave empty to build it from the prices above.",
    )
    price_note = models.CharField(
        max_length=120, blank=True, help_text="e.g. 'plus postage and printing at cost'.",
    )
    plans = models.ManyToManyField(QuotePlan, related_name="addons", blank=True)
    active = models.BooleanField(default=True)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "fee schedule line"

    def __str__(self):
        return self.name

    @property
    def selectable(self):
        return self.active and self.kind == "addon"

    @property
    def takes_quantity(self):
        return bool(self.quantity_label)

    def clamp_quantity(self, quantity):
        """How many of this line a request is for, kept between 1 and the limit.

        Reads the number the way the quote page's script does (the whole number
        at the start, so "2.0" is 2), so the price that is saved, emailed and
        confirmed is the price the board was shown. Nothing sent at all means
        the default; something sent that isn't a number counts as 1, as it
        does on the page.
        """
        if not self.takes_quantity:
            return 1
        if quantity is None:
            quantity = self.default_quantity
        elif not isinstance(quantity, int):
            match = re.match(r"\s*[+-]?\d+", str(quantity))
            quantity = int(match.group()) if match else 1
        return max(1, min(quantity, self.max_quantity))

    @property
    def default_quantity(self):
        return self.included_quantity or 1

    def annual_cost(self, quantity=1):
        """Yearly cost for this many; the first `included_quantity` are free."""
        billable = max(0, self.clamp_quantity(quantity) - self.included_quantity) if self.takes_quantity else 1
        return self.base_price + self.unit_price * billable

    @property
    def display_price(self):
        """Short price text for the page, e.g. '$150 each' or '$25 + $5 each'."""
        if self.price_text:
            return self.price_text

        def money(value):
            return f"${value:,.0f}" if value == value.to_integral_value() else f"${value:,.2f}"

        if self.takes_quantity and self.included_quantity:
            return f"{self.included_quantity} included, then {money(self.unit_price)} each"
        if self.takes_quantity:
            if self.base_price and self.unit_price:
                return f"{money(self.base_price)} + {money(self.unit_price)} each"
            return f"{money(self.unit_price)} each"
        return f"{money(self.base_price)} a year"


class ProposalTracking(models.Model):
    """What happens to a proposal page after it is made (core.proposal_views)."""

    first_viewed_at = models.DateTimeField("First opened", null=True, blank=True, editable=False)
    last_viewed_at = models.DateTimeField("Last opened", null=True, blank=True, editable=False)
    view_count = models.PositiveIntegerField("Times opened", default=0, editable=False)
    accepted_at = models.DateTimeField("Asked to go ahead", null=True, blank=True, editable=False)
    accepted_by = models.CharField(max_length=120, blank=True, editable=False)
    questions = models.JSONField(default=list, blank=True, editable=False,
                                 help_text="Asked from the proposal page, oldest first.")

    class Meta:
        abstract = True


class QuoteRequest(ProposalTracking):
    STATUS_CHOICES = [
        ("new", "New"),
        ("contacted", "Contacted"),
        ("proposal_sent", "Proposal sent"),
        ("won", "Won"),
        ("lost", "Lost"),
    ]
    COMMUNITY_CHOICES = [
        ("condo", "Condominium"),
        ("townhome", "Townhomes"),
        ("single_family", "Single-family homes"),
        ("mixed", "Mixed or other"),
    ]
    MANAGEMENT_CHOICES = [
        ("self", "Self-managed by the board"),
        ("leaving", "With a management company, looking to change"),
        ("new", "New association or developer turnover"),
        ("other", "Something else"),
    ]

    created = models.DateTimeField(auto_now_add=True, db_index=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="new", db_index=True)

    # What they asked for
    plan = models.ForeignKey(QuotePlan, null=True, blank=True, on_delete=models.SET_NULL, related_name="requests")
    plan_name = models.CharField(max_length=80)
    units = models.PositiveIntegerField()
    state = models.CharField(max_length=2)
    community_type = models.CharField(max_length=20, choices=COMMUNITY_CHOICES, blank=True)
    management_now = models.CharField(max_length=20, choices=MANAGEMENT_CHOICES, blank=True)
    addons = models.JSONField(default=list, blank=True, help_text="Add-ons chosen, with the yearly cost shown.")

    # What they were shown
    is_custom = models.BooleanField(default=False, help_text="No instant price was shown; needs a custom quote.")
    monthly_estimate = models.DecimalField(max_digits=9, decimal_places=2, null=True, blank=True)
    addons_annual = models.DecimalField(max_digits=9, decimal_places=2, default=Decimal("0"))
    annual_estimate = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    # Who asked
    name = models.CharField(max_length=120)
    email = models.EmailField()
    phone = models.CharField(max_length=30, blank=True)
    association_name = models.CharField(max_length=160)
    notes = models.TextField(blank=True)

    staff_notes = models.TextField(blank=True, help_text="Internal. Never shown to the board.")
    crm_sent_at = models.DateTimeField(
        "Sent to HOA Fiscal", null=True, blank=True, editable=False,
        help_text="When this request was filed in the Leads pipeline in HOA Fiscal. Empty: not sent yet.",
    )

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return f"{self.reference} {self.association_name} ({self.units} units)"

    @property
    def reference(self):
        return f"Q-{self.pk:05d}" if self.pk else "Q-new"


class TaxInquiry(models.Model):
    """A request for a tax return quote, sent from the form on /hoa-taxes/ (added Dec 2026).

    Boards ask about one association; management companies ask about a portfolio. Either way
    the team gets an email and the request is kept here so none is lost to a mail problem.
    """

    STATUS_CHOICES = QuoteRequest.STATUS_CHOICES
    WHO_CHOICES = [
        ("board", "Board member or treasurer"),
        ("manager", "Management company"),
        ("other", "Accountant, owner or someone else"),
    ]
    RETURN_CHOICES = [
        ("1120h", "Form 1120-H"),
        ("1120", "Form 1120"),
        ("unsure", "Not sure, please tell us"),
    ]
    YEAR_END_CHOICES = [
        ("calendar", "December 31"),
        ("fiscal", "Another month"),
        ("unsure", "Not sure"),
    ]
    BEHIND_CHOICES = [
        ("no", "No, we are current"),
        ("yes", "Yes, a year or more was missed"),
        ("unsure", "Not sure"),
    ]

    created = models.DateTimeField(auto_now_add=True, db_index=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="new", db_index=True)

    who = models.CharField("Who is asking", max_length=10, choices=WHO_CHOICES)
    organization = models.CharField("Association or company", max_length=160)
    state = models.CharField(max_length=2)
    associations = models.PositiveIntegerField("Number of associations", default=1)
    units = models.PositiveIntegerField("Units or homes", null=True, blank=True)
    return_type = models.CharField("Return", max_length=10, choices=RETURN_CHOICES, default="unsure")
    year_end = models.CharField("Tax year ends", max_length=10, choices=YEAR_END_CHOICES, default="calendar")
    behind = models.CharField("Behind on filings", max_length=10, choices=BEHIND_CHOICES, default="no")
    state_return = models.BooleanField("Wants the state return too", default=False)

    name = models.CharField(max_length=120)
    email = models.EmailField()
    phone = models.CharField(max_length=30, blank=True)
    notes = models.TextField(blank=True)

    staff_notes = models.TextField(blank=True, help_text="Internal. Never shown to the person who asked.")

    class Meta:
        ordering = ["-created"]
        verbose_name = "tax return request"
        verbose_name_plural = "tax return requests"

    def __str__(self):
        return f"{self.reference} {self.organization}"

    @property
    def reference(self):
        return f"T-{self.pk:05d}" if self.pk else "T-new"


class TaxProposal(ProposalTracking):
    """An instant tax return proposal from /tax-proposal/, exactly as the board was shown it."""

    MONTH_CHOICES = [(i, name) for i, name in enumerate(
        ["January", "February", "March", "April", "May", "June", "July", "August", "September",
         "October", "November", "December"], start=1)]
    EXTENSION_CHOICES = [("no", "No"), ("yes", "Yes"), ("unsure", "Not sure")]

    created = models.DateTimeField(auto_now_add=True, db_index=True)
    status = models.CharField(max_length=20, choices=QuoteRequest.STATUS_CHOICES, default="new", db_index=True)

    association_name = models.CharField(max_length=160)
    state = models.CharField(max_length=2)
    year_end_month = models.PositiveSmallIntegerField("Tax year ends", choices=MONTH_CHOICES, default=12)
    last_filed = models.CharField("Last tax year filed", max_length=10,
                                  help_text="The year its last filed tax year ended in, 'never' or 'unsure'.")
    extension = models.CharField("Filed an extension", max_length=10, choices=EXTENSION_CHOICES, default="unsure")

    proposal = models.JSONField(default=dict, help_text="The lines and prices shown (core.proposals).")
    total = models.DecimalField(max_digits=9, decimal_places=2)

    name = models.CharField(max_length=120)
    email = models.EmailField()
    phone = models.CharField(max_length=30, blank=True)
    notes = models.TextField(blank=True)

    staff_notes = models.TextField(blank=True, help_text="Internal. Never shown to the board.")
    crm_sent_at = models.DateTimeField("Sent to HOA Fiscal", null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return f"{self.reference} {self.association_name}"

    @property
    def reference(self):
        return f"TP-{self.pk:05d}" if self.pk else "TP-new"
