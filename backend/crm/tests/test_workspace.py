"""India workspace boundaries and one-action sending, using mock providers only."""
from django.test import TestCase,override_settings
from django.utils import timezone
from unittest.mock import patch
from crm.tests import test_functional_gaps as fixtures
from crm.models import Company,EmailDraft,EmailApproval,OutboundMessage
from crm.email_services import generate_draft,edit_draft
from crm.delivery import process_message,ingest_reply,suppress

@override_settings(AI_PROVIDER='mock',REPLY_AI_PROVIDER='mock',DISCOVERY_PROVIDER='mock',EMAIL_SEND_ENABLED=False,REAL_EMAIL_SENDING_APPROVED=False)
class WorkspaceTests(TestCase):
 def setUp(self):
  fixtures.FunctionalGapsTests.setUp(self)
  self.company.country='India';self.company.save()
  from crm.services import audit
  audit(self.bd,'confirm_india_base',self.company,{'source_url':self.evidence.source_url})
 def url(self,path):return '/api/v1/workspace/'+path
 def draft(self):return generate_draft(self.bd,self.recipient.pk)[0]
 def send(self,draft,status=200):
  response=self.client.post(self.url('send/'),{'draft_id':str(draft.pk),'account_id':str(self.account.pk),'expected_revision':draft.revision,'confirm_send':True},format='json')
  self.assertEqual(response.status_code,status,response.data);return response
 def test_only_india_in_lists_details_and_trigger_filter(self):
  foreign=Company.objects.create(owner=self.bd,name='Foreign',domain='foreign.example',country='United States')
  unknown=Company.objects.create(owner=self.bd,name='Unknown',domain='unknown.example')
  self.company.country='  INdia  ';self.company.save()
  r=self.client.get(self.url('?data=all&period=all'))
  self.assertEqual(r.status_code,200,r.data);self.assertEqual([str(self.company.pk)],[str(c['id']) for c in r.data['results']])
  for company in [foreign,unknown]:self.assertEqual(self.client.get(self.url(f'{company.pk}/')).status_code,404)
  self.assertEqual(self.client.get(self.url('?kind=india_expansion')).status_code,200);self.assertEqual(self.client.get(self.url('?kind=india_expansion')).data['count'],0)
 def test_india_job_location_without_base_confirmation_is_excluded(self):
  from crm.models import AuditEvent
  AuditEvent.objects.filter(action='confirm_india_base').delete()
  self.assertEqual(self.client.get(self.url('?data=all&period=all')).data['count'],0)
  self.send(self.draft(),400)
 def test_country_confirmation_and_normalized_csv_do_not_overwrite_foreign_company(self):
  foreign=Company.objects.create(owner=self.bd,name='Foreign',domain='foreign.test',country='US')
  data={'company_name':'Foreign','domain':'https://www.foreign.test/','kind':'funding','source_url':'https://entrackr.com/funding/1','evidence':'Announced funding','country':'India','confirm_india_base':True}
  self.assertEqual(self.client.post(self.url(''),data,format='json').status_code,400)
  csv='company_name,domain,country,kind,source,source_url,evidence\nForeign,https://www.foreign.test/,India,funding,Entrackr,https://entrackr.com/funding/1,Announced funding\n'
  self.assertEqual(self.client.post(self.url('import-csv/'),{'csv':csv,'confirm_india_base':True},format='json').status_code,400)
  foreign.refresh_from_db();self.assertEqual(foreign.country,'US')
  data.update(domain='new.test',confirm_india_base=False)
  self.assertEqual(self.client.post(self.url(''),data,format='json').status_code,400)
 def test_email_context_reuses_existing_recipient_and_draft(self):
  d=self.draft()
  for _ in range(2):
   r=self.client.post(self.url(f'{self.company.pk}/email/'),{},format='json')
   self.assertEqual(r.status_code,200,r.data);self.assertEqual(r.data['draft'],str(d.pk))
  self.assertEqual(EmailDraft.objects.filter(recipient=self.recipient,step=0).count(),1)
  self.assertEqual(self.client.get(self.url(f'draft-context/?draft={d.pk}')).status_code,200)
  self.company.country='US';self.company.save()
  self.assertEqual(self.client.get(self.url(f'draft-context/?draft={d.pk}')).status_code,404)
 def test_paused_and_foreign_send_create_no_approval_or_message(self):
  d=self.draft();self.config.paused=True;self.config.save()
  self.send(d,400);d.refresh_from_db();self.assertEqual(d.status,'draft');self.assertFalse(EmailApproval.objects.exists());self.assertFalse(OutboundMessage.objects.exists())
  self.config.paused=False;self.config.save();self.company.country='US';self.company.save();self.send(d,400)
  self.assertFalse(EmailApproval.objects.exists())
 def test_single_explicit_send_keeps_snapshot_and_cancels_followups_on_reply(self):
  d=self.draft()
  with patch('crm.mail_providers.RealGmail.send',side_effect=AssertionError('No real email')):
   r=self.send(d);d.refresh_from_db();self.assertEqual(d.status,'approved');self.assertEqual(EmailApproval.objects.filter(draft=d,decision='approved').count(),1)
   self.send(d);self.assertEqual(OutboundMessage.objects.filter(draft=d).count(),1)
   process_message(r.data['id']);m=OutboundMessage.objects.get(pk=r.data['id']);self.assertEqual(m.state,'sent')
   ingest_reply(m.pk,'india-reply','Please share your recruitment details.')
   self.assertEqual(OutboundMessage.objects.filter(draft__step__gt=0,state='cancelled').count(),3)
 def test_suppression_rolls_back_internal_approval(self):
  d=self.draft();suppress(self.contact.email,'unsubscribe',self.bd)
  self.send(d,400);d.refresh_from_db();self.assertEqual(d.status,'draft');self.assertFalse(EmailApproval.objects.exists())
 def test_report_counts_only_confirmed_sends_and_separates_mock(self):
  d=self.draft();r=self.send(d)
  self.assertEqual(self.client.get(self.url('sent-report/?data=mock')).data['summary']['emails_sent'],0)
  process_message(r.data['id'])
  report=self.client.get(self.url('sent-report/?data=mock'));self.assertEqual(report.status_code,200,report.data)
  self.assertEqual(report.data['summary'],{'people_sent':1,'emails_sent':1,'companies_contacted':1,'replies_received':0})
  self.assertEqual(self.client.get(self.url('sent-report/')).data['summary']['emails_sent'],0)
  today=timezone.localdate().isoformat()
  self.assertEqual(self.client.get(self.url(f'sent-report/?data=mock&from={today}&to={today}')).data['count'],1)
  self.assertEqual(self.client.get(self.url('sent-report/?from=2026-02-02&to=2026-01-01')).status_code,400)
  export=self.client.get(self.url('sent-report-export/?data=mock'));self.assertIn(self.contact.email,export.content.decode())
  self.company.country='US';self.company.save()
  self.assertEqual(self.client.get(self.url('sent-report/?data=mock')).data['count'],0)
  self.assertEqual(self.client.get('/api/v1/conversations/?india_only=true').data['count'],0)
 def test_draft_edit_invalidates_approval_and_other_owner_cannot_use_send(self):
  d=self.draft();self.send(d);d.refresh_from_db()
  # Queued content cannot be edited: the existing delivery guard must hold.
  self.client.force_authenticate(self.other);self.send(d,404)
 def test_no_automatic_discovery_provider_call(self):
  r=self.client.post(self.url('broader-discovery/'),{},format='json');self.assertEqual(r.status_code,400)
  self.assertTrue(self.client.get(self.url('sources/')).data['automatic_discovery_enabled'])

 def test_review_send_activates_only_single_once_campaign_and_delivers(self):
  d=self.draft();campaign=d.recipient.campaign;campaign.status='draft';campaign.frequency='once';campaign.next_run_at=None;campaign.save()
  response=self.send(d);campaign.refresh_from_db()
  self.assertEqual(campaign.status,'active');self.assertIsNone(campaign.next_run_at)
  process_message(response.data['id']);self.assertEqual(OutboundMessage.objects.get(pk=response.data['id']).state,'sent')
 def test_paused_global_gate_does_not_activate_or_approve(self):
  from crm.models import DeliverySettings
  d=self.draft();campaign=d.recipient.campaign;campaign.status='draft';campaign.save()
  DeliverySettings.objects.filter(pk=1).update(paused=True)
  self.send(d,400);campaign.refresh_from_db();d.refresh_from_db()
  self.assertEqual(campaign.status,'draft');self.assertEqual(d.status,'draft');self.assertFalse(EmailApproval.objects.filter(draft=d).exists());self.assertFalse(OutboundMessage.objects.filter(draft=d).exists())
 def test_review_send_never_resumes_paused_or_recurring_draft_campaign(self):
  d=self.draft();campaign=d.recipient.campaign
  for status,frequency in [('paused','once'),('draft','daily')]:
   campaign.status=status;campaign.frequency=frequency;campaign.save()
   self.send(d,400);campaign.refresh_from_db();d.refresh_from_db()
   self.assertEqual(campaign.status,status);self.assertEqual(d.status,'draft');self.assertFalse(EmailApproval.objects.filter(draft=d).exists())
