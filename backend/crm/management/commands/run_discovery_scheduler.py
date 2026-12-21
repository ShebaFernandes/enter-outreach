"""Local DB-backed discovery and delivery scheduler; live integrations stay gated."""
import time
from django.core.management.base import BaseCommand
from django.utils import timezone
from crm.models import DiscoverySchedule
from crm.discovery import tick_schedule

class Command(BaseCommand):
    help='Run due discovery and delivery jobs once, or poll with --watch. Real provider gates remain enforced.'
    def add_arguments(self,parser):
        parser.add_argument('--watch',action='store_true')
        parser.add_argument('--local-only',action='store_true',help='No discovery provider calls, Gmail polling or real delivery. Local campaign preparation and mock delivery only.')
        parser.add_argument('--interval',type=int,default=30)
    def handle(self,*args,**options):
        try:
            while True:
                due=DiscoverySchedule.objects.none() if options['local_only'] else DiscoverySchedule.objects.filter(enabled=True,next_run_at__lte=timezone.now(),owner__is_active=True).values_list('pk',flat=True)
                for pk in list(due):
                    result=tick_schedule(pk)
                    if result is not None:self.stdout.write(f'Discovery completed: {result}')
                from crm.campaigns import campaign_scheduler_tick
                campaign_scheduler_tick()
                from crm.delivery import scheduler_tick
                processed=scheduler_tick(mock_only=options['local_only'])
                if processed:self.stdout.write(f'Delivery jobs processed: {processed}')
                if not options['watch']:return
                time.sleep(max(5,min(options['interval'],60)))
        except KeyboardInterrupt:
            self.stdout.write('Local discovery scheduler stopped.')
