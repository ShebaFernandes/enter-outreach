"""New-company discovery uses keyless sources and unverified evidence only."""
from datetime import timedelta
from unittest.mock import patch
from django.test import TestCase,override_settings
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.exceptions import ValidationError,PermissionDenied
from crm import free_company_discovery as broad
from crm.models import Company,Contact,BusinessSignal,EmailDraft,EmailApproval,ProviderUsage,AIUsage,OutboundMessage,AuditEvent
from crm.delivery import global_settings

@override_settings(FREE_BROAD_DISCOVERY_ENABLED=True,EMAIL_SEND_ENABLED=False,REAL_EMAIL_SENDING_APPROVED=False,OPPORTUNITY_PROVIDER_DAILY_REQUESTS=0,OPPORTUNITY_PROVIDER_MONTHLY_CREDITS=0,GEMINI_DAILY_REQUEST_LIMIT=0,GEMINI_MONTHLY_REQUEST_LIMIT=0)
class FreeNewCompanyTests(TestCase):
 def setUp(self):
  self.actor=get_user_model().objects.create_user('free-company-owner',role='admin');self.other=get_user_model().objects.create_user('other')
  self.config=global_settings();self.config.paused=True;self.config.save()
 def job(self,**changes):
  row={'id':101,'companyName':'New Product Labs','jobTitle':'LLM Engineer','jobGeo':'India','url':'https://jobicy.com/jobs/101-llm-engineer','pubDate':(timezone.now()-timedelta(days=1)).isoformat(),'jobExcerpt':'Build language model applications.'};return {**row,**changes}
 def source(self,url):
  if 'get=locations' in url:return {'locations':[{'geoName':'India','geoSlug':'india'}]}
  return {'jobs':[self.job()]}
 def test_new_employer_appears_without_domain_or_hq_inference(self):
  with patch.object(broad,'download_json',side_effect=self.source):report=broad.jobicy(self.actor)
  self.assertEqual(report['companies_created'],1);c=Company.objects.get();self.assertIsNone(c.domain);self.assertEqual(c.country,'')
  s=BusinessSignal.objects.get();self.assertEqual(s.evidence.verification_status,'unverified');self.assertIsNotNone(s.evidence.published_at)
  client=APIClient();client.force_authenticate(self.actor);r=client.get('/api/v1/workspace/?data=real');self.assertEqual(r.data['count'],1);self.assertIn('HQ',str(r.data))
  self.assertFalse(Contact.objects.exists());self.assertFalse(EmailDraft.objects.exists());self.assertFalse(ProviderUsage.objects.exists());self.assertFalse(AIUsage.objects.exists());self.assertFalse(OutboundMessage.objects.exists())
 def test_source_and_name_prevent_repeated_company_creation(self):
  row=self.job();text='Published vacancy: LLM Engineer at New Product Labs.'
  first,c1=broad.save_candidate(self.actor,row['companyName'],'niche_hiring',row['url'],text,'Jobicy',101)
  second,c2=broad.save_candidate(self.actor,row['companyName'],'niche_hiring',row['url'],text,'Jobicy',101)
  self.assertEqual(first.pk,second.pk);self.assertEqual(c2['duplicates'],1);self.assertEqual(Company.objects.count(),1)
  broad.save_candidate(self.actor,row['companyName'],'niche_hiring','https://jobicy.com/jobs/102-backend-engineer',text,'Jobicy',102)
  self.assertEqual(Company.objects.count(),1)
 def test_other_owner_and_ambiguous_identities_are_not_adopted(self):
  Company.objects.create(owner=self.other,name='New Product Labs',domain='existing.test')
  with self.assertRaises(PermissionDenied):broad.save_candidate(self.actor,'New Product Labs','niche_hiring',self.job()['url'],'Candidate','Jobicy')
  Company.objects.create(owner=self.actor,name='New Product Labs',domain='second.test')
  with self.assertRaises(ValidationError):broad.save_candidate(self.actor,'New Product Labs','niche_hiring',self.job()['url'],'Candidate','Jobicy')
  self.assertFalse(BusinessSignal.objects.exists());self.assertEqual(Company.objects.count(),2)
 def test_changed_employer_at_same_url_requires_review(self):
  broad.save_candidate(self.actor,'New Product Labs','niche_hiring',self.job()['url'],'Candidate','Jobicy')
  with self.assertRaises(ValidationError):broad.save_candidate(self.actor,'Different Employer','niche_hiring',self.job()['url'],'Candidate','Jobicy')
 def test_foreign_existing_company_not_relabelled_by_india_job(self):
  Company.objects.create(owner=self.actor,name='New Product Labs',domain='foreign.test',country='United States')
  with patch.object(broad,'download_json',side_effect=self.source):r=broad.jobicy(self.actor)
  self.assertEqual(r['companies_created'],0);self.assertEqual(Company.objects.get().country,'United States');self.assertFalse(BusinessSignal.objects.exists())
 def test_missing_india_taxonomy_uses_filtered_keyword_search_not_global_feed(self):
  from urllib.parse import parse_qs,urlsplit
  def fetch(url):
   if 'get=locations' in url:return {'locations':[]}
   self.assertEqual(parse_qs(urlsplit(url).query),{'count':['50'],'industry':['engineering,data-science'],'tag':['India']})
   return {'jobs':[self.job(),self.job(id=102,jobGeo='USA')]}
  with patch.object(broad,'download_json',side_effect=fetch) as get:r=broad.jobicy(self.actor)
  self.assertEqual(get.call_count,2);self.assertEqual(r['companies_created'],1);self.assertEqual(r['skipped'],1)
  self.assertEqual(Company.objects.get().country,'')
 def test_keyword_mention_india_does_not_admit_foreign_vacancy(self):
  with patch.object(broad,'download_json',side_effect=[{'locations':[]},{'jobs':[self.job(jobGeo='USA',jobExcerpt='Our India office is expanding')]}]):r=broad.jobicy(self.actor)
  self.assertEqual(r['companies_created'],0);self.assertEqual(r['skipped'],1)
 def test_future_expiry_is_not_mistaken_for_already_closed(self):
  with patch.object(broad,'download_json',side_effect=[{'locations':[]},{'jobs':[self.job(expiryDate=(timezone.now()+timedelta(days=2)).isoformat())]}]):r=broad.jobicy(self.actor)
  self.assertEqual(r['companies_created'],1)
 def test_news_snapshot_is_shared_without_repeated_requests(self):
  with patch.object(broad,'download_json',return_value={'articles':[{'title':'India-based Fresh Labs appoints CTO','url':'https://news.test/cto'}]}) as fetch:
   broad.broad_news(self.actor);r=broad.broad_news(self.actor)
  self.assertEqual(fetch.call_count,1);self.assertTrue(r['cached']);self.assertEqual(r['duplicates'],1)
 def test_gdelt_429_respects_retry_after_without_retry_or_cache_fabrication(self):
  from urllib.error import HTTPError
  from crm.discovery_limits import ProviderHeld
  with patch.object(broad,'download_json',side_effect=HTTPError('https://api.gdeltproject.org',429,'Limited',{'Retry-After':'172800'},None)) as fetch:
   with self.assertRaises(HTTPError):broad.broad_news(self.actor)
   with self.assertRaises(ProviderHeld):broad.broad_news(self.actor)
  self.assertEqual(fetch.call_count,1);self.assertFalse(Company.objects.exists())
  self.config.refresh_from_db();self.assertNotIn('free-gdelt-news-snapshot',self.config.discovery_state)
  until=timezone.datetime.fromisoformat(self.config.discovery_state['free-gdelt-company-news']['next_allowed_at'])
  self.assertGreater(until,timezone.now()+timedelta(hours=47))
 def test_irrelevant_geography_closed_old_and_sales_jobs_skip(self):
  rows=[self.job(jobGeo='Anywhere'),self.job(jobTitle='AI Sales Manager'),self.job(pubDate=(timezone.now()-timedelta(days=8)).isoformat()),self.job(expiryDate=(timezone.now()-timedelta(hours=1)).isoformat())]
  with patch.object(broad,'download_json',side_effect=[{'locations':[{'geoName':'India','geoSlug':'india'}]},{'jobs':rows}]):r=broad.jobicy(self.actor)
  self.assertEqual(r['skipped'],4);self.assertFalse(Company.objects.exists())
 def test_first_seen_is_not_publication_age_or_long_open(self):
  with patch.object(broad,'download_json',side_effect=self.source):broad.jobicy(self.actor)
  self.assertFalse(BusinessSignal.objects.filter(kind='long_open').exists())
  s=BusinessSignal.objects.get();self.assertGreater(s.first_seen_at,timezone.now()-timedelta(minutes=1))
 def test_continuous_observation_supports_long_open(self):
  s,_=broad.save_candidate(self.actor,'New Product Labs','niche_hiring',self.job()['url'],'Published vacancy: LLM Engineer at New Product Labs.','Jobicy',101)
  BusinessSignal.objects.filter(pk=s.pk).update(first_seen_at=timezone.now()-timedelta(days=31),last_seen_at=timezone.now()-timedelta(days=1))
  with patch.object(broad,'download_json',side_effect=[{'jobs':[{'id':101,'status':'active'}]},{'jobs':[self.job()]}]):r=broad.jobicy_status(self.actor)
  self.assertEqual(r['signals_created'],1);self.assertTrue(BusinessSignal.objects.get(kind='long_open').is_active)
 def test_unknown_and_monitoring_gap_do_not_establish_age(self):
  s,_=broad.save_candidate(self.actor,'New Product Labs','niche_hiring',self.job()['url'],'Candidate','Jobicy',101)
  BusinessSignal.objects.filter(pk=s.pk).update(first_seen_at=timezone.now()-timedelta(days=31),last_seen_at=timezone.now()-timedelta(days=4))
  with patch.object(broad,'download_json',return_value={'jobs':[{'id':101,'status':'active'}]}):broad.jobicy_status(self.actor)
  self.assertFalse(BusinessSignal.objects.filter(kind='long_open').exists())
  self.config.refresh_from_db();self.config.discovery_state={};self.config.save()
  with patch.object(broad,'download_json',return_value={'jobs':[{'id':101,'status':'unknown'}]}):broad.jobicy_status(self.actor)
  s.refresh_from_db();self.assertFalse(s.is_active);self.assertEqual(AuditEvent.objects.filter(action='public_job_status').get().metadata['status'],'unknown')
 def test_reactivation_requires_existing_previous_client_relationship(self):
  c=Company.objects.create(owner=self.actor,name='New Product Labs',domain='known-client.test',country='India',is_previous_client=True)
  AuditEvent.objects.create(actor=self.actor,action='confirm_india_base',entity_type='crm.Company',entity_id=str(c.pk))
  with patch.object(broad,'download_json',side_effect=self.source):broad.jobicy(self.actor)
  self.assertTrue(BusinessSignal.objects.filter(company=c,kind='reactivation').exists());self.assertTrue(c.is_previous_client)
 def test_headline_extraction_and_no_hiring_to_funding_inference(self):
  self.assertEqual(broad.news_identity('Example Labs appoints a new CTO in India'),('Example Labs','leadership'))
  self.assertEqual(broad.news_identity('Jane Smith joins Example Labs as CTO in India'),('Example Labs','leadership'))
  self.assertEqual(broad.news_identity('US-based Example Labs opens engineering centre in India'),('Example Labs','india_expansion'))
  self.assertIsNone(broad.news_identity('Example Labs opens retail shop in India'))
  self.assertIsNone(broad.news_identity('Example Labs raises funding in India'))
 def test_news_discovers_new_company_with_unverified_event_and_hq(self):
  rows=[{'title':'India-based Example Labs appoints a new CTO','url':'https://news.test/new-cto','seendate':'20261220T100000Z'},{'title':'US-based Expansion Labs opens engineering centre in India','url':'https://news.test/india-centre','seendate':'20261220T100000Z'}]
  # India must actually occur in the metadata; a publisher country is not enough.
  with patch.object(broad,'download_json',return_value={'articles':rows}):r=broad.broad_news(self.actor)
  self.assertEqual(r['companies_created'],2)
  for s in BusinessSignal.objects.all():self.assertIsNone(s.evidence.published_at);self.assertEqual(s.evidence.verification_status,'unverified')
  self.assertFalse(AuditEvent.objects.filter(action='confirm_us_base').exists());self.assertFalse(BusinessSignal.objects.filter(kind='funding').exists())
 def test_network_destinations_and_filters_fail_closed(self):
  for url in ['https://jobicy.com/api/jobs?count=50&geo=india&api_key=secret','https://jobicy.com/api/jobs?jobId=1&token=bad','https://127.0.0.1/api/jobs','https://api.gdeltproject.org/api/v2/doc/doc?query=anything','https://user:pass@jobicy.com/api/jobs?get=locations']:
   self.assertFalse(broad.permitted_url(url))
  self.assertTrue(broad.permitted_url('https://jobicy.com/api/jobs?count=50&geo=india'))

 def test_changed_old_listing_does_not_create_thirty_day_signal(self):
  s,_=broad.save_candidate(self.actor,'New Product Labs','niche_hiring',self.job()['url'],'Published vacancy: LLM Engineer at New Product Labs.','Jobicy',101)
  BusinessSignal.objects.filter(pk=s.pk).update(first_seen_at=timezone.now()-timedelta(days=31),last_seen_at=timezone.now()-timedelta(days=1))
  with patch.object(broad,'download_json',side_effect=[{'jobs':[{'id':101,'status':'active'}]},{'jobs':[self.job(jobTitle='Backend Engineer')]}]):broad.jobicy_status(self.actor)
  self.assertFalse(BusinessSignal.objects.filter(kind='long_open').exists());s.refresh_from_db();self.assertGreater(s.first_seen_at,timezone.now()-timedelta(minutes=1))
 def test_extended_sources_use_existing_run_history_and_cooldown(self):
  from crm import free_discovery as free
  def data(url):
   if 'gdeltproject.org' in url:return {'articles':[{'title':'India-based News Product Labs appoints CTO in Bengaluru','url':'https://news.test/cto'}]}
   return self.source(url)
  with patch.object(free,'funding',return_value=broad.result('Entrackr RSS')),patch.object(free,'jobs',return_value=broad.result('Employer job APIs')),patch.object(broad,'download_json',side_effect=data) as fetch:
   r=free.run(self.actor);self.assertEqual(r['last_result']['companies_created'],2);self.assertEqual(len(r['last_result']['reports']),5)
   calls=fetch.call_count;self.assertTrue(free.run(self.actor)['held']);self.assertEqual(fetch.call_count,calls)
  self.assertEqual(r['last_result']['paid_requests'],0);self.assertFalse(ProviderUsage.objects.exists());self.assertTrue(global_settings().paused)

 def test_indian_publisher_does_not_become_headquarters_evidence(self):
  with patch.object(broad,'download_json',return_value={'articles':[{'title':'Fresh Labs appoints new CTO','url':'https://news.test/appointment','sourcecountry':'India'}]}):r=broad.broad_news(self.actor)
  self.assertEqual(r['companies_created'],1);self.assertEqual(Company.objects.get().country,'');self.assertFalse(AuditEvent.objects.filter(action='confirm_india_base').exists())
