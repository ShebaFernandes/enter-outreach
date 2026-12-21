"""Phase 1: isolated PostgreSQL, mocked public sources, no live providers."""
import copy
import json
from urllib.error import HTTPError,URLError
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import TestCase,TransactionTestCase,override_settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError,PermissionDenied
from rest_framework.test import APIClient
from crm import company_reconciliation as recon,free_discovery as free
from crm.delivery import global_settings
from crm.models import Company,Lead,LeadStatusHistory,Evidence,BusinessSignal,AuditEvent,Contact,Campaign,CampaignRecipient,EmailDraft,EmailApproval
from crm.services import audit
from crm.tests.test_free_discovery import feed,jobs


class ReconciliationTests(TestCase):
 def setUp(self):
  self.old=get_user_model().objects.create_user('former-bd',is_active=False)
  self.sheba=get_user_model().objects.create_user('sheba@enterrecruitment.com',role='admin')
  self.other=get_user_model().objects.create_user('other-bd')
  self.config=global_settings();self.config.paused=True;self.config.save()
  self.c=Company.objects.create(owner=self.old,name='Sugar.fit',domain='sugarfit.test',country='India')
  self.alias=Company.objects.create(owner=self.sheba,name='Sugar.fit',country='India')
  self.lead=Lead.objects.create(company=self.c,owner=self.old)
  self.alias_lead=Lead.objects.create(company=self.alias,owner=self.sheba)
  LeadStatusHistory.objects.create(lead=self.lead,actor=self.old,to_status='discovered',reason='Original discovery')
  audit(self.sheba,'confirm_india_base',self.c,{'source_url':'https://sugarfit.test/about'})
  audit(self.sheba,'confirm_india_base',self.alias,{'source_url':'https://entrackr.com/news/sugar-fit-1234'})
  for company in [self.c,self.alias]:
   evidence=Evidence.objects.create(company=company,source='Entrackr RSS',source_url='https://entrackr.com/news/sugar-fit-1234',excerpt='Original source',published_at=timezone.now(),**({'verification_status':'verified','verified_by':self.sheba,'verified_at':timezone.now()} if company==self.c else {}))
   BusinessSignal.objects.create(company=company,evidence=evidence,kind='funding',summary='Original funding',provider='entrackr')
   audit(company.owner,'free_discovery_company',company)
  # Protected, previously approved email: deliberately unrelated to the manifest.
  together=Company.objects.create(owner=self.sheba,name='Together AI',domain='together.test',country='US')
  person=Contact.objects.create(company=together,name='Original contact',email='original@together.test')
  campaign=Campaign.objects.create(owner=self.sheba,name='Existing pilot',kind='active_hiring')
  recipient=CampaignRecipient.objects.create(campaign=campaign,contact=person,email=person.email)
  draft=EmailDraft.objects.create(recipient=recipient,subject='Approved original',body_html='<p>Do not change.</p>',revision=2,status='approved',context_snapshot={})
  EmailApproval.objects.create(draft=draft,actor=self.sheba,revision=2,decision='approved',content_snapshot={'subject':draft.subject,'body_html':draft.body_html})
  self.spec={'version':1,'source_owner':self.old.pk,'target_owner':self.sheba.pk,'actor':self.sheba.pk,'companies':[{'canonical':str(self.c.pk),'aliases':[str(self.alias.pk)]}]}
  self.client=APIClient();self.client.force_authenticate(self.sheba)
 def apply(self):
  plan=recon.prepare(self.spec)
  return recon.apply(self.spec,plan['plan_sha256'])
 def test_dry_run_has_no_writes_and_exact_counts(self):
  before=recon.protected_state();graph=recon.affected_rows([str(self.c.pk),str(self.alias.pk)]);n=AuditEvent.objects.count()
  result=recon.prepare(self.spec)
  self.assertEqual(result['counts'],{'company_handovers':1,'lead_handovers':1,'retained_aliases':1,'deleted_records':0})
  self.assertEqual(before,recon.protected_state());self.assertEqual(n,AuditEvent.objects.count());self.assertEqual(graph,recon.affected_rows([str(self.c.pk),str(self.alias.pk)]))
 def test_handover_retains_children_emails_and_historical_attribution(self):
  before=recon.protected_state();original={str(a.pk):a.metadata for a in AuditEvent.objects.all()};evidence=list(Evidence.objects.values());signals=list(BusinessSignal.objects.values())
  self.apply();self.c.refresh_from_db();self.alias.refresh_from_db();self.lead.refresh_from_db()
  self.assertEqual(self.c.owner_id,self.sheba.pk);self.assertEqual(self.lead.owner_id,self.sheba.pk);self.assertEqual(self.alias.canonical_company_id,self.c.pk)
  self.assertEqual(list(Evidence.objects.values()),evidence);self.assertEqual(list(BusinessSignal.objects.values()),signals);self.assertEqual(before,recon.protected_state())
  self.assertEqual(Company.objects.count(),3);self.assertEqual(Lead.objects.count(),2)
  self.assertEqual(LeadStatusHistory.objects.get().actor_id,self.old.pk)
  for pk,value in original.items():self.assertEqual(AuditEvent.objects.get(pk=pk).metadata,value)
  handover=AuditEvent.objects.get(action='company_ownership_handover');self.assertEqual(handover.metadata['previous_owner_id'],self.old.pk)
 def test_alias_hidden_from_operational_list_but_source_history_readable(self):
  self.apply()
  response=self.client.get('/api/v1/workspace/');self.assertEqual(response.status_code,200);self.assertEqual(response.data['count'],1)
  response=self.client.get(f'/api/v1/workspace/{self.c.pk}/');self.assertEqual(len(response.data['identity_history']),1)
  self.assertEqual(response.data['identity_history'][0]['company_id'],str(self.alias.pk));self.assertEqual(len(response.data['identity_history'][0]['signals']),1)
  self.assertEqual(self.client.get(f'/api/v1/workspace/{self.alias.pk}/').status_code,200)
  self.assertEqual(self.client.patch(f'/api/v1/workspace/{self.alias.pk}/overview/',{'sector':'bad'},format='json').status_code,400)
  self.assertEqual(self.client.patch(f'/api/v1/companies/{self.alias.pk}/',{'name':'bad'},format='json').status_code,400)
  self.assertEqual(self.client.get('/api/v1/companies/').data['count'],2) # canonical and unrelated Together AI
  response=self.client.post(f'/api/v1/leads/{self.alias_lead.pk}/transition/',{'status':'qualifying','reason':'Cannot change retained history'},format='json')
  self.assertEqual(response.status_code,400);self.assertIn('retained identity history',str(response.data).lower())
 def test_other_bd_cannot_access_canonical_alias_or_history(self):
  self.apply();self.client.force_authenticate(self.other)
  for company in [self.c,self.alias]:self.assertEqual(self.client.get(f'/api/v1/workspace/{company.pk}/').status_code,404)
  self.assertEqual(self.client.get('/api/v1/workspace/').data['count'],0)
 def test_exact_source_reused_after_handover_and_no_alias_reactivation(self):
  self.apply();counts=free.save_funding(self.sheba,free.funding_candidates(feed())[0][0])
  self.assertEqual(counts['duplicates'],1);self.assertEqual(Company.objects.count(),3);self.assertEqual(BusinessSignal.objects.count(),2)
 def test_source_in_another_owner_is_held_not_duplicated_even_for_admin(self):
  # A different public source with no alias record exercises cross-owner isolation.
  other_company=Company.objects.create(owner=self.other,name='NewCo',country='India')
  ev=Evidence.objects.create(company=other_company,source='Entrackr RSS',source_url='https://entrackr.com/news/newco',excerpt='NewCo')
  BusinessSignal.objects.create(company=other_company,evidence=ev,kind='funding',summary='NewCo',provider='entrackr')
  row={'name':'NewCo','url':ev.source_url,'date':timezone.now(),'title':'NewCo raises funds','text':'India-based NewCo','base':'India-based'}
  before=Company.objects.count()
  with self.assertRaises(PermissionDenied):free.save_funding(self.sheba,row)
  with self.assertRaises(PermissionDenied):free.save_funding(self.old,row)
  self.assertEqual(Company.objects.count(),before);other_company.refresh_from_db();self.assertEqual(other_company.owner_id,self.other.pk)
 def test_name_match_across_owners_does_not_create_or_take_over(self):
  row=free.funding_candidates(feed())[0][0];row['url']='https://entrackr.com/news/another-round'
  with self.assertRaises(ValidationError):free.save_funding(self.sheba,row) # both canonical candidates are ambiguous until reconciliation
  self.assertEqual(Company.objects.count(),3)
 def test_plan_rejects_active_source_wrong_actor_or_changed_identity(self):
  self.old.is_active=True;self.old.save()
  with self.assertRaises(ValidationError):recon.prepare(self.spec)
  self.old.is_active=False;self.old.save()
  spec=copy.deepcopy(self.spec);spec['actor']=self.other.pk
  with self.assertRaises(PermissionDenied):recon.prepare(spec)
  self.alias.name='Unrelated company';self.alias.save()
  with self.assertRaises(ValidationError):recon.prepare(self.spec)
 def test_contact_appearing_stops_merge_without_touching_drafts(self):
  Contact.objects.create(company=self.alias,name='New contact',email='new@sugarfit.test')
  with self.assertRaises(ValidationError):recon.prepare(self.spec)
  self.c.refresh_from_db();self.assertEqual(self.c.owner_id,self.old.pk)
 def test_unmatched_source_stops_merge(self):
  evidence=self.alias.evidence.get();evidence.source_url='https://entrackr.com/news/different-company';evidence.save()
  signal=self.alias.signals.get();signal.save()
  with self.assertRaises(ValidationError):recon.prepare(self.spec)
 def test_stale_plan_and_wrong_hash_make_no_changes(self):
  plan=recon.prepare(self.spec)
  with self.assertRaises(ValidationError):recon.apply(self.spec,'wrong')
  self.alias.evidence.update(excerpt='A new review changed the graph')
  with self.assertRaises(ValidationError):recon.apply(self.spec,plan['plan_sha256'])
  self.c.refresh_from_db();self.assertEqual(self.c.owner_id,self.old.pk)
 def test_pause_and_sending_gates_are_required(self):
  with override_settings(EMAIL_SEND_ENABLED=True):
   with self.assertRaises(ValidationError):recon.prepare(self.spec)
  self.config.paused=False;self.config.save()
  with self.assertRaises(ValidationError):recon.prepare(self.spec)
 def test_rollback_is_dry_run_then_exact_reversal_without_deletions(self):
  graph=recon.affected_rows([str(self.c.pk),str(self.alias.pk)]);protected=recon.protected_state();receipt=self.apply()
  count=AuditEvent.objects.count();plan=recon.rollback(receipt['receipt_id'],self.sheba.pk)
  self.assertEqual(AuditEvent.objects.count(),count);self.c.refresh_from_db();self.assertEqual(self.c.owner_id,self.sheba.pk)
  recon.rollback(receipt['receipt_id'],self.sheba.pk,plan['rollback_sha256'])
  self.assertEqual(recon.affected_rows([str(self.c.pk),str(self.alias.pk)]),graph);self.assertEqual(protected,recon.protected_state())
  self.assertEqual(AuditEvent.objects.count(),count+1)
  with self.assertRaises(ValidationError):recon.rollback(receipt['receipt_id'],self.sheba.pk)
 def test_rollback_refuses_to_overwrite_newer_source_data(self):
  receipt=self.apply();self.c.evidence.update(excerpt='New successful observation')
  with self.assertRaises(ValidationError):recon.rollback(receipt['receipt_id'],self.sheba.pk)
 def test_transaction_rolls_back_if_preservation_check_fails(self):
  plan=recon.prepare(self.spec);before=recon.protected_state()
  with patch('crm.company_reconciliation.protected_state',side_effect=[before,{'changed':True}]):
   with self.assertRaises(ValidationError):recon.apply(self.spec,plan['plan_sha256'])
  self.c.refresh_from_db();self.alias.refresh_from_db();self.assertEqual(self.c.owner_id,self.old.pk);self.assertIsNone(self.alias.canonical_company_id)
  self.assertFalse(AuditEvent.objects.filter(action='company_ownership_handover').exists())


class BoardOwnershipTests(TestCase):
 def setUp(self):
  self.old=get_user_model().objects.create_user('disabled',is_active=False)
  self.sheba=get_user_model().objects.create_user('sheba',role='admin')
  self.razor=Company.objects.create(owner=self.old,name='Razorpay',domain='razorpay.com',country='India',greenhouse_board=free.STARTER['greenhouse_board'])
  self.meesho=Company.objects.create(owner=self.old,name='Meesho',domain='meesho.com',country='India',lever_board='meesho')
  for company in [self.razor,self.meesho]:
   Lead.objects.create(company=company,owner=self.old)
   audit(self.sheba,'confirm_india_base',company,{'source_url':f'https://{company.domain}/about'})
  self.spec={'version':1,'source_owner':self.old.pk,'target_owner':self.sheba.pk,'actor':self.sheba.pk,'companies':[{'canonical':str(c.pk),'aliases':[]} for c in [self.razor,self.meesho]]}
 def test_owned_boards_become_eligible_only_after_explicit_handover(self):
  with patch('crm.free_discovery.download',side_effect=AssertionError('No source request before ownership review')) as fetch:
   result=free.jobs(self.sheba)
  self.assertEqual(fetch.call_count,0);self.assertEqual(result['boards'][0]['code'],'ownership_review_required')
  receipt=recon.apply(self.spec,recon.prepare(self.spec)['plan_sha256'])
  self.assertTrue(receipt['receipt_id'])
  self.assertEqual({b[1] for b in free.job_boards(self.sheba)},{'razorpay.com','meesho.com'})
  lever=json.dumps([{'id':'meesho-job','text':'ML Engineer','categories':{'location':'Bangalore'},'hostedUrl':'https://jobs.lever.co/meesho/meesho-job'}]).encode()
  with patch('crm.free_discovery.download',side_effect=lambda url:lever if 'lever.co' in url else jobs()) as fetch:
   result=free.jobs(self.sheba)
  self.assertEqual(fetch.call_count,2);self.assertTrue(all(b['status']=='ok' for b in result['boards']));self.assertEqual(result['jobs_observed'],2)
 def test_different_source_errors_are_specific_and_do_not_leak_exception_payloads(self):
  Company.objects.filter(pk=self.razor.pk).update(owner=self.sheba)
  for error,code in [(HTTPError('https://boards-api.greenhouse.io',404,'Missing',{},None),'source_http_error'),(URLError('private debug payload'),'source_connection_error'),(ValueError('private debug payload'),'source_format_error')]:
   config=global_settings();config.discovery_state={};config.save()
   with patch('crm.free_discovery.download',side_effect=error):result=free.jobs(self.sheba)
   self.assertEqual(result['boards'][0]['code'],code);self.assertNotIn('private debug payload',result['boards'][0]['detail']);self.assertNotIn('Board unavailable',result['boards'][0]['detail'])


class ConcurrentIdentityTests(TransactionTestCase):
 def test_two_owners_cannot_create_two_companies_for_the_same_free_source(self):
  from concurrent.futures import ThreadPoolExecutor
  from threading import Barrier
  from django.db import close_old_connections
  users=[get_user_model().objects.create_user('owner-a'),get_user_model().objects.create_user('owner-b')]
  global_settings();barrier=Barrier(2);row=free.funding_candidates(feed())[0][0]
  def run(user_id):
   close_old_connections()
   try:
    actor=get_user_model().objects.get(pk=user_id);barrier.wait(timeout=10)
    try:return free.save_funding(actor,row)['companies_created']
    except PermissionDenied:return 'ownership_review_required'
   finally:close_old_connections()
  with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(run,[u.pk for u in users]))
  self.assertCountEqual(results,[1,'ownership_review_required'])
  self.assertEqual(Company.objects.count(),1);self.assertEqual(BusinessSignal.objects.count(),1)
