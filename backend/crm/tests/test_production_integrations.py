"""Phase 2 capability, budget and secret safety checks; no external I/O."""
import io,json,logging,os
from unittest.mock import patch
from django.test import TestCase,SimpleTestCase,override_settings
from django.core.exceptions import ImproperlyConfigured
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient
from django.core.management import call_command
from crm.ai_status import status
from crm import email_ai
from crm.email_services import generate_draft
from crm.contact_providers import reserve,availability
from crm.models import AIUsage,ProviderUsage,EmailDraft,EmailTemplate
from crm.tests import test_ai_readiness as ai_fixtures, test_production_launch as production_fixtures


@override_settings(AI_PROVIDER='disabled',REPLY_AI_PROVIDER='disabled',AI_SIMULATION_ALLOWED=False,GEMINI_USAGE_APPROVED=False,OPPORTUNITY_PROVIDER_MANUAL_ALLOWLIST=set())
class ProductionAIGates(TestCase):
 setUp=ai_fixtures.AIReadinessTests.setUp
 def test_disabled_ai_does_not_generate_or_reserve(self):
  with patch('crm.email_ai.urlopen',side_effect=AssertionError('No API')):
   with self.assertRaises(ValidationError):generate_draft(self.bd,self.recipient.pk,confirm_ai_usage=True)
  self.assertFalse(EmailDraft.objects.exists());self.assertFalse(AIUsage.objects.exists())
 @override_settings(AI_PROVIDER='mock')
 def test_production_never_silently_substitutes_mock_including_preview(self):
  for preview in [False,True]:
   with self.assertRaisesMessage(ValidationError,'Simulated AI is unavailable in production'):email_ai.generate({},1,preview=preview)
  self.assertEqual(status()['state'],'unavailable')
 def test_template_generation_remains_available_without_ai(self):
  template=EmailTemplate.objects.create(owner=self.bd,name='Approved template',kind='outreach',subject='Hello {{company_name}}',body_html='<p>Hello {{first_name}}</p>')
  with patch('crm.email_ai.urlopen',side_effect=AssertionError('No API')):
   draft,_=generate_draft(self.bd,self.recipient.pk,template_id=template.pk)
  self.assertEqual(draft.provider,'template');self.assertEqual(draft.status,'draft');self.assertFalse(AIUsage.objects.exists())
 @override_settings(AI_PROVIDER='gemini',GEMINI_USAGE_APPROVED=True,GEMINI_API_KEY='phase2-canary-key',GEMINI_MODEL='test-model')
 def test_configured_ai_without_manual_allowlist_cannot_spend(self):
  with self.assertRaisesMessage(ValidationError,'not approved for manual production'):generate_draft(self.bd,self.recipient.pk,confirm_ai_usage=True)
  self.assertFalse(AIUsage.objects.exists());self.assertFalse(EmailDraft.objects.exists());self.assertEqual(status()['state'],'unavailable')
 def test_capability_response_contains_no_credentials_or_fake_live_status(self):
  response=self.client.get('/api/v1/email-templates/variables/')
  self.assertEqual(response.status_code,200);self.assertEqual(response.data['drafting_status']['state'],'unavailable')
  self.assertEqual(response.data['reply_status']['state'],'unavailable');self.assertFalse(response.data['live_drafting_enabled']);self.assertFalse(response.data['reply_ai_enabled']);self.assertFalse(response.data['preview_is_mock'])
  for key in ['GEMINI_API_KEY','HUNTER_API_KEY','PREDICTLEADS_API_TOKEN']:self.assertNotIn(key,json.dumps(response.data))
 @override_settings(AI_PROVIDER='mock',AI_SIMULATION_ALLOWED=True)
 def test_local_simulation_is_explicit(self):
  self.assertEqual(status()['state'],'simulated');self.assertEqual(status()['label'],'Simulated AI')
 @override_settings(AI_PROVIDER='gemini',REPLY_AI_PROVIDER='gemini',GEMINI_USAGE_APPROVED=True,GEMINI_API_KEY='fictional-key',GEMINI_MODEL='test-model',OPPORTUNITY_PROVIDER_MANUAL_ALLOWLIST={'gemini'},GEMINI_DAILY_REQUEST_LIMIT=2,GEMINI_MONTHLY_REQUEST_LIMIT=2,GEMINI_DAILY_BUDGET_USD='0.01',GEMINI_MONTHLY_BUDGET_USD='0.01')
 def test_genuine_gemini_label_requires_all_gates(self):
  self.assertEqual(status()['state'],'live');self.assertEqual(status(reply=True)['label'],'Gemini')
  with override_settings(GEMINI_API_KEY=''):self.assertEqual(status()['state'],'unavailable')
  with override_settings(GEMINI_DAILY_REQUEST_LIMIT=0):self.assertEqual(status()['state'],'unavailable')
  with override_settings(GEMINI_DAILY_BUDGET_USD='0'):self.assertEqual(status()['state'],'unavailable')
  with override_settings(GEMINI_MAX_REQUEST_COST_USD='0'):self.assertEqual(status()['state'],'unavailable')
 def test_provider_requests_require_provider_specific_authorisation(self):
  with override_settings(HUNTER_API_KEY='test',THEIRSTACK_API_KEY='test',PREDICTLEADS_API_KEY='test',PREDICTLEADS_API_TOKEN='test',OPPORTUNITY_PROVIDER_DAILY_REQUESTS=20,OPPORTUNITY_PROVIDER_MONTHLY_CREDITS=100):
   for provider in ['hunter','theirstack','predictleads']:
    self.assertFalse(availability(self.bd,provider,'1')['available'])
    with self.assertRaisesMessage(ValidationError,'not approved for manual production'):reserve(self.bd,None,provider,'test',1,True)
   with override_settings(OPPORTUNITY_PROVIDER_MANUAL_ALLOWLIST={'hunter'}):
    self.assertTrue(availability(self.bd,'hunter','1')['available']);self.assertFalse(availability(self.bd,'predictleads','1')['available'])
    with self.assertRaises(ValidationError):reserve(self.bd,self.company,'hunter','test',1,False)
  self.assertFalse(ProviderUsage.objects.exists())
 def test_production_worker_never_calls_credit_providers(self):
  with patch('crm.management.commands.run_outreach_worker.tick') as free,patch('crm.contact_providers.request_provider',side_effect=AssertionError('No paid request')),patch('crm.predictleads.discover',side_effect=AssertionError('No PredictLeads')),patch('crm.management.commands.run_outreach_worker.scheduler_tick',side_effect=AssertionError('No mail')):
   call_command('run_outreach_worker','--once')
  free.assert_called_once()


class ProductionIntegrationConfig(SimpleTestCase):
 production=production_fixtures.ProductionLaunchTests.production
 tearDown=production_fixtures.ProductionLaunchTests.tearDown
 def test_credentials_can_be_stored_without_authorising_any_usage(self):
  env={'HUNTER_API_KEY':'canary-hunter','THEIRSTACK_API_KEY':'canary-theirstack','GEMINI_API_KEY':'canary-gemini','PREDICTLEADS_API_KEY':'canary-pl-key','PREDICTLEADS_API_TOKEN':'canary-pl-token','OUTREACH_AI_PROVIDER':'gemini','OUTREACH_REPLY_AI_PROVIDER':'gemini','OUTREACH_MANUAL_PROVIDER_VALIDATION_APPROVED':'false','GEMINI_DAILY_REQUEST_LIMIT':'100','OPPORTUNITY_PROVIDER_DAILY_REQUESTS':'100'}
  with patch.dict(os.environ,env):prod=self.production()
  self.assertEqual(prod.HUNTER_API_KEY,'canary-hunter');self.assertEqual(prod.PREDICTLEADS_API_TOKEN,'canary-pl-token')
  self.assertFalse(prod.AI_SIMULATION_ALLOWED);self.assertFalse(prod.GEMINI_USAGE_APPROVED);self.assertEqual(prod.OPPORTUNITY_PROVIDER_MANUAL_ALLOWLIST,set());self.assertEqual(prod.OPPORTUNITY_PROVIDER_DAILY_REQUESTS,0);self.assertEqual(prod.GEMINI_DAILY_REQUEST_LIMIT,0)
  self.assertFalse(prod.REAL_EMAIL_SENDING_APPROVED);self.assertFalse(prod.EMAIL_SEND_ENABLED)
 def test_unknown_provider_is_rejected(self):
  with patch.dict(os.environ,{'OUTREACH_MANUAL_PROVIDERS':'unknown','OUTREACH_MANUAL_PROVIDER_VALIDATION_APPROVED':'true'}):
   with self.assertRaises(ImproperlyConfigured):self.production()
 def test_mock_mode_is_rejected_in_production(self):
  with patch.dict(os.environ,{'OUTREACH_AI_PROVIDER':'mock'}):
   with self.assertRaises(ImproperlyConfigured):self.production()
 def test_manual_trial_still_requires_explicit_limits_and_does_not_enable_sending(self):
  with patch.dict(os.environ,{'OUTREACH_MANUAL_PROVIDER_VALIDATION_APPROVED':'true','OUTREACH_MANUAL_PROVIDERS':'hunter,theirstack','OPPORTUNITY_PROVIDER_DAILY_REQUESTS':'2','OPPORTUNITY_PROVIDER_MONTHLY_CREDITS':'6'}):prod=self.production()
  self.assertEqual(prod.OPPORTUNITY_PROVIDER_MANUAL_ALLOWLIST,{'hunter','theirstack'});self.assertEqual(prod.OPPORTUNITY_PROVIDER_DAILY_REQUESTS,2)
  self.assertFalse(prod.GEMINI_USAGE_APPROVED);self.assertFalse(prod.EMAIL_SEND_ENABLED)


class ProviderLogSafety(SimpleTestCase):
 @override_settings(HUNTER_API_KEY='hunter-canary-secret',THEIRSTACK_API_KEY='their-canary-secret',GEMINI_API_KEY='gemini-canary-secret',PREDICTLEADS_API_KEY='pl-canary-key',PREDICTLEADS_API_TOKEN='pl-canary-token')
 def test_messages_headers_and_exception_text_do_not_leak_keys(self):
  from config.logging import RedactOAuthCodes
  stream=io.StringIO();handler=logging.StreamHandler(stream);handler.addFilter(RedactOAuthCodes())
  logger=logging.Logger('phase2-private-test');logger.addHandler(handler)
  logger.error('Bearer %s; x-api-key: %s; https://example.test/?api_key=other-secret&code=oauth-code; %s','their-canary-secret','hunter-canary-secret','gemini-canary-secret')
  try:raise RuntimeError('pl-canary-key / pl-canary-token')
  except RuntimeError:logger.exception('Provider failure')
  logger.error('Stack diagnostic',stack_info=True)
  text=stream.getvalue()
  for secret in ['hunter-canary-secret','their-canary-secret','gemini-canary-secret','pl-canary-key','pl-canary-token','other-secret','oauth-code']:self.assertNotIn(secret,text)
  self.assertIn('[redacted]',text);self.assertIn('RuntimeError',text)
