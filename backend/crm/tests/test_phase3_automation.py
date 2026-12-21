"""Phase 3: isolated fixtures, no live sources, paid requests or emails."""
from datetime import datetime,timedelta,timezone as utc
from unittest.mock import patch
from django.test import TestCase,override_settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.exceptions import ValidationError
from crm import free_discovery as free
from crm.models import Company,Contact,Evidence,BusinessSignal,Lead,Campaign,EmailTemplate,EmailDraft,OutboundMessage,ProviderUsage,AIUsage,AuditEvent,CampaignRecipient
from crm.delivery import global_settings,scheduler_tick
from crm.opportunities import employer_assessment,prioritised_companies
from crm.tests.test_free_discovery import feed,jobs

class FreeSchedulerTests(TestCase):
 def setUp(self):
  self.sheba=get_user_model().objects.create_user('sheba-local',role='admin');self.old=get_user_model().objects.create_user('disabled-bd',is_active=False)
  self.config=global_settings();self.config.paused=True;self.config.save()
 def report(self,name):return {'provider':name,'status':'ok','companies_created':0,'signals_created':0,'duplicates':0}
 def test_ist_daily_time_and_validation(self):
  now=datetime(2026,12,19,3,0,tzinfo=utc.utc)
  self.assertEqual(free.daily_due(now,'09:00').astimezone(utc.utc),now+timedelta(minutes=30))
  self.assertEqual(free.daily_due(now+timedelta(minutes=30),'09:00').day,20)
  for invalid in ['24:00','9:00','12:60','not a time']:
   with self.assertRaises(ValidationError):free.daily_due(now,invalid)
 def test_api_saves_only_authenticated_account_schedule(self):
  client=APIClient();client.force_authenticate(self.sheba)
  response=client.post('/api/v1/workspace/free-discovery/',{'action':'start_daily','time_ist':'17:45'},format='json')
  self.assertEqual(response.status_code,200,response.data);self.assertEqual(response.data['time_zone'],'Asia/Kolkata');self.assertEqual(free.state(self.old),{})
  self.assertEqual(client.post('/api/v1/workspace/free-discovery/',{'action':'start_daily','time_ist':'25:00'},format='json').status_code,400)
 def test_scheduler_uses_sheba_scope_skips_disabled_and_prevents_duplicate_run(self):
  for actor in [self.sheba,self.old]:free.update(actor,enabled=True,time_ist='09:00',next_run_at=(timezone.now()-timedelta(minutes=1)).isoformat())
  with patch('crm.free_discovery.funding',return_value=self.report('Entrackr RSS')) as funding,patch('crm.free_discovery.jobs',return_value=self.report('Employer job APIs')) as hiring:
   self.assertEqual(free.tick(),1);self.assertEqual(free.tick(),0)
  self.assertEqual(funding.call_args.args[0],self.sheba);self.assertEqual(hiring.call_count,1);self.assertTrue(free.state(self.sheba)['last_run_at']);self.assertNotIn('last_run_at',free.state(self.old))
 def test_live_lease_blocks_overlap_and_expired_lease_recovers_after_restart(self):
  free.schedule(self.sheba,True);run_id=free.claim_run(self.sheba)
  self.assertTrue(run_id);self.assertIsNone(free.claim_run(self.sheba))
  free.update(self.sheba,lease_until=(timezone.now()-timedelta(minutes=1)).isoformat(),next_allowed_at=(timezone.now()-timedelta(minutes=1)).isoformat())
  with patch('crm.free_discovery.funding',return_value=self.report('Entrackr RSS')),patch('crm.free_discovery.jobs',return_value=self.report('Employer job APIs')):
   self.assertEqual(free.tick(),1)
  s=free.state(self.sheba);self.assertFalse(s['running']);self.assertEqual(s['history'][-2]['status'],'interrupted');self.assertNotEqual(s['run_id'],run_id)
 def test_accounts_do_not_share_actor_run_cooldown_and_feed_is_reused(self):
  second=get_user_model().objects.create_user('second-active')
  with patch('crm.free_discovery.funding',return_value=self.report('Entrackr RSS')) as funding,patch('crm.free_discovery.jobs',return_value=self.report('Employer job APIs')):
   free.run(self.sheba);free.run(second)
  self.assertEqual(funding.call_count,2)
  with patch('crm.free_discovery.download',return_value=feed()) as download:
   free.funding(self.sheba);result=free.funding(second)
  self.assertEqual(download.call_count,1);self.assertEqual(Company.objects.filter(name='Sugar.fit').count(),1);self.assertEqual(result['issues'][0]['code'],'ownership_review_required')
 def test_source_failure_records_partial_result_and_no_rapid_retry(self):
  free.schedule(self.sheba,True)
  with patch('crm.free_discovery.funding',return_value=self.report('Entrackr RSS')),patch('crm.free_discovery.jobs',side_effect=ValueError('fixture failure')) as hiring:
   state=free.run(self.sheba);held=free.run(self.sheba)
  self.assertTrue(held['held']);self.assertEqual(hiring.call_count,1);self.assertEqual(state['last_result']['status'],'partial');self.assertTrue(state['last_result']['failure_reasons']);self.assertFalse(state['running'])
 def test_malformed_owner_state_does_not_block_valid_due_account(self):
  free.update(self.sheba,enabled=True,next_run_at='invalid',time_ist='09:00')
  second=get_user_model().objects.create_user('valid-second');free.update(second,enabled=True,next_run_at=(timezone.now()-timedelta(minutes=1)).isoformat())
  with patch('crm.free_discovery.funding',return_value=self.report('Entrackr RSS')),patch('crm.free_discovery.jobs',return_value=self.report('Employer job APIs')):
   self.assertEqual(free.tick(),1)
  self.assertTrue(free.state(self.sheba)['scheduler_error'])
 def test_role_matching_is_targeted(self):
  for title in ['AI Engineer','ML Engineer','LLM Engineer','AI Research Engineer','Generative AI Engineer','Backend Engineer','Front-End Engineer','Full Stack Engineer','MLOps Engineer','AI Infrastructure Engineer','Head of Engineering','CTO']:
   self.assertTrue(free.technical_role(title),title)
  for title in ['Account Executive','AI Sales Engineer','AI Product Manager','Machine Learning Recruiter','Research Engineer - Chemistry','Mechanical Engineer','Engineering Recruiter','Customer Success AI']:
   self.assertFalse(free.technical_role(title),title)

 def test_observation_gap_resets_thirty_day_age(self):
  with patch('crm.free_discovery.download',return_value=jobs()):free.jobs(self.sheba)
  signal=BusinessSignal.objects.get(kind='niche_hiring')
  BusinessSignal.objects.filter(pk=signal.pk).update(first_seen_at=timezone.now()-timedelta(days=40),last_seen_at=timezone.now()-timedelta(days=4))
  self.config.refresh_from_db();self.config.discovery_state={};self.config.save()
  with patch('crm.free_discovery.download',return_value=jobs()):free.jobs(self.sheba)
  signal.refresh_from_db();self.assertGreater(signal.first_seen_at,timezone.now()-timedelta(minutes=1));self.assertFalse(BusinessSignal.objects.filter(kind='long_open',is_active=True).exists())

 def test_failed_feed_retains_provider_backoff_and_cannot_repeat_request(self):
  from crm.discovery_limits import ProviderHeld
  with patch('crm.free_discovery.download',side_effect=ValueError('broken source')) as fetch:
   with self.assertRaises(ValueError):free.funding(self.sheba)
   with self.assertRaises(ProviderHeld):free.funding(self.sheba)
  self.assertEqual(fetch.call_count,1)
 def test_changed_role_on_same_url_does_not_inherit_old_age(self):
  with patch('crm.free_discovery.download',return_value=jobs()):free.jobs(self.sheba)
  signal=BusinessSignal.objects.get(kind='niche_hiring')
  BusinessSignal.objects.filter(pk=signal.pk).update(first_seen_at=timezone.now()-timedelta(days=40),last_seen_at=timezone.now()-timedelta(days=1))
  self.config.refresh_from_db();self.config.discovery_state={};self.config.save()
  with patch('crm.free_discovery.download',return_value=jobs(title='LLM Engineer')):free.jobs(self.sheba)
  signal.refresh_from_db();self.assertGreater(signal.first_seen_at,timezone.now()-timedelta(minutes=1));self.assertFalse(BusinessSignal.objects.filter(kind='long_open',is_active=True).exists())

 def test_previous_client_free_hiring_creates_reactivation_without_paid_calls(self):
  with patch('crm.free_discovery.download',return_value=jobs()):free.jobs(self.sheba)
  company=Company.objects.get(domain='razorpay.com');company.is_previous_client=True;company.save()
  self.config.refresh_from_db();self.config.discovery_state={};self.config.save()
  with patch('crm.free_discovery.download',return_value=jobs()):result=free.jobs(self.sheba)
  self.assertEqual(result['boards'][0]['status'],'ok');self.assertEqual(result['status'],'ok');self.assertEqual(result['contacts_created'],0)
  signal=BusinessSignal.objects.get(kind='reactivation');self.assertIn(str(signal.pk),result['opportunity_ids']);self.assertEqual(result['signals_created'],1)
 def test_run_history_records_real_new_opportunity_ids(self):
  with patch('crm.free_discovery.download',side_effect=lambda url:feed() if url==free.FEED else jobs()):result=free.run(self.sheba)['last_result']
  self.assertEqual(len(result['opportunity_ids']),2);self.assertEqual(BusinessSignal.objects.filter(pk__in=result['opportunity_ids']).count(),2)

class EmployerAssessmentTests(TestCase):
 def setUp(self):self.actor=get_user_model().objects.create_user('employer-review')
 def company(self,name,text,sector='Technology'):
  c=Company.objects.create(owner=self.actor,name=name,domain=name.lower()+'.test',country='India',sector=sector)
  e=Evidence.objects.create(company=c,source='TheirStack',source_url='https://'+c.domain+'/jobs/1',excerpt=text)
  BusinessSignal.objects.create(company=c,evidence=e,kind='niche_hiring',source_key=name,summary=text)
  return c
 def test_direct_employer_prioritised_intermediaries_remain_for_review(self):
  direct=self.company('Direct','Build our own AI ecosystem and product. Hiring ML Engineer.')
  agency=self.company('Agency','Our client requires a Machine Learning Engineer.','Human Resources Services')
  unknown=self.company('Unclear','Hiring ML Engineer; employer responsibility unclear.')
  self.assertEqual(employer_assessment(direct)['classification'],'direct_employer_candidate')
  self.assertEqual(employer_assessment(agency)['classification'],'possible_intermediary')
  self.assertEqual(list(prioritised_companies(Company.objects.all()).order_by('business_priority').values_list('pk',flat=True)),[direct.pk,unknown.pk,agency.pk])
  self.assertEqual(Company.objects.count(),3);self.assertFalse(employer_assessment(agency)['automatic_qualification']);self.assertFalse(Lead.objects.exists())
 def test_funding_does_not_prove_hiring_and_ambiguous_titles_need_review(self):
  c=self.company('Conflicting',"Published vacancy: Senior AI Security Engineer\nWe're Hiring! | SAP Basis Consultant\nJob Title: Senior AI Security Engineer\nBuild our own product")
  self.assertIn('conflicting',employer_assessment(c)['note']);self.assertEqual(employer_assessment(c)['classification'],'needs_review')
  c.signals.update(kind='funding');self.assertIn('Funding alone',employer_assessment(c)['hiring'])
 def test_conflicting_vacancy_sorts_below_direct_employer(self):
  ambiguous=self.company('Ambiguous',"We're Hiring! SAP Consultant\nJob Title: LLM Engineer\nBuild our own product")
  direct=self.company('Direct','Build our own product. Job Title: Backend Engineer')
  self.assertEqual(list(prioritised_companies(Company.objects.all()).order_by('business_priority').values_list('pk',flat=True)),[direct.pk,ambiguous.pk])
 def test_separate_vacancies_do_not_create_heading_conflict(self):
  c=self.company('Multiple','Our own product. Job Title: LLM Engineer')
  e=Evidence.objects.create(company=c,source='Employer',source_url='https://multiple.test/jobs/2',excerpt='Job Title: Backend Engineer')
  BusinessSignal.objects.create(company=c,evidence=e,kind='niche_hiring',source_key='second',summary='Backend Engineer')
  self.assertEqual(employer_assessment(c)['classification'],'direct_employer_candidate')
  self.assertNotIn('conflicting',employer_assessment(c)['note'])
 def test_provider_industry_is_advisory_and_persisted_for_ranking(self):
  from crm.opportunity_discovery import save_provider_profile
  c=self.company('Profile','Hiring AI engineer')
  save_provider_profile(self.actor,c,'theirstack','India',20,'https://profile.test/jobs',industry='Staffing and Recruiting')
  self.assertEqual(employer_assessment(c)['classification'],'possible_intermediary')
  self.assertEqual(prioritised_companies(Company.objects.filter(pk=c.pk)).get().business_priority,2)

@override_settings(EMAIL_SEND_ENABLED=False,REAL_EMAIL_SENDING_APPROVED=False,OPPORTUNITY_PROVIDER_DAILY_REQUESTS=0,OPPORTUNITY_PROVIDER_MONTHLY_CREDITS=0,GEMINI_USAGE_APPROVED=False)
class WorkerPreparationTests(TestCase):
 def setUp(self):
  self.actor=get_user_model().objects.create_user('worker-owner')
  self.c=Company.objects.create(owner=self.actor,name='India Tech',domain='worker-tech.test',country='India')
  AuditEvent.objects.create(actor=self.actor,action='confirm_india_base',entity_type='crm.Company',entity_id=str(self.c.pk),metadata={'source_url':'https://worker-tech.test/about'})
  self.contact=Contact.objects.create(company=self.c,name='CTO',title='CTO',source_url='https://worker-tech.test/team',email='cto@worker-tech.test',decision_maker_confirmed=True,email_verification_status='verified',email_verification_provider='hunter',email_verified_at=timezone.now())
  Lead.objects.create(owner=self.actor,company=self.c,contact=self.contact,status='qualified')
  self.e=Evidence.objects.create(company=self.c,source='Employer',source_url='https://worker-tech.test/jobs/1',excerpt='Hiring AI engineers',verification_status='verified',verified_at=timezone.now(),verified_by=self.actor)
  self.signal=BusinessSignal.objects.create(company=self.c,evidence=self.e,kind='niche_hiring',summary='AI Engineer',source_key='job-1')
  self.template=EmailTemplate.objects.create(owner=self.actor,name='Approved copy',subject='Hello {{first_name}}',body_html='<p>Recruitment support for {{company_name}}</p>')
  self.campaign=Campaign.objects.create(owner=self.actor,name='Daily hiring',kind='active_hiring',status='active',frequency='daily',next_run_at=timezone.now()-timedelta(days=5),email_template=self.template)
  self.config=global_settings()
 def test_worker_prepares_once_without_paid_calls_approval_or_queue_and_skips_missed_runs(self):
  self.config.paused=False;self.config.save()
  with patch('crm.management.commands.run_outreach_worker.tick'),patch('crm.management.commands.run_outreach_worker.scheduler_tick') as delivery,patch('crm.contact_providers.request_provider',side_effect=AssertionError('paid request')),patch('crm.email_ai.generate',side_effect=AssertionError('automatic AI')):
   call_command('run_outreach_worker',once=True);call_command('run_outreach_worker',once=True)
  delivery.assert_not_called();self.assertEqual(EmailDraft.objects.count(),1);self.assertEqual(EmailDraft.objects.get().status,'draft');self.assertEqual(CampaignRecipient.objects.count(),1);self.assertFalse(OutboundMessage.objects.exists());self.assertFalse(ProviderUsage.objects.exists());self.assertFalse(AIUsage.objects.exists())
  self.campaign.refresh_from_db();self.assertGreater(self.campaign.next_run_at,timezone.now());self.assertEqual(len(self.campaign.run_history),1)
 def test_global_pause_blocks_preparation_and_mailbox_calls(self):
  self.config.paused=True;self.config.save()
  with patch('crm.management.commands.run_outreach_worker.tick'),patch('crm.delivery.sync_account') as sync:
   call_command('run_outreach_worker',once=True);self.assertEqual(scheduler_tick(),0)
  sync.assert_not_called();self.assertFalse(EmailDraft.objects.exists())
 def test_real_foreign_company_or_expired_verification_does_not_prepare(self):
  from crm.campaigns import tick_campaign
  self.config.paused=False;self.config.save()
  self.c.country='United States';self.c.save();self.assertEqual(tick_campaign(self.campaign.pk)['added'],0)
  self.c.country='India';self.c.save();self.contact.email_verified_at=timezone.now()-timedelta(days=31);self.contact.save()
  self.campaign.next_run_at=timezone.now();self.campaign.save();self.assertEqual(tick_campaign(self.campaign.pk)['added'],0)
 def test_undated_funding_cannot_prepare_a_real_funding_campaign(self):
  from crm.campaigns import tick_campaign
  self.config.paused=False;self.config.save();self.signal.kind='funding';self.signal.save();self.campaign.kind='funding';self.campaign.save()
  self.assertEqual(tick_campaign(self.campaign.pk)['added'],0);self.assertFalse(EmailDraft.objects.exists())

 def test_verified_us_india_exception_can_prepare_without_relabelling_headquarters(self):
  from crm.campaigns import tick_campaign
  self.config.paused=False;self.config.save();self.c.country='United States';self.c.save()
  AuditEvent.objects.create(actor=self.actor,action='confirm_us_base',entity_type='crm.Company',entity_id=str(self.c.pk),metadata={'source_url':'https://worker-tech.test/about'})
  e=Evidence.objects.create(company=self.c,source='Company',source_url='https://worker-tech.test/news/india',excerpt='US-headquartered company opens India engineering centre.',verification_status='verified',verified_at=timezone.now(),verified_by=self.actor,published_at=timezone.now())
  BusinessSignal.objects.create(company=self.c,evidence=e,kind='india_expansion',summary=e.excerpt,source_key='india')
  self.assertEqual(tick_campaign(self.campaign.pk)['added'],1);self.c.refresh_from_db();self.assertEqual(self.c.country,'United States')
 def test_overdue_backlog_is_held_until_human_requeue(self):
  from crm.campaigns import enroll
  from crm.email_services import generate_draft,submit_draft,decide
  from crm.delivery import queue_draft
  from crm.models import EmailAccount
  self.config.paused=False;self.config.save();self.c.domain='worker.example';self.c.save();self.contact.email='cto@worker.example';self.contact.save();self.contact.email_verification_status='mock_verified';self.contact.save()
  enroll(self.campaign.pk,self.actor,[self.contact.pk]);recipient=CampaignRecipient.objects.get(campaign=self.campaign)
  draft,_=generate_draft(self.actor,recipient.pk,template_id=self.template.pk)
  submit_draft(self.actor,draft.pk,draft.revision);decide(self.actor,draft.pk,draft.revision,'approved')
  account=EmailAccount.objects.create(owner=self.actor,email='sender@enter.example',display_name='ENTER',provider='mock',last_sync_at=timezone.now())
  message,_=queue_draft(self.actor,draft.pk,account.pk,draft.revision);message.due_at=timezone.now()-timedelta(days=2);message.save()
  with patch('crm.delivery.process_message') as dispatch:self.assertEqual(scheduler_tick(mock_only=True),0)
  dispatch.assert_not_called();message.refresh_from_db();self.assertEqual(message.state,'awaiting_approval');self.assertIn('manual review',message.last_error)
  message,_=queue_draft(self.actor,draft.pk,account.pk,draft.revision);self.assertEqual(message.state,'queued');self.assertGreater(message.due_at,timezone.now()-timedelta(seconds=1))


from django.test import TransactionTestCase
class FreeDiscoveryOverlapTests(TransactionTestCase):
 def test_two_workers_cannot_claim_same_owner_together(self):
  from concurrent.futures import ThreadPoolExecutor
  from threading import Barrier
  from django.db import close_old_connections
  actor=get_user_model().objects.create_user('overlap-owner');global_settings();barrier=Barrier(2)
  def claim():
   close_old_connections()
   try:
    user=get_user_model().objects.get(pk=actor.pk);barrier.wait(timeout=10);return free.claim_run(user)
   finally:close_old_connections()
  with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:claim(),range(2)))
  self.assertEqual(sum(bool(result) for result in results),1)
