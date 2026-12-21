"""Explicit production configuration. Sending and paid usage remain disabled.
Does not change local settings or read the workstation's .env.
"""
import ipaddress
from urllib.parse import urlsplit
from .settings import *
from copy import deepcopy
DATABASES=deepcopy(DATABASES)

DEBUG=False
if len(SECRET_KEY)<50 or SECRET_KEY.startswith(('django-insecure-','REPLACE_')):
    raise ImproperlyConfigured('Production requires a separate strong DJANGO_SECRET_KEY')
# Retain validation of previously issued signed unsubscribe links during migration.
# New signatures use only the separate production SECRET_KEY.
previous_signing_key=os.getenv('OUTREACH_PREVIOUS_SIGNING_KEY','')
SECRET_KEY_FALLBACKS=[previous_signing_key] if previous_signing_key else []

def public_origin(value):
    try:
        p=urlsplit(value)
        if p.scheme!='https' or not p.hostname or p.username or p.password or p.port not in [None,443] or p.path not in ['', '/'] or p.query or p.fragment:raise ValueError()
        host=p.hostname.lower()
        if host=='localhost' or '.' not in host or host.endswith(('.localhost','.local','.internal','.invalid','.test','.example')):raise ValueError()
        try:ipaddress.ip_address(host)
        except ValueError:pass
        else:raise ValueError()
        return 'https://'+host
    except (ValueError,TypeError):
        raise ImproperlyConfigured('Configure the actual public HTTPS app origin, without a path, credentials or IP address') from None

OUTREACH_PUBLIC_BASE_URL=public_origin(required('OUTREACH_PUBLIC_BASE_URL'))
OUTREACH_FRONTEND_BASE_URL=OUTREACH_PUBLIC_BASE_URL
host=urlsplit(OUTREACH_PUBLIC_BASE_URL).hostname
ALLOWED_HOSTS=[host]
CSRF_TRUSTED_ORIGINS=[OUTREACH_PUBLIC_BASE_URL]
GOOGLE_OAUTH_REDIRECT_URI=OUTREACH_PUBLIC_BASE_URL+'/api/v1/email-accounts/oauth/callback/'
if DATABASES['default']['HOST'] in ['localhost','127.0.0.1','::1'] or DATABASES['default']['NAME']=='test_enter_outreach_phase1':
    raise ImproperlyConfigured('Production requires its separately provisioned database')
DATABASES['default']['CONN_MAX_AGE']=60
DATABASES['default']['CONN_HEALTH_CHECKS']=True
db_ssl=os.getenv('OUTREACH_DB_SSLMODE','require')
if db_ssl not in ['require','verify-full','disable'] or (db_ssl=='disable' and DATABASES['default']['HOST']!='db'):
    raise ImproperlyConfigured('Only the isolated internal Docker database may disable connection TLS')
DATABASES['default']['OPTIONS']['sslmode']=db_ssl
SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO','https')
SECURE_SSL_REDIRECT=True
SECURE_HSTS_SECONDS=3600
SESSION_COOKIE_SECURE=CSRF_COOKIE_SECURE=True
SECURE_REFERRER_POLICY='same-origin'
ROOT_URLCONF='config.urls_production'
STATIC_URL='/static/'
STATIC_ROOT=BASE_DIR/'staticfiles'
WHITENOISE_ROOT=BASE_DIR.parent/'frontend'/'dist'
WHITENOISE_MAX_AGE=3600
MIDDLEWARE=[MIDDLEWARE[0],'whitenoise.middleware.WhiteNoiseMiddleware',*MIDDLEWARE[1:]]
STORAGES={'default':{'BACKEND':'django.core.files.storage.FileSystemStorage'},'staticfiles':{'BACKEND':'whitenoise.storage.CompressedStaticFilesStorage'}}
# A deployment/restart can never authorize sending. Credentials alone never
# authorize provider spending; a separately approved manual-validation envelope
# must also set its allowlist and explicit nonzero limits.
EMAIL_SEND_ENABLED=False
REAL_EMAIL_SENDING_APPROVED=False
AI_SIMULATION_ALLOWED=False
HUNTER_API_KEY=os.getenv('HUNTER_API_KEY','')
THEIRSTACK_API_KEY=os.getenv('THEIRSTACK_API_KEY','')
GEMINI_API_KEY=os.getenv('GEMINI_API_KEY','')
GEMINI_MODEL=os.getenv('GEMINI_MODEL','')
PREDICTLEADS_API_KEY=os.getenv('PREDICTLEADS_API_KEY','')
PREDICTLEADS_API_TOKEN=os.getenv('PREDICTLEADS_API_TOKEN','')
AI_PROVIDER=os.getenv('OUTREACH_AI_PROVIDER','disabled')
REPLY_AI_PROVIDER=os.getenv('OUTREACH_REPLY_AI_PROVIDER','disabled')
if AI_PROVIDER not in ['disabled','gemini'] or REPLY_AI_PROVIDER not in ['disabled','gemini']:
    raise ImproperlyConfigured('Production AI must be disabled or Gemini; simulated AI is local-only')
manual_validation=os.getenv('OUTREACH_MANUAL_PROVIDER_VALIDATION_APPROVED','false').lower()=='true'
manual_providers={p.strip() for p in os.getenv('OUTREACH_MANUAL_PROVIDERS','').split(',') if p.strip()}
if manual_providers-{'hunter','theirstack','gemini','predictleads'}:
    raise ImproperlyConfigured('Unknown provider in manual validation allowlist')
OPPORTUNITY_PROVIDER_MANUAL_ALLOWLIST=manual_providers if manual_validation else set()
GEMINI_USAGE_APPROVED=manual_validation and 'gemini' in manual_providers
GEMINI_DAILY_REQUEST_LIMIT=int(os.getenv('GEMINI_DAILY_REQUEST_LIMIT','0')) if GEMINI_USAGE_APPROVED else 0
GEMINI_MONTHLY_REQUEST_LIMIT=int(os.getenv('GEMINI_MONTHLY_REQUEST_LIMIT','0')) if GEMINI_USAGE_APPROVED else 0
GEMINI_DAILY_BUDGET_USD=os.getenv('GEMINI_DAILY_BUDGET_USD','0') if GEMINI_USAGE_APPROVED else '0'
GEMINI_MONTHLY_BUDGET_USD=os.getenv('GEMINI_MONTHLY_BUDGET_USD','0') if GEMINI_USAGE_APPROVED else '0'
OPPORTUNITY_PROVIDER_DAILY_REQUESTS=int(os.getenv('OPPORTUNITY_PROVIDER_DAILY_REQUESTS','0')) if manual_validation else 0
OPPORTUNITY_PROVIDER_MONTHLY_CREDITS=os.getenv('OPPORTUNITY_PROVIDER_MONTHLY_CREDITS','0') if manual_validation else '0'
# Existing credentials are loaded from the private server environment by settings.
# The staged Phase 2 allowlist is empty. PredictLeads remains optional and may
# only be listed in a later, separately approved manual validation configuration.
DISCOVERY_PROVIDER='mock'  # production worker uses only the separate free connector
GMAIL_LIVE_CONNECTION_APPROVED=bool(GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET and OUTREACH_TOKEN_ENCRYPTION_KEY)
# No email templates, contacts, users or demo records are seeded on startup.

# Explicit release opt-in for keyless public discovery only. Independent of paid
# provider authority, Gmail access and the global delivery pause.
FREE_BROAD_DISCOVERY_ENABLED=os.getenv('OUTREACH_FREE_BROAD_DISCOVERY_ENABLED','false').lower()=='true'
