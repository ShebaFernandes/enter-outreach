from datetime import timedelta
from unittest.mock import patch,MagicMock
from urllib.error import HTTPError
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase,override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from crm.models import Company,Contact,BusinessSignal,Evidence,Lead,DiscoverySchedule,AIUsage,OutboundMessage
from crm.discovery import run_discovery,tick_schedule
from crm.discovery_providers import run_live,fetch_json

SEEDS=[{'name':'Fictional Beacon AI','domain':'beacon-ai.example','board':'beaconai','country':'United States'}]

@override_settings(DISCOVERY_PROVIDER='live',DISCOVERY_COMPANIES=SEEDS,DISCOVERY_NEWS_SOURCES=[],DISCOVERY_LEVER_COMPANIES=[])
class LiveDiscoveryTests(TransactionTestCase):
    def setUp(self):
        self.bd=get_user_model().objects.create_user('real-discovery-bd')
        self.client=APIClient();self.client.force_authenticate(self.bd)
        self.jobs=[{'id':101,'title':'Machine Learning Engineer','updated_at':'2020-01-01','absolute_url':'https://job-boards.greenhouse.io/beaconai/jobs/101','location':{'name':'India'}},
                   {'id':102,'title':'Account Manager','absolute_url':'https://job-boards.greenhouse.io/beaconai/jobs/102','location':{'name':'US'}},
                   {'id':103,'title':'Python Software Engineer','absolute_url':'https://job-boards.greenhouse.io/beaconai/jobs/103','location':{'name':'US'}}]
        self.news=[{'title':'Fictional Beacon AI raises Series A funding','url':'https://news.example/funding','seendate':'20261215T120000Z'},
                   {'title':'Fictional Beacon AI appoints new CTO','url':'https://news.example/cto'},
                   {'title':'Fictional Beacon AI opens India engineering office','url':'https://news.example/india'},
                   {'title':'Another company raises funding','url':'https://news.example/other'}]
    def provider(self,url):return {'jobs':self.jobs} if 'greenhouse' in url else {'articles':self.news}
    def test_live_ingestion_no_invented_contacts_and_all_evidence_unverified(self):
        with patch('crm.discovery_providers.fetch_json',side_effect=self.provider) as api:r=run_discovery(self.bd)
        self.assertEqual(api.call_count,2);self.assertEqual(r['companies_created'],1);self.assertEqual(r['signals_created'],5)
        self.assertEqual(r['contacts_created'],0);self.assertEqual(Contact.objects.count(),0)
        self.assertEqual(set(BusinessSignal.objects.values_list('kind',flat=True)),{'niche_hiring','funding','leadership','india_expansion'})
        self.assertFalse(Evidence.objects.exclude(verification_status='unverified').exists())
        self.assertIsNone(Lead.objects.get().contact_id)
        self.assertFalse(BusinessSignal.objects.filter(kind='long_open').exists())
        self.assertFalse(AIUsage.objects.exists());self.assertFalse(OutboundMessage.objects.exists())
    def test_live_cooldown_and_repeat_dedup(self):
        with patch('crm.discovery_providers.fetch_json',side_effect=self.provider) as api:
            run_discovery(self.bd);held=run_discovery(self.bd)
        self.assertTrue(held['held']);self.assertEqual(api.call_count,2)
        DiscoverySchedule.objects.update(last_run_at=timezone.now()-timedelta(hours=2))
        with patch('crm.discovery_providers.fetch_json',side_effect=self.provider):r=run_discovery(self.bd)
        self.assertEqual(r['signals_created'],0);self.assertEqual(r['duplicates'],2);self.assertTrue(any(p.get('status')=='cooldown' for p in r['source_reports']))
        self.assertEqual(BusinessSignal.objects.count(),5);self.assertEqual(Company.objects.count(),1)
    def test_long_open_requires_local_observations_and_reopening_resets(self):
        with patch('crm.discovery_providers.fetch_json',side_effect=self.provider):run_live(self.bd)
        signal=BusinessSignal.objects.filter(kind='niche_hiring',evidence__source_url__endswith='/101').get()
        BusinessSignal.objects.filter(pk=signal.pk).update(first_seen_at=timezone.now()-timedelta(days=31),last_seen_at=timezone.now()-timedelta(days=1))
        with patch('crm.discovery_providers.fetch_json',side_effect=self.provider):run_live(self.bd)
        long=BusinessSignal.objects.get(kind='long_open');self.assertTrue(long.is_active)
        original_jobs=self.jobs;self.jobs=[]
        with patch('crm.discovery_providers.fetch_json',side_effect=self.provider):run_live(self.bd)
        signal.refresh_from_db();long.refresh_from_db();self.assertFalse(signal.is_active);self.assertFalse(long.is_active)
        self.jobs=original_jobs
        with patch('crm.discovery_providers.fetch_json',side_effect=self.provider):run_live(self.bd)
        signal.refresh_from_db();long.refresh_from_db();self.assertTrue(signal.is_active);self.assertFalse(long.is_active)
        self.assertLess(timezone.now()-signal.first_seen_at,timedelta(minutes=1))
    def test_source_errors_are_visible_without_mock_fallback(self):
        with patch('crm.discovery_providers.fetch_json',side_effect=HTTPError('https://provider.example',429,'Too many requests',None,None)) as api:r=run_discovery(self.bd)
        self.assertEqual(api.call_count,2);self.assertEqual(r['signals_created'],0)
        self.assertTrue(all(s['status']=='error' and '429' in s['detail'] for s in r['source_reports']))
        self.assertFalse(Company.objects.exists())
    def test_new_contact_can_be_linked_to_discovered_company_without_duplicates(self):
        with patch('crm.discovery_providers.fetch_json',side_effect=self.provider):run_live(self.bd)
        signal=BusinessSignal.objects.filter(kind='niche_hiring').first();e=signal.evidence
        payload={'company_name':signal.company.name,'domain':signal.company.domain,'kind':signal.kind,'source':e.source,
            'source_url':e.source_url,'evidence':e.excerpt,'detected_at':e.detected_at.isoformat(),'contact_name':'Fictional CTO','email':'cto@beacon-ai.example'}
        r=self.client.post('/api/v1/discovery/',payload,format='json')
        self.assertEqual(r.status_code,200,r.data);self.assertEqual(r.data['signals_created'],0)
        signal.refresh_from_db();self.assertIsNotNone(signal.decision_maker_id);self.assertIsNotNone(Lead.objects.get().contact_id)
    def test_scheduler_uses_existing_schedule_and_next_daily_run(self):
        s=DiscoverySchedule.objects.create(owner=self.bd,enabled=True,frequency='daily',next_run_at=timezone.now())
        with patch('crm.discovery_providers.fetch_json',side_effect=self.provider):r=tick_schedule(s.pk)
        self.assertEqual(r['mode'],'live');s.refresh_from_db();self.assertGreater(s.next_run_at,timezone.now()+timedelta(hours=23))
        self.assertEqual(s.last_result['signals_created'],5)
    def test_ownership_conflict_does_not_modify_another_bd_company(self):
        other=get_user_model().objects.create_user('real-other')
        c=Company.objects.create(owner=other,name='Other owner',domain='beacon-ai.example')
        with patch('crm.discovery_providers.fetch_json',side_effect=self.provider):r=run_live(self.bd)
        self.assertGreater(r['unavailable'],0);self.assertEqual(BusinessSignal.objects.count(),0)
        self.assertEqual(self.client.get('/api/v1/discovery/').data['count'],0)
    def test_changed_job_content_revokes_evidence_verification(self):
        with patch('crm.discovery_providers.fetch_json',side_effect=self.provider):run_live(self.bd)
        signal=BusinessSignal.objects.filter(kind='niche_hiring',evidence__source_url__endswith='/101').get()
        admin=get_user_model().objects.create_user('verify-admin',role='admin')
        e=signal.evidence;e.verification_status='verified';e.verified_by=admin;e.verified_at=timezone.now();e.save()
        self.jobs[0]['title']='Senior Software Engineer'
        with patch('crm.discovery_providers.fetch_json',side_effect=self.provider):run_live(self.bd)
        e.refresh_from_db();self.assertEqual(e.verification_status,'unverified');self.assertIsNone(e.verified_at)
    def test_api_source_mode_and_contact_pair_validation(self):
        r=self.client.get('/api/v1/discovery-schedule/');self.assertEqual(r.data['source_mode'],'live')
        r=self.client.post('/api/v1/discovery/',{'company_name':'Fictional','domain':'blank.example','kind':'funding','source':'Fictional',
            'source_url':'https://blank.example/news','evidence':'Fictional only','detected_at':timezone.now().isoformat(),'email':'one@blank.example'},format='json')
        self.assertEqual(r.status_code,400)
    def test_fetch_bounded_and_timeout_not_retried(self):
        response=MagicMock();response.__enter__.return_value=response;response.read.return_value=b'x'*2_000_001
        with patch('crm.discovery_providers.urlopen',return_value=response):
            with self.assertRaises(ValueError):fetch_json('https://boards-api.greenhouse.io/v1/boards/beaconai/jobs')
        with patch('crm.discovery_providers.urlopen',side_effect=TimeoutError()) as api:
            with self.assertRaises(TimeoutError):fetch_json('https://boards-api.greenhouse.io/v1/boards/beaconai/jobs')
        self.assertEqual(api.call_count,1)
