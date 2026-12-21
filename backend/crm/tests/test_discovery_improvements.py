"""Regression coverage for approved provider improvements; all provider I/O mocked."""
from unittest.mock import patch
from datetime import timedelta
from django.test import TestCase,TransactionTestCase,override_settings
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.exceptions import ValidationError,PermissionDenied
from crm.models import Company,Contact,Evidence,BusinessSignal,ProviderUsage,AuditEvent,Suppression
from crm.contact_providers import find_contacts,verify_email,ranked_contacts,claim_operation,finish_operation
from crm.delivery import global_settings

@override_settings(HUNTER_API_KEY='test',OPPORTUNITY_PROVIDER_DAILY_REQUESTS=20,OPPORTUNITY_PROVIDER_MONTHLY_CREDITS=100)
class HunterReuseTests(TestCase):
 def setUp(self):
  self.user=get_user_model().objects.create_user('improved-bd');self.other=get_user_model().objects.create_user('other-bd')
  self.company=Company.objects.create(owner=self.user,name='India tech',domain='india-tech.test',country='India')
 def contact(self,**values):
  fields={'company':self.company,'name':'Pat','title':'CTO','email':'pat@india-tech.test','source':'Hunter domain search','source_url':'https://india-tech.test/team'};fields.update(values);return Contact.objects.create(**fields)
 def test_saved_contacts_reuse_without_key_credit_confirmation_or_provider(self):
  self.contact()
  with override_settings(HUNTER_API_KEY=''),patch('crm.contact_providers.request_provider') as fetch:
   result=find_contacts(self.company,self.user,False)
  self.assertTrue(result['cached']);self.assertEqual(result['credits'],'0');fetch.assert_not_called();self.assertFalse(ProviderUsage.objects.exists())
 def test_fresh_verification_reuses_but_changed_email_invalidates(self):
  c=self.contact(email_verification_status='verified',email_verification_provider='hunter',email_verified_at=timezone.now())
  with patch('crm.contact_providers.request_provider') as fetch:
   self.assertTrue(verify_email(self.company,c,self.user,False)['cached']);fetch.assert_not_called()
  c.email='new@india-tech.test';c.save(update_fields=['email']);c.refresh_from_db();self.assertEqual(c.email_verification_status,'unverified');self.assertIsNone(c.email_verified_at)
  with self.assertRaises(ValidationError):verify_email(self.company,c,self.user,False)
 def test_empty_result_cached_and_duplicate_call_spends_nothing(self):
  with patch('crm.contact_providers.request_provider',return_value={'data':{'emails':[]}}) as fetch:
   first=find_contacts(self.company,self.user,True);second=find_contacts(self.company,self.user,False)
  self.assertEqual(fetch.call_count,1);self.assertEqual(ProviderUsage.objects.count(),1);self.assertEqual(first['created'],0);self.assertTrue(second['cached'])
 def test_running_and_uncertain_claim_blocks_other_user_and_retry(self):
  key,usage,_=claim_operation(self.user,self.company,'hunter','domain-search',{},'5',True)
  with self.assertRaises(ValidationError):claim_operation(self.user,self.company,'hunter','domain-search',{},'5',True)
  finish_operation(key)
  with self.assertRaises(ValidationError):claim_operation(self.user,self.company,'hunter','domain-search',{},'5',True)
  with self.assertRaises(PermissionDenied):find_contacts(self.company,self.other,True)
  self.assertEqual(ProviderUsage.objects.count(),1)
 def test_unknown_verification_cached_and_suppression_blocks_paid_request(self):
  c=self.contact()
  with patch('crm.contact_providers.request_provider',return_value={'data':{'status':'unknown'}}) as fetch:
   verify_email(self.company,c,self.user,True);self.assertTrue(verify_email(self.company,c,self.user,False)['cached']);self.assertEqual(fetch.call_count,1)
  Suppression.objects.create(email=c.email,reason='unsubscribe')
  with self.assertRaises(ValidationError):verify_email(self.company,c,self.user,True)
 def test_trigger_and_size_ranking_does_not_confirm_contacts(self):
  founder=self.contact(name='Founder',title='Founder and CEO',email='founder@india-tech.test');ta=self.contact(name='Talent',title='Head of Talent Acquisition',email='talent@india-tech.test')
  e=Evidence.objects.create(company=self.company,source='Reviewed',source_url='https://india-tech.test/jobs',excerpt='Engineer',verification_status='verified',verified_at=timezone.now(),verified_by=self.user)
  s=BusinessSignal.objects.create(company=self.company,evidence=e,kind='niche_hiring',summary='Engineering',source_key='a')
  AuditEvent.objects.create(actor=self.user,action='provider_company_profile',entity_type='crm.Company',entity_id=str(self.company.pk),metadata={'employee_count':500})
  self.assertEqual(ranked_contacts(self.company)[0][0].pk,ta.pk)
  s.kind='funding';s.save();AuditEvent.objects.create(actor=self.user,action='provider_company_profile',entity_type='crm.Company',entity_id=str(self.company.pk),metadata={'employee_count':20})
  self.assertEqual(ranked_contacts(self.company)[0][0].pk,founder.pk)
  founder.refresh_from_db();self.assertFalse(founder.decision_maker_confirmed)

@override_settings(THEIRSTACK_API_KEY='test',OPPORTUNITY_PROVIDER_DAILY_REQUESTS=20,OPPORTUNITY_PROVIDER_MONTHLY_CREDITS=100)
class BroaderHiringTests(TestCase):
 def setUp(self):
  from rest_framework.test import APIClient
  self.user=get_user_model().objects.create_user('hiring-bd');self.admin=get_user_model().objects.create_user('hiring-manager',role='admin')
  self.client=APIClient();self.client.force_authenticate(self.user)
 def job(self,**values):
  row={'id':902,'job_title':'Lead Software Development Engineer','url':'https://india-software.test/jobs/902','company':'India software','company_object':{'domain':'india-software.test','name':'India software','country':'India','country_code':'IN','employee_count':300},'country':'India','country_code':'IN','description':'Python, distributed systems','date_posted':timezone.now().date().isoformat()};row.update(values);return row
 def test_workspace_requires_explicit_credits_then_imports_hq_and_caches(self):
  with patch('crm.contact_providers.request_provider',return_value={'data':[self.job()]}) as fetch:
   self.assertEqual(self.client.post('/api/v1/workspace/broader-discovery/',{},format='json').status_code,400);fetch.assert_not_called()
   first=self.client.post('/api/v1/workspace/broader-discovery/',{'confirm_credits':True},format='json');self.assertEqual(first.status_code,200,first.data)
   again=self.client.post('/api/v1/workspace/broader-discovery/',{},format='json');self.assertEqual(again.status_code,200,again.data);self.assertTrue(again.data['cached']);self.assertEqual(fetch.call_count,1)
  c=Company.objects.get(domain='india-software.test');self.assertEqual(c.country,'India');self.assertEqual(self.client.get('/api/v1/workspace/').data['count'],1)
  self.assertEqual(c.signals.get().evidence.verification_status,'unverified');self.assertEqual(ProviderUsage.objects.count(),1)
 def test_job_location_never_becomes_company_headquarters(self):
  from crm.opportunity_discovery import broader_discovery
  payload=[self.job(company_object={'name':'Unknown','domain':'unknown.test'}),self.job(id=903,company_object={'name':'US company','domain':'us-company.test','country':'United States','country_code':'US'}),self.job(id=904,job_title='Product Manager - AI')]
  with patch('crm.contact_providers.request_provider',return_value={'data':payload}):result=broader_discovery(self.user,True)
  self.assertEqual(result['skipped'],3);self.assertFalse(Company.objects.exists())
 def test_expansion_exception_requires_admin_explicit_base_and_verified_event(self):
  from crm.normalization import outreach_company_allowed
  c=Company.objects.create(owner=self.user,name='US platform',domain='us-platform.test',country='United States')
  e=Evidence.objects.create(company=c,source='Company announcement',source_url='https://us-platform.test/news/india',excerpt='US-headquartered platform opens its first engineering centre in India.')
  BusinessSignal.objects.create(company=c,evidence=e,kind='india_expansion',source_key='india',summary=e.excerpt)
  self.assertFalse(outreach_company_allowed(c));url=f'/api/v1/workspace/{c.pk}/review-evidence/'
  values={'evidence_id':str(e.pk),'status':'verified','note':'Company headquarters and new India engineering centre confirmed.'}
  self.client.force_authenticate(self.admin);self.assertEqual(self.client.post(url,values,format='json').status_code,400)
  values.update(confirm_us_india_expansion=True,hq_source_url='https://us-platform.test/about')
  result=self.client.post(url,values,format='json');self.assertEqual(result.status_code,200,result.data);self.assertTrue(outreach_company_allowed(c))
  e.verification_status='unverified';e.verified_at=None;e.verified_by=None;e.save();self.assertFalse(outreach_company_allowed(c))
 def test_approved_US_exception_can_have_india_job_without_relabelling_HQ(self):
  from crm.opportunity_discovery import broader_discovery
  c=Company.objects.create(owner=self.user,name='US company',domain='us-company.test',country='United States')
  e=Evidence.objects.create(company=c,source='Announcement',source_url='https://us-company.test/india',excerpt='Opens India centre',verification_status='verified',verified_at=timezone.now(),verified_by=self.admin)
  BusinessSignal.objects.create(company=c,evidence=e,kind='india_expansion',source_key='exception',summary=e.excerpt)
  AuditEvent.objects.create(actor=self.admin,action='confirm_us_base',entity_type='crm.Company',entity_id=str(c.pk),metadata={'source_url':'https://us-company.test/about'})
  row=self.job(company_object={'name':c.name,'domain':c.domain,'country':'United States','country_code':'US'})
  with patch('crm.contact_providers.request_provider',return_value={'data':[row]}):result=broader_discovery(self.user,True)
  self.assertEqual(result['signals_created'],1);c.refresh_from_db();self.assertEqual(c.country,'United States')

@override_settings(PREDICTLEADS_API_KEY='pl-test-key',PREDICTLEADS_API_TOKEN='pl-test-token',OPPORTUNITY_PROVIDER_DAILY_REQUESTS=20,OPPORTUNITY_PROVIDER_MONTHLY_CREDITS=100)
class PredictLeadsTests(TestCase):
 def setUp(self):
  from rest_framework.test import APIClient
  self.user=get_user_model().objects.create_user('pl-bd');self.admin=get_user_model().objects.create_user('pl-manager',role='admin')
  self.client=APIClient();self.client.force_authenticate(self.user)
 def payload(self,kind='funding',country=None,age=1):
  today=(timezone.now()-timedelta(days=age)).date().isoformat()
  company={'id':'company-1','type':'company','attributes':{'domain':'fresh-startup.test','company_name':'Fresh startup','ticker':None}}
  if country:company['attributes']['location_data']=[{'country':country,'category':'headquarters','fuzzy_match':False}]
  attrs={'effective_date':today,'found_at':timezone.now().isoformat(),'financing_type_normalized':'seed','amount':'$2 million','source_urls':['https://fresh-startup.test/news/seed']}
  item={'id':'signal-1','type':'financing_event','attributes':attrs,'relationships':{'company':{'data':{'id':'company-1','type':'company'}}}}
  data={'data':[item],'included':[company]}
  if kind=='hiring':
   item.update(type='job_opening',attributes={'title':'Machine Learning Engineer','url':'https://fresh-startup.test/jobs/ml','description':'Python and ML','location':'Bengaluru, India','location_data':[{'country':'India'}],'status':None,'last_seen_at':timezone.now().isoformat(),'posted_at':None})
  if kind in ['leadership','expansion']:
   article={'id':'article-1','type':'news_article','attributes':{'url':'https://fresh-startup.test/news/event','published_at':today}}
   data['included'].append(article);item.update(type='news_event',attributes={'summary':'Company appoints a new CTO' if kind=='leadership' else 'Company opens an engineering centre in Bengaluru, India.','category':'hires' if kind=='leadership' else 'expands_offices_to','job_title':'CTO','location_data':[{'country':'India','fuzzy_match':False}],'effective_date':today,'planning':False},relationships={'company1':{'data':{'id':'company-1','type':'company'}},'most_relevant_source':{'data':{'id':'article-1','type':'news_article'}}})
  return data
 def test_no_credit_confirmation_or_missing_token_never_dispatches(self):
  from crm.predictleads import discover
  with patch('crm.contact_providers.request_provider') as fetch:
   with self.assertRaises(ValidationError):discover(self.user,'funding',False)
   with override_settings(PREDICTLEADS_API_TOKEN=''):
    with self.assertRaises(ValidationError):discover(self.user,'funding',True)
   fetch.assert_not_called()
  self.assertFalse(ProviderUsage.objects.exists())
 def test_funding_is_recent_not_found_today_and_duplicates_are_cached(self):
  from crm.predictleads import discover,normalized_rows
  self.assertEqual(normalized_rows(self.payload(age=40),'funding')[0],[])
  with patch('crm.contact_providers.request_provider',return_value=self.payload(country='India')) as fetch:
   first=discover(self.user,'funding',True);second=discover(self.user,'funding',False)
  self.assertEqual(first['signals_created'],1);self.assertTrue(second['cached']);self.assertEqual(fetch.call_count,1)
  s=BusinessSignal.objects.get();self.assertIsNotNone(s.evidence.published_at);self.assertEqual(s.evidence.verification_status,'unverified')
 def test_company_lite_never_proves_headquarters_and_review_is_explicit(self):
  from crm.predictleads import discover
  with patch('crm.contact_providers.request_provider',return_value=self.payload()):discover(self.user,'funding',True)
  c=Company.objects.get();self.assertEqual(c.country,'');self.assertEqual(self.client.get('/api/v1/workspace/').data['count'],1)
  e=c.evidence.get();url=f'/api/v1/workspace/{c.pk}/review-evidence/'
  values={'evidence_id':str(e.pk),'status':'verified','note':'Reviewed announcement'}
  self.client.force_authenticate(self.admin);self.assertEqual(self.client.post(url,values,format='json').status_code,400)
  values.update(hq_country='India',hq_source_url='https://user:secret@fresh-startup.test/about',confirm_headquarters=True)
  self.assertEqual(self.client.post(url,values,format='json').status_code,400);c.refresh_from_db();self.assertEqual(c.country,'')
  values.update(hq_country='India',hq_source_url='https://fresh-startup.test/about',confirm_headquarters=True)
  response=self.client.post(url,values,format='json');self.assertEqual(response.status_code,200,response.data);c.refresh_from_db();self.assertEqual(c.country,'India')
 def test_hiring_and_leadership_and_US_expansion_require_real_fields(self):
  from crm.predictleads import normalized_rows
  for kind,country in [('hiring','India'),('leadership','India'),('expansion','United States')]:
   rows,skipped=normalized_rows(self.payload(kind,country),kind);self.assertEqual(len(rows),1,kind)
  p=self.payload('expansion','United States');p['data'][0]['attributes']['location_data']=[{'country':'Singapore'}]
  self.assertEqual(normalized_rows(p,'expansion')[0],[])
  p=self.payload('leadership','India');p['data'][0]['attributes']['job_title']='Chief Financial Officer'
  self.assertEqual(normalized_rows(p,'leadership')[0],[])
  p=self.payload('hiring','India');p['data'][0]['attributes']['status']='closed';self.assertEqual(normalized_rows(p,'hiring')[0],[])
 def test_planned_future_or_undated_events_not_imported(self):
  from crm.predictleads import normalized_rows
  p=self.payload('expansion','United States');p['data'][0]['attributes']['planning']=True
  self.assertEqual(normalized_rows(p,'expansion')[0],[])
  p=self.payload();p['data'][0]['attributes']['effective_date']=None;self.assertEqual(normalized_rows(p,'funding')[0],[])
 def test_official_headers_paths_bounded_response_cost_no_secrets_in_url(self):
  import json
  from unittest.mock import MagicMock
  from crm.predictleads import discover
  response=MagicMock();response.status=200;response.read.return_value=json.dumps(self.payload(country='India')).encode();response.headers={}
  with patch('crm.contact_providers.urlopen') as network:
   network.return_value.__enter__.return_value=response
   discover(self.user,'funding',True)
  request=network.call_args.args[0];self.assertIn('/api/v3/discover/financing_events?',request.full_url);self.assertIn('limit=5',request.full_url)
  self.assertNotIn('pl-test',request.full_url);self.assertEqual(request.get_header('X-api-key'),'pl-test-key');self.assertEqual(request.get_header('X-api-token'),'pl-test-token')
  self.assertEqual(ProviderUsage.objects.get().actual_credits,1)
 def test_timeout_and_malformed_response_have_no_automatic_retry(self):
  from crm.predictleads import discover
  with patch('crm.contact_providers.request_provider',side_effect=ValidationError('timeout')) as fetch:
   for _ in range(2):
    with self.assertRaises(ValidationError):discover(self.user,'funding',True)
   self.assertEqual(fetch.call_count,1)
  self.assertEqual(ProviderUsage.objects.count(),1)
 def test_endpoint_only_adapts_permitted_signal_not_arbitrary_URL(self):
  with patch('crm.contact_providers.request_provider') as fetch:
   r=self.client.post('/api/v1/workspace/predictleads-discovery/',{'signal':'http://localhost','confirm_credits':True},format='json')
   self.assertEqual(r.status_code,400);fetch.assert_not_called()

class AdditionalProviderSafetyTests(TestCase):
 def test_predictleads_future_event_not_relabelled_as_recent_publication(self):
  from crm.predictleads import normalized_rows
  fixture=PredictLeadsTests();p=fixture.payload('leadership','India')
  p['data'][0]['attributes']['effective_date']=(timezone.now()+timedelta(days=30)).date().isoformat()
  self.assertEqual(normalized_rows(p,'leadership')[0],[])
 def test_predictleads_bad_domain_and_non_US_India_HQ_rejected(self):
  from crm.predictleads import normalized_rows
  fixture=PredictLeadsTests();p=fixture.payload(country='Singapore');self.assertEqual(normalized_rows(p,'funding')[0],[])
  p=fixture.payload();p['included'][0]['attributes']['domain']='https://user:secret@bad.test';self.assertEqual(normalized_rows(p,'funding')[0],[])
 def test_provider_response_over_limit_is_not_silently_imported(self):
  from crm.predictleads import normalized_rows
  p=PredictLeadsTests().payload();p['data']*=6
  with self.assertRaises(ValidationError):normalized_rows(p,'funding')
 def test_headquarters_country_conflicts_and_no_job_HQ_fallback(self):
  from crm.opportunity_discovery import headquarters_country
  self.assertIsNone(headquarters_country({'country_code':'US','country':'India'}));self.assertIsNone(headquarters_country({}));self.assertEqual(headquarters_country({'country_code':'IN','country':'India'}),'India')

@override_settings(HUNTER_API_KEY='test',OPPORTUNITY_PROVIDER_DAILY_REQUESTS=20,OPPORTUNITY_PROVIDER_MONTHLY_CREDITS=100)
class ConcurrentHunterClaimsTests(TransactionTestCase):
 def test_two_users_cannot_reserve_same_company_request_twice(self):
  from concurrent.futures import ThreadPoolExecutor
  from threading import Barrier
  from django.db import close_old_connections
  first=get_user_model().objects.create_user('claim-owner');second=get_user_model().objects.create_user('claim-admin',role='admin')
  company=Company.objects.create(owner=first,name='Concurrent',domain='concurrent.test',country='India');global_settings()
  barrier=Barrier(2)
  def attempt(user_id):
   close_old_connections()
   try:
    user=get_user_model().objects.get(pk=user_id);c=Company.objects.get(pk=company.pk);barrier.wait(timeout=5)
    try:claim_operation(user,c,'hunter','domain-search',{'domain':c.domain},'5',True);return 'claimed'
    except ValidationError:return 'held'
   finally:close_old_connections()
  with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(attempt,[first.pk,second.pk]))
  self.assertCountEqual(results,['claimed','held']);self.assertEqual(ProviderUsage.objects.count(),1)
