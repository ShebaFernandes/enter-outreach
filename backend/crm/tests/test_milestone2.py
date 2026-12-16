import csv
import io
from datetime import timedelta
from unittest.mock import patch
from django.test import TestCase, TransactionTestCase
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction, close_old_connections
from django.utils import timezone
from rest_framework.test import APIClient
from crm.models import Company, Contact, Evidence, BusinessSignal, Campaign, CampaignRecipient, DiscoverySchedule, Lead, AuditEvent
from crm.discovery import mock_rows, tick_schedule, next_due
from crm import campaigns

class MilestoneTwoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user=get_user_model().objects.create_user('discovery-bd')
        cls.other=get_user_model().objects.create_user('private-bd')
        cls.admin=get_user_model().objects.create_user('discovery-admin',role='admin')
    def setUp(self):
        self.client=APIClient();self.client.force_authenticate(self.user)
    def row(self,kind='funding',domain='fresh.example'):
        row={**mock_rows()[0],'kind':kind,'domain':domain,'source_url':f'https://{domain}/news/{kind}', 'email':f'cto@{domain}','detected_at':(timezone.now()-timedelta(days=1)).isoformat()}
        return row
    def discover(self,kind='funding',domain='fresh.example'):
        response=self.client.post('/api/v1/discovery/',self.row(kind,domain),format='json')
        self.assertEqual(response.status_code,201,response.data)
        return response.data['record']
    def campaign(self,kind='funding'):
        r=self.client.post('/api/v1/campaigns/',{'name':'Fictional campaign','kind':kind},format='json')
        self.assertEqual(r.status_code,201,r.data)
        return r.data
    def csv_text(self,rows):
        output=io.StringIO();writer=csv.DictWriter(output,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows);return output.getvalue()
    def test_all_seven_mock_triggers_and_repeat_run(self):
        first=self.client.post('/api/v1/discovery/run/',{},format='json')
        self.assertEqual(first.status_code,200,first.data)
        self.assertEqual(first.data['signals_created'],7)
        second=self.client.post('/api/v1/discovery/run/',{},format='json')
        self.assertEqual(second.data['signals_created'],0)
        self.assertEqual(second.data['duplicates'],7)
        self.assertEqual(Company.objects.count(),7)
        self.assertEqual(Contact.objects.count(),7)
        self.assertEqual(Lead.objects.count(),7)
        self.assertEqual(set(BusinessSignal.objects.values_list('kind',flat=True)),set(BusinessSignal.Kind.values))
        self.assertFalse(Evidence.objects.exclude(verification_status='unverified').exists())
        self.assertTrue(Contact.objects.filter(email_verification_status='mock_verified').exists())
    def test_normalized_manual_dedup_and_source_tracking_parameters(self):
        row=self.row();row['domain']='https://www.fresh.example/jobs';row['email']='CTO@FRESH.EXAMPLE';row['source_url']+='?utm_source=test'
        first=self.client.post('/api/v1/discovery/',row,format='json')
        self.assertEqual(first.status_code,201,first.data)
        row['domain']='fresh.example';row['source_url']='https://fresh.example/news/funding/'
        second=self.client.post('/api/v1/discovery/',row,format='json')
        self.assertEqual(second.status_code,200,second.data)
        self.assertEqual(second.data['duplicates'],1)
        self.assertEqual((Company.objects.count(),Contact.objects.count(),BusinessSignal.objects.count(),Evidence.objects.count()),(1,1,1,1))
    def test_db_duplicate_signal_prevention(self):
        record=self.discover();signal=BusinessSignal.objects.get(pk=record['id'])
        with self.assertRaises(IntegrityError),transaction.atomic():
            BusinessSignal.objects.create(company=signal.company,evidence=signal.evidence,kind=signal.kind,summary='Duplicate')
    def test_distinct_sources_allowed(self):
        self.discover();row=self.row();row['source_url']='https://fresh.example/separate-announcement'
        self.assertEqual(self.client.post('/api/v1/discovery/',row,format='json').status_code,201)
        self.assertEqual(BusinessSignal.objects.count(),2)
        self.assertEqual(Company.objects.count(),1)
    def test_discovery_scopes_search_filter_and_direct_id(self):
        record=self.discover();self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get('/api/v1/discovery/?search=Fictional&kind=funding').data['count'],0)
        self.assertEqual(self.client.get(f"/api/v1/discovery/{record['id']}/").status_code,404)
        self.assertEqual(self.client.post('/api/v1/discovery/',self.row(),format='json').status_code,403)
        self.assertEqual(Contact.objects.count(),1)
    def test_csv_preview_import_repeat(self):
        text=self.csv_text([self.row(),self.row('leadership','cto.example')])
        preview=self.client.post('/api/v1/discovery/preview-csv/',{'csv':text},format='json')
        self.assertEqual(preview.data['valid_rows'],2)
        self.assertEqual(Company.objects.count(),0)
        result=self.client.post('/api/v1/discovery/import-csv/',{'csv':text},format='json')
        self.assertEqual(result.status_code,200,result.data)
        self.assertEqual(result.data['signals_created'],2)
        again=self.client.post('/api/v1/discovery/import-csv/',{'csv':text},format='json')
        self.assertEqual(again.data['duplicates'],2)
    def test_invalid_csv_atomic_and_validation(self):
        row=self.row();row['email']='broken'
        text=self.csv_text([self.row('funding','valid.example'),row])
        result=self.client.post('/api/v1/discovery/import-csv/',{'csv':text},format='json')
        self.assertEqual(result.status_code,400)
        self.assertEqual(Company.objects.count(),0)
        self.assertEqual(str(result.data['rows'][0]['row']),'3')
        for text in ['name,email\nx,y', 'company_name,company_name\nx,y','', 'a'*1_000_001]:
            self.assertEqual(self.client.post('/api/v1/discovery/preview-csv/',{'csv':text},format='json').status_code,400)
    def test_csv_ownership_conflict_rolls_back_whole_file(self):
        self.discover();self.client.force_authenticate(self.other)
        text=self.csv_text([self.row('funding','new-private.example'),self.row()])
        result=self.client.post('/api/v1/discovery/import-csv/',{'csv':text},format='json')
        self.assertEqual(result.status_code,403)
        self.assertFalse(Company.objects.filter(domain='new-private.example').exists())
    def test_no_forged_verified_status_or_future_date(self):
        row=self.row();row['email_verification_status']='verified'
        self.assertEqual(self.client.post('/api/v1/discovery/',row,format='json').status_code,400)
        row=self.row();row['detected_at']=(timezone.now()+timedelta(days=2)).isoformat()
        self.assertEqual(self.client.post('/api/v1/discovery/',row,format='json').status_code,400)
    def test_campaign_defaults_and_edit(self):
        for kind,frequency in [('funding','daily'),('active_hiring','daily'),('reactivation','monthly'),('newsletter','once')]:
            c=self.campaign(kind);self.assertEqual(c['frequency'],frequency)
        c=self.campaign();r=self.client.patch(f"/api/v1/campaigns/{c['id']}/",{'frequency':'weekly','follow_up_days':[14,4]},format='json')
        self.assertEqual(r.status_code,200,r.data);self.assertEqual(r.data['follow_up_days'],[4,14])
        self.assertEqual(self.client.patch(f"/api/v1/campaigns/{c['id']}/",{'follow_up_days':[4,4]},format='json').status_code,400)
        self.assertEqual(self.client.patch(f"/api/v1/campaigns/{c['id']}/",{'kind':'newsletter'},format='json').status_code,400)
    def test_recipient_dedup_persists_across_frequency_and_pause_resume(self):
        record=self.discover();c=self.campaign();base=f"/api/v1/campaigns/{c['id']}/"
        payload={'contacts':[record['decision_maker']['id']]}
        self.assertEqual(self.client.post(base+'recipients/',payload,format='json').data['added'],1)
        self.assertEqual(self.client.post(base+'recipients/',payload,format='json').data['duplicates'],1)
        self.assertEqual(self.client.post(base+'resume/',{},format='json').status_code,200)
        self.assertEqual(self.client.post(base+'pause/',{},format='json').data['status'],'paused')
        self.assertEqual(self.client.patch(base,{'frequency':'monthly'},format='json').status_code,200)
        self.client.post(base+'resume/',{},format='json')
        self.assertEqual(self.client.post(base+'recipients/',payload,format='json').data['added'],0)
        self.assertEqual(CampaignRecipient.objects.count(),1)
    def test_email_and_contact_duplicate_constraints(self):
        record=self.discover();c=self.campaign();contact=Contact.objects.get(pk=record['decision_maker']['id']);campaign=Campaign.objects.get(pk=c['id'])
        campaigns.enroll(campaign.pk,self.user,[contact.pk])
        another=Contact.objects.create(company=contact.company,name='Alias',email='alias@fresh.example')
        # The contact email can change later; the immutable audience email snapshot remains reserved.
        contact.email='new@fresh.example';contact.save()
        self.assertEqual(campaigns.enroll(campaign.pk,self.user,[contact.pk])['added'],0)
        with self.assertRaises(IntegrityError),transaction.atomic():
            CampaignRecipient.objects.create(campaign=campaign,contact=another,email='CTO@FRESH.EXAMPLE')
    def test_campaign_private_endpoints_and_foreign_contact_injection(self):
        record=self.discover();c=self.campaign();self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get('/api/v1/campaigns/').data['count'],0)
        for suffix in ['', 'eligible-contacts/', 'recipients/']:
            self.assertEqual(self.client.get(f"/api/v1/campaigns/{c['id']}/"+suffix).status_code,404)
        own=self.campaign()
        response=self.client.post(f"/api/v1/campaigns/{own['id']}/recipients/",{'contacts':[record['decision_maker']['id']]},format='json')
        self.assertEqual(response.status_code,400)
    def test_campaign_trigger_matching_and_invalid_contacts(self):
        record=self.discover('leadership');c=self.campaign('funding')
        base=f"/api/v1/campaigns/{c['id']}/"
        self.assertEqual(self.client.get(base+'eligible-contacts/').data['count'],0)
        self.assertEqual(self.client.post(base+'recipients/',{'contacts':[record['decision_maker']['id']]},format='json').status_code,400)
        c=self.campaign('leadership');base=f"/api/v1/campaigns/{c['id']}/"
        self.assertEqual(self.client.get(base+'eligible-contacts/').data['count'],1)
        Contact.objects.filter(pk=record['decision_maker']['id']).update(email_verification_status='invalid')
        self.assertEqual(self.client.get(base+'eligible-contacts/').data['count'],0)
    def test_talent_record_allowed_but_all_campaign_routes_blocked(self):
        record=self.discover('talent');self.assertTrue(record['outreach_disabled'])
        for kind in ['talent','newsletter','funding']:
            c=self.campaign(kind);base=f"/api/v1/campaigns/{c['id']}/"
            self.assertEqual(self.client.get(base+'eligible-contacts/').data['count'],0)
            self.assertEqual(self.client.post(base+'recipients/',{'contacts':[record['decision_maker']['id']]},format='json').status_code,400)
        c=self.campaign('talent');base=f"/api/v1/campaigns/{c['id']}/"
        self.assertEqual(self.client.post(base+'resume/',{},format='json').status_code,400)
        self.assertEqual(self.client.patch(base,{'status':'active'},format='json').status_code,400)
        with self.assertRaises(IntegrityError),transaction.atomic():
            Campaign.objects.filter(pk=c['id']).update(status='active')
    def test_activation_requires_recipients(self):
        c=self.campaign()
        self.assertEqual(self.client.post(f"/api/v1/campaigns/{c['id']}/resume/",{},format='json').status_code,400)
    def test_schedule_scope_due_and_disabled_behavior(self):
        self.client.patch('/api/v1/discovery-schedule/',{'enabled':True,'frequency':'daily'},format='json')
        schedule=DiscoverySchedule.objects.get(owner=self.user)
        self.assertEqual(tick_schedule(schedule.pk)['signals_created'],7)
        self.assertIsNone(tick_schedule(schedule.pk))
        schedule.refresh_from_db();self.assertGreater(schedule.next_run_at,timezone.now())
        self.client.force_authenticate(self.other)
        other=self.client.get('/api/v1/discovery-schedule/').data
        self.assertFalse(other['enabled'])
        self.client.force_authenticate(self.user)
        self.client.patch('/api/v1/discovery-schedule/',{'enabled':False},format='json')
        self.assertIsNone(tick_schedule(schedule.pk))
    def test_monthly_scheduler_calendar_rollover(self):
        from datetime import datetime,timezone as tz
        result=next_due(datetime(2028,1,31,tzinfo=tz.utc),'monthly')
        self.assertEqual((result.month,result.day),(2,29))
    def test_m2_mutations_require_auth_and_csrf(self):
        self.client.force_authenticate(None)
        for route in ['discovery/','discovery/run/','discovery/import-csv/','campaigns/']:
            self.assertEqual(self.client.post('/api/v1/'+route,{},format='json').status_code,403)
        client=APIClient(enforce_csrf_checks=True);client.force_login(self.user)
        self.assertEqual(client.post('/api/v1/discovery/run/',{},format='json').status_code,403)
    def test_referenced_evidence_source_immutable(self):
        record=self.discover();evidence_id=record['evidence']['id']
        self.assertEqual(self.client.patch(f'/api/v1/evidence/{evidence_id}/',{'source_url':'https://fresh.example/changed'},format='json').status_code,400)

    def test_reassignment_hides_old_campaign_recipient_details(self):
        from crm.services import assign
        record=self.discover()
        campaign=self.campaign()
        url=f"/api/v1/campaigns/{campaign['id']}/"
        self.client.post(url+'recipients/',{'contacts':[record['decision_maker']['id']]},format='json')
        lead=Lead.objects.get(company_id=record['company']['id'])
        assign(lead,self.admin,self.other)
        self.assertEqual(self.client.get(url+'recipients/').data['count'],0)
        self.assertEqual(self.client.get(url+'eligible-contacts/').data['count'],0)
        self.assertEqual(self.client.get(url).data['recipient_count'],0)
        self.assertEqual(self.client.get(f"/api/v1/discovery/{record['id']}/").status_code,404)

class DiscoveryConcurrencyTests(TransactionTestCase):
    def test_two_due_ticks_run_only_once(self):
        from concurrent.futures import ThreadPoolExecutor
        user=get_user_model().objects.create_user('scheduler-concurrency')
        schedule=DiscoverySchedule.objects.create(owner=user,enabled=True)
        def worker():
            close_old_connections()
            try:return tick_schedule(schedule.pk)
            finally:close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:worker(),range(2)))
        self.assertEqual(sum(result is not None for result in results),1)
        self.assertEqual(BusinessSignal.objects.count(),7)
    def test_concurrent_recipient_enrollment_is_idempotent(self):
        from concurrent.futures import ThreadPoolExecutor
        user=get_user_model().objects.create_user('audience-concurrency')
        company=Company.objects.create(owner=user,name='Fictional Parallel',domain='parallel.example')
        contact=Contact.objects.create(company=company,name='Fictional CTO',email='cto@parallel.example')
        evidence=Evidence.objects.create(company=company,source='Fictional',source_url='https://parallel.example/news',excerpt='Funding')
        BusinessSignal.objects.create(company=company,evidence=evidence,kind='funding',summary='Fictional funding')
        campaign=Campaign.objects.create(owner=user,name='Concurrent campaign',kind='funding')
        def worker():
            close_old_connections()
            try:return campaigns.enroll(campaign.pk,user,[contact.pk])
            finally:close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:worker(),range(2)))
        self.assertEqual(sum(result['added'] for result in results),1)
        self.assertEqual(CampaignRecipient.objects.count(),1)
