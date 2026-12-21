"""Hunter diagnostics and context ranking. Network is mocked; no real workspace writes."""
import json
from decimal import Decimal
from unittest.mock import MagicMock,patch
from urllib.error import HTTPError
from django.test import TestCase,override_settings
from django.utils import timezone
from django.contrib.auth import get_user_model
from rest_framework.exceptions import ValidationError
from crm.models import Company,Contact,ProviderUsage,AuditEvent,Evidence,BusinessSignal,Suppression
from crm.contact_providers import find_contacts,hunter_params,ranked_contacts,hunter_search_summary

@override_settings(HUNTER_API_KEY='mock-only',OPPORTUNITY_PROVIDER_DAILY_REQUESTS=10,OPPORTUNITY_PROVIDER_MONTHLY_CREDITS='20')
class HunterTargetedTests(TestCase):
 def setUp(self):
  self.actor=get_user_model().objects.create_user('hunter-local')
  self.company=Company.objects.create(owner=self.actor,name='Tech',domain='tech.test',country='India')
 def row(self,**values):
  r={'value':'head@tech.test','first_name':'Taylor','last_name':'Lee','position':'Engineering Manager','type':'personal','decision_maker':False,'sources':[{'uri':'https://tech.test/team'}]};r.update(values);return r
 def search(self,rows):
  response=MagicMock();response.status=200;response.read.return_value=json.dumps({'data':{'emails':rows}}).encode();response.headers={'X-Credits-Used':'1','X-Credits-Unit':'credit'}
  with patch('crm.contact_providers.urlopen') as fetch:
   fetch.return_value.__enter__.return_value=response
   result=find_contacts(self.company,self.actor,True)
   self.assertEqual(fetch.call_count,1)
  return result
 def signal(self,kind):
  e=Evidence.objects.create(company=self.company,source='Reviewed',source_url='https://tech.test/jobs',excerpt='Reviewed opportunity',verification_status='verified',verified_at=timezone.now(),verified_by=self.actor)
  return BusinessSignal.objects.create(company=self.company,evidence=e,kind=kind,source_key=kind,summary=kind)
 def contact(self,name,title):
  return Contact.objects.create(company=self.company,name=name,title=title,email=name.lower()+'@tech.test',source='Hunter domain search',source_url='https://tech.test/team')
 def test_filters_do_not_exclude_unknown_authority_or_managers(self):
  params=hunter_params(self.company);self.assertNotIn('decision_maker',params);self.assertNotIn('seniority',params);self.assertEqual(params['limit'],5)
  result=self.search([self.row()]);self.assertEqual(result['outcome'],'contacts_found');self.assertEqual(result['diagnostics']['accepted'],1)
  c=Contact.objects.get();self.assertFalse(c.decision_maker_confirmed);self.assertEqual(c.email_verification_status,'unverified')
 def test_rejection_counts_are_private_and_explain_filtering(self):
  Suppression.objects.create(email='blocked@tech.test',reason='unsubscribe')
  rows=[self.row(type='generic'),self.row(first_name='',last_name=''),self.row(value='wrong@other.test'),self.row(value='bad email'),self.row(value='blocked@tech.test')]
  result=self.search(rows);d=result['diagnostics'];self.assertEqual(result['outcome'],'application_filtered');self.assertEqual(d['provider_returned'],5);self.assertEqual(d['accepted'],0);self.assertEqual(d['rejected'],5)
  self.assertEqual(d['rejection_reasons'],{'generic_address':1,'missing_name':1,'domain_mismatch':1,'invalid_email':1,'suppressed':1})
  text=json.dumps(hunter_search_summary(self.company));self.assertNotIn('@',text);self.assertNotIn('Taylor',text);self.assertEqual(d['actual_credits'],'1.00')
 def test_empty_cached_without_second_request(self):
  first=self.search([]);self.assertEqual(first['outcome'],'no_provider_results')
  with patch('crm.contact_providers.urlopen') as fetch:
   again=find_contacts(self.company,self.actor,False);fetch.assert_not_called()
  self.assertTrue(again['cached']);self.assertEqual(again['credits'],'0');self.assertEqual(ProviderUsage.objects.count(),1)
 def test_error_is_not_empty_and_does_not_retry(self):
  with patch('crm.contact_providers.urlopen',side_effect=HTTPError('https://api.hunter.io',503,'unavailable',{},None)) as fetch:
   with self.assertRaisesMessage(ValidationError,'Hunter provider error'):find_contacts(self.company,self.actor,True)
   self.assertEqual(fetch.call_count,1)
  d=hunter_search_summary(self.company);self.assertEqual(d['outcome'],'provider_error');self.assertIsNone(d['provider_returned']);self.assertIsNone(d['actual_credits'])
  with patch('crm.contact_providers.urlopen') as fetch:
   with self.assertRaises(ValidationError):find_contacts(self.company,self.actor,True)
   fetch.assert_not_called()
 def test_context_changes_priority_and_authority_is_only_a_bonus(self):
  talent=self.contact('Talent','Talent Acquisition Manager');engineer=self.contact('Engineer','Director of Engineering');cto=self.contact('CTO','CTO');founder=self.contact('Founder','Founder and CEO');hr=self.contact('People','Head of Human Resources')
  s=self.signal('reactivation');self.assertEqual(ranked_contacts(self.company)[0][0],talent)
  s.kind='niche_hiring';s.save();self.assertEqual(ranked_contacts(self.company)[0][0],engineer)
  s.kind='funding';s.save();self.assertEqual(ranked_contacts(self.company)[0][0],founder)
  AuditEvent.objects.create(actor=self.actor,action='hunter_contact_found',entity_type='crm.Contact',entity_id=str(hr.pk),metadata={'decision_maker':True})
  scores={c.pk:score for c,score,_ in ranked_contacts(self.company)};self.assertEqual(scores[hr.pk],83)
  self.assertFalse(Contact.objects.filter(decision_maker_confirmed=True).exists())
 def test_zero_budget_and_missing_confirmation_never_dispatch(self):
  with override_settings(OPPORTUNITY_PROVIDER_DAILY_REQUESTS=0,OPPORTUNITY_PROVIDER_MONTHLY_CREDITS=0),patch('crm.contact_providers.urlopen') as fetch:
   with self.assertRaises(ValidationError):find_contacts(self.company,self.actor,True)
   fetch.assert_not_called()
  with patch('crm.contact_providers.urlopen') as fetch:
   with self.assertRaises(ValidationError):find_contacts(self.company,self.actor,False)
   fetch.assert_not_called()

 def test_diagnostics_visible_only_to_company_owner(self):
  from rest_framework.test import APIClient
  self.search([])
  client=APIClient();client.force_authenticate(self.actor)
  response=client.get(f'/api/v1/opportunities/{self.company.pk}/')
  self.assertEqual(response.status_code,200);self.assertEqual(response.data['contact_provider']['last_search']['outcome'],'no_provider_results')
  other=get_user_model().objects.create_user('unrelated-owner');client.force_authenticate(other)
  self.assertEqual(client.get(f'/api/v1/opportunities/{self.company.pk}/').status_code,404)
 def test_result_limit_missing_email_invalid_record_and_duplicate_protection(self):
  result=self.search([None,self.row(value=''),self.row(),self.row(),self.row(value='info@tech.test'),self.row(value='extra@tech.test')])
  self.assertEqual(Contact.objects.count(),1);self.assertEqual(result['created'],1)
  self.assertEqual(result['diagnostics']['provider_returned'],6);self.assertEqual(result['diagnostics']['accepted'],2);self.assertEqual(result['diagnostics']['rejected'],4)
  self.assertEqual(result['diagnostics']['rejection_reasons'],{'invalid_record':1,'missing_email':1,'generic_address':1,'result_limit':1})
