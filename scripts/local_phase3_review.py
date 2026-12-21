"""Offline Phase 3 review on a restored local database. Never targets production.
Usage: python scripts/local_phase3_review.py seed|web|worker|inspect
Private credentials/backup stay in the git-ignored .local-backups directory.
"""
import os,sys,json,socket,secrets,uuid
from pathlib import Path
from datetime import timedelta
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'));os.environ['DJANGO_SETTINGS_MODULE']='config.settings'
from django.conf import settings
assert (settings.DATABASES['default']['NAME'],settings.DATABASES['default']['HOST'],str(settings.DATABASES['default']['PORT']))==('enter_outreach','127.0.0.1','5434')
REVIEW_DB='enter_outreach_phase3_review_20261219'
settings.DATABASES['default']['NAME']=REVIEW_DB
settings.LOCAL_REVIEW_OFFLINE=True
settings.ALLOWED_HOSTS=['localhost','127.0.0.1','testserver']
settings.CSRF_TRUSTED_ORIGINS=['http://127.0.0.1:59738','http://localhost:59738']
settings.SESSION_COOKIE_NAME='enter_phase3_review_session';settings.CSRF_COOKIE_NAME='enter_phase3_review_csrf'
settings.SESSION_COOKIE_SECURE=False;settings.CSRF_COOKIE_SECURE=False
settings.EMAIL_SEND_ENABLED=False;settings.REAL_EMAIL_SENDING_APPROVED=False
settings.GMAIL_LIVE_CONNECTION_APPROVED=False;settings.GEMINI_USAGE_APPROVED=False
settings.OPPORTUNITY_PROVIDER_MANUAL_ALLOWLIST=set()
settings.AI_PROVIDER='disabled';settings.REPLY_AI_PROVIDER='mock'
for name in ['HUNTER_API_KEY','THEIRSTACK_API_KEY','GEMINI_API_KEY','PREDICTLEADS_API_KEY','PREDICTLEADS_API_TOKEN','GOOGLE_OAUTH_CLIENT_ID','GOOGLE_OAUTH_CLIENT_SECRET']:setattr(settings,name,'')
for name in ['OPPORTUNITY_PROVIDER_DAILY_REQUESTS','OPPORTUNITY_PROVIDER_MONTHLY_CREDITS','GEMINI_DAILY_REQUEST_LIMIT','GEMINI_MONTHLY_REQUEST_LIMIT','GEMINI_DAILY_BUDGET_USD','GEMINI_MONTHLY_BUDGET_USD']:setattr(settings,name,0)
_connect=socket.socket.connect;_connect_ex=socket.socket.connect_ex

def permitted(address):return not isinstance(address,tuple) or address[0] in ['127.0.0.1','::1','localhost']
def connect(sock,address):
 if not permitted(address):raise RuntimeError('Offline local review blocks external network traffic.')
 return _connect(sock,address)
def connect_ex(sock,address):
 if not permitted(address):raise RuntimeError('Offline local review blocks external network traffic.')
 return _connect_ex(sock,address)
socket.socket.connect=connect;socket.socket.connect_ex=connect_ex
import django;django.setup()
from django.db import connection,transaction
from django.core.management import call_command
from django.contrib.auth import get_user_model
from django.utils import timezone
from crm import free_discovery
from crm.models import Company,Contact,Lead,Evidence,BusinessSignal,Campaign,CampaignRecipient,EmailTemplate,EmailDraft,EmailAccount,OutboundMessage,ProviderUsage,AIUsage
from crm.delivery import global_settings,plan_followups,ingest_reply,approved_snapshot,content_hash
from crm.email_services import generate_draft,submit_draft,decide
from crm.discovery import ingest
from crm.campaigns import enroll,campaign_next_due
from crm.services import audit
with connection.cursor() as cursor:
 cursor.execute('select current_database()');assert cursor.fetchone()[0]==REVIEW_DB
assert global_settings().paused,'Keep global pause ON in the review database.'
LOGIN=ROOT/'.local-backups/phase3-review-login.json'
LABEL='Fictional Phase3 '

def company(actor,name,slug,text,sector='Software Development',kind='niche_hiring',verified=False):
 assert slug.startswith('phase3-')
 before=set(BusinessSignal.objects.filter(company__domain=slug+'.example').values_list('pk',flat=True))
 signal,counts=ingest({'company_name':LABEL+name,'domain':slug+'.example','country':'India','sector':sector,'kind':kind,'source':'MOCK fixture — no provider request','source_url':'https://'+slug+'.example/jobs/1','evidence':text+' MOCK FIXTURE ONLY.','detected_at':timezone.now()},actor)
 c=signal.company
 if not c.country:c.country='India';c.save()
 if not c.signals.filter(evidence__source_url__startswith='https://'+slug+'.example/').exists():raise RuntimeError('Fixture identity mismatch')
 if not c.contacts.exists() and verified:
  contact=Contact.objects.create(company=c,name='Fictional Asha',title='Head of Engineering',email='asha@'+slug+'.example',source='MOCK fixture',source_url='https://'+slug+'.example/team',decision_maker_confirmed=True,email_verification_status='mock_verified')
  Lead.objects.filter(company=c).update(contact=contact,status='qualified')
 if verified:
  Evidence.objects.filter(pk=signal.evidence_id).update(verification_status='verified',verified_by=actor,verified_at=timezone.now())
 if kind=='funding':Evidence.objects.filter(pk=signal.evidence_id).update(published_at=timezone.now())
 if not c.contacts.exists() and not verified:pass
 if not __import__('crm.models',fromlist=['AuditEvent']).AuditEvent.objects.filter(action='confirm_india_base',entity_type='crm.Company',entity_id=str(c.pk)).exists():audit(actor,'confirm_india_base',c,{'method':'Explicit fictional UI fixture only'})
 return c,signal,counts

def mock_funding(actor):
 if actor.username!='phase3.review':return {'provider':'Entrackr RSS (offline fixture)','status':'ok','companies_created':0,'signals_created':0,'duplicates':0,'opportunity_ids':[],'detail':'Offline fixtures are limited to the dedicated review account.'}
 c,s,counts=company(actor,'Funding Demo','phase3-funded','Fictional Phase3 Funding Demo raises a funding round; this is an invented test fixture, not a real announcement.',kind='funding')
 return {'provider':'Entrackr RSS (offline fixture)','status':'ok',**counts,'opportunity_ids':[str(s.pk)] if counts['signals_created'] else []}
def mock_jobs(actor):
 if actor.username!='phase3.review':return {'provider':'Employer job APIs (offline fixture)','status':'ok','companies_created':0,'signals_created':0,'duplicates':0,'opportunity_ids':[]}
 c,s,counts=company(actor,'LLM Discovery Demo','phase3-llm-discovery','Published vacancy: LLM Engineer at Fictional Phase3 LLM Discovery Demo. Job location: Bengaluru. Building our own AI ecosystem. Source is an offline fixture.')
 return {'provider':'Employer job APIs (offline fixture)','status':'ok',**counts,'jobs_observed':1,'boards':[{'board':'offline-fixture','status':'ok','matches':1}],'opportunity_ids':[str(s.pk)] if counts['signals_created'] else []}
free_discovery.funding=mock_funding;free_discovery.jobs=mock_jobs

def seed():
 assert not get_user_model().objects.filter(username='phase3.review').exists(),'Fixtures already seeded; do not duplicate.'
 password=secrets.token_urlsafe(24)
 with transaction.atomic():
  actor=get_user_model().objects.create_user('phase3.review',password=password,first_name='Sheba',last_name='Local Review',role='admin')
  direct,signal,_=company(actor,'Direct Employer','phase3-direct','Published vacancy: LLM Engineer at Fictional Phase3 Direct Employer. Building our own AI ecosystem and product in Bengaluru.',verified=True)
  company(actor,'Staffing Intermediary','phase3-agency','Our client needs an AI Engineer; the end employer is unidentified.','Human Resources Services')
  company(actor,'Ambiguous Employer','phase3-ambiguous',"Published vacancy: Senior AI Security Engineer at Fictional Phase3 Ambiguous Employer.\nWe're Hiring! | SAP Basis Consultant\nJob Title: Senior AI Security Engineer\nBuild our own product.")
  previous,_,_=company(actor,'Previous Client','phase3-previous','Published vacancy: Backend Engineer at Fictional Phase3 Previous Client. Our engineering team is hiring in India.',verified=True)
  previous.is_previous_client=True;previous.save(update_fields=['is_previous_client','updated_at'])
  from crm.opportunity_discovery import match_reactivation
  match_reactivation(previous,actor)
  template=EmailTemplate.objects.filter(is_archived=False,name__icontains='Hiring').first() or EmailTemplate.objects.filter(is_archived=False).first();assert template
  for name,kind,frequency,c in [('MOCK · Daily engineering','active_hiring','daily',direct),('MOCK · Monthly previous clients','reactivation','monthly',previous)]:
   campaign=Campaign.objects.create(owner=actor,name=name,kind=kind,frequency=frequency,status='active',email_template=template,follow_up_days=[4,7,14],schedule_anchor_at=timezone.now())
   campaign.next_run_at=campaign_next_due(campaign,timezone.now());campaign.save(update_fields=['next_run_at'])
   enroll(campaign.pk,actor,[c.contacts.get().pk]);r=campaign.recipients.get();generate_draft(actor,r.pk,template_id=template.pk)
  # Synthetic delivery history only: no mail provider send method is called.
  follow=Campaign.objects.create(owner=actor,name='MOCK · Follow-up cancellation',kind='active_hiring',status='active',follow_up_days=[4,7,14])
  enroll(follow.pk,actor,[direct.contacts.get().pk]);r=follow.recipients.get();draft,_=generate_draft(actor,r.pk,template_id=template.pk)
  submit_draft(actor,draft.pk,draft.revision);decide(actor,draft.pk,draft.revision,'approved',reason='Explicit fictional review fixture')
  account=EmailAccount.objects.create(owner=actor,email='phase3-review@enter.example',display_name='ENTER Mock Review',provider='mock',last_sync_at=timezone.now())
  draft.refresh_from_db();content=approved_snapshot(draft);message=OutboundMessage.objects.create(draft=draft,account=account,requested_by=actor,state='sent',sent_at=timezone.now()-timedelta(days=5),rfc_message_id='<phase3-fixture@enter.example>',provider_message_id='mock-phase3-initial',provider_thread_id='mock-phase3-thread',simulated=True,approved_revision=draft.revision,approved_content=content,content_hash=content_hash(content))
  plan_followups(message);before=OutboundMessage.objects.filter(draft__recipient=r,state='awaiting_approval').count();assert before==3
  ingest_reply(message.pk,'mock-phase3-reply','Interested. Please share details.',rfc_message_id='<mock-phase3-reply@inbound.example>')
  assert OutboundMessage.objects.filter(draft__recipient=r,state='cancelled').count()==3
  free_discovery.schedule(actor,False,'09:00')
 LOGIN.write_text(json.dumps({'username':actor.username,'password':password,'url':'http://127.0.0.1:59738/'}));os.chmod(LOGIN,0o600)
 print('Offline review fixtures ready. Private login saved; password not printed.',flush=True)

mode=sys.argv[1] if len(sys.argv)>1 else 'inspect'
if mode=='seed':seed()
elif mode=='web':call_command('runserver','127.0.0.1:8001',use_reloader=False)
elif mode=='worker':call_command('run_outreach_worker')
elif mode=='inspect':
 print(json.dumps({'database':REVIEW_DB,'local_only':True,'global_pause':global_settings().paused,'real_sending':False,'provider_requests_blocked':True,'provider_budgets':0,'review_login_available':LOGIN.exists(),'api_usage_count':AIUsage.objects.count(),'provider_usage_count':ProviderUsage.objects.count()}))
else:raise SystemExit('Use seed, web, worker or inspect.')
