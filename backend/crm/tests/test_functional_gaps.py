"""Database-backed journeys and invariants; every send uses MockGmail."""
from datetime import datetime,timedelta,timezone as dt_timezone
from email import policy
from email.parser import BytesParser
from unittest.mock import patch
from django.test import TestCase,override_settings
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.exceptions import ValidationError
from crm.models import Company,Contact,Lead,Evidence,BusinessSignal,Campaign,CampaignRecipient,EmailAccount,EmailDraft,EmailTemplate,EmailApproval,OutboundMessage,Notification,DiscoverySchedule
from crm.email_services import generate_draft,submit_draft,decide,edit_draft,response_draft
from crm.delivery import global_settings,queue_draft,process_message,ingest_reply,mime_bytes,suppress
from crm.campaigns import tick_campaign,campaign_scheduler_tick,change_status,campaign_next_due

@override_settings(AI_PROVIDER='mock',REPLY_AI_PROVIDER='mock',DISCOVERY_PROVIDER='mock')
class FunctionalGapsTests(TestCase):
 def setUp(self):
  self.bd=get_user_model().objects.create_user('functional-bd')
  self.admin=get_user_model().objects.create_user('functional-admin',role='admin')
  self.other=get_user_model().objects.create_user('functional-other')
  self.company=Company.objects.create(owner=self.bd,name='Fictional Functional Labs',domain='functional.example')
  self.contact=Contact.objects.create(company=self.company,name='Jamie CTO',email='jamie@functional.example',title='CTO',decision_maker_confirmed=True,email_verification_status='mock_verified')
  self.lead=Lead.objects.create(company=self.company,contact=self.contact,owner=self.bd,status='qualified')
  self.evidence=Evidence.objects.create(company=self.company,source='Official careers',source_url='https://functional.example/jobs/1',excerpt='Hiring AI engineers',verification_status='verified',verified_by=self.admin,verified_at=timezone.now())
  self.signal=BusinessSignal.objects.create(company=self.company,evidence=self.evidence,kind='niche_hiring',summary='AI engineering',decision_maker=self.contact)
  self.campaign=Campaign.objects.create(owner=self.bd,name='Hiring',kind='active_hiring',status='active',follow_up_days=[4,7,14])
  self.recipient=CampaignRecipient.objects.create(campaign=self.campaign,contact=self.contact,email=self.contact.email)
  self.account=EmailAccount.objects.create(owner=self.bd,email='functional@enter.example',display_name='ENTER',provider='mock')
  self.client=APIClient();self.client.force_authenticate(self.bd)
  self.config=global_settings();self.config.paused=False;self.config.save()
 def post(self,path,data=None,status=200):
  r=self.client.post('/api/v1/'+path,data or {},format='json');self.assertEqual(r.status_code,status,r.data);return r.data
 def sent(self):
  draft,_=generate_draft(self.bd,self.recipient.pk)
  self.assertEqual(draft.status,'draft')
  with self.assertRaises(ValidationError):decide(self.bd,draft.pk,1,'approved')
  submit_draft(self.bd,draft.pk,1);decide(self.bd,draft.pk,1,'approved')
  message,_=queue_draft(self.bd,draft.pk,self.account.pk,1)
  process_message(message.pk);message.refresh_from_db();self.assertEqual(message.state,'sent');return message
 def test_full_draft_submit_approve_send_reply_classify_cancel_and_respond(self):
  with patch('crm.mail_providers.RealGmail.send',side_effect=AssertionError('No live sending')):
   sent=self.sent()
   self.assertEqual(list(OutboundMessage.objects.filter(draft__step__gt=0).order_by('draft__step').values_list('state',flat=True)),['awaiting_approval']*3)
   reply,_=ingest_reply(sent.pk,'incoming-1','Please send more information.',rfc_message_id='<incoming-1@functional.example>')
   self.assertEqual(OutboundMessage.objects.filter(draft__step__gt=0,state='cancelled').count(),3)
   self.assertTrue(Notification.objects.filter(reply=reply,owner=self.bd).exists())
   self.post(f'replies/{reply.pk}/correct/',{'category':'information_requested','reason':'Reviewed information request'})
   draft=response_draft(self.bd,reply.pk,'<p>Here is the requested information.</p>')
   self.assertEqual(draft.status,'draft')
   with self.assertRaises(ValidationError):queue_draft(self.bd,draft.pk,self.account.pk,1)
   submit_draft(self.bd,draft.pk,1);decide(self.bd,draft.pk,1,'approved')
   response,created=queue_draft(self.bd,draft.pk,self.account.pk,1);self.assertTrue(created)
   process_message(response.pk);response.refresh_from_db();self.assertEqual(response.state,'sent')
   self.assertEqual(response.provider_thread_id,sent.provider_thread_id)
   mime=BytesParser(policy=policy.default).parsebytes(mime_bytes(response))
   self.assertEqual(mime['In-Reply-To'],'<incoming-1@functional.example>')
   self.assertIn(sent.rfc_message_id,mime['References'])
   self.assertEqual(OutboundMessage.objects.filter(draft__step__gt=0).count(),3)
   _,created=queue_draft(self.bd,draft.pk,self.account.pk,1);self.assertFalse(created)
   detail=self.client.get(f'/api/v1/conversations/{self.recipient.pk}/').data
   self.assertEqual(len([m for m in detail['messages'] if m['state']=='sent']),2)
 def test_edit_invalidates_approval_submit_and_stale_revision(self):
  d,_=generate_draft(self.bd,self.recipient.pk);submit_draft(self.bd,d.pk,1);decide(self.bd,d.pk,1,'approved')
  d=edit_draft(self.bd,d.pk,1,{'subject':'Updated subject'})
  self.assertEqual((d.status,d.revision),('draft',2));self.assertEqual(EmailApproval.objects.get().revision,1)
  with self.assertRaises(ValidationError):queue_draft(self.bd,d.pk,self.account.pk,2)
  self.post(f'email-drafts/{d.pk}/submit/',{'expected_revision':1},400)
  self.post(f'email-drafts/{d.pk}/submit/',{'expected_revision':2})
  self.post(f'email-drafts/{d.pk}/decision/',{'expected_revision':2,'decision':'approved'})
  d.refresh_from_db();self.assertEqual(d.status,'approved')
 def test_persistent_per_user_unread_new_reply_and_scope(self):
  sent=self.sent();ingest_reply(sent.pk,'incoming-1','Hello')
  url='conversations/unread-count/'
  self.assertEqual(self.client.get('/api/v1/'+url).data['count'],1)
  self.post(f'conversations/{self.recipient.pk}/read/')
  self.assertEqual(self.client.get('/api/v1/'+url).data['count'],0)
  other=APIClient();other.force_authenticate(self.admin)
  self.assertEqual(other.get('/api/v1/'+url).data['count'],1)
  self.post(f'conversations/{self.recipient.pk}/unread/')
  self.assertEqual(self.client.get('/api/v1/conversations/?unread=true').data['count'],1)
  self.post(f'conversations/{self.recipient.pk}/read/')
  ingest_reply(sent.pk,'incoming-2','Another question')
  self.assertEqual(self.client.get('/api/v1/'+url).data['count'],1)
  other.force_authenticate(self.other)
  self.assertEqual(other.get('/api/v1/'+url).data['count'],0)
  self.assertEqual(other.post(f'/api/v1/conversations/{self.recipient.pk}/read/',{},format='json').status_code,404)
 def test_reply_guard_pause_suppression_wrong_account_and_missing_thread(self):
  sent=self.sent();incoming,_=ingest_reply(sent.pk,'reply-1','Interested')
  d=response_draft(self.bd,incoming.pk,'<p>Thank you.</p>');submit_draft(self.bd,d.pk,1);decide(self.bd,d.pk,1,'approved')
  wrong=EmailAccount.objects.create(owner=self.bd,email='wrong@enter.example',display_name='Wrong')
  with self.assertRaises(ValidationError):queue_draft(self.bd,d.pk,wrong.pk,1)
  m,_=queue_draft(self.bd,d.pk,self.account.pk,1)
  self.config.paused=True;self.config.save()
  self.assertIsNone(process_message(m.pk));m.refresh_from_db();self.assertEqual(m.attempts,0)
  self.config.paused=False;self.config.save();suppress(self.recipient.email,'unsubscribe',self.bd)
  self.assertIsNone(process_message(m.pk));m.refresh_from_db();self.assertEqual(m.state,'cancelled')
 def test_response_draft_ownership_and_revision(self):
  sent=self.sent();incoming,_=ingest_reply(sent.pk,'reply-1','Hello')
  self.post(f'conversations/{self.recipient.pk}/reply-draft/',{'reply_id':str(incoming.pk),'body_html':'<p>Hello</p>'})
  self.post(f'conversations/{self.recipient.pk}/reply-draft/',{'reply_id':str(incoming.pk),'body_html':'<p>Overwrite</p>'},400)
  self.post(f'conversations/{self.recipient.pk}/reply-draft/',{'reply_id':str(incoming.pk),'body_html':'<p>Edited</p>','expected_revision':1})
  d=EmailDraft.objects.get(in_reply_to=incoming);self.assertEqual((d.revision,d.status),(2,'draft'))
 def test_recurring_runs_only_new_qualified_audience_no_paid_calls_or_sends(self):
  c=Campaign.objects.create(owner=self.bd,name='Daily engineering',kind='active_hiring',status='active',frequency='daily',next_run_at=timezone.now())
  # First eligible contact is already enrolled: it must not be selected again in a new campaign.
  with patch('crm.email_ai.generate',side_effect=AssertionError('No automatic AI')):
   r=tick_campaign(c.pk)
  self.assertEqual(r['added'],0)
  contact=Contact.objects.create(company=self.company,name='New decision maker',title='CTO',email='new@functional.example',decision_maker_confirmed=True,email_verification_status='mock_verified')
  c.refresh_from_db();c.next_run_at=timezone.now();c.save()
  r=tick_campaign(c.pk);self.assertEqual(r['added'],1)
  c.refresh_from_db();self.assertGreater(c.next_run_at,timezone.now()+timedelta(hours=23));self.assertEqual(len(c.run_history),2)
  self.assertIsNone(tick_campaign(c.pk));self.assertEqual(CampaignRecipient.objects.filter(campaign=c).count(),1)
  c.next_run_at=timezone.now();c.save();tick_campaign(c.pk)
  self.assertEqual(CampaignRecipient.objects.filter(campaign=c).count(),1)
  self.assertFalse(OutboundMessage.objects.exists())
 def test_campaign_template_only_creates_unapproved_draft_pause_resume_and_restart(self):
  template=EmailTemplate.objects.create(owner=self.bd,name='Reviewed reusable copy',subject='Hello {{first_name}}',body_html='<p>Hello {{first_name}}</p>')
  contact=Contact.objects.create(company=self.company,name='New',email='new@functional.example',decision_maker_confirmed=True,email_verification_status='mock_verified')
  c=Campaign.objects.create(owner=self.bd,name='Daily hiring',kind='active_hiring',frequency='daily',email_template=template)
  CampaignRecipient.objects.create(campaign=c,contact=contact,email=contact.email)
  c=change_status(c.pk,self.bd,'active');self.assertIsNotNone(c.next_run_at)
  self.config.paused=True;self.config.save();self.assertEqual(campaign_scheduler_tick(),0)
  self.config.paused=False;self.config.save();self.assertEqual(campaign_scheduler_tick(),1)
  d=EmailDraft.objects.get(recipient__campaign=c);self.assertEqual(d.status,'draft');self.assertFalse(EmailApproval.objects.exists());self.assertFalse(OutboundMessage.objects.exists())
  c=change_status(c.pk,self.bd,'paused');self.assertIsNone(c.next_run_at);self.assertIsNone(tick_campaign(c.pk))
  c=change_status(c.pk,self.bd,'active');self.assertEqual(campaign_scheduler_tick(),1)
  self.assertEqual(EmailDraft.objects.filter(recipient__campaign=c).count(),1)
 def test_monthly_schedule_retains_month_end_anchor(self):
  c=Campaign(frequency='monthly',schedule_anchor_at=datetime(2026,1,31,4,0,tzinfo=dt_timezone.utc))
  feb=campaign_next_due(c,c.schedule_anchor_at);mar=campaign_next_due(c,feb)
  self.assertEqual((feb.day,feb.month),(28,2));self.assertEqual((mar.day,mar.month),(31,3))
 def test_funding_daily_and_previous_client_monthly_require_reviewed_matching_signals(self):
  BusinessSignal.objects.create(company=self.company,evidence=self.evidence,kind='funding',summary='Funding announcement')
  funding_contact=Contact.objects.create(company=self.company,name='Funding CTO',email='funding@functional.example',decision_maker_confirmed=True,email_verification_status='mock_verified')
  funding=Campaign.objects.create(owner=self.bd,name='Daily funding',kind='funding',frequency='daily',status='active',next_run_at=timezone.now())
  self.assertEqual(tick_campaign(funding.pk)['added'],1)
  self.assertTrue(CampaignRecipient.objects.filter(campaign=funding,contact=funding_contact).exists())
  BusinessSignal.objects.create(company=self.company,evidence=self.evidence,kind='reactivation',summary='Previous client is hiring')
  previous_contact=Contact.objects.create(company=self.company,name='Previous client CTO',email='previous@functional.example',decision_maker_confirmed=True,email_verification_status='mock_verified')
  monthly=Campaign.objects.create(owner=self.bd,name='Monthly previous clients',kind='reactivation',frequency='monthly',status='active',next_run_at=timezone.now())
  self.assertEqual(tick_campaign(monthly.pk)['added'],0)
  self.company.is_previous_client=True;self.company.save()
  monthly.refresh_from_db();monthly.next_run_at=timezone.now();monthly.save()
  self.assertEqual(tick_campaign(monthly.pk)['added'],1)
  monthly.refresh_from_db();self.assertGreater(monthly.next_run_at,timezone.now()+timedelta(days=27))
  self.assertTrue(CampaignRecipient.objects.filter(campaign=monthly,contact=previous_contact).exists())
 def test_failed_campaign_run_rolls_back_audience_and_survives_restart_without_fast_retry(self):
  new=Contact.objects.create(company=self.company,name='New CTO',email='failure@functional.example',decision_maker_confirmed=True,email_verification_status='mock_verified')
  template=EmailTemplate.objects.create(owner=self.bd,name='Reusable',subject='Hello',body_html='<p>Hello</p>')
  c=Campaign.objects.create(owner=self.bd,name='Recovery',kind='active_hiring',frequency='daily',status='active',email_template=template,next_run_at=timezone.now())
  with patch('crm.email_services.generate_draft',side_effect=RuntimeError('Simulated interrupted preparation')):
   self.assertEqual(campaign_scheduler_tick(),0)
  self.assertFalse(CampaignRecipient.objects.filter(campaign=c).exists())
  self.assertFalse(EmailDraft.objects.exists());self.assertFalse(OutboundMessage.objects.exists())
  c=Campaign.objects.get(pk=c.pk)
  self.assertEqual(c.run_history[-1]['state'],'failed');self.assertGreater(c.next_run_at,timezone.now())
  self.assertEqual(campaign_scheduler_tick(),0)
 def test_missing_thread_header_cannot_send_response_and_real_gate_is_unchanged(self):
  sent=self.sent();reply,_=ingest_reply(sent.pk,'incoming-threadless','Hello')
  reply.rfc_message_id='';reply.save()
  d=response_draft(self.bd,reply.pk,'<p>Reply</p>');submit_draft(self.bd,d.pk,1);decide(self.bd,d.pk,1,'approved')
  with self.assertRaises(ValidationError):queue_draft(self.bd,d.pk,self.account.pk,1)
  reply.rfc_message_id='<restored@functional.example>';reply.save()
  self.account.provider='gmail';self.account.email='sheba@enterrecruitment.com';self.account.save()
  with self.assertRaises(ValidationError):queue_draft(self.bd,d.pk,self.account.pk,1)
  self.assertFalse(OutboundMessage.objects.filter(draft=d).exists())
 def test_email_status_filters_match_the_delivery_lifecycle(self):
  d,_=generate_draft(self.bd,self.recipient.pk)
  self.assertEqual(self.client.get('/api/v1/email-drafts/?status=drafts').data['count'],1)
  self.assertEqual(self.client.get('/api/v1/email-drafts/?status=pending').data['count'],0)
  submit_draft(self.bd,d.pk,1)
  self.assertEqual(self.client.get('/api/v1/email-drafts/?status=pending').data['count'],1)
  decide(self.bd,d.pk,1,'approved')
  self.assertEqual(self.client.get('/api/v1/email-drafts/?status=approved').data['count'],1)
  m,_=queue_draft(self.bd,d.pk,self.account.pk,1);process_message(m.pk)
  self.assertEqual(self.client.get('/api/v1/email-drafts/?status=sent').data['count'],1)
  self.assertEqual(self.client.get('/api/v1/email-drafts/?status=approved').data['count'],0)
 def test_local_only_worker_never_polls_or_dispatches_real_accounts(self):
  from crm.delivery import scheduler_tick
  from django.core.management import call_command
  gmail=EmailAccount.objects.create(owner=self.bd,email='sheba@enterrecruitment.com',display_name='ENTER',provider='gmail')
  sent=self.sent()
  OutboundMessage.objects.filter(pk=sent.pk).update(account=gmail,simulated=False,state='queued')
  DiscoverySchedule.objects.create(owner=self.bd,enabled=True,next_run_at=timezone.now())
  with patch('crm.delivery.sync_account') as sync,patch('crm.management.commands.run_discovery_scheduler.tick_schedule',side_effect=AssertionError('No discovery calls')),patch('crm.delivery.process_message') as dispatch,patch('crm.mail_providers.RealGmail.send',side_effect=AssertionError('No Gmail sends')):
   call_command('run_discovery_scheduler',local_only=True)
   for call in sync.call_args_list:self.assertEqual(call.args[0].provider,'mock')
   dispatch.assert_not_called()
 def test_editing_active_frequency_recalculates_next_due_without_changing_audience(self):
  self.campaign.frequency='daily';self.campaign.last_run_at=timezone.now();self.campaign.next_run_at=timezone.now()+timedelta(days=1);self.campaign.save()
  r=self.client.patch(f'/api/v1/campaigns/{self.campaign.pk}/',{'frequency':'monthly'},format='json')
  self.assertEqual(r.status_code,200,r.data)
  self.campaign.refresh_from_db();self.assertGreater(self.campaign.next_run_at,timezone.now()+timedelta(days=27))
  self.assertEqual(self.campaign.recipients.count(),1)
  self.assertEqual(self.campaign.status,'active');self.assertFalse(OutboundMessage.objects.exists())
 def test_combined_outreach_settings_preserve_approved_email_and_limits(self):
  draft,_=generate_draft(self.bd,self.recipient.pk)
  submit_draft(self.bd,draft.pk,1);decide(self.bd,draft.pk,1,'approved')
  draft.refresh_from_db();snapshot=EmailApproval.objects.get(draft=draft).content_snapshot.copy()
  before=(draft.subject,draft.body_html,draft.revision,draft.status)
  response=self.client.patch(f'/api/v1/campaigns/{self.campaign.pk}/',{'name':self.campaign.name,'frequency':'daily','follow_up_days':[4,7],'email_template':None},format='json')
  self.assertEqual(response.status_code,200,response.data)
  draft.refresh_from_db();self.assertEqual((draft.subject,draft.body_html,draft.revision,draft.status),before)
  self.assertEqual(EmailApproval.objects.get(draft=draft).content_snapshot,snapshot)
  self.assertFalse(OutboundMessage.objects.exists())
  self.assertEqual(response.data['follow_up_days'],[4,7]);self.assertIsNotNone(response.data['next_run_at'])
  invalid=self.client.patch(f'/api/v1/campaigns/{self.campaign.pk}/',{'follow_up_days':[4,4]},format='json')
  self.assertEqual(invalid.status_code,400)
  other=APIClient();other.force_authenticate(self.other)
  self.assertEqual(other.patch(f'/api/v1/campaigns/{self.campaign.pk}/',{'frequency':'monthly'},format='json').status_code,404)
 def test_combined_outreach_type_filters_are_scoped_and_accurate(self):
  draft,_=generate_draft(self.bd,self.recipient.pk)
  url='/api/v1/email-drafts/?outreach_type='
  self.assertEqual(self.client.get(url+'once').data['count'],1)
  self.assertEqual(self.client.get(url+'daily_hiring').data['count'],0)
  self.campaign.frequency='daily';self.campaign.save()
  self.assertEqual(self.client.get(url+'daily_hiring').data['count'],1)
  self.assertEqual(self.client.get(url+'daily_funding').data['count'],0)
  self.campaign.frequency='monthly';self.campaign.kind='reactivation';self.campaign.save()
  self.assertEqual(self.client.get(url+'monthly_previous').data['count'],1)
  self.assertEqual(self.client.get(url+'unsupported').status_code,400)
  other=APIClient();other.force_authenticate(self.other)
  self.assertEqual(other.get(url+'monthly_previous').data['count'],0)
 def test_manual_composer_is_unapproved_provider_free_and_preserves_existing(self):
  with patch('crm.email_ai.generate',side_effect=AssertionError('Manual writing must not call AI')):
   result=self.post('email-drafts/manual/',{'recipient_id':str(self.recipient.pk),'subject':'Manual introduction','body_html':'<p>Hello Jamie.</p>'})
  draft=EmailDraft.objects.get(pk=result['draft']['id'])
  self.assertTrue(result['created']);self.assertEqual((draft.provider,draft.status,draft.revision),('manual','draft',1))
  self.assertFalse(EmailApproval.objects.exists());self.assertFalse(OutboundMessage.objects.exists())
  with self.assertRaises(ValidationError):queue_draft(self.bd,draft.pk,self.account.pk,1)
  submit_draft(self.bd,draft.pk,1);decide(self.bd,draft.pk,1,'approved')
  before=(draft.subject,draft.body_html)
  result=self.post('email-drafts/manual/',{'recipient_id':str(self.recipient.pk),'subject':'Must not replace','body_html':'<p>Unwanted replacement.</p>'})
  draft.refresh_from_db();self.assertFalse(result['created']);self.assertEqual((draft.subject,draft.body_html),before)
  self.assertEqual((draft.status,draft.revision),('approved',1));self.assertEqual(EmailApproval.objects.count(),1)
  self.client.force_authenticate(self.other)
  self.post('email-drafts/manual/',{'recipient_id':str(self.recipient.pk),'subject':'Denied','body_html':'<p>No.</p>'},404)
 def test_manual_composer_validation_and_real_contact_filter(self):
  self.post('email-drafts/manual/',{'recipient_id':str(self.recipient.pk),'subject':'','body_html':'<p>Hello.</p>'},400)
  self.contact.email_verification_status='invalid';self.contact.save()
  self.post('email-drafts/manual/',{'recipient_id':str(self.recipient.pk),'subject':'Invalid contact','body_html':'<p>Hello.</p>'},400)
  self.assertFalse(EmailDraft.objects.exists())
  real=self.client.get('/api/v1/email-drafts/recipients/?data=real').data
  self.assertEqual(real['count'],0)
  mock=self.client.get('/api/v1/email-drafts/recipients/?data=mock').data
  self.assertEqual(mock['count'],1)
 def test_archived_template_is_unavailable_without_changing_approved_email(self):
  template=EmailTemplate.objects.create(owner=self.bd,name='Retired test template',subject='Hello {{first_name}}',body_html='<p>Hello {{first_name}}</p>')
  active=EmailTemplate.objects.create(owner=self.bd,name='Current template',subject='Introduction',body_html='<p>Hello</p>')
  draft,_=generate_draft(self.bd,self.recipient.pk,template.pk)
  submit_draft(self.bd,draft.pk,1);decide(self.bd,draft.pk,1,'approved')
  snapshot=EmailApproval.objects.get().content_snapshot
  draft.refresh_from_db()
  content=(draft.subject,draft.body_html,draft.template_id,draft.revision,draft.status)
  template.is_archived=True;template.save(update_fields=['is_archived'])
  ids=[r['id'] for r in self.client.get('/api/v1/email-templates/').data['results']]
  self.assertNotIn(str(template.pk),ids);self.assertIn(str(active.pk),ids)
  self.assertEqual(self.client.get(f'/api/v1/email-templates/{template.pk}/').status_code,404)
  self.post('email-drafts/generate/',{'recipients':[str(self.recipient.pk)],'template_id':str(template.pk)},404)
  self.post('email-drafts/preview/',{'recipient_id':str(self.recipient.pk),'template_id':str(template.pk)},404)
  r=self.client.patch(f'/api/v1/campaigns/{self.campaign.pk}/',{'email_template':str(template.pk)},format='json')
  self.assertEqual(r.status_code,400)
  draft.refresh_from_db();self.assertEqual((draft.subject,draft.body_html,draft.template_id,draft.revision,draft.status),content)
  self.assertEqual(EmailApproval.objects.get().content_snapshot,snapshot)
  self.assertEqual(self.client.get(f'/api/v1/email-drafts/{draft.pk}/').status_code,200)
  self.assertFalse(OutboundMessage.objects.exists())
 def test_approved_manager_templates_save_and_merge_without_provider_calls(self):
  import json
  from pathlib import Path
  from django.conf import settings
  definitions=json.loads((Path(settings.BASE_DIR).parent/'docs/manager-templates/approved-templates.json').read_text())
  self.assertEqual(len(definitions),2)
  existing,_=generate_draft(self.bd,self.recipient.pk)
  submit_draft(self.bd,existing.pk,1);decide(self.bd,existing.pk,1,'approved')
  before=list(EmailDraft.objects.values());approvals=list(EmailApproval.objects.values())
  self.config.paused=True;self.config.save()
  with patch('crm.email_ai.generate',side_effect=AssertionError('Templates require no AI call')):
   for definition in definitions:
    template=self.post('email-templates/',definition,201)
    preview=self.post('email-drafts/preview/',{'recipient_id':str(self.recipient.pk),'template_id':template['id']})
    self.assertIn('Hey Jamie,',preview['body_html'])
    self.assertNotIn('{{',preview['subject']+preview['body_html'])
    self.assertEqual(preview['cta_url'],definition['cta_url'])
    self.assertEqual(preview['preview_html'].count(definition['cta_url']),1)
    self.assertNotIn('Find a time to connect',preview['preview_html'])
    self.assertNotIn("Let's Connect",preview['preview_html'])
    self.assertIn('Dikshita Verma',preview['body_html'])
    self.assertEqual(template['body_html'],definition['body_html'])
  self.assertEqual(list(EmailDraft.objects.values()),before)
  self.assertEqual(list(EmailApproval.objects.values()),approvals)
  self.assertFalse(OutboundMessage.objects.exists())
  self.config.refresh_from_db();self.assertTrue(self.config.paused)
 def test_apply_template_creates_unapproved_revision_without_paid_ai(self):
  original,_=generate_draft(self.bd,self.recipient.pk)
  submit_draft(self.bd,original.pk,1);decide(self.bd,original.pk,1,'approved')
  approval=EmailApproval.objects.get();snapshot=approval.content_snapshot
  template=EmailTemplate.objects.create(owner=self.bd,name='Manager funding template',subject='Hello {{company_name}}',body_html='<p>Hey {{first_name}},</p><p>Manager-approved wording.</p>',cta_label='Explore ENTER',cta_url='https://enter.careers/')
  self.config.paused=True;self.config.save()
  with override_settings(AI_PROVIDER='gemini',GEMINI_USAGE_APPROVED=False),patch('crm.email_ai.generate',side_effect=AssertionError('Applying a template cannot call AI')):
   self.post(f'email-drafts/{original.pk}/regenerate/',{'expected_revision':1,'template_id':str(template.pk),'context':{},'confirm_ai_usage':False})
  original.refresh_from_db()
  self.assertEqual((original.status,original.revision,original.provider),('draft',2,'template'))
  self.assertEqual(original.subject,'Hello Fictional Functional Labs')
  self.assertIn('Hey Jamie,',original.body_html)
  self.assertEqual(original.cta_url,'https://enter.careers/')
  approval.refresh_from_db();self.assertEqual(approval.content_snapshot,snapshot)
  self.assertEqual(EmailApproval.objects.count(),1)
  self.assertFalse(OutboundMessage.objects.exists())
  self.post(f'email-drafts/{original.pk}/decision/',{'expected_revision':2,'decision':'approved'},400)
  self.post(f'email-drafts/{original.pk}/regenerate/',{'expected_revision':1,'template_id':str(template.pk)},400)
  self.config.refresh_from_db();self.assertTrue(self.config.paused)
