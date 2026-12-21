"""Settings summaries are read-only, honest about availability, and secret-free."""
import json
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import TestCase,override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from crm.models import ProviderUsage,AIUsage
from crm.settings_status import integration_status

@override_settings(DEBUG=False,AI_SIMULATION_ALLOWED=False,AI_PROVIDER='disabled',REPLY_AI_PROVIDER='disabled',HUNTER_API_KEY='settings-canary',THEIRSTACK_API_KEY='settings-canary',GEMINI_API_KEY='settings-canary',PREDICTLEADS_API_KEY='',PREDICTLEADS_API_TOKEN='',OPPORTUNITY_PROVIDER_DAILY_REQUESTS=0,OPPORTUNITY_PROVIDER_MONTHLY_CREDITS=0,GEMINI_DAILY_REQUEST_LIMIT=0,GEMINI_MONTHLY_REQUEST_LIMIT=0,GEMINI_DAILY_BUDGET_USD=0,GEMINI_MONTHLY_BUDGET_USD=0,OPPORTUNITY_PROVIDER_MANUAL_ALLOWLIST=set())
class SettingsSummaryTests(TestCase):
 def setUp(self):
  self.actor=get_user_model().objects.create_user('settings-admin',role='admin')
  self.client=APIClient();self.client.force_authenticate(self.actor)
 def test_page_status_does_not_request_or_reserve_and_hides_developer_tools(self):
  with patch('crm.contact_providers.urlopen',side_effect=AssertionError('No provider call')),patch('crm.email_ai.urlopen',side_effect=AssertionError('No AI call')):
   response=self.client.get('/api/v1/delivery-settings/')
  self.assertEqual(response.status_code,200)
  self.assertFalse(response.data['developer_tools_enabled'])
  rows={p['id']:p for p in response.data['integrations']}
  self.assertEqual(set(rows),{'hunter','theirstack','gemini','predictleads'})
  for key in ['hunter','theirstack','gemini']:self.assertEqual(rows[key]['state'],'configured');self.assertFalse(rows[key]['manual_available'])
  self.assertEqual(rows['predictleads']['state'],'disabled')
  self.assertEqual(rows['hunter']['app_credits_remaining'],'0')
  self.assertIsNone(rows['hunter']['provider_credit_balance'])
  self.assertNotIn('settings-canary',json.dumps(response.data));self.assertFalse(ProviderUsage.objects.exists());self.assertFalse(AIUsage.objects.exists())
 def test_historical_success_does_not_mean_enabled_with_zero_budget(self):
  ProviderUsage.objects.create(actor=self.actor,provider='hunter',operation='domain-search',reserved_credits=1,actual_credits=1,state='succeeded')
  row=next(r for r in integration_status(self.actor) if r['id']=='hunter')
  self.assertEqual(row['state'],'configured');self.assertIsNotNone(row['last_success_at']);self.assertEqual(row['app_credits_remaining'],'0');self.assertEqual(row['monthly_used_or_reserved'],'1.00')
 @override_settings(DEBUG=True,AI_SIMULATION_ALLOWED=True,REPLY_AI_PROVIDER='mock',LOCAL_REVIEW_OFFLINE=True)
 def test_local_simulation_is_explicit_and_tools_remain_local(self):
  response=self.client.get('/api/v1/delivery-settings/');self.assertTrue(response.data['developer_tools_enabled']);self.assertTrue(response.data['offline_review'])
  gemini=next(p for p in response.data['integrations'] if p['id']=='gemini');self.assertEqual(gemini['state'],'simulated');self.assertEqual(gemini['reply_state'],'simulated')
 def test_non_admin_history_does_not_expose_another_users_last_validation(self):
  other=get_user_model().objects.create_user('settings-bd',role='bd')
  ProviderUsage.objects.create(actor=self.actor,provider='hunter',operation='domain-search',reserved_credits=1,actual_credits=1,state='succeeded')
  row=next(r for r in integration_status(other) if r['id']=='hunter');self.assertIsNone(row['last_success_at'])
 def test_authentication_required(self):
  self.client.force_authenticate(None);self.assertIn(self.client.get('/api/v1/delivery-settings/').status_code,[401,403])
