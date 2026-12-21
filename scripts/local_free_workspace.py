"""Main local workspace, manual public free-source discovery only.
Run with the existing backend virtual environment: inspect | web | worker.
Does not alter .env or copy review fixtures into the main database.
"""
import os,sys,re
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import OpenerDirector
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'));os.environ['DJANGO_SETTINGS_MODULE']='config.settings'
from django.conf import settings
assert (settings.DATABASES['default']['NAME'],settings.DATABASES['default']['HOST'],str(settings.DATABASES['default']['PORT']))==('enter_outreach','127.0.0.1','5434')
settings.LOCAL_REVIEW_OFFLINE=False
settings.FREE_BROAD_DISCOVERY_ENABLED=True
settings.ALLOWED_HOSTS=['127.0.0.1','localhost','testserver']
settings.CSRF_TRUSTED_ORIGINS=['http://127.0.0.1:59738','http://localhost:59738']
settings.SESSION_COOKIE_NAME='enter_main_free_session';settings.CSRF_COOKIE_NAME='enter_main_free_csrf'
settings.SESSION_COOKIE_SECURE=False;settings.CSRF_COOKIE_SECURE=False
settings.EMAIL_SEND_ENABLED=False;settings.REAL_EMAIL_SENDING_APPROVED=False
settings.GMAIL_LIVE_CONNECTION_APPROVED=False;settings.GEMINI_USAGE_APPROVED=False
settings.AI_PROVIDER='disabled';settings.REPLY_AI_PROVIDER='disabled';settings.AI_SIMULATION_ALLOWED=False
settings.OPPORTUNITY_PROVIDER_MANUAL_ALLOWLIST=set()
for name in ['HUNTER_API_KEY','THEIRSTACK_API_KEY','GEMINI_API_KEY','PREDICTLEADS_API_KEY','PREDICTLEADS_API_TOKEN','GOOGLE_OAUTH_CLIENT_ID','GOOGLE_OAUTH_CLIENT_SECRET']:setattr(settings,name,'')
for name in ['OPPORTUNITY_PROVIDER_DAILY_REQUESTS','OPPORTUNITY_PROVIDER_MONTHLY_CREDITS','GEMINI_DAILY_REQUEST_LIMIT','GEMINI_MONTHLY_REQUEST_LIMIT','GEMINI_DAILY_BUDGET_USD','GEMINI_MONTHLY_BUDGET_USD']:setattr(settings,name,0)
# Defense in depth: urllib traffic may reach only the existing public source paths.
# Registration, OAuth, AI, enrichment and Gmail requests are not permitted.
_original_open=OpenerDirector.open
def free_source_only(self,url,*args,**kwargs):
 value=url.full_url if hasattr(url,'full_url') else str(url);p=urlsplit(value)
 allowed=p.scheme=='https' and not (p.username or p.password or p.port or p.query) and ((p.hostname=='entrackr.com' and p.path=='/rss') or (p.hostname=='boards-api.greenhouse.io' and re.fullmatch(r'/v1/boards/[\w-]+/jobs',p.path)) or (p.hostname=='api.lever.co' and re.fullmatch(r'/v0/postings/[\w-]+',p.path)))
 from crm.free_company_discovery import permitted_url
 allowed=allowed or permitted_url(value)
 if not allowed:raise RuntimeError('Only approved public free discovery sources are enabled locally.')
 return _original_open(self,url,*args,**kwargs)
OpenerDirector.open=free_source_only
import django;django.setup()
from django.db import connection
from django.core.management import call_command
from django.contrib.auth import get_user_model
from crm.delivery import global_settings
from crm.models import Company,EmailDraft,EmailApproval,EmailTemplate,ProviderUsage,AIUsage
with connection.cursor() as cursor:
 cursor.execute('select current_database()');assert cursor.fetchone()[0]=='enter_outreach'
assert global_settings().paused,'Global pause must be ON before starting.'
mode=sys.argv[1] if len(sys.argv)>1 else 'inspect'
if mode=='inspect':
 import json
 print(json.dumps({'database':'enter_outreach','host':'127.0.0.1:5434','global_pause':True,'real_sending':False,'paid_budgets':0,'daily_discovery_configured':bool(global_settings().discovery_state.get('free-discovery:2',{}).get('enabled')),'companies':Company.objects.count(),'drafts':EmailDraft.objects.count(),'approvals':EmailApproval.objects.count(),'templates':EmailTemplate.objects.count(),'provider_usage_rows':ProviderUsage.objects.count(),'ai_usage_rows':AIUsage.objects.count(),'active_local_accounts':list(get_user_model().objects.filter(is_active=True).values_list('username',flat=True))}))
elif mode=='web':call_command('runserver','127.0.0.1:8001',use_reloader=False)
elif mode=='worker':call_command('run_outreach_worker')
else:raise SystemExit('Use inspect, web or worker.')
