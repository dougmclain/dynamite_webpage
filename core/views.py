from django.shortcuts import render, redirect
from django.http import Http404
from django.contrib import messages
from django.core import signing
from django.core.mail import EmailMessage, get_connection, send_mail
from django.conf import settings
from django.urls import reverse
from django.utils.safestring import mark_safe
from content_pipeline.leads import record_lead
from . import crm, pitch, state_taxes
from .forms import ContactForm, QuoteRequestForm, TaxInquiryForm
from .models import QuoteRequest, TaxInquiry
from .quotes import US_STATES, active_plans, build_quote, pricing_payload
from honeypot.decorators import check_honeypot  # Add this import
from decimal import Decimal
import json
import logging
import requests
import time

logger = logging.getLogger(__name__)

TURNSTILE_VERIFY_URL = 'https://challenges.cloudflare.com/turnstile/v0/siteverify'


def turnstile_passed(request):
    """
    Verify the Cloudflare Turnstile token posted with a form.

    Returns True when the token checks out, or when Turnstile isn't configured
    (so a missing env var degrades to "no check" rather than a broken form).
    Returns False for a missing/invalid token or a Cloudflare error.
    """
    secret = settings.TURNSTILE_SECRET_KEY
    if not secret:
        logger.warning("TURNSTILE_SECRET_KEY not set; skipping Turnstile verification")
        return True

    token = request.POST.get('cf-turnstile-response', '')
    if not token:
        return False

    payload = {'secret': secret, 'response': token}
    remote_ip = request.META.get('HTTP_X_FORWARDED_FOR', '').split(',')[0].strip() \
        or request.META.get('REMOTE_ADDR')
    if remote_ip:
        payload['remoteip'] = remote_ip

    try:
        resp = requests.post(TURNSTILE_VERIFY_URL, data=payload, timeout=5)
        result = resp.json()
    except (requests.RequestException, ValueError) as e:
        logger.error("Turnstile verification request failed: %s", e)
        return False

    if not result.get('success'):
        logger.info("Turnstile rejected submission: %s", result.get('error-codes'))
    return bool(result.get('success'))

# Create your views here.
def home(request):
    return render(request, 'core/home.html')

def location_detail(request, location_type, location_name=None, state_name=None):
    """
    View to handle location pages for both states and cities.
    
    Args:
        location_type: Either 'state' or 'city'
        location_name: Name of the location (state or city)
        state_name: Name of the state (only used for city pages)
    """
    # Dictionary of available locations with their image paths
    states = {
        'california': {
            'name': 'California',
            'image_path': 'images/locations/california.jpg',
            'intro': "From coastal condo towers to inland planned communities, California HOAs operate under some of the most detailed common-interest laws in the country. Dynamite Management gives California boards dedicated accounting, fraud protection, and financial oversight built for that complexity.",
            'law': "California community associations are governed by the Davis-Stirling Common Interest Development Act (Civil Code §4000 et seq.), which sets detailed rules for annual budgets, reserve funding, owner disclosures, and assessment collection. Boards must distribute an annual budget report each year — including a pro forma operating budget and a reserve funding disclosure — and most associations must complete a full reserve study at least every three years, reviewing it annually. We keep your financial statements, reserve reporting, and required disclosures accurate and on schedule so your California board stays compliant.",
        },
        'florida': {
            'name': 'Florida',
            'image_path': 'images/locations/florida.jpg',
            'intro': "Florida's condominium and HOA communities — especially along the coast — face the nation's most demanding financial and structural-reserve requirements. Dynamite Management helps Florida boards stay funded, compliant, and audit-ready.",
            'law': "Florida condominiums fall under Chapter 718 and HOAs under Chapter 720 of the Florida Statutes. Following the 2021 Surfside collapse, the state now requires milestone inspections and Structural Integrity Reserve Studies (SIRS) for condominium and cooperative buildings three or more habitable stories tall, and reserves for the SIRS structural components generally can no longer be waived. Under 2025's HB 913, boards gained more funding flexibility — including special assessments, loans, or lines of credit, and a limited pause after a milestone inspection — making accurate reserve reporting, financial statements, and Form 1120-H tax preparation more important than ever.",
        },
        'georgia': {
            'name': 'Georgia',
            'image_path': 'images/locations/georgia.jpg',
            'intro': "Georgia's fast-growing metro and suburban communities depend on sound association finances to protect property values. Dynamite Management provides Georgia HOA and condo boards with professional accounting and fraud-protection controls.",
            'law': "Georgia associations are typically governed by the Georgia Property Owners' Association Act (O.C.G.A. §44-3-220 et seq.) or the Georgia Condominium Act (O.C.G.A. §44-3-70 et seq.), depending on how the community was organized. A major 2026 reform — the Georgia Property Owners' Bill of Rights Act (SB 406) — adds Secretary of State registration, a 10-year financial-records retention rule, and new assessment and payment-application requirements, with most provisions taking effect January 1, 2027. Sound bookkeeping and long-term financial records will be essential for compliance, and that is exactly what we provide.",
        },
        'hawaii': {
            'name': 'Hawaii',
            'image_path': 'images/locations/hawaii.jpg',
            'intro': "Hawaii's condominium associations manage high-value property in a unique island market, where careful financial stewardship is essential. Dynamite Management delivers islands-wide associations dependable accounting and reserve oversight.",
            'law': "Hawaii condominiums are governed by HRS Chapter 514B (the Condominium Property Act), with planned community associations covered under HRS Chapter 421J. Chapter 514B requires condominium boards to base their budgets on a reserve study and to fund replacement reserves at statutory levels, with the study reviewed at least every three years; Chapter 421J communities have fewer explicit reserve mandates but face the same long-term risks. We manage your financial statements, reserve reporting, and tax filings so your Hawaii board can meet those obligations with confidence.",
        },
        'illinois': {
            'name': 'Illinois',
            'image_path': 'images/locations/illinois.jpg',
            'intro': "From Chicago high-rises to suburban townhome communities, Illinois associations operate under detailed condominium and common-interest statutes. Dynamite Management keeps Illinois boards' books accurate and their owners informed.",
            'law': "Illinois condominiums are governed by the Condominium Property Act (765 ILCS 605), and many non-condominium communities by the Common Interest Community Association Act (765 ILCS 160). Both require boards to budget for reasonable reserves for capital expenditures and deferred maintenance and to disclose reserve allocations to owners, though Illinois does not mandate reserve studies on a fixed schedule. We provide the transparent financial statements and recordkeeping that keep your association compliant and owner requests easy to answer.",
        },
        'new-york': {
            'name': 'New York',
            'image_path': 'images/locations/new-york.jpg',
            'intro': "New York's condos and co-ops carry significant financial responsibility in one of the country's most demanding real-estate markets. Dynamite Management supports New York boards with rigorous accounting and reserve oversight.",
            'law': "New York condominiums are formed under the Condominium Act (Article 9-B of the Real Property Law), while cooperatives are organized as corporations governed largely by the Business Corporation Law and their proprietary leases. The two structures carry different financial, reporting, and tax considerations — including whether a condominium files Form 1120-H. We handle the accounting, reserve tracking, and association tax preparation that keep your New York community financially sound.",
        },
        'oregon': {
            'name': 'Oregon',
            'image_path': 'images/locations/oregon.jpg',
            'intro': "Oregon's planned communities and condominiums are required to plan ahead financially — and Dynamite Management helps Oregon boards do exactly that with dependable accounting and reserve reporting.",
            'law': "Oregon associations are governed by the Oregon Planned Community Act (ORS Chapter 94) and the Oregon Condominium Act (ORS Chapter 100), which require a reserve account, a reserve study, and a maintenance plan for most communities (ORS 94.595 and ORS 100.175). Boards must review or update the reserve study and fund the reserve account, with only limited owner-approved opportunities to skip funding in a given year. We keep your reserve schedules, financial statements, and filings accurate so your association meets Oregon's requirements.",
        },
        'texas': {
            'name': 'Texas',
            'image_path': 'images/locations/texas.jpg',
            'intro': "Texas's fast-growing HOA and condo communities need finances that scale with them. Dynamite Management gives Texas boards professional accounting, collections support, and fraud protection.",
            'law': "Texas HOAs are governed by the Texas Residential Property Owners Protection Act (Chapter 209 of the Property Code), and condominiums by the Texas Uniform Condominium Act (Chapter 82, for declarations recorded on or after January 1, 1994). These statutes set rules for assessments, collections, records retention, and owner notices, but Texas does not mandate reserve studies — making proactive reserve reporting and clear financial statements a best practice. We also handle Form 1120-H tax preparation, a common need for both HOAs and condos.",
        },
        'washington': {
            'name': 'Washington',
            'image_path': 'images/locations/washington.jpg',
            'intro': "Washington associations are in the middle of a major legal transition, and Dynamite Management helps Washington boards — especially self-managed condos — stay compliant and financially healthy.",
            'law': "Washington's common-interest communities are increasingly governed by the Washington Uniform Common Interest Ownership Act (WUCIOA, RCW 64.90), which sets requirements for budgets, reserve studies, and reserve funding. Under 2024's \"WUCIOA for All\" law (SB 5796), WUCIOA will apply to essentially all condominiums and HOAs regardless of formation date starting January 1, 2028, repealing the older Condominium Act (RCW 64.34) and Homeowners' Associations Act (RCW 64.38) — and some provisions, including reserve studies and budget rules, already apply retroactively. We keep your reserve studies, financial statements, and disclosures aligned with WUCIOA so your board stays ahead of the transition.",
        },
    }

    cities = {
        'san-francisco': {
            'name': 'San Francisco',
            'state': 'California',
            'image_path': 'images/locations/cities/san-francisco.jpg',
            'intro': "San Francisco's dense condominium market and high property values make professional association finances essential. Dynamite Management serves San Francisco condo and HOA boards with dedicated accounting and oversight.",
            'law': "San Francisco associations operate under California's Davis-Stirling Common Interest Development Act (Civil Code §4000 et seq.), with its detailed budget, reserve-funding, and annual disclosure requirements; most associations complete a full reserve study at least every three years. There is no separate San Francisco condo ordinance, so state law controls — and the city's older, high-value buildings make reserve planning especially important. We keep your reserves, financial statements, and disclosures accurate so your board can protect owners' investments.",
        },
        'miami': {
            'name': 'Miami',
            'state': 'Florida',
            'image_path': 'images/locations/cities/miami.jpg',
            'intro': "Miami's coastal condo towers face Florida's most stringent structural and reserve requirements. Dynamite Management helps Miami boards stay funded, compliant, and audit-ready.",
            'law': "Miami-area condominiums fall under Florida's Chapter 718 and the state's post-Surfside milestone inspection and Structural Integrity Reserve Study (SIRS) requirements, which apply to buildings three or more habitable stories tall. Reserves for the SIRS structural components generally cannot be waived, though 2025's HB 913 added funding flexibility such as special assessments, loans, and lines of credit, plus a limited post-inspection pause. Miami's older coastal high-rises make accurate reserve reporting, financial statements, and Form 1120-H tax preparation especially important.",
        },
        'chicago': {
            'name': 'Chicago',
            'state': 'Illinois',
            'image_path': 'images/locations/cities/chicago.jpg',
            'intro': "Chicago's high-rise condominiums and the City's own condominium ordinance add a layer of complexity for boards. Dynamite Management keeps Chicago associations' finances accurate and transparent.",
            'law': "Chicago condominiums are governed by the Illinois Condominium Property Act (765 ILCS 605) and the City of Chicago Condominium Ordinance (Municipal Code Chapter 13-72), which gives owners strong record-inspection rights — including access to financial books and records for the current and 10 preceding fiscal years. Boards must also retain key disclosure documents for several years. We provide the organized financial statements and recordkeeping that make compliance and owner requests straightforward.",
        },
        'portland': {
            'name': 'Portland',
            'state': 'Oregon',
            'image_path': 'images/locations/cities/portland.jpg',
            'intro': "Portland's condos and planned communities must fund reserves for the long term, and Dynamite Management helps Portland boards plan and report with confidence.",
            'law': "Portland associations follow Oregon's Planned Community Act (ORS Chapter 94) and Condominium Act (ORS Chapter 100), which require a reserve account, a reserve study, and a maintenance plan for most communities (ORS 94.595 and ORS 100.175). Boards must review or update the study and fund reserves, with only limited owner-approved exceptions. There is no separate Portland condo ordinance, so ongoing reserve reporting and financial statements are what keep boards aligned with state law.",
        }
    }
    
    # Determine which location data to use based on URL parameters
    if location_type == 'state':
        location = states.get(location_name)
    else:  # City
        location = cities.get(location_name)

    # Unknown / legacy location slugs must return 404. Otherwise the template
    # renders an empty page (HTTP 200) that Google flags as a thin duplicate
    # (e.g. old URLs like /locations/washington-condo-association-accounting/...).
    if not location:
        raise Http404("Location not found")

    context = {
        'location': location,
        'location_type': location_type,
    }

    return render(request, 'core/location_detail.html', context)

def financial_management(request):
    """
    View for the condo financial management page
    """
    return render(request, 'core/financial_management.html')

def about(request):
    """
    View for the about page
    """
    return render(request, 'core/about.html')

TAX_SALT = 'core.tax'


def _notify_tax_inquiry(request, inquiry):
    """Email the team about a tax return request. It is already saved, so a mail failure
    is logged and never shown to the person who asked."""
    count = inquiry.associations or 1
    size = f'{count} associations' if count > 1 else (f'{inquiry.units} units' if inquiry.units else '1 association')
    subject = (f'TAX RETURN REQUEST {inquiry.reference}: {inquiry.organization}, {inquiry.state}, '
               f'{size}, {inquiry.get_return_type_display()}')
    lines = [
        f'{inquiry.name} asked about tax return preparation on dynamitemanagement.com/hoa-taxes/.',
        '',
        f'Who:            {inquiry.get_who_display()}',
        f'Organization:   {inquiry.organization}',
        f'State:          {inquiry.state}',
        f'Associations:   {count}',
        f'Units:          {inquiry.units or "not given"}',
        f'Return:         {inquiry.get_return_type_display()}',
        f'State return:   {"yes, wants it" if inquiry.state_return else "not asked for"}',
        f'Tax year ends:  {inquiry.get_year_end_display()}',
        f'Behind:         {inquiry.get_behind_display()}',
        '',
        f'Name:   {inquiry.name}',
        f'Email:  {inquiry.email}',
        f'Phone:  {inquiry.phone or "not given"}',
    ]
    if inquiry.notes:
        lines += ['', 'Notes:', inquiry.notes]
    lines += [
        '',
        'Reply to this email to answer them directly.',
        'Record: ' + request.build_absolute_uri(reverse('admin:core_taxinquiry_change', args=[inquiry.pk])),
    ]
    try:
        EmailMessage(
            subject=subject[:200],
            body='\n'.join(lines),
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=settings.QUOTE_NOTIFY_EMAILS,
            reply_to=[inquiry.email],
            connection=get_connection(timeout=10),
        ).send(fail_silently=False)
    except Exception:  # noqa: BLE001 -- the request is saved; never lose it over a mail error
        logger.exception('Could not email tax return request %s', inquiry.reference)


def _tax_crm_message(inquiry):
    """The request as one plain message for the Leads pipeline in HOA Fiscal."""
    parts = [
        f'Tax return request {inquiry.reference} from /hoa-taxes/.',
        f'{inquiry.get_who_display()}: {inquiry.organization} ({inquiry.state}).',
        f'Associations: {inquiry.associations or 1}. Units: {inquiry.units or "not given"}.',
        f'Return: {inquiry.get_return_type_display()}. State return: {"yes" if inquiry.state_return else "no"}.',
        f'Tax year ends: {inquiry.get_year_end_display()}. Behind: {inquiry.get_behind_display()}.',
    ]
    if inquiry.notes:
        parts.append(inquiry.notes)
    return '\n'.join(parts)


@check_honeypot
def hoa_taxes(request):
    """
    HOA tax preparation page, with the tax return request form at #tax-request.
    """
    # The "Pick your state" box near the top submits ?state_page=<slug> when
    # JavaScript is off; send it to that state's page.
    state_page = state_taxes.BY_SLUG.get(str(request.GET.get('state_page', '')))
    if request.method != 'POST' and state_page:
        return redirect('core:hoa_taxes_state', state_slug=state_page['slug'])

    errors = []
    sent = request.GET.get('sent') == '1'
    initial = {}

    if request.method == 'POST':
        form = TaxInquiryForm(request.POST)
        if _form_sent_too_fast(request, TAX_SALT):
            errors.append('That went through faster than we expected. Please check your details and send again.')
        elif not turnstile_passed(request):
            errors.append("We couldn't confirm you're not a robot. Please try sending the form again.")
        elif form.is_valid():
            data = form.cleaned_data
            inquiry = TaxInquiry.objects.create(
                who=data['who'],
                organization=_one_line(data['organization']),
                state=data['state'],
                associations=data['associations'] or 1,
                units=data['units'],
                return_type=data['return_type'] or 'unsure',
                year_end=data['year_end'] or 'unsure',
                behind=data['behind'] or 'unsure',
                state_return=data['state_return'],
                name=_one_line(data['name']),
                email=data['email'],
                phone=_one_line(data['phone']),
                notes=data['notes'],
            )
            _notify_tax_inquiry(request, inquiry)
            record_lead(request, 'tax')
            first, _, last = inquiry.name.partition(' ')
            crm.send_contact(first, last, inquiry.email, inquiry.phone, _tax_crm_message(inquiry), request)
            return redirect(reverse('core:hoa_taxes') + '?sent=1#tax-request')
        else:
            for field_errors in form.errors.values():
                errors.extend(field_errors)
        fields = ('who', 'organization', 'state', 'associations', 'units', 'return_type',
                  'year_end', 'behind', 'name', 'email', 'phone')
        initial = {f: _one_line(request.POST.get(f, ''))[:200] for f in fields}
        initial['notes'] = str(request.POST.get('notes', ''))[:3000]
        initial['state_return'] = bool(request.POST.get('state_return'))
    else:
        # Links from the state pages (/hoa-taxes/<state>/) arrive as ?state=XX.
        code = str(request.GET.get('state', '')).upper()
        if code in dict(US_STATES):
            initial['state'] = code
            initial['state_return'] = request.GET.get('state_return') == '1'

    return render(request, 'core/hoa_taxes.html', {
        'sent': sent,
        'errors': errors,
        'initial': initial,
        'states': US_STATES,
        'who_choices': TaxInquiry.WHO_CHOICES,
        'return_choices': TaxInquiry.RETURN_CHOICES,
        'year_end_choices': TaxInquiry.YEAR_END_CHOICES,
        'behind_choices': TaxInquiry.BEHIND_CHOICES,
        'started': signing.dumps(time.time(), salt=TAX_SALT),
        'turnstile_site_key': settings.TURNSTILE_SITE_KEY,
        'tax_states': state_taxes.STATE_TAXES,
    })

def hoa_taxes_state(request, state_slug):
    """
    One state's HOA tax page: what the state wants from an association that files
    Form 1120-H, and what we charge. Facts live in core/state_taxes.py.
    """
    state = state_taxes.BY_SLUG.get(state_slug)
    if state is None:
        raise Http404('No such state')
    name = state['name']
    may_owe = state_taxes.may_owe_state_return(state)
    faqs = state_taxes.faqs(state)
    url = request.build_absolute_uri(reverse('core:hoa_taxes_state', args=[state['slug']]))
    if may_owe:
        description = (f"Does your {name} HOA file a state tax return? {state['answer']} We prepare Form 1120-H "
                       f"for ${state_taxes.FEDERAL_PRICE} and the {name} return for ${state_taxes.STATE_PRICE}.")
    else:
        description = (f"Does your {name} HOA file a state tax return? {state['answer']} We prepare Form 1120-H "
                       f"for ${state_taxes.FEDERAL_PRICE} flat.")
    offers = [{
        '@type': 'Offer', 'name': 'Federal Form 1120-H preparation',
        'price': str(state_taxes.FEDERAL_PRICE), 'priceCurrency': 'USD',
    }]
    if may_owe:
        offers.append({
            '@type': 'Offer', 'name': f'{name} state return preparation',
            'price': str(state_taxes.STATE_PRICE), 'priceCurrency': 'USD',
        })
    jsonld = [
        {
            '@context': 'https://schema.org',
            '@type': 'Service',
            'name': f'{name} HOA tax return preparation',
            'serviceType': 'Tax return preparation',
            'url': url,
            'provider': {'@type': 'Organization', 'name': 'Dynamite Management',
                         'url': 'https://dynamitemanagement.com'},
            'areaServed': {'@type': 'State', 'name': name},
            'audience': {'@type': 'Audience',
                         'audienceType': 'Homeowners associations and condominium associations'},
            'offers': offers,
        },
        {
            '@context': 'https://schema.org',
            '@type': 'FAQPage',
            'mainEntity': [
                {'@type': 'Question', 'name': q,
                 'acceptedAnswer': {'@type': 'Answer', 'text': a}}
                for q, a in faqs
            ],
        },
    ]
    same_group = [s for s in state_taxes.states_in_group(state['group']) if s['code'] != state['code']]
    request_url = reverse('core:hoa_taxes') + f"?state={state['code']}"
    if may_owe:
        request_url += '&state_return=1'
    return render(request, 'core/hoa_taxes_state.html', {
        'state': state,
        'meta_description': description,
        'faqs': faqs,
        'jsonld': _jsonld(jsonld),
        'same_group': same_group,
        'all_states': state_taxes.STATE_TAXES,
        'may_owe': may_owe,
        'price_text': state_taxes.price_text(state),
        'request_url': request_url + '#tax-request',
        'federal_price': state_taxes.FEDERAL_PRICE,
        'state_price': state_taxes.STATE_PRICE,
        'both_price': state_taxes.FEDERAL_PRICE + state_taxes.STATE_PRICE,
        'reviewed': state_taxes.REVIEWED,
    })


def _jsonld(data):
    """Structured data for a <script type="application/ld+json"> block, safe to drop into HTML."""
    text = json.dumps(data, indent=2)
    for char, escaped in (('<', '\\u003c'), ('>', '\\u003e'), ('&', '\\u0026')):
        text = text.replace(char, escaped)
    return mark_safe(text)

def hoa_management_company(request):
    """
    Landing page for the Google Ads "HOA & Condo Management" ad group.
    """
    return render(request, 'core/hoa_management_company.html')

def wa_condo(request):
    """
    Landing page for the Washington self-managed condo postcard campaign.
    QR code on the postcard targets this URL (/wa-condo/).
    """
    return render(request, 'core/wa_condo.html')

def privacy_policy(request):
    return render(request, 'core/privacy_policy.html')

def terms_of_service(request):
    return render(request, 'core/terms_of_service.html')

CONTACT_SALT = 'core.contact'
FORM_MIN_SECONDS = 3             # a person cannot fill a form faster than this


def _form_sent_too_fast(request, salt):
    """True when a form came back without a valid start time, or within seconds of loading.

    Each form page carries a signed timestamp in a hidden ``started`` field. A script that
    posts without loading the page, or the instant it loads, fails this check.
    """
    try:
        started = signing.loads(request.POST.get('started', ''), salt=salt)
        return time.time() - float(started) < FORM_MIN_SECONDS
    except (signing.BadSignature, TypeError, ValueError):
        return True


@check_honeypot
def contact(request):
    """
    View for the contact page and form handling
    """
    if request.method == 'POST':
        form = ContactForm(request.POST)
        
        if _form_sent_too_fast(request, CONTACT_SALT):
            messages.error(request, "That went through faster than we expected. Please check your message and send it again.")
        elif not turnstile_passed(request):
            messages.error(request, "We couldn't confirm you're not a robot. Please try submitting the form again.")
        elif form.is_valid():
            try:
                # Extract form data
                first_name = form.cleaned_data['first_name']
                last_name = form.cleaned_data['last_name']
                email = form.cleaned_data['email']
                phone = form.cleaned_data['phone']
                comments = form.cleaned_data['comments']

                # A message that reads as someone selling something is still sent on and
                # filed, marked so it can be skipped at a glance; it is only kept out of
                # the lead count (see core/pitch.py).
                is_pitch = pitch.looks_like_pitch(
                    comments,
                    tracked=bool(request.POST.get('lead_landing')),
                    site_host=request.get_host(),
                )

                # Prepare email content
                subject = f'New Contact Form Submission from {first_name} {last_name}'
                if is_pitch:
                    subject = f'{pitch.MARK} {subject}'
                message = f"""
                Contact Form Details:
                
                Name: {first_name} {last_name}
                Email: {email}
                Phone: {phone if phone else 'Not provided'}
                
                Message:
                {comments}
                """
                
                # Log to console in development/debug environments
                print(f"Sending email with subject: {subject}")
                print(f"To: info@hoafiscal.com")
                
                # Send email
                send_mail(
                    subject,
                    message,
                    settings.DEFAULT_FROM_EMAIL,
                    ['info@hoafiscal.com'],
                    fail_silently=False,
                )
                
                record_lead(request, "contact_pitch" if is_pitch else "contact")
                crm.send_contact(first_name, last_name, email, phone,
                                 f'{pitch.MARK} {comments}' if is_pitch else comments, request)
                messages.success(request, "Thank you for contacting us! Your message has been sent successfully.")
                return redirect('core:contact')
                
            except Exception as e:
                # Log the error
                print(f"Error sending email: {str(e)}")
                messages.error(request, "Sorry, there was an error sending your message. Please try again later or contact us directly at (888) 575-0563.")
        else:
            # If form is invalid, display validation errors
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f"{field}: {error}")
    else:
        form = ContactForm()
    
    return render(request, 'core/contact.html', {
        'form': form,
        'turnstile_site_key': settings.TURNSTILE_SITE_KEY,
        'started': signing.dumps(time.time(), salt=CONTACT_SALT),
    })


# ---------------------------------------------------------------------------
# Instant quote (/quote/) -- added Dec 2026.
#
# A board enters its size, picks a service level and add-ons, and sees a price
# straight away (computed in the browser from the pricing JSON below). Sending
# the form recomputes the quote on the server, saves a QuoteRequest, emails the
# team and shows a confirmation page. Prices are edited in the Django admin.
# ---------------------------------------------------------------------------

QUOTE_SALT = 'core.quote'
QUOTE_LINK_MAX_AGE = 60 * 60 * 24 * 60   # confirmation links work for 60 days


def _quote_sent_too_fast(request):
    return _form_sent_too_fast(request, QUOTE_SALT)


def _one_line(value):
    return ' '.join(str(value).split())


def _money(value):
    return f'${value:,.0f}' if value == value.to_integral_value() else f'${value:,.2f}'


def _notify_quote_request(request, quote):
    """Email the team about a new quote request. The request is already saved, so a mail
    failure is logged and never shown to the board."""
    price = f'{_money(quote.monthly_estimate)}/mo' if quote.monthly_estimate is not None else 'CUSTOM QUOTE'
    subject = (f'QUOTE REQUEST {quote.reference}: {quote.association_name}, '
               f'{quote.units} units, {quote.plan_name}, {price}')
    lines = [
        f'{quote.name} asked for a quote on dynamitemanagement.com.',
        '',
        f'Association: {quote.association_name}',
        f'Units:       {quote.units}',
        f'State:       {quote.state}',
        f'Community:   {quote.get_community_type_display() or "not given"}',
        f'Today:       {quote.get_management_now_display() or "not given"}',
        '',
        f'Service:     {quote.plan_name}',
    ]
    if quote.is_custom:
        lines.append('Estimate:    none shown. This size or service needs a custom quote.')
    else:
        lines.append(f'Estimate:    {_money(quote.monthly_estimate)} a month, '
                     f'{_money(quote.annual_estimate)} a year with add-ons')
    if quote.addons:
        lines.append('Add-ons:')
        for item in quote.addons:
            count = f' x {item["quantity"]}' if item.get('quantity') else ''
            covered = f' ({item["included"]} included)' if item.get('included') else ''
            lines.append(f'  - {item["name"]}{count}{covered}: ${item["annual"]} a year')
    lines += [
        '',
        f'Name:   {quote.name}',
        f'Email:  {quote.email}',
        f'Phone:  {quote.phone or "not given"}',
    ]
    if quote.notes:
        lines += ['', 'Notes:', quote.notes]
    lines += [
        '',
        'Reply to this email to answer the board directly.',
        'Record: ' + request.build_absolute_uri(reverse('admin:core_quoterequest_change', args=[quote.pk])),
    ]
    try:
        EmailMessage(
            subject=subject[:200],
            body='\n'.join(lines),
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=settings.QUOTE_NOTIFY_EMAILS,
            reply_to=[quote.email],
            connection=get_connection(timeout=10),   # never hang the board's request on mail
        ).send(fail_silently=False)
    except Exception:  # noqa: BLE001 -- the lead is saved; never lose it over a mail error
        logger.exception('Could not email quote request %s', quote.reference)


def _quote_initial(source):
    """Starting values for the form, from a failed POST or from ?units=&plan=&state= links."""
    fields = ('plan', 'units', 'state', 'community_type', 'management_now',
              'name', 'email', 'phone', 'association_name', 'notes')
    initial = {field: _one_line(source.get(field, ''))[:200] for field in fields}
    initial['notes'] = str(source.get('notes', ''))[:3000]
    return initial


@check_honeypot
def quote(request):
    """Instant quote page and form."""
    plans = list(active_plans())
    errors = []

    if request.method == 'POST':
        form = QuoteRequestForm(request.POST)
        if _quote_sent_too_fast(request):
            errors.append('That went through faster than we expected. Please check your details and send again.')
        elif not turnstile_passed(request):
            errors.append("We couldn't confirm you're not a robot. Please try sending the form again.")
        elif form.is_valid():
            data = form.cleaned_data
            plan = next(p for p in plans if p.pk == data['plan'].pk)
            result = build_quote(plan, data['units'], request.POST)
            saved = QuoteRequest.objects.create(
                plan=plan,
                plan_name=plan.name,
                units=data['units'],
                state=data['state'],
                community_type=data['community_type'],
                management_now=data['management_now'],
                addons=result['addons'],
                is_custom=result['is_custom'],
                monthly_estimate=result['monthly'],
                addons_annual=result['addons_annual'],
                annual_estimate=result['annual'],
                name=_one_line(data['name']),
                email=data['email'],
                phone=_one_line(data['phone']),
                association_name=_one_line(data['association_name']),
                notes=data['notes'],
            )
            _notify_quote_request(request, saved)
            record_lead(request, 'quote')
            crm.send_quote(saved, request)
            return redirect('core:quote_sent', token=signing.dumps(saved.pk, salt=QUOTE_SALT))
        else:
            for field_errors in form.errors.values():
                errors.extend(field_errors)
        initial = _quote_initial(request.POST)
        chosen = {slug[len('addon_'):]: request.POST.get('qty_' + slug[len('addon_'):], '')
                  for slug in request.POST if slug.startswith('addon_')}
    else:
        initial = _quote_initial(request.GET)
        chosen = {}

    plan_slugs = [p.slug for p in plans]
    if initial['plan'] not in plan_slugs:
        default = next((p for p in plans if p.is_default), plans[0] if plans else None)
        initial['plan'] = default.slug if default else ''

    # One row per fee-schedule line, tagged with the plans it belongs to so the page
    # script can show the right ones for the chosen service level.
    fee_lines = {}
    for plan in plans:
        for line in plan.addons.all():
            if not line.active:
                continue
            row = fee_lines.setdefault(line.slug, {'line': line, 'plans': []})
            row['plans'].append(plan.slug)
    rows = sorted(fee_lines.values(), key=lambda r: (r['line'].order, r['line'].pk))
    for row in rows:
        row['plan_list'] = ' '.join(row['plans'])
        row['checked'] = row['line'].slug in chosen
        row['quantity'] = chosen.get(row['line'].slug) or row['line'].default_quantity

    return render(request, 'core/quote.html', {
        'plans': plans,
        'addon_rows': [r for r in rows if r['line'].kind == 'addon'],
        'owner_rows': [r for r in rows if r['line'].kind == 'owner'],
        'pricing': pricing_payload(plans),
        'initial': initial,
        'errors': errors,
        'states': US_STATES,
        'community_choices': QuoteRequest.COMMUNITY_CHOICES,
        'management_choices': QuoteRequest.MANAGEMENT_CHOICES,
        'started': signing.dumps(time.time(), salt=QUOTE_SALT),
        'turnstile_site_key': settings.TURNSTILE_SITE_KEY,
    })


def quote_sent(request, token):
    """Confirmation page: the estimate the board was shown, behind an unguessable link."""
    try:
        pk = signing.loads(token, salt=QUOTE_SALT, max_age=QUOTE_LINK_MAX_AGE)
        saved = QuoteRequest.objects.get(pk=pk)
    except (signing.BadSignature, QuoteRequest.DoesNotExist, TypeError, ValueError):
        raise Http404('Quote not found')
    lines = []
    if not saved.is_custom:
        lines.append((
            f'{saved.plan_name}, {saved.units} unit{"" if saved.units == 1 else "s"}',
            f'{_money(saved.monthly_estimate * 12)} a year',
        ))
        for item in saved.addons:
            label = item['name'] + (f' x {item["quantity"]}' if item.get('quantity') else '')
            if Decimal(item['annual']) == 0 and item.get('included'):
                amount = 'Included'
            else:
                amount = f'{_money(Decimal(item["annual"]))} a year'
                if item.get('price_note'):
                    amount += f', {item["price_note"]}'
            lines.append((label, amount))
    return render(request, 'core/quote_sent.html', {
        'quote': saved,
        'first_name': saved.name.split()[0] if saved.name.split() else '',
        'monthly_text': _money(saved.monthly_estimate) if saved.monthly_estimate is not None else '',
        'annual_text': _money(saved.annual_estimate) if saved.annual_estimate is not None else '',
        'lines': lines,
        'robots_meta': 'noindex, nofollow',
    })


# ---------------------------------------------------------------------------
# llms.txt (https://llmstxt.org) -- added Sep 2026 for the AI-search /
# authority track. A plain-text summary of the site and its guides for AI
# assistants and crawlers; lists every published post so it never goes stale.
# ---------------------------------------------------------------------------

def llms_txt(request):
    from blog.models import BlogPost
    posts = BlogPost.objects.filter(status='published').order_by('-published_at')
    return render(
        request,
        'llms.txt',
        {'posts': posts},
        content_type='text/plain; charset=utf-8',
    )
