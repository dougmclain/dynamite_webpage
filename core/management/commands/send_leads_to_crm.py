"""send_leads_to_crm: file quote requests in the Leads pipeline in HOA Fiscal.

  manage.py send_leads_to_crm          send the ones that haven't got through yet
  manage.py send_leads_to_crm --all    send every request again

Quote requests are sent as they come in (core/crm.py). This is for the ones
that failed at the time, and for sending the backlog the day the connection is
first set up. Safe to run as often as you like: HOA Fiscal files each request
once however many times it is sent.
"""
from django.core.management.base import BaseCommand, CommandError

from core import crm
from core.models import QuoteRequest


class Command(BaseCommand):
    help = "Send quote requests to the Leads pipeline in HOA Fiscal."

    def add_arguments(self, parser):
        parser.add_argument('--all', action='store_true', help="Send every request, not only unsent ones")

    def handle(self, *args, **opts):
        if not crm.is_configured():
            raise CommandError("LEADS_API_URL and LEADS_API_KEY are not set.")
        quotes = QuoteRequest.objects.order_by('pk')
        if not opts['all']:
            quotes = quotes.filter(crm_sent_at__isnull=True)
        sent = failed = 0
        for quote in quotes:
            if crm.send_quote(quote):
                sent += 1
            else:
                failed += 1
                self.stderr.write(f"{quote.reference} could not be sent.")
        self.stdout.write(f"{sent} sent, {failed} failed.")
        if failed:
            raise CommandError("Some requests did not get through. Run it again later.")
