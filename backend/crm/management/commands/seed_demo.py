"""Idempotent fictional local demo. Never resets an existing user's password."""
import secrets
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from django.contrib.auth import get_user_model
from django.db import transaction, connection
from django.utils import timezone
from crm.models import Company, Contact, Evidence, BusinessSignal, Lead, LeadStatusHistory
from crm.services import audit, rescore

class Command(BaseCommand):
    help = 'Create fictional demo data and store new local logins in ignored .env.demo.'
    @transaction.atomic
    def handle(self, *args, **options):
        if connection.settings_dict['NAME'] != 'enter_outreach':
            raise CommandError('Demo seed is restricted to the local outreach database.')
        credentials = []
        users=[]
        for username, role in [('demo.bd','bd'),('demo.manager','admin')]:
            user, created = get_user_model().objects.get_or_create(username=username, defaults={'role':role,'is_staff':role=='admin','is_superuser':role=='admin'})
            if created:
                password=secrets.token_urlsafe(18)
                user.set_password(password); user.save()
                credentials.append(f'{username}={password}')
            users.append(user)
        bd, manager=users
        for index,(name,domain,kind) in enumerate([
            ('Orbit Labs','orbit.example','niche_hiring'),('Nimbus Systems','nimbus.example','funding'),
            ('Cedar Robotics','cedar.example','long_open'),('Atlas Logic','atlas.example','india_expansion'),
            ('Vertex Works','vertex.example','leadership'),('Lumen Data','lumen.example','reactivation')]):
            company,_=Company.objects.get_or_create(domain=domain,defaults={'name':name+' (fictional)','owner':bd,'country':'India' if index%2 else 'United States','sector':'Technology'})
            contact,_=Contact.objects.get_or_create(company=company,email=f'contact@{domain}',defaults={'name':['Alex Rao','Jamie Chen','Sam Taylor','Robin Shah','Morgan Lee','Casey Das'][index],'title':'Engineering leader'})
            evidence,_=Evidence.objects.get_or_create(company=company,source='Fictional demo notice',defaults={'source_url':f'https://{domain}/news','excerpt':'Invented hiring signal for local demonstration only.','verification_status':'verified' if index<4 else 'unverified','verified_at':timezone.now() if index<4 else None,'verified_by':manager if index<4 else None})
            BusinessSignal.objects.get_or_create(company=company,evidence=evidence,kind=kind,defaults={'summary':'Fictional business opportunity — demonstration data'})
            lead,created=Lead.objects.get_or_create(company=company,defaults={'contact':contact,'owner':bd,'status':['qualified','qualifying','discovered'][index%3]})
            if created:
                LeadStatusHistory.objects.create(lead=lead,actor=manager,to_status=lead.status,reason='Fictional demo initialization')
                audit(manager,'demo_create',lead)
                rescore(lead,manager)
        if credentials:
            path=Path(__file__).resolve().parents[4]/'.env.demo'
            with path.open('a') as file:
                file.write('\n'.join(credentials)+'\n')
            path.chmod(0o600)
        self.stdout.write(self.style.SUCCESS('Fictional demo ready. New credentials stored privately in .env.demo at project root.'))
