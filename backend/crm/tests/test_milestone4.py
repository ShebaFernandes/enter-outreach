from datetime import timedelta
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.db import transaction,IntegrityError,close_old_connections
from django.test import TestCase,TransactionTestCase,override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.exceptions import ValidationError
from crm.models import (Company,Contact,Lead,Campaign,CampaignRecipient,EmailAccount,EmailDraft,EmailApproval,
                        DeliverySettings,OutboundMessage,InboxReply,Suppression,Notification)
from crm.email_services import generate_draft,decide,edit_draft,submit_draft
from crm.delivery import (queue_draft,process_message,reconcile_message,suppress,ingest_reply,scheduler_tick,
                         global_settings,unsubscribe_token,correct_classification,mime_bytes)
from crm.mail_providers import encrypt_tokens,decrypt_tokens,MockEmailVerifier,RealEmailVerifier
from crm.reply_ai import mock_classify

class DeliveryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.bd=get_user_model().objects.create_user('mail-bd')
        cls.other=get_user_model().objects.create_user('mail-other')
        cls.admin=get_user_model().objects.create_user('mail-admin',role='admin')
        cls.company=Company.objects.create(owner=cls.bd,name='Fictional Mail Labs',domain='mail-labs.example')
        cls.contact=Contact.objects.create(company=cls.company,name='Jamie CTO',title='CTO',email='jamie@mail-labs.example',email_verification_status='mock_verified')
        cls.campaign=Campaign.objects.create(owner=cls.bd,name='Mail demo',kind='newsletter',status='active',follow_up_days=[4,7,14])
        cls.recipient=CampaignRecipient.objects.create(campaign=cls.campaign,contact=cls.contact,email=cls.contact.email)
        cls.account=EmailAccount.objects.create(owner=cls.bd,email='bd@enter.example',display_name='ENTER BD',encrypted_tokens=encrypt_tokens({'refresh_token':'fictional-token'}))
    def setUp(self):
        self.client=APIClient();self.client.force_authenticate(self.bd)
        config=global_settings();config.paused=False;config.save()
    def approved(self,recipient=None):
        draft,_=generate_draft(self.bd,(recipient or self.recipient).pk)
        if draft.status=='draft':submit_draft(self.bd,draft.pk,draft.revision)
        return decide(self.bd,draft.pk,draft.revision,'approved')
    def queued(self,outcome='success'):
        draft=self.approved();message,_=queue_draft(self.bd,draft.pk,self.account.pk,draft.revision,outcome)
        return message
    def sent(self):
        message=self.queued();process_message(message.pk);message.refresh_from_db();self.assertEqual(message.state,'sent',message.last_error);return message
    def test_mail_merge_uses_only_authorised_stored_email_history(self):
        message=self.sent()
        from crm.email_services import build_context
        context=build_context(self.recipient,self.bd,{})
        self.assertEqual(context['previous_interaction_source'],'Stored email history')
        self.assertIn(message.approved_content['subject'],context['variables']['previous_interaction'])
        self.assertEqual(build_context(self.recipient,self.other,{})['variables']['previous_interaction'],'')
        explicit=build_context(self.recipient,self.bd,{'previous_interaction':'Discussed hiring priorities'})
        self.assertEqual(explicit['variables']['previous_interaction'],'Discussed hiring priorities')
        self.assertEqual(explicit['previous_interaction_source'],'User-provided context')
    def test_real_company_context_excludes_simulated_history(self):
        self.sent()
        from crm.email_services import build_context
        self.company.domain='real-company.test';self.company.save()
        self.assertEqual(build_context(self.recipient,self.bd,{})['variables']['previous_interaction'],'')
    @override_settings(EMAIL_SEND_ENABLED=True,REAL_EMAIL_SENDING_APPROVED=True,GMAIL_LIVE_CONNECTION_APPROVED=True,OUTREACH_SENDER_EMAIL='sheba@enterrecruitment.com')
    def test_unapproved_mailbox_cannot_queue_real_delivery(self):
        draft=self.approved()
        self.account.provider='gmail';self.account.email='personal@gmail.com';self.account.save()
        with self.assertRaisesMessage(ValidationError,'Sender mailbox is not the configured approved ENTER account'):
            queue_draft(self.bd,draft.pk,self.account.pk,draft.revision)
        self.assertFalse(OutboundMessage.objects.exists())
    def test_encrypted_tokens_not_exposed_in_api(self):
        self.assertNotIn('fictional-token',self.account.encrypted_tokens)
        self.assertEqual(decrypt_tokens(self.account.encrypted_tokens)['refresh_token'],'fictional-token')
        response=self.client.get('/api/v1/email-accounts/')
        self.assertNotIn('encrypted_tokens',str(response.data));self.assertNotIn('fictional-token',str(response.data))
    def test_mock_connection_only_and_owner_scope(self):
        r=self.client.post('/api/v1/email-accounts/connect-mock/',{'email':'test@gmail.com','display_name':'Test'},format='json');self.assertEqual(r.status_code,400)
        r=self.client.post('/api/v1/email-accounts/connect-mock/',{'email':'new@enter.example','display_name':'Fictional BD'},format='json');self.assertEqual(r.status_code,200,r.data)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(f'/api/v1/email-accounts/{self.account.pk}/').status_code,404)
        self.assertEqual(self.client.get('/api/v1/email-accounts/').data['count'],0)
    def test_live_oauth_and_real_provider_disabled(self):
        with patch('google_auth_oauthlib.flow.Flow.from_client_config',side_effect=AssertionError('No live consent')):
            self.assertEqual(self.client.post('/api/v1/email-accounts/oauth/start/',{},format='json').status_code,403)
        self.assertFalse(settings.GMAIL_LIVE_CONNECTION_APPROVED);self.assertFalse(settings.REAL_EMAIL_SENDING_APPROVED)
    def test_queue_requires_approval_and_verification(self):
        draft,_=generate_draft(self.bd,self.recipient.pk)
        with self.assertRaises(ValidationError):queue_draft(self.bd,draft.pk,self.account.pk,1)
        submit_draft(self.bd,draft.pk,1)
        decide(self.bd,draft.pk,1,'approved')
        Contact.objects.filter(pk=self.contact.pk).update(email_verification_status='unverified')
        with self.assertRaises(ValidationError):queue_draft(self.bd,draft.pk,self.account.pk,1)
        self.assertEqual(OutboundMessage.objects.count(),0)
        self.assertEqual(self.client.post(f'/api/v1/contacts/{self.contact.pk}/verify-email/',{},format='json').data['status'],'mock_verified')
        self.assertEqual(queue_draft(self.bd,draft.pk,self.account.pk,1)[0].state,'queued')
    def test_mock_send_ids_history_followups_and_no_network(self):
        with patch('crm.mail_providers.RealGmail.send',side_effect=AssertionError('Real send prohibited')):
            message=self.sent()
        self.assertTrue(message.simulated);self.assertTrue(message.provider_message_id.startswith('mock-msg-'));self.assertTrue(message.provider_thread_id.startswith('mock-thread-'))
        self.assertEqual(message.attempts,1);self.assertIn('sent',str(message.attempt_log))
        followups=OutboundMessage.objects.filter(draft__recipient=self.recipient,draft__step__gt=0).order_by('draft__step')
        self.assertEqual(followups.count(),3)
        self.assertEqual([round((m.due_at-message.sent_at).total_seconds()/86400) for m in followups],[4,7,14])
        self.assertTrue(all(m.state=='awaiting_approval' for m in followups))
    def test_duplicate_queue_and_dispatch_do_not_resend(self):
        message=self.sent();draft=message.draft
        duplicate,created=queue_draft(self.bd,draft.pk,self.account.pk,1)
        self.assertFalse(created);self.assertEqual(duplicate.pk,message.pk)
        self.assertIsNone(process_message(message.pk));message.refresh_from_db();self.assertEqual(message.attempts,1)
    def test_paused_global_and_campaign_hold_queue(self):
        message=self.queued();config=global_settings();config.paused=True;config.save()
        self.assertIsNone(process_message(message.pk));message.refresh_from_db();self.assertEqual(message.attempts,0)
        config.paused=False;config.save();Campaign.objects.filter(pk=self.campaign.pk).update(status='paused')
        self.assertIsNone(process_message(message.pk));message.refresh_from_db();self.assertEqual(message.attempts,0)
    def test_bd_can_pause_but_only_admin_can_resume(self):
        self.assertEqual(self.client.patch('/api/v1/delivery-settings/',{'paused':True},format='json').status_code,200)
        self.assertEqual(self.client.patch('/api/v1/delivery-settings/',{'paused':False},format='json').status_code,403)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.patch('/api/v1/delivery-settings/',{'paused':False,'daily_limit':50},format='json').status_code,200)
    def test_edit_queued_content_invalidates_queue_approval(self):
        message=self.queued();draft=edit_draft(self.bd,message.draft_id,1,{'subject':'Changed before send'})
        message.refresh_from_db();self.assertEqual(message.state,'awaiting_approval');self.assertIsNone(process_message(message.pk))
        submit_draft(self.bd,draft.pk,draft.revision)
        decide(self.bd,draft.pk,draft.revision,'approved')
        message,created=queue_draft(self.bd,draft.pk,self.account.pk,2)
        self.assertTrue(created);self.assertEqual(message.approved_revision,2)
    def test_sent_content_is_immutable_and_history_is_preserved(self):
        message=self.sent()
        with self.assertRaises(ValidationError):edit_draft(self.bd,message.draft_id,1,{'subject':'Should not alter sent copy'})
        self.assertEqual(message.approved_content['subject'],message.draft.subject)
    def test_snapshot_tampering_and_stale_revision_blocked(self):
        draft=self.approved()
        with self.assertRaises(ValidationError):queue_draft(self.bd,draft.pk,self.account.pk,99)
        EmailDraft.objects.filter(pk=draft.pk).update(subject='Unreviewed DB content')
        with self.assertRaises(ValidationError):queue_draft(self.bd,draft.pk,self.account.pk,1)
    def test_daily_account_and_global_limits(self):
        message=self.sent();EmailAccount.objects.filter(pk=self.account.pk).update(daily_limit=1)
        contact=Contact.objects.create(company=self.company,name='Second',email='second@mail-labs.example',email_verification_status='mock_verified')
        recipient=CampaignRecipient.objects.create(campaign=self.campaign,contact=contact,email=contact.email)
        draft=self.approved(recipient);second,_=queue_draft(self.bd,draft.pk,self.account.pk,1)
        self.assertIsNone(process_message(second.pk));second.refresh_from_db();self.assertEqual(second.state,'queued');self.assertIn('limit',second.last_error)
        EmailAccount.objects.filter(pk=self.account.pk).update(daily_limit=20)
        config=global_settings();config.daily_limit=1;config.save()
        second.due_at=timezone.now();second.save();self.assertIsNone(process_message(second.pk))
    def test_cross_campaign_cooldown(self):
        self.sent()
        campaign=Campaign.objects.create(owner=self.bd,name='Another campaign',kind='newsletter',status='active')
        recipient=CampaignRecipient.objects.create(campaign=campaign,contact=self.contact,email=self.contact.email)
        draft=self.approved(recipient);second,_=queue_draft(self.bd,draft.pk,self.account.pk,1)
        self.assertIsNone(process_message(second.pk));second.refresh_from_db();self.assertIn('cooldown',second.last_error)
    def test_transient_retry_only_after_confirmed_rejection(self):
        message=self.queued('transient_once');process_message(message.pk);message.refresh_from_db()
        self.assertEqual(message.state,'retry');self.assertEqual(message.attempts,1)
        self.assertIsNone(process_message(message.pk))
        message.due_at=timezone.now()-timedelta(seconds=1);message.save();process_message(message.pk);message.refresh_from_db()
        self.assertEqual(message.state,'sent');self.assertEqual(message.attempts,2)
    def test_ambiguous_result_never_retries_and_reconciles(self):
        message=self.queued('ambiguous');process_message(message.pk);message.refresh_from_db();self.assertEqual(message.state,'ambiguous')
        self.assertIsNone(process_message(message.pk));self.assertEqual(EmailDraft.objects.filter(step__gt=0).count(),0)
        reconciled=reconcile_message(self.bd,message.pk)
        self.assertEqual(reconciled.state,'sent');self.assertEqual(reconciled.attempts,1);self.assertEqual(EmailDraft.objects.filter(step__gt=0).count(),3)
    def test_unknown_exception_is_quarantined_and_crash_recovery(self):
        message=self.queued()
        with patch('crm.mail_providers.MockGmail.send',side_effect=TimeoutError('Unknown transport result')):process_message(message.pk)
        message.refresh_from_db();self.assertEqual(message.state,'ambiguous')
        message.state='sending';message.claimed_at=timezone.now()-timedelta(minutes=10);message.save()
        scheduler_tick();message.refresh_from_db();self.assertEqual(message.state,'ambiguous');self.assertEqual(message.attempts,1)
    def test_permanent_failure_stays_failed(self):
        message=self.queued('permanent_failure');process_message(message.pk);message.refresh_from_db();self.assertEqual(message.state,'failed')
        self.assertIsNone(process_message(message.pk))
        with self.assertRaises(ValidationError):queue_draft(self.bd,message.draft_id,self.account.pk,1)
    def test_followups_require_approval_and_due_date(self):
        message=self.sent();followup=OutboundMessage.objects.filter(draft__step=1).get()
        followup.due_at=timezone.now()-timedelta(days=1);followup.save()
        self.assertIsNone(process_message(followup.pk))
        decide(self.bd,followup.draft_id,1,'approved');queue_draft(self.bd,followup.draft_id,self.account.pk,1)
        self.assertIsNone(process_message(followup.pk)) # 24-hour spacing prevents a catch-up burst.
        OutboundMessage.objects.filter(pk=message.pk).update(sent_at=timezone.now()-timedelta(days=5))
        OutboundMessage.objects.filter(pk=followup.pk).update(due_at=timezone.now()-timedelta(seconds=1))
        process_message(followup.pk);followup.refresh_from_db();self.assertEqual(followup.state,'sent')
        self.assertEqual(OutboundMessage.objects.filter(draft__step__gt=0).count(),3)
    def test_reply_cancels_followups_notifies_and_dedupes(self):
        message=self.sent();reply,created=ingest_reply(message.pk,'mock-reply-1','Interested, please share details.')
        self.assertTrue(created);self.assertEqual(reply.category,'interested')
        self.assertEqual(OutboundMessage.objects.filter(draft__step__gt=0,state='cancelled').count(),3)
        self.assertEqual(EmailDraft.objects.filter(step__gt=0,status='cancelled').count(),3)
        self.assertEqual(Notification.objects.get().owner,self.bd)
        self.assertFalse(ingest_reply(message.pk,'mock-reply-1','Different repeated payload')[1]);self.assertEqual(Notification.objects.count(),1)
    def test_unsubscribe_and_permanent_bounce_suppress_all_pending(self):
        message=self.sent();reply,_=ingest_reply(message.pk,'mock-unsub','Please unsubscribe me.')
        self.assertEqual(reply.category,'unsubscribe');self.assertTrue(Suppression.objects.filter(email=self.contact.email).exists())
        self.assertEqual(OutboundMessage.objects.filter(state='awaiting_approval').count(),0)
        ingest_reply(message.pk,'mock-bounce','Mailbox does not exist',event_kind='permanent_bounce')
        self.assertEqual(Suppression.objects.get().reason,'permanent_bounce')
    def test_ooo_and_later_also_cancel_followups(self):
        message=self.sent();reply,_=ingest_reply(message.pk,'mock-ooo','Automatic reply: out of office')
        self.assertEqual(reply.category,'out_of_office');self.assertFalse(OutboundMessage.objects.filter(draft__step__gt=0,state='awaiting_approval').exists())
    def test_manual_correction_preserves_history_never_unsuppresses(self):
        message=self.sent();reply,_=ingest_reply(message.pk,'mock-unsub','Unsubscribe')
        corrected=correct_classification(self.bd,reply.pk,'interested','Reviewed manually')
        self.assertEqual(corrected.classification_source,'manual');self.assertEqual(len(corrected.classification_history),1)
        self.assertTrue(Suppression.objects.exists());self.assertFalse(OutboundMessage.objects.filter(draft__step__gt=0,state='queued').exists())
    def test_classifier_all_eight_categories(self):
        examples={'interested':'Interested in learning more','not_interested':'Not interested, thank you','meeting_requested':'Please schedule a call','hiring_requirement_shared':'We are hiring a Python engineer','follow_up_later':'Please contact me next month','out_of_office':'I am out of office','unsubscribe':'Please remove my email','unclear':'Thanks for your note'}
        for category,text in examples.items():self.assertEqual(mock_classify(text)['category'],category)
    def test_public_unsubscribe_requires_signed_link_get_does_not_mutate(self):
        message=self.sent();client=APIClient(enforce_csrf_checks=True)
        url='/api/v1/unsubscribe/'+unsubscribe_token(message)+'/'
        self.assertEqual(client.get(url).status_code,200);self.assertFalse(Suppression.objects.exists())
        self.assertEqual(client.post(url,{},format='json').status_code,200);self.assertTrue(Suppression.objects.exists())
        self.assertEqual(client.post('/api/v1/unsubscribe/tampered/',{}).status_code,400)
    def test_manual_followup_cancel_and_disconnect(self):
        self.sent();followup=OutboundMessage.objects.filter(draft__step=1).get()
        self.assertEqual(self.client.post(f'/api/v1/messages/{followup.pk}/cancel/',{},format='json').status_code,200)
        followup.refresh_from_db();self.assertEqual(followup.state,'cancelled')
        self.assertEqual(self.client.post(f'/api/v1/email-accounts/{self.account.pk}/disconnect/',{},format='json').status_code,200)
        self.account.refresh_from_db();self.assertFalse(self.account.connected);self.assertEqual(self.account.encrypted_tokens,'')
    def test_conversation_meeting_conversion_and_metrics(self):
        message=self.sent();ingest_reply(message.pk,'mock-meeting','Please schedule a meeting')
        r=self.client.post(f'/api/v1/conversations/{self.recipient.pk}/status/',{'meeting_status':'scheduled','meeting_at':(timezone.now()+timedelta(days=2)).isoformat(),'conversion_status':'converted'},format='json')
        self.assertEqual(r.status_code,200,r.data)
        metrics=self.client.get('/api/v1/dashboard/').data
        self.assertEqual(metrics['emails_sent'],1);self.assertEqual(metrics['replies'],1);self.assertEqual(metrics['interested'],1);self.assertEqual(metrics['meetings'],1);self.assertEqual(metrics['conversions'],1)
        self.assertEqual(metrics['activity']['simulated']['emails_sent'],1);self.assertEqual(metrics['activity']['real']['emails_sent'],0)
        detail=self.client.get(f'/api/v1/conversations/{self.recipient.pk}/')
        self.assertEqual(detail.status_code,200,detail.data);self.assertEqual(len(detail.data['messages']),4);self.assertEqual(len(detail.data['replies']),1)
    def test_ownership_isolation_all_new_endpoints(self):
        message=self.sent();reply,_=ingest_reply(message.pk,'mock-private','Interested')
        self.client.force_authenticate(self.other)
        for route in ['email-accounts','messages','conversations','replies','notifications','suppressions']:
            self.assertEqual(self.client.get('/api/v1/'+route+'/').data['count'],0)
        for route,pk in [('messages',message.pk),('replies',reply.pk),('conversations',self.recipient.pk)]:self.assertEqual(self.client.get(f'/api/v1/{route}/{pk}/').status_code,404)
        self.assertEqual(self.client.post(f'/api/v1/messages/{message.pk}/reconcile/',{}).status_code,404)
    def test_scope_after_company_reassignment(self):
        from crm.services import assign
        message=self.sent();lead=Lead.objects.create(company=self.company,owner=self.bd,contact=self.contact)
        assign(lead,self.admin,self.other)
        self.assertEqual(self.client.get(f'/api/v1/messages/{message.pk}/').status_code,404)
        self.assertEqual(self.client.get('/api/v1/conversations/').data['count'],0)
    def test_csrf_and_anonymous_mutations_denied(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.post('/api/v1/messages/process-mock/',{}).status_code,403)
        client=APIClient(enforce_csrf_checks=True);client.force_login(self.bd)
        self.assertEqual(client.patch('/api/v1/delivery-settings/',{'paused':True},format='json').status_code,403)
    def test_suppression_before_queue_prevents_send(self):
        draft=self.approved();suppress(self.contact.email,'manual',self.bd)
        with self.assertRaises(ValidationError):queue_draft(self.bd,draft.pk,self.account.pk,1)
    def test_mock_verifier_is_not_real_verification(self):
        self.assertEqual(MockEmailVerifier().verify('real@company.com')['status'],'unknown')
        with self.assertRaises(ValidationError):RealEmailVerifier().verify('real@company.com')
    def test_offline_dns_checks_never_modify_or_query_dns(self):
        import base64
        r=self.client.post('/api/v1/deliverability/check/',{'spf':'v=spf1 include:_spf.google.com ~all','dkim':'v=DKIM1; k=rsa; p='+base64.b64encode(b'x'*40).decode(),'dmarc':'v=DMARC1; p=none; rua=mailto:reports@example.com'},format='json')
        self.assertEqual(r.status_code,200,r.data);self.assertFalse(r.data['dns_queried']);self.assertTrue(all(item['ok'] for item in r.data['checks']))
    def test_mime_unsubscribe_and_stable_message_id(self):
        message=self.queued();wire=mime_bytes(message)
        self.assertIn(message.rfc_message_id.encode(),wire);self.assertIn(b'List-Unsubscribe:',wire);self.assertIn(b'List-Unsubscribe-Post:',wire)
    def test_worker_scope_processes_only_owned_mock_queue(self):
        message=self.queued();self.client.force_authenticate(self.other)
        self.assertEqual(self.client.post('/api/v1/messages/process-mock/',{},format='json').data['processed'],0)
        message.refresh_from_db();self.assertEqual(message.attempts,0)

    def test_pause_or_suppression_between_claim_and_dispatch_prevents_submission(self):
        from crm.delivery import claim
        message=self.queued()
        def claim_then_pause(pk):
            result=claim(pk)
            config=global_settings();config.paused=True;config.save()
            return result
        with patch('crm.delivery.claim',side_effect=claim_then_pause),patch('crm.mail_providers.MockGmail.send') as send:
            self.assertIsNone(process_message(message.pk));send.assert_not_called()
        message.refresh_from_db();self.assertEqual(message.state,'queued');self.assertEqual(message.attempts,0)
        config=global_settings();config.paused=False;config.save()
        def claim_then_suppress(pk):
            result=claim(pk);suppress(self.contact.email,'manual',self.bd);return result
        with patch('crm.delivery.claim',side_effect=claim_then_suppress),patch('crm.mail_providers.MockGmail.send') as send:
            self.assertIsNone(process_message(message.pk));send.assert_not_called()
        message.refresh_from_db();self.assertEqual(message.state,'cancelled')
    def test_wrong_encryption_key_fails_closed(self):
        from cryptography.fernet import Fernet
        with override_settings(OUTREACH_TOKEN_ENCRYPTION_KEY=Fernet.generate_key().decode()):
            with self.assertRaises(ValidationError):decrypt_tokens(self.account.encrypted_tokens)
    def test_provider_thread_reply_is_saved_once_and_mismatch_rejected(self):
        from crm.delivery import sync_account
        message=self.sent()
        event={'message_id':str(message.pk),'provider_message_id':'real-shaped-reply','provider_thread_id':message.provider_thread_id,'sender':message.draft.recipient.email,'body':'Interested'}
        with patch('crm.delivery.gmail_provider') as provider:
            provider.return_value.replies.return_value=[event]
            self.assertEqual(sync_account(self.account),1)
            self.assertEqual(sync_account(self.account),0)
        with self.assertRaises(ValidationError):ingest_reply(**{**event,'provider_thread_id':'wrong'})

    def test_real_inbox_excludes_mock_and_unsent_records(self):
        message=self.sent()
        self.assertEqual(self.client.get('/api/v1/conversations/?real=true').data['count'],0)
        OutboundMessage.objects.filter(pk=message.pk).update(simulated=False)
        self.assertEqual(self.client.get('/api/v1/conversations/?real=true').data['count'],1)
        OutboundMessage.objects.filter(pk=message.pk).update(state='queued')
        self.assertEqual(self.client.get('/api/v1/conversations/?real=true').data['count'],0)

    def test_reply_sync_mock_and_notification_acknowledgement(self):
        message=self.sent();ingest_reply(message.pk,'mock-notification','Interested')
        r=self.client.post(f'/api/v1/email-accounts/{self.account.pk}/sync/',{},format='json')
        self.assertEqual(r.status_code,200,r.data);self.assertEqual(r.data['received'],0)
        notice=self.client.get('/api/v1/notifications/?unread=true').data['results'][0]
        self.assertEqual(self.client.post(f"/api/v1/notifications/{notice['id']}/read/",{},format='json').status_code,200)
        self.assertEqual(self.client.get('/api/v1/notifications/?unread=true').data['count'],0)
    def test_notification_access_removed_after_reassignment(self):
        from crm.services import assign
        message=self.sent();ingest_reply(message.pk,'mock-notification-private','Interested')
        lead=Lead.objects.create(company=self.company,owner=self.bd,contact=self.contact)
        assign(lead,self.admin,self.other)
        self.assertEqual(self.client.get('/api/v1/notifications/').data['count'],0)
    def test_generation_still_targets_initial_draft_after_followups_exist(self):
        message=self.sent();draft,created=generate_draft(self.bd,self.recipient.pk)
        self.assertFalse(created);self.assertEqual(draft.pk,message.draft_id);self.assertEqual(draft.step,0)
    def test_queue_bulk_reports_individual_validation_failures(self):
        draft=self.approved()
        contact=Contact.objects.create(company=self.company,name='Pending',email='pending@mail-labs.example',email_verification_status='mock_verified')
        recipient=CampaignRecipient.objects.create(campaign=self.campaign,contact=contact,email=contact.email)
        pending,_=generate_draft(self.bd,recipient.pk)
        result=self.client.post('/api/v1/messages/queue/',{'account_id':str(self.account.pk),'items':[{'id':str(draft.pk),'expected_revision':1},{'id':str(pending.pk),'expected_revision':1}]},format='json')
        self.assertEqual(result.status_code,200,result.data);self.assertTrue(result.data['results'][0]['queued']);self.assertIn('error',result.data['results'][1])
        self.assertEqual(OutboundMessage.objects.count(),1)
    @override_settings(GMAIL_LIVE_CONNECTION_APPROVED=True,REAL_EMAIL_SENDING_APPROVED=True,EMAIL_SEND_ENABLED=True,OUTREACH_PUBLIC_BASE_URL='https://outreach.example',ENTER_ALLOWED_EMAIL_DOMAINS=['enter.example'])
    def test_even_approved_live_mode_rejects_mock_verification(self):
        draft=self.approved();EmailAccount.objects.filter(pk=self.account.pk).update(provider='gmail')
        with patch('crm.mail_providers.RealGmail.send',side_effect=AssertionError('No real send')):
            with self.assertRaises(ValidationError):queue_draft(self.bd,draft.pk,self.account.pk,1)
    def test_oauth_state_validation_happens_before_token_exchange(self):
        with override_settings(GMAIL_LIVE_CONNECTION_APPROVED=True):
            with patch('crm.mail_providers.oauth_flow',side_effect=AssertionError('No token exchange')):
                self.assertEqual(self.client.get('/api/v1/email-accounts/oauth/callback/?state=wrong&code=fake').status_code,400)
    @override_settings(GMAIL_LIVE_CONNECTION_APPROVED=True,GOOGLE_OAUTH_CLIENT_ID='fictional-client-id',GOOGLE_OAUTH_CLIENT_SECRET='fictional-client-secret',ENTER_ALLOWED_EMAIL_DOMAINS=['enter.example'])
    def test_oauth_pkce_state_is_session_bound_without_network(self):
        r=self.client.post('/api/v1/email-accounts/oauth/start/',{},format='json')
        self.assertEqual(r.status_code,200,r.data)
        self.assertIn('code_challenge=',r.data['authorization_url'])
        pending=self.client.session['gmail_oauth']
        self.assertEqual(pending['owner'],self.bd.pk);self.assertNotIn('fictional-client-secret',str(r.data))
        self.assertIn('value',decrypt_tokens(pending['verifier']))
    def test_oauth_log_filter_redacts_codes(self):
        import logging
        from config.logging import RedactOAuthCodes
        record=logging.LogRecord('django.server',20,'test',1,'GET /callback/?code=private-code&state=private-state',(),None)
        RedactOAuthCodes().filter(record)
        self.assertNotIn('private-code',record.getMessage());self.assertNotIn('private-state',record.getMessage())
    def test_daily_limits_follow_india_calendar_day(self):
        from datetime import datetime,timezone as tz
        from crm.delivery import day_bounds
        start,end=day_bounds(datetime(2026,12,16,20,0,tzinfo=tz.utc))
        self.assertEqual(start.day,17);self.assertEqual(start.hour,0)
        self.assertEqual(start.astimezone(tz.utc).hour,18);self.assertEqual((end-start).days,1)

    @override_settings(GMAIL_LIVE_CONNECTION_APPROVED=True,ENTER_ALLOWED_EMAIL_DOMAINS=['enter.example'])
    def test_oauth_callback_stores_encrypted_tokens_and_enforces_profile(self):
        import json,time
        from unittest.mock import MagicMock
        session=self.client.session
        session['gmail_oauth']={'state':'test-state','owner':self.bd.pk,'expires':time.time()+600,'verifier':encrypt_tokens({'value':'fake-verifier'})};session.save()
        flow=MagicMock();flow.credentials.granted_scopes=['https://www.googleapis.com/auth/gmail.send','https://www.googleapis.com/auth/gmail.readonly']
        flow.credentials.to_json.return_value=json.dumps({'token':'fake-access-secret','refresh_token':'fake-refresh-secret'})
        profile=MagicMock();profile.json.return_value={'emailAddress':'authorized@enter.example'}
        authorized=MagicMock();authorized.get.return_value=profile
        with patch('crm.mail_providers.oauth_flow',return_value=flow),patch('google.auth.transport.requests.AuthorizedSession',return_value=authorized):
            r=self.client.get('/api/v1/email-accounts/oauth/callback/?state=test-state&code=fake-code')
        self.assertEqual(r.status_code,302)
        account=EmailAccount.objects.get(email='authorized@enter.example')
        self.assertNotIn('fake-refresh-secret',account.encrypted_tokens)
        self.assertEqual(decrypt_tokens(account.encrypted_tokens)['refresh_token'],'fake-refresh-secret')
        self.assertNotIn('gmail_oauth',self.client.session)
    @override_settings(GMAIL_LIVE_CONNECTION_APPROVED=True,REAL_EMAIL_SENDING_APPROVED=True,EMAIL_SEND_ENABLED=True)
    def test_real_gmail_transport_contract_uses_mocked_http_only(self):
        from unittest.mock import MagicMock
        from crm.mail_providers import RealGmail,AmbiguousSendError
        message=self.queued();session=MagicMock();response=MagicMock();response.status_code=200;response.json.return_value={'id':'fake-google-id','threadId':'fake-thread-id'};session.post.return_value=response
        provider=RealGmail()
        with patch.object(provider,'session',return_value=session),patch.object(provider,'store_refreshed'):
            result=provider.send(message,mime_bytes(message))
            self.assertEqual(result['id'],'fake-google-id');self.assertIn('/messages/send',session.post.call_args.args[0])
            response.status_code=503
            with self.assertRaises(AmbiguousSendError):provider.send(message,mime_bytes(message))
    def test_provider_event_cannot_leak_another_conversation(self):
        message=self.sent();ingest_reply(message.pk,'same-provider-id','Private reply')
        contact=Contact.objects.create(company=self.company,name='Another',email='another@mail-labs.example',email_verification_status='mock_verified')
        recipient=CampaignRecipient.objects.create(campaign=self.campaign,contact=contact,email=contact.email)
        draft=self.approved(recipient);second,_=queue_draft(self.bd,draft.pk,self.account.pk,1);process_message(second.pk)
        with self.assertRaises(ValidationError):ingest_reply(second.pk,'same-provider-id','Cannot reuse event identity')
    def test_real_reply_classification_adapter_is_gated(self):
        from crm.reply_ai import classify
        with override_settings(REPLY_AI_PROVIDER='gemini',GEMINI_USAGE_APPROVED=False):
            with patch('crm.reply_ai.urlopen',side_effect=AssertionError('No paid call')):
                with self.assertRaises(ValidationError):classify('Interested in your recruitment support')

    @override_settings(GMAIL_LIVE_CONNECTION_APPROVED=True)
    def test_real_reply_fetch_uses_only_mocked_http(self):
        import base64
        from email.message import EmailMessage
        from unittest.mock import MagicMock
        from crm.mail_providers import RealGmail
        message=self.sent()
        email=EmailMessage();email['From']=self.contact.email;email['To']=self.account.email;email.set_content('Interested, please share details.')
        encoded=base64.urlsafe_b64encode(email.as_bytes()).decode()
        def response(value):
            item=MagicMock();item.json.return_value=value;return item
        def get(url,**kwargs):
            if '/threads/' in url:return response({'messages':[{'id':'fake-incoming','labelIds':['INBOX'],'internalDate':'1797420000000','payload':{'headers':[{'name':'From','value':self.contact.email}]}}]})
            if url.endswith('/messages/fake-incoming'):return response({'raw':encoded})
            return response({'messages':[]})
        session=MagicMock();session.get.side_effect=get;provider=RealGmail()
        with patch.object(provider,'session',return_value=session),patch.object(provider,'store_refreshed'):
            events=provider.replies(self.account)
        self.assertEqual(len(events),1);self.assertIn('Interested',events[0]['body']);self.assertEqual(events[0]['sender'],self.contact.email)
    @override_settings(GMAIL_LIVE_CONNECTION_APPROVED=True)
    def test_real_dsn_requires_our_message_id_and_recipient(self):
        import base64
        from email.message import EmailMessage,Message
        from email.mime.message import MIMEMessage
        from email.mime.base import MIMEBase
        from unittest.mock import MagicMock
        from crm.mail_providers import RealGmail
        message=self.sent()
        def make_dsn(original_id):
            email=EmailMessage();email['From']='mailer-daemon@googlemail.com';email.set_type('multipart/report')
            block=Message();block['Final-Recipient']='rfc822; '+self.contact.email;block['Status']='5.1.1';block['Action']='failed';block['Diagnostic-Code']='smtp; 550 mailbox missing'
            status=MIMEBase('message','delivery-status');status.set_payload([block]);email.attach(status)
            original=EmailMessage();original['Message-ID']=original_id;original['To']=self.contact.email;original.set_content('Original note')
            email.attach(MIMEMessage(original));return base64.urlsafe_b64encode(email.as_bytes()).decode()
        raw={'value':make_dsn(message.rfc_message_id)}
        def response(value):
            item=MagicMock();item.json.return_value=value;return item
        def get(url,**kwargs):
            if '/threads/' in url:return response({'messages':[]})
            if url.endswith('/messages/fake-bounce'):return response({'raw':raw['value']})
            return response({'messages':[{'id':'fake-bounce'}]})
        session=MagicMock();session.get.side_effect=get;provider=RealGmail()
        with patch.object(provider,'session',return_value=session),patch.object(provider,'store_refreshed'):
            events=provider.replies(self.account)
            self.assertEqual(events[0]['event_kind'],'permanent_bounce')
            raw['value']=make_dsn('<unrelated@other.example>')
            self.assertEqual(provider.replies(self.account),[])

class DeliveryConcurrencyTests(TransactionTestCase):
    def test_concurrent_workers_send_once(self):
        bd=get_user_model().objects.create_user('concurrent-send')
        company=Company.objects.create(owner=bd,name='Fictional Parallel Mail',domain='parallel-mail.example')
        contact=Contact.objects.create(company=company,name='Sam',email='sam@parallel-mail.example',email_verification_status='mock_verified')
        campaign=Campaign.objects.create(owner=bd,name='Parallel',kind='newsletter',status='active')
        recipient=CampaignRecipient.objects.create(campaign=campaign,contact=contact,email=contact.email)
        account=EmailAccount.objects.create(owner=bd,email='parallel@enter.example',display_name='Parallel')
        draft,_=generate_draft(bd,recipient.pk);submit_draft(bd,draft.pk,1);decide(bd,draft.pk,1,'approved')
        message,_=queue_draft(bd,draft.pk,account.pk,1)
        config=global_settings();config.paused=False;config.save()
        def worker():
            close_old_connections()
            try:return process_message(message.pk) is not None
            finally:close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:worker(),range(2)))
        self.assertEqual(sum(results),1);message.refresh_from_db();self.assertEqual(message.attempts,1);self.assertEqual(message.state,'sent')
