from django import forms

from .models import QuotePlan, QuoteRequest, TaxInquiry, TaxProposal
from .proposals import FILED_NEVER, FILED_UNSURE
from .quotes import US_STATES


class ContactForm(forms.Form):
    first_name = forms.CharField(max_length=100, required=True)
    last_name = forms.CharField(max_length=100, required=True)
    email = forms.EmailField(required=True)
    phone = forms.CharField(max_length=20, required=False)
    comments = forms.CharField(widget=forms.Textarea, required=True)


class QuoteRequestForm(forms.Form):
    """The instant quote form. Add-on choices are read straight from POST in core.quotes."""

    plan = forms.ModelChoiceField(
        queryset=QuotePlan.objects.filter(active=True),
        to_field_name="slug",
        error_messages={"required": "Choose a service level.", "invalid_choice": "Choose a service level."},
    )
    units = forms.IntegerField(
        min_value=1,
        max_value=20000,
        error_messages={
            "required": "Enter the number of units or homes.",
            "invalid": "Enter the number of units or homes.",
            "min_value": "Enter the number of units or homes.",
        },
    )
    state = forms.ChoiceField(
        choices=[("", "Select a state")] + US_STATES,
        error_messages={"required": "Select your state."},
    )
    community_type = forms.ChoiceField(choices=[("", "")] + QuoteRequest.COMMUNITY_CHOICES, required=False)
    management_now = forms.ChoiceField(choices=[("", "")] + QuoteRequest.MANAGEMENT_CHOICES, required=False)

    name = forms.CharField(max_length=120, error_messages={"required": "Enter your name."})
    email = forms.EmailField(error_messages={"required": "Enter your email address."})
    phone = forms.CharField(max_length=30, required=False)
    association_name = forms.CharField(
        max_length=160, error_messages={"required": "Enter your association's name."}
    )
    notes = forms.CharField(widget=forms.Textarea, required=False, max_length=3000)


class TaxInquiryForm(forms.Form):
    """The tax return request form on /hoa-taxes/."""

    who = forms.ChoiceField(
        choices=TaxInquiry.WHO_CHOICES,
        error_messages={"required": "Tell us who is asking.", "invalid_choice": "Tell us who is asking."},
    )
    organization = forms.CharField(
        max_length=160, error_messages={"required": "Enter the association's or company's name."}
    )
    state = forms.ChoiceField(
        choices=[("", "Select a state")] + US_STATES,
        error_messages={"required": "Select the state.", "invalid_choice": "Select the state."},
    )
    associations = forms.IntegerField(
        min_value=1, max_value=5000, required=False,
        error_messages={"invalid": "Enter how many associations.", "min_value": "Enter how many associations."},
    )
    units = forms.IntegerField(
        min_value=1, max_value=100000, required=False,
        error_messages={"invalid": "Enter the number of units or homes.",
                        "min_value": "Enter the number of units or homes."},
    )
    return_type = forms.ChoiceField(choices=TaxInquiry.RETURN_CHOICES, required=False)
    year_end = forms.ChoiceField(choices=TaxInquiry.YEAR_END_CHOICES, required=False)
    behind = forms.ChoiceField(choices=TaxInquiry.BEHIND_CHOICES, required=False)
    state_return = forms.BooleanField(required=False)

    name = forms.CharField(max_length=120, error_messages={"required": "Enter your name."})
    email = forms.EmailField(error_messages={"required": "Enter your email address.",
                                             "invalid": "Enter a valid email address."})
    phone = forms.CharField(max_length=30, required=False)
    notes = forms.CharField(widget=forms.Textarea, required=False, max_length=3000)


def last_filed_choices(today):
    """The years a last filed return can have ended in, newest first."""
    return ([(str(year), str(year)) for year in range(today.year, today.year - 9, -1)]
            + [(FILED_NEVER, "It has never filed"), (FILED_UNSURE, "Not sure")])


class TaxProposalForm(forms.Form):
    """The few questions an instant tax proposal needs. Everything else waits for the engagement."""

    association_name = forms.CharField(
        max_length=160, error_messages={"required": "Enter your association's name."})
    state = forms.ChoiceField(
        choices=[("", "Select a state")] + US_STATES,
        error_messages={"required": "Select your state.", "invalid_choice": "Select your state."})
    year_end_month = forms.TypedChoiceField(
        choices=TaxProposal.MONTH_CHOICES, coerce=int,
        error_messages={"required": "Choose the month your tax year ends.",
                        "invalid_choice": "Choose the month your tax year ends."})
    last_filed = forms.ChoiceField(
        error_messages={"required": "Tell us the last year the association filed a tax return.",
                        "invalid_choice": "Tell us the last year the association filed a tax return."})
    extension = forms.ChoiceField(choices=TaxProposal.EXTENSION_CHOICES, required=False)

    name = forms.CharField(max_length=120, error_messages={"required": "Enter your name."})
    email = forms.EmailField(error_messages={"required": "Enter your email address.",
                                             "invalid": "Enter a valid email address."})
    phone = forms.CharField(max_length=30, required=False)
    notes = forms.CharField(widget=forms.Textarea, required=False, max_length=3000)

    def __init__(self, *args, today, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["last_filed"].choices = last_filed_choices(today)
