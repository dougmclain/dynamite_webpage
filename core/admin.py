from django.contrib import admin, messages
from django.utils.html import format_html

from . import crm
from .models import QuoteAddOn, QuotePlan, QuotePriceBand, QuoteRequest, TaxInquiry, TaxProposal


TRACKING = ("proposal_page", "view_count", "first_viewed_at", "last_viewed_at", "accepted_at", "accepted_by",
            "questions")


class ProposalPageLink:
    """A link to the page the board sees. Opening it signed in here doesn't count as a view."""

    @admin.display(description="Proposal page")
    def proposal_page(self, obj):
        from .proposal_views import proposal_url
        return format_html('<a href="{0}" target="_blank" rel="noopener">Open the proposal</a>', proposal_url(obj))


class QuotePriceBandInline(admin.TabularInline):
    model = QuotePriceBand
    extra = 1


@admin.register(QuotePlan)
class QuotePlanAdmin(admin.ModelAdmin):
    """Service levels on the instant quote page. Edit a band's price here to change the page."""

    list_display = ("name", "slug", "price_bands", "is_default", "active", "order")
    list_editable = ("active", "order")
    prepopulated_fields = {"slug": ("name",)}
    inlines = [QuotePriceBandInline]

    @admin.display(description="Monthly price by size")
    def price_bands(self, obj):
        parts = []
        for band in obj.bands.all():
            top = band.max_units if band.max_units is not None else "+"
            size = f"{band.min_units}{top}" if top == "+" else f"{band.min_units}-{top}"
            price = f"${band.monthly_price:,.0f}" if band.monthly_price is not None else "custom"
            parts.append(f"{size}: {price}")
        return " | ".join(parts) or "custom quote for every size"


@admin.register(QuoteAddOn)
class QuoteAddOnAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "display_price", "applies_to", "active", "order")
    list_editable = ("active", "order")
    list_filter = ("kind", "active", "plans")
    prepopulated_fields = {"slug": ("name",)}
    filter_horizontal = ("plans",)

    @admin.display(description="Plans")
    def applies_to(self, obj):
        return ", ".join(plan.name for plan in obj.plans.all())


@admin.register(QuoteRequest)
class QuoteRequestAdmin(ProposalPageLink, admin.ModelAdmin):
    """Every request sent from /quote/. Doubles as the pipeline list: set the status as it moves."""

    list_display = ("reference", "created", "association_name", "units", "state", "plan_name",
                    "estimate", "name", "phone", "view_count", "accepted_at", "status", "in_hoa_fiscal")
    list_editable = ("status",)
    list_filter = ("status", "is_custom", "plan", "state")
    search_fields = ("association_name", "name", "email", "phone")
    date_hierarchy = "created"
    readonly_fields = ("created", "plan", "plan_name", "units", "state", "community_type",
                       "management_now", "addons", "is_custom", "monthly_estimate",
                       "addons_annual", "annual_estimate", "crm_sent_at") + TRACKING
    actions = ["send_to_hoa_fiscal"]
    fieldsets = (
        ("Follow-up", {"fields": ("status", "staff_notes", "crm_sent_at")}),
        ("Their proposal page", {"fields": TRACKING}),
        ("Who asked", {"fields": ("name", "association_name", "email", "phone", "notes")}),
        ("What they asked for", {"fields": ("created", "plan_name", "units", "state",
                                            "community_type", "management_now", "addons")}),
        ("What they were shown", {"fields": ("is_custom", "monthly_estimate",
                                             "addons_annual", "annual_estimate")}),
    )

    def has_add_permission(self, request):
        # Requests come from the quote page, which prices them. The form here
        # could not: the priced fields are read-only.
        return False

    @admin.display(description="Estimate")
    def estimate(self, obj):
        if obj.monthly_estimate is None:
            return "custom"
        return f"${obj.monthly_estimate:,.0f}/mo"

    @admin.display(description="In HOA Fiscal", boolean=True)
    def in_hoa_fiscal(self, obj):
        return obj.crm_sent_at is not None

    @admin.action(description="Send to the Leads pipeline in HOA Fiscal")
    def send_to_hoa_fiscal(self, request, queryset):
        """Send, or send again, the selected requests. HOA Fiscal files each one once."""
        if not crm.is_configured():
            self.message_user(request, "LEADS_API_URL and LEADS_API_KEY are not set, so nothing was sent.",
                              level=messages.ERROR)
            return
        sent = sum(1 for quote in queryset if crm.send_quote(quote))
        failed = queryset.count() - sent
        if sent:
            self.message_user(request, f"{sent} sent to HOA Fiscal.", level=messages.SUCCESS)
        if failed:
            self.message_user(request, f"{failed} could not be sent. Check the logs and try again.",
                              level=messages.ERROR)


@admin.register(TaxInquiry)
class TaxInquiryAdmin(admin.ModelAdmin):
    """Every request sent from the form on /hoa-taxes/. Set the status as it moves."""

    list_display = ("reference", "created", "organization", "who", "state", "associations",
                    "return_type", "behind", "name", "phone", "status")
    list_editable = ("status",)
    list_filter = ("status", "who", "return_type", "behind", "state")
    search_fields = ("organization", "name", "email", "phone")
    date_hierarchy = "created"
    readonly_fields = ("created",)
    fieldsets = (
        ("Follow-up", {"fields": ("status", "staff_notes")}),
        ("Who asked", {"fields": ("name", "email", "phone", "who", "organization", "notes")}),
        ("What they asked for", {"fields": ("created", "state", "associations", "units", "return_type",
                                            "state_return", "year_end", "behind")}),
    )

    def has_add_permission(self, request):
        return False


@admin.register(TaxProposal)
class TaxProposalAdmin(ProposalPageLink, admin.ModelAdmin):
    """Every instant proposal from /tax-proposal/. Set the status as it moves."""

    list_display = ("reference", "created", "association_name", "state", "last_filed", "total", "name", "phone",
                    "view_count", "accepted_at", "status")
    list_editable = ("status",)
    list_filter = ("status", "state")
    search_fields = ("association_name", "name", "email", "phone")
    date_hierarchy = "created"
    readonly_fields = ("created", "association_name", "state", "year_end_month", "last_filed", "extension",
                       "proposal", "total", "crm_sent_at") + TRACKING
    fieldsets = (
        ("Follow-up", {"fields": ("status", "staff_notes", "crm_sent_at")}),
        ("Their proposal page", {"fields": TRACKING}),
        ("Who asked", {"fields": ("name", "email", "phone", "notes")}),
        ("What they told us", {"fields": ("created", "association_name", "state", "year_end_month", "last_filed",
                                          "extension")}),
        ("What they were shown", {"fields": ("total", "proposal")}),
    )

    def has_add_permission(self, request):
        return False
