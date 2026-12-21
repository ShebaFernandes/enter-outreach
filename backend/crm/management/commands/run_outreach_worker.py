"""Small production worker: free discovery; Gmail/delivery only when authorized.
No legacy broad discovery and no automatic paid AI/contact requests.
"""
import time,logging
from django.conf import settings
from django.core.management.base import BaseCommand
from crm.free_discovery import tick
from crm.campaigns import campaign_scheduler_tick
from crm.delivery import global_settings,scheduler_tick
logger=logging.getLogger(__name__)
class Command(BaseCommand):
    help='Run free India discovery. Email processing remains gated and paused.'
    def add_arguments(self,parser):parser.add_argument('--once',action='store_true')
    def handle(self,*args,**options):
        try:
            while True:
                try:tick()
                except Exception:logger.error('Free discovery tick failed; durable cooldown remains in place.')
                try:campaign_scheduler_tick(limit=5)
                except Exception:logger.error('Campaign preparation failed; no paid fallback or sending.')
                # No mailbox calls or delivery jobs during the paused initial launch.
                if settings.EMAIL_SEND_ENABLED and settings.REAL_EMAIL_SENDING_APPROVED and not global_settings().paused:
                    try:scheduler_tick(limit=5)
                    except Exception:logger.error('Email worker tick failed; inspect durable job state before retrying.')
                if options['once']:return
                time.sleep(30)
        except KeyboardInterrupt:return
