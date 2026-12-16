"""Local-only Django 5.2 configuration. Missing secrets fail closed."""
import os
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR.parent / '.env')
def required(name):
    value = os.environ.get(name)
    if not value:
        raise ImproperlyConfigured(f'{name} must be configured')
    return value
SECRET_KEY = required('DJANGO_SECRET_KEY')
DEBUG = os.getenv('DJANGO_DEBUG', 'false').lower() == 'true'
ALLOWED_HOSTS = os.getenv('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',')
INSTALLED_APPS = [
    'django.contrib.admin', 'django.contrib.auth', 'django.contrib.contenttypes',
    'django.contrib.sessions', 'django.contrib.messages', 'django.contrib.staticfiles',
    'rest_framework', 'accounts', 'crm',
]
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware', 'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware', 'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware', 'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]
ROOT_URLCONF = 'config.urls'
TEMPLATES = [{'BACKEND': 'django.template.backends.django.DjangoTemplates', 'DIRS': [], 'APP_DIRS': True,
              'OPTIONS': {'context_processors': ['django.template.context_processors.request',
              'django.contrib.auth.context_processors.auth', 'django.contrib.messages.context_processors.messages']}}]
WSGI_APPLICATION = 'config.wsgi.application'
DATABASES = {'default': {'ENGINE': 'django.db.backends.postgresql', 'NAME': required('DB_NAME'),
    'USER': required('DB_USER'), 'PASSWORD': required('DB_PASSWORD'), 'HOST': required('DB_HOST'),
    'PORT': required('DB_PORT'), 'CONN_MAX_AGE': 0, 'OPTIONS': {'connect_timeout': 5},
    'TEST': {'NAME': 'test_enter_outreach_phase1'}}}
# This project is intentionally restricted to the independently managed local database.
if (DATABASES['default']['NAME'], DATABASES['default']['HOST'], DATABASES['default']['PORT']) != ('enter_outreach', '127.0.0.1', '5434'):
    raise ImproperlyConfigured('Only the local outreach database on port 5434 is permitted')
CSRF_TRUSTED_ORIGINS = os.getenv('DJANGO_CSRF_TRUSTED_ORIGINS', 'http://127.0.0.1:5173').split(',')
AUTH_USER_MODEL = 'accounts.User'
AUTH_PASSWORD_VALIDATORS = [{'NAME': f'django.contrib.auth.password_validation.{name}'} for name in
    ['UserAttributeSimilarityValidator', 'MinimumLengthValidator', 'CommonPasswordValidator', 'NumericPasswordValidator']]
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': ['rest_framework.authentication.SessionAuthentication'],
    'DEFAULT_PERMISSION_CLASSES': ['rest_framework.permissions.IsAuthenticated'],
    'DEFAULT_PAGINATION_CLASS': 'crm.pagination.StandardPagination', 'PAGE_SIZE': 25,
    'DEFAULT_FILTER_BACKENDS': ['rest_framework.filters.SearchFilter', 'rest_framework.filters.OrderingFilter'],
    'DEFAULT_THROTTLE_CLASSES': ['rest_framework.throttling.AnonRateThrottle', 'rest_framework.throttling.UserRateThrottle'],
    'DEFAULT_THROTTLE_RATES': {'anon': '60/minute', 'user': '300/minute', 'login': '10/minute'},
    'EXCEPTION_HANDLER': 'crm.exceptions.api_exception_handler',
}
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = USE_TZ = True
STATIC_URL = 'static/'
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = CSRF_COOKIE_SAMESITE = 'Lax'
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = not DEBUG
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'
EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
EMAIL_SEND_ENABLED = False

# Gemini is prepared but cannot be enabled through a web request.
AI_PROVIDER = os.getenv('AI_PROVIDER', 'mock')
GEMINI_USAGE_APPROVED = False
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY', '')
GEMINI_MODEL = os.getenv('GEMINI_MODEL', '')

# These gates cannot be enabled from the browser. No live use is authorized.
GMAIL_LIVE_CONNECTION_APPROVED = False
REAL_EMAIL_SENDING_APPROVED = False
OUTREACH_TOKEN_ENCRYPTION_KEY = os.getenv('OUTREACH_TOKEN_ENCRYPTION_KEY', '')
GOOGLE_OAUTH_CLIENT_ID = os.getenv('GOOGLE_OAUTH_CLIENT_ID', '')
GOOGLE_OAUTH_CLIENT_SECRET = os.getenv('GOOGLE_OAUTH_CLIENT_SECRET', '')
GOOGLE_OAUTH_REDIRECT_URI = os.getenv('GOOGLE_OAUTH_REDIRECT_URI', 'http://127.0.0.1:8001/api/v1/email-accounts/oauth/callback/')
ENTER_ALLOWED_EMAIL_DOMAINS = [v.strip().lower() for v in os.getenv('ENTER_ALLOWED_EMAIL_DOMAINS','').split(',') if v.strip()]
OUTREACH_PUBLIC_BASE_URL = os.getenv('OUTREACH_PUBLIC_BASE_URL','http://127.0.0.1:8001')
OUTREACH_DAY_TIME_ZONE = 'Asia/Kolkata'
REPLY_AI_PROVIDER = 'mock'
LOGGING = {
    'version':1, 'disable_existing_loggers':False,
    'filters':{'oauth_redaction':{'()':'config.logging.RedactOAuthCodes'}},
    'handlers':{'safe_console':{'class':'logging.StreamHandler','filters':['oauth_redaction']}},
    'loggers':{'django.server':{'handlers':['safe_console'],'level':'INFO','propagate':False},
               'django.request':{'handlers':['safe_console'],'level':'ERROR','propagate':False}},
}

OUTREACH_FRONTEND_BASE_URL = os.getenv('OUTREACH_FRONTEND_BASE_URL','http://127.0.0.1:59738')
