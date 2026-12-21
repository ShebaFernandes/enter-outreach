"""Independent free-discovery worker; never processes email or paid providers."""
import time
from django.core.management.base import BaseCommand
from crm.free_discovery import tick
class Command(BaseCommand):
 help='Run due free India-source checks only. No Gmail, AI or paid APIs.'
 def add_arguments(self,parser):
  parser.add_argument('--watch',action='store_true')
 def handle(self,*args,**options):
  try:
   while True:
    count=tick()
    if count:self.stdout.write(f'Free discovery owners checked: {count}')
    if not options['watch']:return
    time.sleep(30)
  except KeyboardInterrupt:self.stdout.write('Free discovery stopped.')
