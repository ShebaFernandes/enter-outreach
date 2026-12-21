from datetime import timedelta
from email.utils import format_datetime
from unittest.mock import patch,MagicMock
from urllib.error import HTTPError
from concurrent.futures import ThreadPoolExecutor
from django.test import TransactionTestCase,override_settings
from django.contrib.auth import get_user_model
from django.db import close_old_connections,connection
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied,ValidationError
from crm.models import Company,Evidence,BusinessSignal,Lead,DiscoverySchedule,DeliverySettings,ProviderUsage
from crm.discovery_limits import claim,finish,call,ProviderHeld,retry_delay
from crm.news_discovery import run_news,read_source,published
from crm.discovery_providers import process_jobs
from crm.opportunity_discovery import import_clients,match_reactivation
from crm.discovery import tick_schedule
from crm.opportunities import company_query
from crm.services import rescore

C={'name':'Fictional Beacon AI','domain':'beacon.example','country':'United States'}
SOURCE={'label':'Fictional public RSS','format':'rss','url':'https://news.example/rss'}
@override_settings(DISCOVERY_NEWS_SOURCES=[SOURCE],DISCOVERY_NEWS_COMPANIES=[C],DISCOVERY_LEVER_COMPANIES=[])
class NewsDiscoveryTests(TransactionTestCase):
 def setUp(self):
  self.bd=get_user_model().objects.create_user('news-bd');self.admin=get_user_model().objects.create_user('news-admin',role='admin')
 def result(self):return {'companies_created':0,'contacts_created':0,'signals_created':0,'duplicates':0,'unavailable':0}
 def article(self,title,age=0,url='https://news.example/event'):
  return {'title':title,'summary':'Official announcement metadata.','url':url,'published_at':timezone.now()-timedelta(days=age)}
 def test_real_shaped_rss_three_triggers_identity_scope_and_unknown_not_invented(self):
  rows=[self.article('Fictional Beacon AI raises Series B funding',url='https://news.example/fund'),self.article('Fictional Beacon AI appoints new CTO',url='https://news.example/cto'),self.article('Fictional Beacon AI opens India engineering office',url='https://news.example/india'),self.article('Unknown Company raises Series A',url='https://news.example/unknown')]
  with patch('crm.news_discovery.read_source',return_value=rows) as p:r=run_news(self.bd)
  self.assertEqual(p.call_count,1);self.assertEqual(r['companies_created'],1);self.assertEqual(r['signals_created'],3);self.assertEqual(r['source_reports'][0]['identity_unresolved'],1)
  self.assertEqual(set(BusinessSignal.objects.values_list('kind',flat=True)),{'funding','leadership','india_expansion'});self.assertFalse(Evidence.objects.exclude(verification_status='unverified').exists());self.assertFalse(ProviderUsage.objects.exists())
 def test_repeat_run_held_globally_without_network_or_duplicate_rows(self):
  with patch('crm.news_discovery.read_source',return_value=[self.article('Fictional Beacon AI raises funding')]) as p:
   run_news(self.bd);r=run_news(self.bd);self.assertEqual(p.call_count,1)
  self.assertEqual(r['source_reports'][0]['status'],'cooldown');self.assertEqual(BusinessSignal.objects.count(),1)
 def test_second_user_cannot_bypass_provider_cooldown(self):
  other=get_user_model().objects.create_user('news-other')
  with patch('crm.news_discovery.read_source',return_value=[] ) as p:
   run_news(self.bd);run_news(other);self.assertEqual(p.call_count,1)
 def test_successive_daily_runs_deduplicate_canonical_sources(self):
  row=self.article('Fictional Beacon AI raises funding',url='https://news.example/event?utm_source=test')
  with patch('crm.news_discovery.read_source',return_value=[row]):run_news(self.bd)
  settings=DeliverySettings.objects.get(pk=1);settings.discovery_state={};settings.save()
  row['url']='https://news.example/event'
  with patch('crm.news_discovery.read_source',return_value=[row]):r=run_news(self.bd)
  self.assertEqual(r['duplicates'],1);self.assertEqual(BusinessSignal.objects.count(),1)
 def test_rate_limit_retry_after_numeric_and_no_retry(self):
  error=HTTPError('https://api.example',429,'Limited',{'Retry-After':'7200'},None)
  start=timezone.now()
  with patch('crm.news_discovery.read_source',side_effect=error) as p:
   r=run_news(self.bd);run_news(self.bd);self.assertEqual(p.call_count,1)
  self.assertEqual(r['source_reports'][0]['status'],'error')
  state=next(iter(DeliverySettings.objects.get(pk=1).discovery_state.values()));self.assertGreaterEqual(timezone.datetime.fromisoformat(state['next_allowed_at']),start+timedelta(seconds=7200))
 def test_rate_limit_http_date_and_exponential_backoff(self):
  now=timezone.now();value=format_datetime(now+timedelta(hours=3));self.assertGreater(retry_delay(value,now),10790)
  claim('gdelt');finish('gdelt',429,headers={'Retry-After':value})
  state=DeliverySettings.objects.get(pk=1).discovery_state['gdelt'];self.assertEqual(state['last_status'],429)
  with self.assertRaises(ProviderHeld):claim('gdelt')
  self.assertIsNone(retry_delay('invalid',now));self.assertEqual(retry_delay('864000',now),864000)
 def test_daily_provider_budget(self):
  claim('fixture',gap=0,daily_limit=1);finish('fixture',200)
  with self.assertRaises(ProviderHeld):claim('fixture',gap=0,daily_limit=1)
 def test_concurrent_claims_only_one_wins(self):
  DeliverySettings.objects.create(pk=1)
  def one():
   close_old_connections()
   try:claim('shared');return True
   except ProviderHeld:return False
   finally:close_old_connections()
  with ThreadPoolExecutor(max_workers=2) as p:r=list(p.map(lambda _:one(),range(2)))
  self.assertEqual(r.count(True),1)
 def test_rss_parser_strips_html_and_retains_publication_date(self):
  xml=b'<rss><channel><item><title>Fictional Beacon AI raises funding</title><link>https://news.example/event</link><description>&lt;p&gt;Funding announcement&lt;/p&gt;</description><pubDate>Tue, 01 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>'
  with patch('crm.news_discovery.download',return_value=xml):rows=read_source(SOURCE)
  self.assertEqual(rows[0]['summary'],'Funding announcement');self.assertEqual(rows[0]['published_at'].year,2026)
 def test_reject_xml_entities(self):
  with patch('crm.news_discovery.download',return_value=b'<!DOCTYPE rss [<!ENTITY x "bad">]><rss/>'):
   with self.assertRaises(ValueError):read_source(SOURCE)
 def test_official_page_obeys_robots_and_uses_only_metadata(self):
  source={'label':'Official','format':'announcement','url':'https://beacon.example/announcement'}
  with patch('crm.news_discovery.allowed',return_value=False),patch('crm.news_discovery.download') as download:
   with self.assertRaises(ValueError):read_source(source)
   download.assert_not_called()
  html=b'<html><head><title>Fictional Beacon AI appoints CTO</title><meta name="description" content="Official leadership news"><script type="application/ld+json">{"datePublished":"2026-12-01T00:00:00Z"}</script></head></html>'
  with patch('crm.news_discovery.allowed',return_value=True),patch('crm.news_discovery.download',return_value=html):rows=read_source(source)
  self.assertEqual(rows[0]['published_at'].day,1);self.assertEqual(rows[0]['title'],'Fictional Beacon AI appoints CTO')
 def test_future_or_invalid_publication_date_not_invented(self):
  self.assertIsNone(published('not a date'));self.assertIsNone(published((timezone.now()+timedelta(days=1)).isoformat()))
 def test_historical_news_does_not_score_as_fresh_when_newly_detected(self):
  with patch('crm.news_discovery.read_source',return_value=[self.article('Fictional Beacon AI raises funding',age=365)]):run_news(self.bd)
  e=Evidence.objects.get();e.verification_status='verified';e.verified_at=timezone.now();e.verified_by=self.admin;e.save()
  lead=Lead.objects.get();rescore(lead,self.bd);lead.refresh_from_db();self.assertEqual(lead.score,0);self.assertFalse(company_query(self.bd).get().reviewed)
 def test_ownership_news_cannot_modify_another_bd(self):
  other=get_user_model().objects.create_user('existing-other');Company.objects.create(name=C['name'],domain=C['domain'],owner=other)
  with patch('crm.news_discovery.read_source',return_value=[self.article('Fictional Beacon AI raises funding')]):r=run_news(self.bd)
  self.assertEqual(r['unavailable'],1);self.assertFalse(BusinessSignal.objects.exists())
 def test_vacancy_day_29_30_gap_and_reopening_without_backdating(self):
  job={'id':123,'title':'AI Engineer','absolute_url':'https://careers.example/jobs/123','location':{'name':'India'}}
  process_jobs(C,self.bd,self.result(),[job],'Fixture public jobs','Fixture')
  signal=BusinessSignal.objects.get();original=signal.first_seen_at;self.assertGreater(original,timezone.now()-timedelta(minutes=1));self.assertFalse(BusinessSignal.objects.filter(kind='long_open').exists())
  BusinessSignal.objects.filter(pk=signal.pk).update(first_seen_at=timezone.now()-timedelta(days=29),last_seen_at=timezone.now()-timedelta(days=1))
  process_jobs(C,self.bd,self.result(),[job],'Fixture public jobs','Fixture');self.assertFalse(BusinessSignal.objects.filter(kind='long_open').exists())
  BusinessSignal.objects.filter(pk=signal.pk).update(first_seen_at=timezone.now()-timedelta(days=30),last_seen_at=timezone.now()-timedelta(days=1))
  process_jobs(C,self.bd,self.result(),[job],'Fixture public jobs','Fixture');self.assertTrue(BusinessSignal.objects.get(kind='long_open').is_active)
  BusinessSignal.objects.filter(pk=signal.pk).update(last_seen_at=timezone.now()-timedelta(days=3))
  process_jobs(C,self.bd,self.result(),[job],'Fixture public jobs','Fixture');self.assertFalse(BusinessSignal.objects.get(kind='long_open').is_active)
  process_jobs(C,self.bd,self.result(),[],'Fixture public jobs','Fixture');process_jobs(C,self.bd,self.result(),[job],'Fixture public jobs','Fixture');signal.refresh_from_db();self.assertGreater(signal.first_seen_at,timezone.now()-timedelta(minutes=1))
 def test_previous_client_matching_tracks_open_and_closed_jobs(self):
  csv='company_name,domain,greenhouse_board\nFictional Beacon AI,beacon.example,beacon\n'
  import_clients(csv,self.bd);self.assertFalse(BusinessSignal.objects.exists())
  job={'id':123,'title':'AI Engineer','absolute_url':'https://careers.example/jobs/123','location':{'name':'India'}}
  process_jobs(C,self.bd,self.result(),[job],'Fixture jobs','Fixture');self.assertEqual(BusinessSignal.objects.filter(kind='reactivation',is_active=True).count(),1)
  process_jobs(C,self.bd,self.result(),[],'Fixture jobs','Fixture');self.assertFalse(BusinessSignal.objects.filter(kind='reactivation',is_active=True).exists())
  import_clients(csv,self.bd);self.assertEqual(Company.objects.count(),1)
 def test_scheduler_network_call_is_outside_database_transaction_and_failure_saved(self):
  schedule=DiscoverySchedule.objects.create(owner=self.bd,enabled=True,next_run_at=timezone.now())
  def fail(actor):
   self.assertFalse(connection.in_atomic_block);raise RuntimeError('fixture failure')
  with patch('crm.discovery.run_discovery',side_effect=fail):r=tick_schedule(schedule.pk)
  self.assertIn('error',r);schedule.refresh_from_db();self.assertGreater(schedule.next_run_at,timezone.now());self.assertIn('error',schedule.last_result)
