"""The web proposals: /tax-proposal/ makes one, /proposal/<kind>/<token>/ shows it.

One page design serves both kinds:

    tax      TaxProposal, from the short form on /tax-proposal/
    service  QuoteRequest, from the instant quote page /quote/

A proposal lives behind a signed, unguessable link and is never indexed. From the page the
board can print it or save it as a PDF, share the link, ask for something that isn't on it,
and say it wants to go ahead. Each of those emails the team; opening the page is counted.
Nothing here is a contract: going ahead starts the review and the engagement letter.
"""
import logging
import time
from datetime import timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core import signing
from django.core.mail import EmailMessage, get_connection
from django.db.models import F
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from honeypot.decorators import check_honeypot

from content_pipeline.leads import record_lead

from . import crm, proposals
from .forms import TaxProposalForm, last_filed_choices
from .models import QuoteRequest, TaxProposal
from .quotes import US_STATES

logger = logging.getLogger(__name__)

TAX_PROPOSAL_SALT = 'core.tax-proposal'
PROPOSAL_SALT = 'core.proposal'
LINK_MAX_AGE = 60 * 60 * 24 * 60   # a proposal's price holds, and its link works, for 60 days
KINDS = {'tax': TaxProposal, 'service': QuoteRequest}
MAX_QUESTIONS = 10
OFFICE_TZ = ZoneInfo('America/Los_Angeles')   # the site itself runs on UTC


def proposal_url(record):
    kind = 'tax' if isinstance(record, TaxProposal) else 'service'
    return reverse('core:proposal', args=[kind, signing.dumps([kind, record.pk], salt=PROPOSAL_SALT)])


def _load(kind, token):
    try:
        signed_kind, pk = signing.loads(token, salt=PROPOSAL_SALT, max_age=LINK_MAX_AGE)
        if signed_kind != kind:
            raise ValueError
        return KINDS[kind].objects.get(pk=pk)
    except (signing.BadSignature, KeyError, TypeError, ValueError, QuoteRequest.DoesNotExist, TaxProposal.DoesNotExist):
        raise Http404('Proposal not found')


def _money(value):
    value = Decimal(value)
    return f'${value:,.0f}' if value == value.to_integral_value() else f'${value:,.2f}'


def _email_team(record, subject, lines):
    """Tell the team. The record is saved first, so a mail failure is only logged."""
    try:
        EmailMessage(
            subject=' '.join(subject.split())[:200], body='\n'.join(lines), from_email=settings.DEFAULT_FROM_EMAIL,
            to=settings.QUOTE_NOTIFY_EMAILS, reply_to=[record.email], connection=get_connection(timeout=10),
        ).send(fail_silently=False)
    except Exception:  # noqa: BLE001
        logger.exception('Could not email about proposal %s', record.reference)


def _contact_lines(request, record):
    return ['', f'Name:   {record.name}', f'Email:  {record.email}', f'Phone:  {record.phone or "not given"}', '',
            'Reply to this email to answer them directly.',
            'What they see: ' + request.build_absolute_uri(proposal_url(record))]


# ---------------------------------------------------------------------------
# Making a tax proposal
# ---------------------------------------------------------------------------

@check_honeypot
def tax_proposal(request):
    from .views import _form_sent_too_fast, _one_line, turnstile_passed

    today = timezone.localdate(timezone=OFFICE_TZ)
    errors = []
    if request.method == 'POST':
        form = TaxProposalForm(request.POST, today=today)
        if _form_sent_too_fast(request, TAX_PROPOSAL_SALT):
            errors.append('That went through faster than we expected. Please check your details and send again.')
        elif not turnstile_passed(request):
            errors.append("We couldn't confirm you're not a robot. Please try sending the form again.")
        elif form.is_valid():
            data = form.cleaned_data
            filed = data['last_filed']
            priced = proposals.build_tax_proposal(
                data['state'], data['year_end_month'], int(filed) if filed.isdigit() else filed,
                data['extension'] == 'yes', today)
            record = TaxProposal.objects.create(
                association_name=_one_line(data['association_name']), state=data['state'],
                year_end_month=data['year_end_month'], last_filed=filed, extension=data['extension'] or 'unsure',
                proposal=priced, total=Decimal(priced['total']), name=_one_line(data['name']), email=data['email'],
                phone=_one_line(data['phone']), notes=data['notes'])
            _email_team(record, f'TAX PROPOSAL {record.reference}: {record.association_name}, {record.state}, '
                                f'{_money(record.total)}', [
                f'{record.name} made a tax proposal on dynamitemanagement.com.', '',
                f'Association:     {record.association_name}', f'State:           {record.state}',
                f'Tax year ends:   {record.get_year_end_month_display()}',
                f'Last year filed: {record.last_filed}', f'Extension:       {record.get_extension_display()}', '',
                *[f'  {line["name"]}: {_money(line["amount"])}  ({line["note"]})' for line in priced['lines']],
                f'  Total shown: {_money(record.total)}, pending review',
                *(['', 'Notes:', record.notes] if record.notes else []),
                *_contact_lines(request, record)])
            record_lead(request, 'tax_proposal')
            crm.send_tax_proposal(record, request)
            return redirect(proposal_url(record) + '?new=1')
        else:
            for field_errors in form.errors.values():
                errors.extend(field_errors)
        source = request.POST
    else:
        source = request.GET
    fields = ('association_name', 'state', 'year_end_month', 'last_filed', 'extension', 'name', 'email', 'phone')
    initial = {f: _one_line(source.get(f, ''))[:200] for f in fields}
    initial['notes'] = str(source.get('notes', ''))[:3000]
    initial['state'] = initial['state'].upper()
    initial['year_end_month'] = initial['year_end_month'] or '12'
    return render(request, 'core/tax_proposal.html', {
        'errors': errors, 'initial': initial, 'states': US_STATES,
        'months': [(str(value), label) for value, label in TaxProposal.MONTH_CHOICES],
        'last_filed_choices': last_filed_choices(today), 'extension_choices': TaxProposal.EXTENSION_CHOICES,
        'price_1120h': _money(proposals.PRICE_1120H), 'price_1120': _money(proposals.PRICE_1120),
        'price_state': _money(proposals.PRICE_STATE),
        'started': signing.dumps(time.time(), salt=TAX_PROPOSAL_SALT),
        'turnstile_site_key': settings.TURNSTILE_SITE_KEY,
    })


# ---------------------------------------------------------------------------
# What each kind of proposal says
# ---------------------------------------------------------------------------

def _tax_content(record):
    priced = record.proposal
    options, notes = [], []
    if priced['state_need'] == proposals.STATE_MAYBE:
        options.append({'name': f'{priced["state_name"]} return, for each year one is needed',
                        'price': f'+{_money(proposals.PRICE_STATE)}', 'note': priced['state_text'],
                        'amount': str(proposals.PRICE_STATE), 'label': 'Show the total with one'})
    options.append({'name': 'City or county return, only if yours requires one',
                    'price': f'+{_money(proposals.PRICE_LOCAL)}', 'note': 'Most places have none. We check yours.',
                    'amount': str(proposals.PRICE_LOCAL), 'label': 'Show the total with one'})
    if priced['needs_1120']:
        notes.append(f'Form 1120 is a longer return that recreates the whole year, so it is '
                     f'{_money(proposals.PRICE_1120)}. If our review finds a year can go on Form 1120-H, that year is '
                     f'{_money(proposals.PRICE_1120H)} instead.')
    else:
        notes.append(f'This assumes Form 1120-H. If your filing history or your numbers call for Form 1120, that '
                     f'return is {_money(proposals.PRICE_1120)}. We look at both and prepare whichever is best for '
                     'the association.')
    if priced['more_years']:
        notes.append('Other years may need a return too. We look at your history with you and agree on which years '
                     'to file, and the price, before starting any of them.')
    if priced['state_need'] == proposals.STATE_NO:
        notes.append(f'{priced["state_name"]}: {priced["state_text"]}')
    count = sum(1 for line in priced['lines'] if line['kind'] == 'federal')
    return {
        'title': 'Tax return preparation',
        'headline': _money(record.total),
        'headline_unit': 'in all' if len(priced['lines']) > 1 else 'flat',
        'summary': f'{count} federal return{"" if count == 1 else "s"} for {record.association_name}'
                   + (f', with the {priced["state_name"]} return{"" if count == 1 else "s"}'
                      if priced['state_need'] == proposals.STATE_YES else '') + '.',
        'lines': [{'name': line['name'], 'note': line['note'], 'price': _money(line['amount'])}
                  for line in priced['lines']],
        'total': _money(record.total), 'total_value': str(record.total), 'total_label': 'Total', 'options': options,
        'notes': notes,
        'included_title': "What's included",
        'included': [
            'The return prepared from your year-end statements',
            'The Form 1120-H qualification tests, with the result in writing',
            'A plain-English memo your treasurer can read into the minutes',
            'A return ready for an officer to sign. The association mails it.',
        ],
        'steps': [
            'You tell us to go ahead.',
            'We review your filing history and confirm which returns you need and the final price.',
            'You sign a short engagement letter and send your year-end statements.',
            'You get the finished returns, ready to sign.',
        ],
        'fineprint': 'IRS notices and other correspondence are not part of the preparation fee.',
    }


def _service_content(record):
    lines = []
    if not record.is_custom:
        lines.append({'name': f'{record.plan_name}, {record.units} unit{"" if record.units == 1 else "s"}',
                      'note': f'{_money(record.monthly_estimate)} a month',
                      'price': f'{_money(record.monthly_estimate * 12)} a year'})
    for item in record.addons:
        amount = Decimal(item['annual'])
        free = amount == 0 and item.get('included')
        note = item.get('price_note') or ''
        if item.get('included') and not free:
            note = f'{item["included"]} included in the monthly fee' + (f'; {note}' if note else '')
        lines.append({'name': item['name'] + (f' x {item["quantity"]}' if item.get('quantity') else ''),
                      'note': note, 'price': 'Included' if free else f'{_money(amount)} a year'})
    plan = record.plan
    owner_fees = [line for line in plan.addons.all() if line.active and line.kind == 'owner'] if plan else []
    return {
        'title': record.plan_name,
        'headline': 'Custom price' if record.is_custom else _money(record.monthly_estimate),
        'headline_unit': '' if record.is_custom else 'a month',
        'summary': (f'{record.association_name} is priced for its size and budget. We send your price within one '
                    'business day, usually the same day.' if record.is_custom else
                    f'{record.plan_name} for {record.association_name}. No setup fee.'),
        'lines': lines,
        'total': '' if record.is_custom else _money(record.annual_estimate),
        'total_label': 'Yearly total', 'options': [], 'notes': [],
        'included_title': 'Included in the monthly fee',
        'included': plan.included_items() if plan else [],
        'owner_fees': [{'name': line.name, 'price': line.display_price} for line in owner_fees],
        'steps': [
            'You tell us to go ahead.',
            'You send your current budget and latest financial statements.',
            'We confirm the fee and send the agreement for your board to review.',
            'We set up your books. Onboarding is included.',
        ],
        'fineprint': '',
    }


def _render(request, kind, token, record, **extra):
    content = _tax_content(record) if kind == 'tax' else _service_content(record)
    state = dict(US_STATES).get(record.state, record.state)
    return render(request, 'core/proposal.html', {
        'kind': kind, 'token': token, 'record': record, 'content': content, 'state_name': state,
        'first_name': record.name.split()[0] if record.name.split() else '',
        'valid_until': timezone.localtime(record.created + timedelta(seconds=LINK_MAX_AGE), OFFICE_TZ).date(),
        'made_on': timezone.localtime(record.created, OFFICE_TZ).date(),
        'started': signing.dumps(time.time(), salt=PROPOSAL_SALT),
        'is_new': request.GET.get('new') == '1',
        'lead_value': (record.total if kind == 'tax' else record.annual_estimate) or 0,
        'robots_meta': 'noindex, nofollow',
        'canonical_url': 'https://dynamitemanagement.com/' + ('tax-proposal/' if kind == 'tax' else 'quote/'),
        **extra,
    })


def proposal(request, kind, token):
    record = _load(kind, token)
    if request.method == 'GET' and not (request.user.is_authenticated and request.user.is_staff):
        now = timezone.now()
        type(record).objects.filter(pk=record.pk).update(view_count=F('view_count') + 1, last_viewed_at=now)
        type(record).objects.filter(pk=record.pk, first_viewed_at__isnull=True).update(first_viewed_at=now)
    return _render(request, kind, token, record, done=request.GET.get('done', ''))


@require_POST
@check_honeypot
def proposal_reply(request, kind, token):
    """"Go ahead" or a question, from the proposal page."""
    from .views import _form_sent_too_fast, _one_line

    record = _load(kind, token)
    page = reverse('core:proposal', args=[kind, token])
    if _form_sent_too_fast(request, PROPOSAL_SALT):
        return _render(request, kind, token, record,
                       error='That went through faster than we expected. Please send it again.')
    if request.POST.get('action') == 'accept':
        who = _one_line(request.POST.get('accepted_by', ''))[:120]
        if not who:
            return _render(request, kind, token, record, error='Enter your name so we know who is going ahead.')
        changed = type(record).objects.filter(pk=record.pk, accepted_at__isnull=True).update(
            accepted_at=timezone.now(), accepted_by=who)
        if changed:
            _email_team(record, f'GO AHEAD {record.reference}: {record.association_name}', [
                f'{who} wants to go ahead with proposal {record.reference} for {record.association_name}.',
                'Next: review it, confirm the final price, and send the engagement letter.',
                *_contact_lines(request, record)])
        return redirect(f'{page}?done=accepted#next')
    question = str(request.POST.get('question', '')).strip()[:3000]
    if not question:
        return _render(request, kind, token, record, error='Type your question first.')
    if len(record.questions) >= MAX_QUESTIONS:
        return _render(request, kind, token, record, error='Please call or email us so we can help with the rest.')
    record.questions = record.questions + [{'at': timezone.now().isoformat(timespec='minutes'), 'text': question}]
    record.save(update_fields=['questions'])
    _email_team(record, f'QUESTION on {record.reference}: {record.association_name}', [
        f'{record.name or "Someone"} asked from proposal {record.reference}:', '', question,
        *_contact_lines(request, record)])
    return redirect(f'{page}?done=asked#ask')
