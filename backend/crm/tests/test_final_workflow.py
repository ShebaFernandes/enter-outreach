"""One integrated fictional journey; all dispatch happens in Django's test database."""
from datetime import timedelta
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from crm.models import Lead, OutboundMessage, Notification, AuditEvent
from crm.delivery import global_settings, process_message


class FinalWorkflowTest(TestCase):
    def test_discovery_to_conversion_with_approved_followup(self):
        bd = get_user_model().objects.create_user('final-bd')
        admin = get_user_model().objects.create_user('final-admin', role='admin')
        self.client = APIClient()
        self.client.force_authenticate(bd)

        def post(path, data):
            response = self.client.post('/api/v1/' + path, data, format='json')
            self.assertIn(response.status_code, [200, 201], response.data)
            return response.data

        row = dict(company_name='Fictional Final Labs', domain='final-labs.example',
                   kind='niche_hiring', source='Fictional hiring notice',
                   source_url='https://final-labs.example/jobs', evidence='Seeking Python engineers',
                   detected_at=timezone.now().isoformat(), contact_name='Taylor Review', title='CTO',
                   email='taylor@final-labs.example')
        record = post('discovery/', row)['record']
        self.assertEqual(post('discovery/', row)['duplicates'], 1)
        contact = record['decision_maker']['id']
        lead = Lead.objects.get(company_id=record['company']['id'])
        post(f'leads/{lead.pk}/transition/', {'status': 'qualifying', 'reason': 'Review'})
        post(f'leads/{lead.pk}/transition/', {'status': 'qualified', 'reason': 'Fictional fit'})
        self.assertEqual(post(f'leads/{lead.pk}/rescore/', {})['score'], 0)
        self.client.force_authenticate(admin)
        response = self.client.patch('/api/v1/evidence/' + record['evidence']['id'] + '/',
                                     {'verification_status': 'verified'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.client.force_authenticate(bd)
        self.assertEqual(post(f'leads/{lead.pk}/rescore/', {})['score'], 25)
        post(f'contacts/{contact}/verify-email/', {})
        campaign = post('campaigns/', {'name': 'Final workflow', 'kind': 'active_hiring', 'follow_up_days': [4, 7, 14]})
        base = 'campaigns/' + campaign['id'] + '/'
        post(base + 'recipients/', {'contacts': [contact]})
        post(base + 'resume/', {})
        recipient = self.client.get('/api/v1/' + base + 'recipients/').data['results'][0]['id']
        ai = post('email-drafts/preview/', {'recipient_id': recipient})
        self.assertEqual(len(ai['context_snapshot']['verified_signals']), 1)
        template = post('email-templates/', {'name': 'Final merge', 'kind': 'outreach',
            'subject': 'Hello {{first_name}} at {{company_name}}',
            'body_html': '<p>{{first_name}} {{last_name}} · {{designation}} · {{hiring_requirement}} · {{business_trigger}} · {{previous_interaction}} · {{sender_name}}</p>'})
        payload = {'recipients': [recipient], 'template_id': template['id'],
                   'context': {'sender_name': 'ENTER BD', 'previous_interaction': 'Fictional introduction'}}
        result = post('email-drafts/generate/', payload)['results'][0]
        draft_id = result['id']
        self.assertFalse(post('email-drafts/generate/', payload)['results'][0]['created'])
        detail = self.client.get('/api/v1/email-drafts/' + draft_id + '/').data
        self.assertNotIn('{{', detail['body_html'])
        self.assertIn('Taylor Review', detail['body_html'])
        self.assertEqual(detail['status'],'draft')
        self.assertEqual(self.client.post('/api/v1/'+f'email-drafts/{draft_id}/decision/', {'expected_revision':1,'decision':'approved'},format='json').status_code,400)
        post(f'email-drafts/{draft_id}/submit/', {'expected_revision':1})
        post(f'email-drafts/{draft_id}/decision/', {'expected_revision': 1, 'decision': 'approved'})
        account = post('email-accounts/connect-mock/', {'email': 'final@enter.example', 'display_name': 'ENTER BD'})
        queue = {'account_id': account['id'], 'items': [{'id': draft_id, 'expected_revision': 1}]}
        message_id = post('messages/queue/', queue)['results'][0]['id']
        self.assertTrue(global_settings().paused)
        self.assertIsNone(process_message(message_id))
        # Only the isolated test database is resumed; the local review database stays paused.
        config = global_settings(); config.paused = False; config.save()
        with patch('crm.mail_providers.RealGmail.send', side_effect=AssertionError('No live sending')):
            process_message(message_id)
            initial = OutboundMessage.objects.get(pk=message_id)
            self.assertEqual(initial.state, 'sent')
            self.assertTrue(initial.simulated)
            followup = OutboundMessage.objects.get(draft__recipient_id=recipient, draft__step=1)
            self.assertEqual(followup.state, 'awaiting_approval')
            post(f'email-drafts/{followup.draft_id}/decision/', {'expected_revision': 1, 'decision': 'approved'})
            post('messages/queue/', {'account_id': account['id'], 'items': [{'id': str(followup.draft_id), 'expected_revision': 1}]})
            OutboundMessage.objects.filter(pk=message_id).update(sent_at=timezone.now()-timedelta(days=5))
            OutboundMessage.objects.filter(pk=followup.pk).update(due_at=timezone.now()-timedelta(seconds=1))
            process_message(followup.pk)
            followup.refresh_from_db(); self.assertEqual(followup.state, 'sent')
        reply = post('replies/simulate/', {'message_id': message_id, 'body': 'Interested, please schedule a call.'})
        self.assertEqual(reply['category'], 'meeting_requested')
        self.assertEqual(OutboundMessage.objects.filter(draft__recipient_id=recipient, state='cancelled').count(), 2)
        post(f'conversations/{recipient}/status/', {'meeting_status': 'scheduled',
             'meeting_at': (timezone.now()+timedelta(days=1)).isoformat(), 'conversion_status': 'converted'})
        dashboard = self.client.get('/api/v1/dashboard/').data
        self.assertEqual(dashboard['activity']['simulated'], {'emails_sent': 2, 'replies': 1, 'interested': 1, 'meetings': 1, 'conversions': 1})
        self.assertEqual(sum(dashboard['activity']['real'].values()), 0)
        self.assertEqual(Notification.objects.filter(owner=bd).count(), 1)
        self.assertTrue(AuditEvent.objects.exists())
        config.paused = True; config.save()
