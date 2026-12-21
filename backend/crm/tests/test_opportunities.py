from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch,MagicMock
from urllib.error import HTTPError
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase,override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from crm.models import Company,Contact,Lead,Evidence,BusinessSignal,Campaign,CampaignRecipient,ProviderUsage,AuditEvent,Suppression,DiscoverySchedule,OutboundMessage
from crm.discovery import DiscoveryInput,ingest
from crm.opportunities import company_query
from crm.contact_providers import find_contacts,verify_email
from crm.opportunity_discovery import lever,import_clients,broader_discovery
from crm.discovery_providers import run_live

@override_settings(DISCOVERY_PROVIDER='mock',HUNTER_API_KEY='',THEIRSTACK_API_KEY='',DISCOVERY_LEVER_COMPANIES=[],OPPORTUNITY_PROVIDER_DAILY_REQUESTS=5,OPPORTUNITY_PROVIDER_MONTHLY_CREDITS=20)
class OpportunitiesTests(TransactionTestCase):
 def setUp(self):
  U=get_user_model();self.bd=U.objects.create_user('opps-bd');self.other=U.objects.create_user('other-bd');self.admin=U.objects.create_user('opps-admin',role='admin')
  self.client=APIClient();self.client.force_authenticate(self.bd)
  self.company=Company.objects.create(name='Beacon AI',domain='beacon.test',owner=self.bd,country='United States')
  self.lead=Lead.objects.create(company=self.company,owner=self.bd)
  self.evidence=Evidence.objects.create(company=self.company,source='Company careers',source_url='https://beacon.test/jobs/1',excerpt='Senior AI Engineer')
  self.signal=BusinessSignal.objects.create(company=self.company,evidence=self.evidence,kind='niche_hiring',summary='Senior AI Engineer')
 def url(self,action=''):return f'/api/v1/opportunities/{self.company.pk}/'+(action+'/' if action else '')
 def post(self,action,data):return self.client.post(self.url(action),data,format='json')
 def reviewed(self):
  self.evidence.verification_status='verified';self.evidence.verified_by=self.admin;self.evidence.verified_at=timezone.now();self.evidence.save()
 def contact(self,**kwargs):
  defaults={'company':self.company,'name':'Taylor Morgan','email':'taylor@beacon.test','title':'CTO','source':'Company team','source_url':'https://beacon.test/team','decision_maker_confirmed':True,'email_verification_status':'verified','email_verification_provider':'hunter','email_verified_at':timezone.now()};defaults.update(kwargs)
  c=Contact.objects.create(**defaults);self.lead.contact=c;self.lead.save();return c
 def ready(self):
  self.reviewed();c=self.contact();self.lead.status='qualified';self.lead.save();return c
 def test_real_default_metrics_company_grouping_and_filter(self):
  demo=Company.objects.create(name='Demo',domain='demo.example',owner=self.bd);Lead.objects.create(company=demo,owner=self.bd)
  e=Evidence.objects.create(company=self.company,source='Careers',source_url='https://beacon.test/jobs/2',excerpt='Software engineer')
  BusinessSignal.objects.create(company=self.company,evidence=e,kind='niche_hiring',summary='Software engineer')
  r=self.client.get('/api/v1/opportunities/?discovery=true');self.assertEqual(r.status_code,200);self.assertEqual(r.data['count'],1);self.assertEqual(r.data['results'][0]['signal_count'],2)
  self.assertEqual(self.client.get('/api/v1/opportunities/?data=demo').data['count'],1)
  self.assertEqual(self.client.get('/api/v1/opportunities/metrics/').data,{'companies':1,'review':1,'contact':0,'ready':0})
  self.assertEqual(self.client.get('/api/v1/opportunities/?metric=ready').data['count'],0)
 def test_unified_workspace_searches_signals_and_contacts(self):
  self.contact()
  for term in ['Senior AI Engineer','Taylor Morgan','taylor@beacon.test','Beacon']:
   r=self.client.get('/api/v1/opportunities/',{'search':term})
   self.assertEqual(r.status_code,200);self.assertEqual(r.data['count'],1)
  self.client.force_authenticate(self.other)
  self.assertEqual(self.client.get('/api/v1/opportunities/',{'search':'Senior AI Engineer'}).data['count'],0)
 def test_direct_company_handoff_creates_one_internal_campaign(self):
  self.ready()
  first=self.post('prepare-outreach',{})
  self.assertEqual(first.status_code,200);self.assertEqual(first.data['added'],1)
  second=self.post('prepare-outreach',{})
  self.assertEqual(second.status_code,200);self.assertEqual(second.data['duplicates'],1)
  self.assertEqual(Campaign.objects.count(),1);self.assertEqual(CampaignRecipient.objects.count(),1)
  self.assertEqual(Campaign.objects.get().status,'draft');self.assertFalse(OutboundMessage.objects.exists())
 def test_company_outreach_queue_groups_real_records_and_keeps_scope(self):
  contact=self.ready()
  for name in ['First','Second']:
   campaign=Campaign.objects.create(name=name,kind='active_hiring',owner=self.bd)
   CampaignRecipient.objects.create(campaign=campaign,contact=contact,email=contact.email)
  demo=Company.objects.create(name='Demo only',domain='demo.example',owner=self.bd)
  fake=Contact.objects.create(company=demo,name='Demo',email='demo@demo.example')
  campaign=Campaign.objects.create(name='Demo',kind='newsletter',owner=self.bd)
  CampaignRecipient.objects.create(campaign=campaign,contact=fake,email=fake.email)
  result=self.client.get('/api/v1/email-drafts/recipients/',{'workspace':'true'})
  self.assertEqual(result.status_code,200);self.assertEqual(result.data['count'],1)
  row=result.data['results'][0];self.assertEqual(row['company_name'],self.company.name)
  self.assertIn('campaign_id',row);self.assertIsNone(row['draft_id'])
  self.client.force_authenticate(self.other)
  self.assertEqual(self.client.get('/api/v1/email-drafts/recipients/',{'workspace':'true'}).data['count'],0)
 def test_manual_minimal_dedup_auto_date_and_no_verified(self):
  values={'company_name':'Beacon AI','domain':'https://www.beacon.test/','kind':'funding','source_url':'https://beacon.test/news/raise','evidence':'Funding announcement'}
  for _ in range(2):self.assertEqual(self.client.post('/api/v1/opportunities/',values,format='json').status_code,200)
  self.assertEqual(Company.objects.count(),1);self.assertEqual(BusinessSignal.objects.count(),2);self.assertFalse(Evidence.objects.exclude(verification_status='unverified').exists())
  self.assertEqual(self.client.get(self.url()).data['signal_count'],2)
 def test_owner_isolation_every_related_action(self):
  self.client.force_authenticate(self.other)
  for path in ['', 'history','communications']:
   self.assertEqual(self.client.get(self.url(path)).status_code,404)
  for path,data in [('qualify',{'status':'qualified'}),('find-contacts',{'confirm_credits':True}),('verify-contact',{}),('contacts',{}),('review-evidence',{}),('prepare-outreach',{})]:
   self.assertEqual(self.post(path,data).status_code,404)
  self.assertEqual(self.client.get('/api/v1/opportunities/').data['count'],0)
 def test_evidence_review_permissions_note_score_and_invalidation(self):
  payload={'evidence_id':str(self.evidence.pk),'status':'verified','note':'Checked original company job page'}
  self.assertEqual(self.post('review-evidence',payload).status_code,403)
  self.client.force_authenticate(self.admin)
  self.assertEqual(self.post('review-evidence',{**payload,'note':''}).status_code,400)
  self.assertEqual(self.post('review-evidence',payload).status_code,200);self.lead.refresh_from_db();self.assertEqual(self.lead.score,25)
  r=self.client.patch(f'/api/v1/evidence/{self.evidence.pk}/',{'excerpt':'Changed content'},format='json');self.assertEqual(r.status_code,200)
  self.lead.refresh_from_db();self.assertEqual(self.lead.score,0)
  self.assertTrue(AuditEvent.objects.filter(action='evidence_review').exists())
 def test_qualification_requires_review_and_selected_contact(self):
  self.assertEqual(self.post('qualify',{'status':'qualified'}).status_code,400)
  self.reviewed();self.assertEqual(self.post('qualify',{'status':'qualified'}).status_code,200)
  r=self.client.get(self.url());self.assertFalse(r.data['readiness']['ready']);self.assertEqual(r.data['opportunity_status'],'qualified')
 def test_ready_guard_rejects_unknown_acceptall_mock_stale_generic_suppressed(self):
  c=self.ready();self.assertTrue(company_query(self.bd).get(pk=self.company.pk).ready)
  for status in ['unknown','accept_all','mock_verified','invalid']:
   Contact.objects.filter(pk=c.pk).update(email_verification_status=status);self.assertFalse(company_query(self.bd).get(pk=self.company.pk).ready)
  Contact.objects.filter(pk=c.pk).update(email_verification_status='verified',email_verified_at=timezone.now()-timedelta(days=31));self.assertFalse(company_query(self.bd).get(pk=self.company.pk).ready)
  Contact.objects.filter(pk=c.pk).update(email_verified_at=timezone.now(),email='info@beacon.test');self.assertFalse(company_query(self.bd).get(pk=self.company.pk).ready)
  Contact.objects.filter(pk=c.pk).update(email='taylor@beacon.test');Suppression.objects.create(email='taylor@beacon.test',reason='manual');self.assertFalse(company_query(self.bd).get(pk=self.company.pk).ready)
 def test_prepare_reuses_campaign_recipient_no_draft_no_email(self):
  c=self.ready();campaign=Campaign.objects.create(name='AI hiring',kind='active_hiring',owner=self.bd)
  for _ in range(2):self.assertEqual(self.post('prepare-outreach',{'campaign_id':str(campaign.pk)}).status_code,200)
  self.assertEqual(CampaignRecipient.objects.count(),1);self.assertEqual(CampaignRecipient.objects.get().contact_id,c.pk);self.assertFalse(OutboundMessage.objects.exists())
  self.evidence.verification_status='rejected';self.evidence.verified_by=None;self.evidence.verified_at=None;self.evidence.save()
  self.assertEqual(self.post('prepare-outreach',{'campaign_id':str(campaign.pk)}).status_code,400)
 def test_add_contact_dedup_primary_and_no_fake_verification(self):
  values={'name':'Taylor','title':'CTO','email':'Taylor@beacon.test','source_url':'https://beacon.test/team'}
  a=self.post('contacts',values);b=self.post('contacts',values);self.assertEqual(a.data['id'],b.data['id'])
  r=self.post('primary-contact',{'contact_id':a.data['id'],'confirmed':True});self.assertEqual(r.status_code,200);self.assertEqual(r.data['primary_contact']['email_verification_status'],'unverified')
  self.client.force_authenticate(self.admin)
  self.assertEqual(self.client.patch(f"/api/v1/contacts/{a.data['id']}/",{'email_verification_status':'verified'},format='json').status_code,400)
 def test_hunter_key_confirmation_and_reservation_are_required(self):
  with patch('crm.contact_providers.urlopen') as call:
   self.assertEqual(self.post('find-contacts',{}).status_code,400)
   self.assertEqual(self.post('find-contacts',{'confirm_credits':True}).status_code,400)
   call.assert_not_called();self.assertEqual(ProviderUsage.objects.count(),0)
 @override_settings(HUNTER_API_KEY='test-only-key')
 def test_hunter_domain_search_no_fabrication_and_no_auto_verify(self):
  payload={'data':{'emails':[{'value':'taylor@beacon.test','first_name':'Taylor','last_name':'Morgan','position':'CTO','type':'personal','verification':{'status':'valid'},'sources':[{'uri':'https://beacon.test/team'}]},{'value':'info@beacon.test','type':'generic'},{'value':'someone@unrelated.test','first_name':'Other'}]}}
  response=MagicMock();response.status=200;response.read.return_value=__import__('json').dumps(payload).encode();response.headers={'X-Credits-Used':'1'}
  with patch('crm.contact_providers.urlopen') as call:
   call.return_value.__enter__.return_value=response
   r=find_contacts(self.company,self.bd,True)
   self.assertEqual(call.call_count,1);request=call.call_args.args[0];self.assertNotIn('test-only-key',request.full_url);self.assertTrue(request.headers.get('Authorization'))
  self.assertEqual(r['created'],1);self.assertEqual(Contact.objects.get().email_verification_status,'unverified');self.assertFalse(Contact.objects.get().decision_maker_confirmed)
  self.assertEqual(ProviderUsage.objects.get().actual_credits,Decimal('1'))
 @override_settings(HUNTER_API_KEY='test-only-key')
 def test_hunter_verify_accept_all_not_ready(self):
  c=self.ready()
  c.email_verified_at=timezone.now()-timedelta(days=31);c.save(update_fields=['email_verified_at'])
  with patch('crm.contact_providers.request_provider',return_value={'data':{'status':'accept_all','accept_all':True}}):r=verify_email(self.company,c,self.bd,True)
  self.assertEqual(r['status'],'accept_all');self.assertFalse(company_query(self.bd).get(pk=self.company.pk).ready)
 @override_settings(HUNTER_API_KEY='test-only-key')
 def test_credit_timeout_no_retry_and_budget_survives(self):
  with patch('crm.contact_providers.urlopen',side_effect=TimeoutError()) as call:
   r=self.post('find-contacts',{'confirm_credits':True});self.assertEqual(r.status_code,400);self.assertEqual(call.call_count,1)
  u=ProviderUsage.objects.get();self.assertEqual(u.state,'uncertain');self.assertEqual(u.reserved_credits,5);self.assertIsNone(u.actual_credits)
  with patch('crm.contact_providers.urlopen') as call:
   self.assertEqual(self.post('find-contacts',{'confirm_credits':True}).status_code,400);call.assert_not_called()
 @override_settings(HUNTER_API_KEY='test-only-key',OPPORTUNITY_PROVIDER_MONTHLY_CREDITS=0)
 def test_credit_zero_budget_blocks(self):
  with patch('crm.contact_providers.urlopen') as call:self.assertEqual(self.post('find-contacts',{'confirm_credits':True}).status_code,400);call.assert_not_called()
 def test_lever_real_shape_and_repeat_job_dedup(self):
  company={'name':'Beacon AI','domain':'beacon.test','board':'beacon','country':'United States'}
  result={'companies_created':0,'contacts_created':0,'signals_created':0,'duplicates':0,'unavailable':0}
  payload=[{'id':'job-123','text':'Machine Learning Engineer','hostedUrl':'https://jobs.lever.co/beacon/job-123','categories':{'location':'India'}}]
  with patch('crm.discovery_providers.fetch_json',return_value=payload) as call:
   lever(company,self.bd,result);lever(company,self.bd,result);self.assertEqual(call.call_count,2)
  s=BusinessSignal.objects.get(provider='lever');self.assertEqual(s.provider_id,'job-123');self.assertIsNotNone(s.first_seen_at);self.assertFalse(BusinessSignal.objects.filter(kind='long_open').exists());self.assertEqual(result['signals_created'],1)
 def test_previous_client_import_links_hiring_and_deduplicates(self):
  csv='company_name,domain,lever_board\nBeacon AI,beacon.test,beacon\n'
  for _ in range(2):import_clients(csv,self.bd)
  self.company.refresh_from_db();self.assertTrue(self.company.is_previous_client);self.assertEqual(self.company.lever_board,'beacon');self.assertEqual(Company.objects.count(),1);self.assertEqual(BusinessSignal.objects.filter(kind='reactivation').count(),1)
  before=Company.objects.count()
  with self.assertRaises(Exception):import_clients('company_name,domain\nNew,new.test\nBad,bad-domain\n',self.bd)
  self.assertEqual(Company.objects.count(),before)
 @override_settings(THEIRSTACK_API_KEY='test-only-key')
 def test_broader_discovery_real_shape_credit_gated(self):
  payload={'data':[{'id':101,'job_title':'AI Engineer','url':'https://careers.new.test/101','company':'New AI','company_object':{'name':'New AI','domain':'new.test','country':'India','country_code':'IN'},'country':'India'}]}
  with patch('crm.contact_providers.request_provider',return_value=payload) as call:r=broader_discovery(self.bd,True)
  self.assertEqual(r['companies_created'],1);self.assertEqual(BusinessSignal.objects.get(provider='theirstack').provider_id,'101');self.assertEqual(call.call_count,1)
 def test_provider_status_not_connected_from_key_or_config_alone(self):
  r=self.client.get('/api/v1/opportunities/providers/');self.assertEqual(r.status_code,200)
  p={v['provider']:v for v in r.data['providers']};self.assertEqual(p['Hunter']['status'],'key_required');self.assertEqual(p['Greenhouse']['status'],'not_tested');self.assertIsNone(p['Greenhouse']['last_success'])
 def test_bad_filters_pagination_and_unauthenticated(self):
  self.assertEqual(self.client.get('/api/v1/opportunities/?ordering=secret').status_code,400)
  self.assertEqual(self.client.get('/api/v1/opportunities/?data=bad').status_code,400)
  self.assertEqual(self.client.get('/api/v1/opportunities/?page=500').status_code,404)
  self.client.force_authenticate(None);self.assertEqual(self.client.get('/api/v1/opportunities/').status_code,403)
 def test_verified_metric_counts_contacts_filters_companies_and_rejects_bad_filters(self):
  self.contact();Contact.objects.create(company=self.company,name='Alex',title='Engineering Director',email='alex@beacon.test',email_verification_status='verified',email_verification_provider='hunter',email_verified_at=timezone.now())
  self.assertEqual(self.client.get('/api/v1/opportunities/metrics/').data['contact'],0)
  self.assertEqual(self.client.get('/api/v1/opportunities/?metric=verified').data['count'],1)
  self.assertEqual(self.client.get('/api/v1/opportunities/?kind=invalid').status_code,400)
  self.assertEqual(self.client.get('/api/v1/opportunities/?status=invalid').status_code,400)
 def test_provider_metadata_distinguishes_empty_and_rate_limited(self):
  DiscoverySchedule.objects.create(owner=self.bd,last_result={'source_reports':[{'provider':'Lever','status':'ok','jobs_observed':0,'jobs_available':0},{'provider':'GDELT','status':'error','detail':'HTTP 429'}],'provider_success':{'Lever':timezone.now().isoformat()}})
  providers={v['provider']:v for v in self.client.get('/api/v1/opportunities/providers/').data['providers']}
  self.assertEqual(providers['Lever']['status'],'empty');self.assertIsNotNone(providers['Lever']['last_success']);self.assertEqual(providers['GDELT']['status'],'error')

 def test_prepared_theirstack_request_is_bounded_targeted_and_excludes_saved_ids(self):
  from crm.opportunity_discovery import theirstack_request
  BusinessSignal.objects.filter(pk=self.signal.pk).update(provider='theirstack',provider_id='12345')
  with patch('crm.contact_providers.urlopen') as call:
   request=theirstack_request();call.assert_not_called()
  self.assertEqual(request['limit'],5);self.assertEqual(request['page'],0)
  self.assertEqual(request['job_id_not'],[12345]);self.assertIn('Python Engineer',request['job_title_or']);self.assertIn('Backend Engineer',request['job_title_or']);self.assertIn('Full-Stack Engineer',request['job_title_or'])
  self.assertIn('Software Engineer',request['job_title_or']);self.assertEqual(request['job_country_code_or'],['IN']);self.assertFalse(ProviderUsage.objects.exists())

 def test_gdelt_attempt_and_next_check_follow_shared_cooldown(self):
  from crm.models import DeliverySettings
  now=timezone.now();due=now+timedelta(hours=1);allowed=now+timedelta(hours=2)
  DiscoverySchedule.objects.create(owner=self.bd,enabled=True,next_run_at=due,last_result={'source_reports':[{'provider':'GDELT','status':'error','detail':'HTTP 429'}]})
  control=DeliverySettings.objects.create(pk=1,discovery_state={'gdelt':{'status':'error','last_status':429,'last_attempt_at':now.isoformat(),'next_allowed_at':allowed.isoformat(),'error':'HTTP 429'}})
  p=next(v for v in self.client.get('/api/v1/opportunities/providers/').data['providers'] if v['provider']=='GDELT')
  self.assertEqual(p['last_attempt'],now.isoformat());self.assertEqual(p['next_check_at'],allowed);self.assertEqual(p['last_http_status'],429);self.assertEqual(p['status'],'cooldown')
  control.discovery_state['gdelt'].update(status='ok',last_status=200,last_success_at=now.isoformat());control.save()
  p=next(v for v in self.client.get('/api/v1/opportunities/providers/').data['providers'] if v['provider']=='GDELT')
  self.assertEqual(p['status'],'verified');self.assertEqual(p['detail'],'HTTP 200')
 def test_gdelt_legacy_attempt_unknown_and_disabled_schedule(self):
  DiscoverySchedule.objects.create(owner=self.bd,enabled=False,last_result={'source_reports':[{'provider':'GDELT','status':'error','detail':'HTTP 429'}]})
  p=next(v for v in self.client.get('/api/v1/opportunities/providers/').data['providers'] if v['provider']=='GDELT')
  self.assertIsNone(p['last_attempt']);self.assertIsNone(p['next_check_at'])

 def test_ui_workflow_prioritises_evidence_then_contact_verification_and_qualification(self):
  def current():return self.client.get(self.url()).data
  self.assertEqual(current()['opportunity_status'],'needs_review');self.assertEqual(current()['workflow']['action'],'review_evidence')
  self.reviewed();self.assertEqual(current()['workflow']['action'],'find_contact');self.assertEqual(current()['opportunity_status'],'needs_contact')
  c=self.contact(email_verification_status='unknown');self.assertEqual(current()['workflow']['action'],'verify_email')
  Contact.objects.filter(pk=c.pk).update(email_verification_status='verified');self.assertEqual(current()['workflow']['action'],'qualify')
  self.lead.status='qualified';self.lead.save();self.assertEqual(current()['workflow']['action'],'prepare_outreach');self.assertTrue(current()['readiness']['ready'])
  campaign=Campaign.objects.create(name='Existing',kind='active_hiring',owner=self.bd);CampaignRecipient.objects.create(campaign=campaign,contact=c,email=c.email)
  self.assertEqual(current()['workflow']['action'],'view_campaign');self.assertEqual(current()['opportunity_status'],'in_outreach')
  other=Campaign.objects.create(name='Other',kind='active_hiring',owner=self.bd)
  result=self.post('prepare-outreach',{'campaign_id':str(other.pk)});self.assertEqual(result.status_code,200);self.assertEqual(result.data['campaign_id'],str(campaign.pk));self.assertEqual(CampaignRecipient.objects.count(),1)
 def test_historical_hidden_by_default_and_cannot_be_ready(self):
  self.ready();self.evidence.published_at=timezone.now()-timedelta(days=180);self.evidence.save()
  self.assertEqual(self.client.get('/api/v1/opportunities/').data['count'],0)
  self.assertEqual(self.client.get('/api/v1/opportunities/?period=historical').data['count'],1)
  self.assertFalse(self.client.get(self.url()).data['readiness']['ready']);self.assertEqual(self.client.get(self.url()).data['workflow']['action'],'review_evidence')
 def test_client_preview_validates_without_writing_and_template(self):
  before=Company.objects.count();audits=AuditEvent.objects.count()
  url='/api/v1/opportunities/preview-clients/'
  r=self.client.post(url,{'csv':'company_name,domain\nNew,new.test\nExisting,beacon.test\n'},format='json')
  self.assertEqual(r.status_code,200);self.assertEqual(r.data['valid_rows'],2);self.assertEqual(r.data['duplicates'],1);self.assertEqual(Company.objects.count(),before);self.assertEqual(AuditEvent.objects.count(),audits);self.assertFalse(Company.objects.get(pk=self.company.pk).is_previous_client)
  r=self.client.post(url,{'csv':'bad,headers\nwrong,wrong\n'},format='json');self.assertTrue(r.data['errors']);self.assertNotIn('ErrorDetail',str(r.data['errors']))
  self.assertEqual(self.client.get('/api/v1/opportunities/clients-template/').status_code,200)
 def test_metrics_and_filters_share_readiness_and_handoff(self):
  self.assertEqual(self.client.get('/api/v1/opportunities/?metric=review').data['count'],1)
  self.reviewed();self.assertEqual(self.client.get('/api/v1/opportunities/?metric=contact').data['count'],1)
  c=self.ready();campaign=Campaign.objects.create(name='Existing',kind='active_hiring',owner=self.bd);CampaignRecipient.objects.create(campaign=campaign,contact=c,email=c.email)
  self.assertEqual(self.client.get('/api/v1/opportunities/metrics/').data['ready'],0);self.assertEqual(self.client.get('/api/v1/opportunities/?metric=ready').data['count'],0)

 def test_advanced_filters_match_same_signal_and_scoped_options(self):
  e=Evidence.objects.create(company=self.company,source='Official news',source_url='https://beacon.test/funding',excerpt='Series B announcement',verification_status='verified',verified_at=timezone.now(),verified_by=self.admin,published_at=timezone.now())
  BusinessSignal.objects.create(company=self.company,evidence=e,kind='funding',summary='Series B announcement')
  foreign=Company.objects.create(name='Private',domain='private.test',country='Private location',owner=self.other)
  Evidence.objects.create(company=foreign,source='Private source',source_url='https://private.test/news',excerpt='Private')
  self.assertEqual(self.client.get('/api/v1/opportunities/?location=United%20States&source=Official%20news&evidence=verified&kind=funding').data['count'],1)
  self.assertEqual(self.client.get('/api/v1/opportunities/?source=Company%20careers&evidence=verified').data['count'],0)
  r=self.client.get('/api/v1/opportunities/?source=Official%20news&evidence=verified').data
  self.assertEqual(len(r['results'][0]['signals']),1);self.assertEqual(r['results'][0]['signals'][0]['kind'],'funding')
  options=self.client.get('/api/v1/opportunities/filter-options/').data
  self.assertIn('United States',options['locations']);self.assertNotIn('Private location',options['locations']);self.assertNotIn('Private source',options['sources'])
 def test_discovery_search_and_dated_filters_do_not_use_detection_as_publication(self):
  self.signal.summary='Exceptional Python infrastructure vacancy';self.signal.first_seen_at=timezone.now()-timedelta(days=40);self.signal.save()
  url='/api/v1/opportunities/?discovery=true&search=Python'
  self.assertEqual(self.client.get(url).data['count'],1)
  self.assertEqual(self.client.get(url+'&period=7days').data['count'],0)
  self.evidence.published_at=timezone.now()-timedelta(days=180);self.evidence.save()
  self.assertEqual(self.client.get('/api/v1/opportunities/?discovery=true&period=historical').data['count'],1)
  self.assertEqual(self.client.get('/api/v1/opportunities/?discovery=true&period=30days').data['count'],0)
  self.evidence.published_at=None;self.evidence.save();self.signal.first_seen_at=timezone.now()-timedelta(days=2);self.signal.save()
  self.assertEqual(self.client.get(url+'&period=7days').data['count'],1)
 def test_combined_filters_metrics_and_pagination_agree(self):
  for n in range(26):
   c=Company.objects.create(name=f'Batch {n:02}',domain=f'batch{n}.test',country='India',owner=self.bd)
   Lead.objects.create(company=c,owner=self.bd)
   e=Evidence.objects.create(company=c,source='Batch careers',source_url=f'https://batch{n}.test/job',excerpt='Backend')
   BusinessSignal.objects.create(company=c,evidence=e,kind='niche_hiring',summary='Backend Engineer')
  query='location=India&source=Batch%20careers&evidence=unverified&ordering=name'
  r=self.client.get('/api/v1/opportunities/?'+query).data;self.assertEqual(r['count'],26);self.assertEqual(len(r['results']),25);self.assertEqual(r['results'][0]['name'],'Batch 00')
  r=self.client.get('/api/v1/opportunities/?'+query+'&page=2').data;self.assertEqual(len(r['results']),1)
  self.assertEqual(self.client.get('/api/v1/opportunities/metrics/?'+query).data['companies'],26)
  for param in ['evidence=bogus','period=bogus','location='+('a'*101),'source='+('x'*201)]:self.assertEqual(self.client.get('/api/v1/opportunities/?'+param).status_code,400)

 @override_settings(HUNTER_API_KEY='test-only-key',OPPORTUNITY_PROVIDER_DAILY_REQUESTS=1)
 def test_company_workspace_shows_provider_limit_without_external_calls(self):
  ProviderUsage.objects.create(actor=self.bd,company=self.company,provider='hunter',operation='domain-search',reserved_credits=5)
  with patch('crm.contact_providers.urlopen') as request:r=self.client.get(self.url())
  request.assert_not_called();gate=r.data['contact_provider']
  self.assertFalse(gate['search']['available']);self.assertFalse(gate['verify']['available']);self.assertIn('today',gate['search']['reason']);self.assertIsNotNone(gate['search']['retry_at']);self.assertEqual(ProviderUsage.objects.count(),1)
 @override_settings(HUNTER_API_KEY='test-only-key',OPPORTUNITY_PROVIDER_DAILY_REQUESTS=5,OPPORTUNITY_PROVIDER_MONTHLY_CREDITS=5)
 def test_workspace_credit_guidance_matches_operation_budget_and_cooldown(self):
  from crm.contact_providers import availability
  u=ProviderUsage.objects.create(actor=self.other,company=self.company,provider='hunter',operation='domain-search',reserved_credits=4)
  self.assertFalse(availability(self.bd,'hunter','5')['available']);self.assertTrue(availability(self.bd,'hunter','1')['available'])
  u.actor=self.bd;u.save();self.assertFalse(availability(self.bd,'hunter','1')['available'])
 def test_accept_all_workspace_stays_blocked_without_changing_contact(self):
  c=self.ready();Contact.objects.filter(pk=c.pk).update(email_verification_status='accept_all')
  r=self.client.get(self.url());self.assertEqual(r.data['workflow']['action'],'review_contact');self.assertFalse(r.data['readiness']['ready']);self.assertFalse(r.data['workflow']['checks'][2]['done']);self.assertEqual(r.data['primary_contact']['email_verification_status'],'accept_all')
