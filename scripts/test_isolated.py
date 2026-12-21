import os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
os.environ['DJANGO_SETTINGS_MODULE']='config.settings'
import django
django.setup()
from django.conf import settings
settings.AI_PROVIDER='mock'
settings.DISCOVERY_PROVIDER='mock'
settings.REPLY_AI_PROVIDER='mock'
settings.GEMINI_USAGE_APPROVED=False
settings.GMAIL_LIVE_CONNECTION_APPROVED=False
settings.GEMINI_API_KEY=''
settings.GOOGLE_OAUTH_CLIENT_ID=''
settings.GOOGLE_OAUTH_CLIENT_SECRET=''
settings.HUNTER_API_KEY=''
settings.THEIRSTACK_API_KEY=''
settings.PREDICTLEADS_API_KEY=''
settings.PREDICTLEADS_API_TOKEN=''
settings.EMAIL_SEND_ENABLED=False
settings.REAL_EMAIL_SENDING_APPROVED=False
from cryptography.fernet import Fernet
settings.OUTREACH_TOKEN_ENCRYPTION_KEY=Fernet.generate_key().decode()
# Block outbound Python sockets even if a future test accidentally enables a provider.
import socket
_original_connect=socket.socket.connect
def local_only(sock,address):
    if not isinstance(address,tuple) or address[0] not in ['127.0.0.1','::1','localhost']:raise AssertionError('External network prohibited in isolated tests')
    return _original_connect(sock,address)
socket.socket.connect=local_only
from django.test.utils import get_runner
sys.exit(bool(get_runner(settings)(verbosity=1,interactive=False).run_tests(sys.argv[1:] or ['crm.tests'])))
