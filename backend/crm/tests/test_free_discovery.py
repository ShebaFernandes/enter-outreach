"""Free discovery regressions. All source responses are mocked; no provider credits."""
import json
from datetime import timedelta
from email.utils import format_datetime
from unittest.mock import patch
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient
from crm import free_discovery as free
from crm.models import Company,BusinessSignal,EmailDraft,OutboundMessage,ProviderUsage,Evidence,AuditEvent
from crm.normalization import confirmed_india_company
from crm.delivery import global_settings

def feed(title='Sugar.fit raises $17 Mn in Series B',text='Bengaluru-based healthcare startup Sugar.fit has raised $17 million.',days=1):
 date=format_datetime(timezone.now()-timedelta(days=days))
 return f'<rss><channel><item><title>{title}</title><link>https://entrackr.com/news/sugar-fit-1234</link><description>{text}</description><pubDate>{date}</pubDate></item></channel></rss>'.encode()

def jobs(title='Senior Machine Learning Engineer',location='Bengaluru'):
 return json.dumps({'jobs':[{'id':1,'title':title,'absolute_url':'https://job-boards.greenhouse.io/razorpaysoftwareprivatelimited/jobs/1','location':{'name':location}}]}).encode()
class FreeDiscoveryTests(TestCase):
 def setUp(self):
  self.user=get_user_model().objects.create_user('free-bd');self.other=get_user_model().objects.create_user('other')
  self.client=APIClient();self.client.force_authenticate(self.user)
  self.config=global_settings();self.config.paused=True;self.config.save()
 def download(self,url):return feed() if url==free.FEED else jobs()
 def test_run_populates_real_india_workspace_without_contact_ai_or_delivery(self):
  with patch('crm.free_discovery.download',side_effect=self.download),patch('crm.mail_providers.RealGmail.send',side_effect=AssertionError('No email')),patch('crm.contact_providers.request_provider',side_effect=AssertionError('No paid provider')):
   r=self.client.post('/api/v1/workspace/free-discovery/',{'action':'run'},format='json')
  self.assertEqual(r.status_code,200,r.data);self.assertEqual(r.data['last_result']['companies_created'],2)
  companies=Company.objects.filter(owner=self.user);self.assertEqual(companies.count(),2)
  for c in companies:self.assertTrue(confirmed_india_company(c))
  self.assertIsNone(companies.get(name='Sugar.fit').domain)
  self.assertEqual(self.client.get('/api/v1/workspace/').data['count'],2)
  self.assertFalse(Evidence.objects.exclude(verification_status='unverified').exists())
  self.assertFalse(EmailDraft.objects.exists());self.assertFalse(OutboundMessage.objects.exists());self.assertFalse(ProviderUsage.objects.exists())
  self.config.refresh_from_db();self.assertTrue(self.config.paused)
 def test_cooldown_prevents_repeated_network_requests_and_duplicates(self):
  with patch('crm.free_discovery.download',side_effect=self.download) as fetch:
   free.run(self.user);self.assertEqual(fetch.call_count,2);result=free.run(self.user);self.assertTrue(result['held']);self.assertEqual(fetch.call_count,2)
  free.save_funding(self.user,free.funding_candidates(feed())[0][0]);self.assertEqual(BusinessSignal.objects.filter(kind='funding').count(),1)
 def test_funding_rejects_foreign_unknown_old_planned_and_investor_geography(self):
  for raw in [feed(text='Singapore-based healthcare startup Sugar.fit has raised $17 million from India investors.'),feed(text='Sugar.fit has raised funding from Bengaluru-based investors.'),feed(days=31),feed(title='Sugar.fit plans to raise $17 Mn'),feed(title='Sugar.fit raises $17 Mn',text='US-based Sugar.fit has raised $17 million to expand into India.')]:
   self.assertEqual(free.funding_candidates(raw)[0],[])
 def test_investor_led_funding_uses_recipient_company_not_investor(self):
  raw=feed(title='Example Ventures leads Series C round in supply chain startup Prozo',text='Gurugram-based supply chain startup Prozo has raised $35 million in its Series C round.')
  rows,_=free.funding_candidates(raw);self.assertEqual([r['name'] for r in rows],['Prozo'])
 def test_multicity_india_company_base_is_supported(self):
  raw=feed(title='Example Fund invests in enterprise AI startup humanizetech.ai',text='Noida and Bengaluru-based enterprise technology startup humanizetech.ai has raised Rs 25 crore in its first institutional funding round.')
  rows,_=free.funding_candidates(raw);self.assertEqual([r['name'] for r in rows],['humanizetech.ai'])
 def test_investor_led_foreign_planned_historical_and_wrong_identity_skip(self):
  for title,text in [
   ('Example Fund invests in Startup','Singapore-based technology startup Startup has raised $3 million.'),
   ('Example Fund plans to invest in Startup','Noida-based technology startup Startup has raised $3 million.'),
   ('Example Fund invests in Startup','Noida-based technology startup Startup had raised $3 million last year.'),
   ('Example Fund invests in OtherCo','Noida-based technology startup Startup has raised $3 million.'),
   ('Startup raises $3 million','Noida and Singapore-based technology startup Startup has raised $3 million.'),
   ('Startup files DRHP to raise money','Noida-based technology startup Startup has raised $3 million.')]:
   with self.subTest(title=title,text=text):self.assertEqual(free.funding_candidates(feed(title=title,text=text))[0],[])
 def test_future_dated_funding_not_presented_as_current(self):
  self.assertEqual(free.funding_candidates(feed(days=-1))[0],[])
 def test_unsafe_xml_and_arbitrary_network_hosts_rejected(self):
  with self.assertRaises(ValueError):free.funding_candidates(b'<!DOCTYPE rss><rss/>')
  for url in ['https://www.ycombinator.com/companies','http://entrackr.com/rss','https://127.0.0.1/rss','https://api.lever.co/v0/postings/foo?token=bad']:
   with self.assertRaises(ValueError):free.download(url)
 def test_foreign_existing_company_is_not_relabelled(self):
  c=Company.objects.create(owner=self.user,name='Sugar.fit',domain='sugar.test',country='US')
  from rest_framework.exceptions import ValidationError
  with self.assertRaises(ValidationError):free.save_funding(self.user,free.funding_candidates(feed())[0][0])
  c.refresh_from_db();self.assertEqual(c.country,'US');self.assertFalse(BusinessSignal.objects.exists())
 def test_board_failure_does_not_create_starter_or_use_fallback(self):
  with patch('crm.free_discovery.download',side_effect=ValueError('Unavailable')):
   result=free.jobs(self.user)
  self.assertEqual(result['status'],'unavailable');self.assertFalse(Company.objects.exists())
 def test_non_relevant_and_foreign_job_locations_skipped(self):
  for payload in [jobs(title='Account Executive'),jobs(location='New York')]:
   with patch('crm.free_discovery.download',return_value=payload):free.jobs(self.user)
   # reset only test provider budget to permit the next mocked check
   self.config.refresh_from_db();self.config.discovery_state={};self.config.save()
  self.assertFalse(BusinessSignal.objects.exists());self.assertFalse(Company.objects.exists())
 def test_closed_roles_cancel_active_signal_and_observation_does_not_invent_posting_age(self):
  with patch('crm.free_discovery.download',return_value=jobs()):free.jobs(self.user)
  signal=BusinessSignal.objects.get(kind='niche_hiring');self.assertIsNone(signal.evidence.published_at);self.assertFalse(BusinessSignal.objects.filter(kind='long_open').exists())
  self.config.refresh_from_db();self.config.discovery_state={};self.config.save()
  with patch('crm.free_discovery.download',return_value=b'{"jobs":[]}'):free.jobs(self.user)
  signal.refresh_from_db();self.assertFalse(signal.is_active)
 def test_genuine_long_open_observation_and_cancellation_when_job_disappears(self):
  with patch('crm.free_discovery.download',return_value=jobs()):free.jobs(self.user)
  signal=BusinessSignal.objects.get(kind='niche_hiring')
  BusinessSignal.objects.filter(pk=signal.pk).update(first_seen_at=timezone.now()-timedelta(days=31),last_seen_at=timezone.now()-timedelta(days=1))
  self.config.refresh_from_db();self.config.discovery_state={};self.config.save()
  with patch('crm.free_discovery.download',return_value=jobs()):free.jobs(self.user)
  older=BusinessSignal.objects.get(kind='long_open');self.assertTrue(older.is_active)
  self.config.refresh_from_db();self.config.discovery_state={};self.config.save()
  with patch('crm.free_discovery.download',return_value=b'{"jobs":[]}'):free.jobs(self.user)
  older.refresh_from_db();self.assertFalse(older.is_active)
 def test_daily_schedule_persistent_due_claim_and_owner_isolation(self):
  free.schedule(self.user,True);free.update(self.user,next_run_at=(timezone.now()-timedelta(seconds=1)).isoformat())
  with patch('crm.free_discovery.download',side_effect=self.download):self.assertEqual(free.tick(),1)
  self.assertGreater(timezone.datetime.fromisoformat(free.state(self.user)['next_run_at']),timezone.now())
  self.assertEqual(free.tick(),0);free.schedule(self.user,False);self.assertFalse(free.state(self.user)['enabled']);self.assertEqual(free.state(self.other),{})
 def test_website_assignment_is_explicit_no_domain_guess_or_merge(self):
  row=free.funding_candidates(feed())[0][0];free.save_funding(self.user,row);c=Company.objects.get(name='Sugar.fit')
  Company.objects.create(owner=self.other,name='Other',domain='other.test')
  path=f'/api/v1/workspace/{c.pk}/company-website/'
  self.assertEqual(self.client.post(path,{'website':'https://other.test'},format='json').status_code,400)
  self.assertEqual(self.client.post(path,{'website':'https://sugar.test'},format='json').status_code,200)
  c.refresh_from_db();self.assertEqual(c.domain,'sugar.test')
 def test_register_board_is_explicit_and_makes_no_network_calls(self):
  values={'name':'India Test','website':'https://india-board.test','base_source':'https://india-board.test/about','board_url':'https://jobs.lever.co/india-test','confirm_india_base':True}
  Company.objects.create(owner=self.user,name='India Test',country='India')
  with patch('crm.free_discovery.download',side_effect=AssertionError('No network during registration')):
   r=self.client.post('/api/v1/workspace/free-job-board/',values,format='json')
  self.assertEqual(r.status_code,200,r.data);c=Company.objects.get(domain='india-board.test');self.assertEqual(Company.objects.filter(name='India Test').count(),1);self.assertEqual(c.lever_board,'india-test');self.assertTrue(confirmed_india_company(c))
  values.update(website='https://another.test',confirm_india_base=False)
  self.assertEqual(self.client.post('/api/v1/workspace/free-job-board/',values,format='json').status_code,400)
  values.update(confirm_india_base=True,board_url='https://www.ycombinator.com/companies/example/jobs')
  self.assertEqual(self.client.post('/api/v1/workspace/free-job-board/',values,format='json').status_code,400)

class TechnicalRoleTests(TestCase):
 def test_technical_titles_include_development_security_and_data_science(self):
  for title in ['Lead Software Development Engineer','Software Development Engineer III Data','Senior Machine Learning Engineer','Data Scientist III','Engineering Manager -Backend','Security Engineer III','Embedded Engineer']:
   self.assertTrue(free.technical_role(title),title)
 def test_ai_keyword_does_not_make_commercial_role_technical(self):
  for title in ['Product Manager II - AI','Manager – GTM & Sales, Meesho AI Services','AI Account Executive','HR Engineering Recruitment']:
   self.assertFalse(free.technical_role(title),title)
 def test_live_out_of_scope_job_is_audited_without_rewriting_its_evidence(self):
  user=get_user_model().objects.create_user('role-review')
  with patch('crm.free_discovery.download',return_value=jobs()):free.jobs(user)
  signal=BusinessSignal.objects.get();evidence_id=signal.evidence_id
  config=global_settings();config.discovery_state={};config.save()
  with patch('crm.free_discovery.download',return_value=jobs(title='Product Manager II - AI')):free.jobs(user)
  signal.refresh_from_db();self.assertFalse(signal.is_active);self.assertEqual(signal.evidence_id,evidence_id)
  self.assertTrue(AuditEvent.objects.filter(action='free_job_out_of_scope',entity_id=str(signal.pk)).exists())

class FundingFreshnessTests(TestCase):
 def test_funding_requires_actual_recent_publication_not_recent_import(self):
  from crm.opportunities import current_signal_query
  user=get_user_model().objects.create_user('freshness-review')
  c=Company.objects.create(owner=user,name='Reviewed company',country='India')
  for days in [1,31,None,-1]:
   evidence=Evidence.objects.create(company=c,source='Public source',source_url=f'https://news.test/{days}',excerpt='Funding announcement',published_at=timezone.now()-timedelta(days=days) if days is not None else None)
   signal=BusinessSignal.objects.create(company=c,evidence=evidence,kind='funding',source_key=str(days),summary='Funding')
   self.assertEqual(BusinessSignal.objects.filter(pk=signal.pk).filter(current_signal_query()).exists(),days==1)
