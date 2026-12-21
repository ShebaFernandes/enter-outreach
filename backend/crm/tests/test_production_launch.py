"""Launch configuration tests without AWS, paid providers or real email."""
import importlib,os,sys,tempfile
from pathlib import Path
from unittest.mock import patch
from django.test import SimpleTestCase,override_settings
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.test import RequestFactory

class ProductionLaunchTests(SimpleTestCase):
 def production(self):
  values={'OUTREACH_PUBLIC_BASE_URL':'https://outreach.enter.careers'}
  with patch.dict(os.environ,values),patch('config.settings.SECRET_KEY','unit-test-secret-with-at-least-fifty-characters-xxxxxxxxxxxx'),patch.dict(importlib.import_module('config.settings').DATABASES['default'],{'HOST':'production-db','NAME':'outreach_production'}):
   sys.modules.pop('config.settings_production',None)
   return importlib.import_module('config.settings_production')
 def tearDown(self):sys.modules.pop('config.settings_production',None)
 def test_production_requires_public_https_and_separate_database(self):
  prod=self.production()
  for url in ['http://outreach.enter.careers','https://localhost','https://127.0.0.1','https://10.0.0.1','https://outreach.local','https://user:pass@enter.careers','https://enter.careers/path','https://enter.careers?key=bad']:
   with self.assertRaises(ImproperlyConfigured):prod.public_origin(url)
  self.assertEqual(prod.public_origin('https://outreach.enter.careers/'),'https://outreach.enter.careers')
 def test_launch_cannot_enable_sending_or_paid_usage(self):
  prod=self.production()
  self.assertFalse(prod.EMAIL_SEND_ENABLED);self.assertFalse(prod.REAL_EMAIL_SENDING_APPROVED)
  self.assertFalse(prod.GEMINI_USAGE_APPROVED);self.assertEqual(prod.OPPORTUNITY_PROVIDER_DAILY_REQUESTS,0)
  self.assertFalse(prod.DEBUG);self.assertTrue(prod.SESSION_COOKIE_SECURE);self.assertTrue(prod.SECURE_SSL_REDIRECT)
  self.assertEqual(prod.ALLOWED_HOSTS,['outreach.enter.careers'])
 def test_expanded_free_discovery_requires_explicit_opt_in_and_cannot_enable_spending(self):
  with patch.dict(os.environ,{'OUTREACH_FREE_BROAD_DISCOVERY_ENABLED':'false'}):prod=self.production()
  self.assertFalse(prod.FREE_BROAD_DISCOVERY_ENABLED)
  with patch.dict(os.environ,{'OUTREACH_FREE_BROAD_DISCOVERY_ENABLED':'true','OUTREACH_MANUAL_PROVIDER_VALIDATION_APPROVED':'false'}):prod=self.production()
  self.assertTrue(prod.FREE_BROAD_DISCOVERY_ENABLED)
  self.assertFalse(prod.EMAIL_SEND_ENABLED);self.assertFalse(prod.REAL_EMAIL_SENDING_APPROVED)
  self.assertFalse(prod.GEMINI_USAGE_APPROVED);self.assertEqual(prod.OPPORTUNITY_PROVIDER_DAILY_REQUESTS,0)
  self.assertEqual(str(prod.OPPORTUNITY_PROVIDER_MONTHLY_CREDITS),'0');self.assertEqual(prod.OPPORTUNITY_PROVIDER_MANUAL_ALLOWLIST,set())
 def test_migrated_unsubscribe_signature_survives_key_rotation(self):
  from django.core import signing
  old='previous-private-signing-key-for-migration-test'
  token=signing.dumps({'message':'test-message'},key=old,salt='outreach.unsubscribe')
  with patch.dict(os.environ,{'OUTREACH_PREVIOUS_SIGNING_KEY':old}):prod=self.production()
  with override_settings(SECRET_KEY=prod.SECRET_KEY,SECRET_KEY_FALLBACKS=prod.SECRET_KEY_FALLBACKS):
   self.assertEqual(signing.loads(token,salt='outreach.unsubscribe'),{'message':'test-message'})
   self.assertNotEqual(prod.SECRET_KEY,old)
 def test_frontend_is_served_without_turning_unknown_api_routes_into_html(self):
  from config.urls_production import app
  with tempfile.TemporaryDirectory() as folder,override_settings(WHITENOISE_ROOT=folder):
   self.assertEqual(app(RequestFactory().get('/')).status_code,404)
   Path(folder,'index.html').write_text('<html>Outreach</html>')
   response=app(RequestFactory().get('/'));self.assertEqual(response.status_code,200);self.assertEqual(response['Cache-Control'],'no-store');response.close()
  with override_settings(ROOT_URLCONF='config.urls_production'):
   self.assertEqual(self.client.get('/api/v1/not-an-endpoint/').status_code,404)
 @override_settings(EMAIL_SEND_ENABLED=False,REAL_EMAIL_SENDING_APPROVED=False)
 def test_initial_worker_calls_only_free_discovery(self):
  with patch('crm.management.commands.run_outreach_worker.tick') as free,patch('crm.management.commands.run_outreach_worker.scheduler_tick',side_effect=AssertionError('No delivery or mailbox requests')):
   call_command('run_outreach_worker','--once')
  free.assert_called_once()
