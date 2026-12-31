"""Send new inquiries to the Leads pipeline in HOA Fiscal.

Every quote request and contact-form message is posted to HOA Fiscal's lead
intake API, so the team works one list (Company > Leads in HOA Fiscal) instead
of an inbox.

Two settings switch it on, both from the Render environment:

    LEADS_API_URL   https://hoafiscal.com/api/leads/v1/intake/
    LEADS_API_KEY   the key from Leads > Website connections in HOA Fiscal

With either one missing nothing is sent and nothing breaks.

Sending is best effort. The notification email has already gone out by the
time this runs, so a slow or failed post is logged and swallowed: it must
never stop a board from seeing its confirmation page. A quote request that
didn't get through keeps ``crm_sent_at`` empty and can be sent again from the
admin or with ``manage.py send_leads_to_crm``. HOA Fiscal files each quote
once however many times it is sent.
"""
import logging
from urllib.parse import parse_qs, urlsplit

import requests
from django.conf import settings
from django.utils import timezone

from content_pipeline.leads import classify

logger = logging.getLogger(__name__)

# (connect, read) seconds. Short on purpose: a visitor is waiting on this.
TIMEOUT = (3.05, 5)


def is_configured():
    return bool(settings.LEADS_API_URL and settings.LEADS_API_KEY)


def attribution(request):
    """How the visitor found the site, from the hidden fields the pages add to every form."""
    if request is None:
        return {}
    landing = (request.POST.get('lead_landing') or '')[:500]
    referrer = (request.POST.get('lead_referrer') or '')[:500]
    query = parse_qs(urlsplit(landing).query)
    parts = urlsplit(landing)
    return {
        'channel': classify(referrer, landing, request.get_host().split(':')[0]),
        'landing_page': ((parts.path or '/') + (f'?{parts.query}' if parts.query else '')) if landing else '',
        'referrer': referrer,
        'utm_source': (query.get('utm_source') or [''])[0],
        'utm_medium': (query.get('utm_medium') or [''])[0],
        'utm_campaign': (query.get('utm_campaign') or [''])[0],
    }


def send(payload):
    """Post one lead. Returns True when HOA Fiscal has it; never raises."""
    if not is_configured():
        return False
    try:
        response = requests.post(
            settings.LEADS_API_URL,
            json=payload,
            headers={'Authorization': f'Bearer {settings.LEADS_API_KEY}'},
            timeout=TIMEOUT,
        )
    except requests.RequestException as exc:
        logger.error("Leads API could not be reached: %s", exc)
        return False
    if response.status_code not in (200, 201):
        logger.error("Leads API answered %s: %s", response.status_code, response.text[:200])
        return False
    return True


def _line_note(addon):
    included = addon.get('included') or 0
    if included:
        return f"{included} included"
    return addon.get('price_note') or ''


def quote_payload(quote, request=None):
    payload = {
        'external_id': f'quote:{quote.pk}',
        'source': 'quote',
        'association_name': quote.association_name,
        'units': quote.units,
        'state': quote.state,
        'community_type': quote.get_community_type_display() if quote.community_type else '',
        'current_management': quote.get_management_now_display() if quote.management_now else '',
        'contact_name': quote.name,
        'contact_email': quote.email,
        'contact_phone': quote.phone,
        'service': quote.plan_name,
        'monthly_estimate': str(quote.monthly_estimate) if quote.monthly_estimate is not None else None,
        'annual_estimate': str(quote.annual_estimate) if quote.annual_estimate is not None else None,
        'is_custom_quote': quote.is_custom,
        'quote_reference': quote.reference,
        'quote_lines': [
            {
                'name': addon.get('name', ''),
                'quantity': addon.get('quantity'),
                'annual': addon.get('annual'),
                'note': _line_note(addon),
            }
            for addon in (quote.addons or [])
        ],
        'message': quote.notes,
    }
    payload.update(attribution(request))
    return payload


def send_quote(quote, request=None):
    """Send a saved quote request and stamp it when it lands."""
    try:
        if not send(quote_payload(quote, request)):
            return False
        quote.crm_sent_at = timezone.now()
        quote.save(update_fields=['crm_sent_at'])
        return True
    except Exception:  # noqa: BLE001 - reporting a lead must never break the quote page
        logger.exception("send_quote failed for quote %s", getattr(quote, 'pk', None))
        return False


def tax_proposal_payload(proposal, request=None):
    lines = proposal.proposal.get('lines', [])
    payload = {
        'external_id': f'tax-proposal:{proposal.pk}',
        'source': 'quote',
        'association_name': proposal.association_name,
        'state': proposal.state,
        'contact_name': proposal.name,
        'contact_email': proposal.email,
        'contact_phone': proposal.phone,
        'service': 'HOA tax return preparation',
        'annual_estimate': str(proposal.total),
        'quote_reference': proposal.reference,
        'quote_lines': [{'name': line['name'], 'quantity': None, 'annual': line['amount'], 'note': line['note']}
                        for line in lines[:30]],
        'message': proposal.notes,
    }
    payload.update(attribution(request))
    return payload


def send_tax_proposal(proposal, request=None):
    """Send a saved tax proposal and stamp it when it lands."""
    try:
        if not send(tax_proposal_payload(proposal, request)):
            return False
        proposal.crm_sent_at = timezone.now()
        proposal.save(update_fields=['crm_sent_at'])
        return True
    except Exception:  # noqa: BLE001 - see send_quote
        logger.exception("send_tax_proposal failed for %s", getattr(proposal, 'pk', None))
        return False


def send_contact(first_name, last_name, email, phone, comments, request=None):
    """Send a contact-form message."""
    try:
        payload = {
            'source': 'contact',
            'contact_name': f'{first_name} {last_name}'.strip(),
            'contact_email': email,
            'contact_phone': phone or '',
            'message': comments,
        }
        payload.update(attribution(request))
        return send(payload)
    except Exception:  # noqa: BLE001 - see send_quote
        logger.exception("send_contact failed")
        return False
