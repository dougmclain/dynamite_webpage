from django import forms

from .models import QuotePlan, QuoteRequest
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
