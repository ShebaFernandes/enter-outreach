import json
from decimal import Decimal
from unittest.mock import patch,MagicMock
from concurrent.futures import ThreadPoolExecutor
from django.contrib.auth import get_user_model
from django.db import close_old_connections
from django.test import TransactionTestCase,override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.exceptions import ValidationError
from crm.models import Company,Contact,Evidence,BusinessSignal,Campaign,CampaignRecipient,EmailDraft,AIUsage
from crm.email_services import generate_draft
from crm.ai_usage import reserve

@override_settings(AI_PROVIDER='gemini',GEMINI_USAGE_APPROVED=True,GEMINI_API_KEY='fictional-test-key',GEMINI_MODEL='fictional-test-model',GEMINI_MIN_INTERVAL_SECONDS=0,GEMINI_DAILY_REQUEST_LIMIT=10,GEMINI_MONTHLY_REQUEST_LIMIT=100,GEMINI_DAILY_BUDGET_USD='0.05',GEMINI_MONTHLY_BUDGET_USD='0.50')
class AIReadinessTests(TransactionTestCase):
    def setUp(self):
        self.bd=get_user_model().objects.create_user('ai-bd')
        self.admin=get_user_model().objects.create_user('ai-admin',role='admin')
        self.company=Company.objects.create(owner=self.bd,name='Fictional Beacon AI',domain='beacon-ai.example')
        self.contact=Contact.objects.create(company=self.company,name='Taylor Morgan',email='taylor@beacon-ai.example')
        self.evidence=Evidence.objects.create(company=self.company,source='Fictional careers page',source_url='https://beacon-ai.example/jobs',excerpt='Hiring two Python engineers.',verification_status='verified',verified_at=timezone.now(),verified_by=self.admin)
        self.signal=BusinessSignal.objects.create(company=self.company,evidence=self.evidence,kind='niche_hiring',summary='Fictional hiring')
        self.campaign=Campaign.objects.create(owner=self.bd,name='AI pilot',kind='active_hiring')
        self.recipient=CampaignRecipient.objects.create(campaign=self.campaign,contact=self.contact,email=self.contact.email)
        self.client=APIClient();self.client.force_authenticate(self.bd)
    def response(self,plan=None,tokens=None,finish='STOP'):
        r=MagicMock();r.status=200
        r.__enter__.return_value=r
        r.read.return_value=json.dumps({'candidates':[{'finishReason':finish,'content':{'parts':[{'text':json.dumps(plan or {'subject':'Recruitment support for Beacon AI','paragraphs':[self.evidence.excerpt, 'Would recruitment support with this search be useful?'],'evidence':[{'signal_id':str(self.signal.pk),'quote':self.evidence.excerpt}]})}]}}],
            'usageMetadata':tokens or {'promptTokenCount':100,'candidatesTokenCount':20,'thoughtsTokenCount':5}}).encode()
        return r
    def draft(self,**kwargs):
        return generate_draft(self.bd,self.recipient.pk,confirm_ai_usage=True,**kwargs)[0]
    def test_success_cost_ledger_thinking_and_natural_grounding(self):
        with patch('crm.email_ai.urlopen',return_value=self.response()) as api:
            d=self.draft(inputs={'hiring_requirement':'Invented 900 AI vacancies'})
        self.assertEqual(api.call_count,1)
        self.assertIn(self.evidence.excerpt,d.body_html)
        self.assertNotIn('900',d.body_html)
        self.assertNotIn('Your reviewed source mentions',d.body_html)
        self.assertNotIn('Regarding the hiring requirement',d.body_html)
        event=AIUsage.objects.get();self.assertEqual(event.state,'succeeded')
        self.assertEqual(event.estimated_cost,Decimal('0.00009250'))
        self.assertEqual(d.usage['thinking_tokens'],5)
        payload=json.loads(api.call_args.args[0].data)
        self.assertNotIn(self.contact.email,str(payload))
        self.assertNotIn('Invented 900 AI vacancies',str(payload))
        safe_context=json.loads(payload['contents'][0]['parts'][0]['text'].split('Context:\n',1)[1])
        self.assertNotIn('hiring_requirement',safe_context)
        self.assertEqual(safe_context['verified_signals'][0]['excerpt'],self.evidence.excerpt)
    def test_timeout_retains_reservation_after_draft_rollback_no_retry(self):
        with patch('crm.email_ai.urlopen',side_effect=TimeoutError('fictional timeout')) as api:
            with self.assertRaises(ValidationError):self.draft()
        self.assertEqual(api.call_count,1);self.assertFalse(EmailDraft.objects.exists())
        event=AIUsage.objects.get();self.assertEqual(event.state,'uncertain');self.assertIsNone(event.estimated_cost)
    def test_invalid_ai_fact_still_records_paid_tokens(self):
        bad={'opening_style':'direct','signal_ids':['invented'],'closing_style':'question'}
        with patch('crm.email_ai.urlopen',return_value=self.response(plan=bad)):
            with self.assertRaises(ValidationError):self.draft()
        self.assertFalse(EmailDraft.objects.exists())
        event=AIUsage.objects.get();self.assertEqual(event.state,'uncertain');self.assertIsNotNone(event.estimated_cost)
    def test_truncated_output_and_malformed_usage_never_create_draft(self):
        with patch('crm.email_ai.urlopen',return_value=self.response(finish='MAX_TOKENS')):
            with self.assertRaises(ValidationError):self.draft()
        self.assertFalse(EmailDraft.objects.exists());self.assertEqual(AIUsage.objects.get().state,'uncertain')
    def test_unapproved_and_unconfirmed_have_no_cost_or_network(self):
        with patch('crm.email_ai.urlopen',side_effect=AssertionError('No API')):
            with self.assertRaises(ValidationError):generate_draft(self.bd,self.recipient.pk)
            with override_settings(GEMINI_USAGE_APPROVED=False):
                with self.assertRaises(ValidationError):self.draft()
        self.assertFalse(AIUsage.objects.exists())
    def test_preview_and_templates_never_call_paid_provider(self):
        with patch('crm.email_ai.urlopen',side_effect=AssertionError('No paid preview')):
            r=self.client.post('/api/v1/email-drafts/preview/',{'recipient_id':str(self.recipient.pk)},format='json')
        self.assertEqual(r.status_code,200,r.data);self.assertFalse(AIUsage.objects.exists())
    def test_paid_bulk_rejected_before_first_call(self):
        with patch('crm.email_ai.urlopen',side_effect=AssertionError('No bulk')):
            r=self.client.post('/api/v1/email-drafts/generate/',{'recipients':[str(self.recipient.pk)]*2,'confirm_ai_usage':True},format='json')
        self.assertEqual(r.status_code,400);self.assertFalse(AIUsage.objects.exists())
    def test_zero_limits_and_tiny_budgets_fail_closed(self):
        for controls in [{'GEMINI_DAILY_REQUEST_LIMIT':0},{'GEMINI_MONTHLY_REQUEST_LIMIT':0},{'GEMINI_DAILY_BUDGET_USD':'0'},{'GEMINI_MONTHLY_BUDGET_USD':'0'},{'GEMINI_MAX_REQUEST_COST_USD':'0.000001'},{'GEMINI_INPUT_USD_PER_MILLION':'NaN'}]:
            with override_settings(**controls),patch('crm.email_ai.urlopen',side_effect=AssertionError('Budget blocked')):
                with self.assertRaises(ValidationError):self.draft()
        self.assertFalse(AIUsage.objects.exists())
    def test_unknown_cost_counts_against_later_budget(self):
        with patch('crm.email_ai.urlopen',side_effect=TimeoutError()):
            with self.assertRaises(ValidationError):self.draft()
        with override_settings(GEMINI_DAILY_REQUEST_LIMIT=1),patch('crm.email_ai.urlopen',side_effect=AssertionError('Limit blocked')):
            with self.assertRaises(ValidationError):self.draft()
        self.assertEqual(AIUsage.objects.count(),1)
    @override_settings(GEMINI_MIN_INTERVAL_SECONDS=60)
    def test_user_cooldown_and_api_regeneration_failure_preserves_draft_and_usage(self):
        with patch('crm.email_ai.urlopen',return_value=self.response()):d=self.draft()
        with patch('crm.email_ai.urlopen',side_effect=AssertionError('Cooldown must block')):
            r=self.client.post(f'/api/v1/email-drafts/{d.pk}/regenerate/',{'expected_revision':1,'confirm_ai_usage':True},format='json')
        self.assertEqual(r.status_code,400);self.assertEqual(AIUsage.objects.count(),1)
        with override_settings(GEMINI_MIN_INTERVAL_SECONDS=0),patch('crm.email_ai.urlopen',side_effect=TimeoutError()) as api:
            r=self.client.post(f'/api/v1/email-drafts/{d.pk}/regenerate/',{'expected_revision':1,'confirm_ai_usage':True},format='json')
        self.assertEqual(r.status_code,400);self.assertEqual(api.call_count,1)
        d.refresh_from_db();self.assertEqual(d.revision,1)
        self.assertEqual(AIUsage.objects.filter(state='uncertain').count(),1)
    def test_large_context_cancelled_before_dispatch_and_duplicate_draft_free(self):
        self.evidence.excerpt='Very long reviewed evidence. '*100;self.evidence.save()
        with override_settings(GEMINI_MAX_INPUT_TOKENS=1000),patch('crm.email_ai.urlopen',side_effect=AssertionError('Too large')):
            with self.assertRaises(ValidationError):self.draft()
        self.assertEqual(AIUsage.objects.get().state,'cancelled')
        self.evidence.excerpt='Hiring Python engineers.';self.evidence.save()
        with patch('crm.email_ai.urlopen',return_value=self.response()) as api:
            d=self.draft();same=self.draft()
        self.assertEqual(d.pk,same.pk);self.assertEqual(api.call_count,1)
    def test_concurrent_reservations_cannot_exceed_global_limit(self):
        other_contact=Contact.objects.create(company=self.company,name='Other',email='other@beacon-ai.example')
        other=CampaignRecipient.objects.create(campaign=self.campaign,contact=other_contact,email=other_contact.email)
        def worker(recipient):
            close_old_connections()
            try:
                try:reserve(self.bd,recipient);return True
                except Exception:return False
            finally:close_old_connections()
        with override_settings(GEMINI_DAILY_REQUEST_LIMIT=1):
            with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(worker,[self.recipient,other]))
        self.assertEqual(sum(results),1);self.assertEqual(AIUsage.objects.count(),1)

    def test_written_prose_used_and_unsupported_figures_rejected(self):
        from crm.email_ai import validate_email
        context={'company':{'name':'Beacon AI'},'verified_signals':[{'id':'reviewed','excerpt':'Hiring a Python engineer.'}]}
        good={'subject':'A question about your Python search','paragraphs':['Your Python engineering opening caught my attention.', 'Would an introduction to ENTER Recruitment be useful?'],'evidence':[{'signal_id':'reviewed','quote':'Hiring a Python engineer.'}]}
        self.assertEqual(validate_email(good,context),good)
        for changes in [
            {'evidence':[{'signal_id':'reviewed','quote':'Raised ten million dollars'}]},
            {'paragraphs':['You are hiring 900 engineers.', 'Can we help?']},
            {'paragraphs':['<script>bad</script>', 'Can we help?']},
            {'evidence':[]},
        ]:
            with self.assertRaises(ValidationError):validate_email({**good,**changes},context)

    def test_six_trigger_dossiers_and_actual_generated_prose(self):
        from crm.email_services import build_context
        from crm.email_ai import generate
        scenarios=[
            ('funding','funding','Beacon AI announced a seed funding round.','Congratulations on your seed funding round. ENTER Recruitment can support technical recruitment as priorities develop.'),
            ('niche_hiring','active_hiring','Beacon AI is hiring a Python backend engineer.','I noticed your Python backend engineering opening. ENTER Recruitment could support this search.'),
            ('long_open','hard_to_fill','Beacon AI Python vacancy has been continuously observed open for 30 days.','Your Python vacancy has been listed for 30 days. Would targeted recruitment support help with this search?'),
            ('leadership','leadership','Beacon AI appointed Morgan Lee as CTO.','I read about Morgan Lee’s appointment as CTO. I wanted to introduce ENTER Recruitment as a potential hiring partner.'),
            ('india_expansion','india_expansion','Beacon AI announced an engineering office in India.','I read about your engineering office in India. ENTER Recruitment could support engineering recruitment there if useful.'),
            ('reactivation','reactivation','Beacon AI is hiring a Python engineer again.','I noticed your Python engineering opening. As a previous ENTER client, would reconnecting about recruitment support be useful?'),
        ]
        for kind,campaign,claim,opening in scenarios:
            with self.subTest(trigger=kind):
                self.signal.kind=kind;self.signal.save()
                self.campaign.kind=campaign;self.campaign.save()
                self.evidence.excerpt=claim;self.evidence.published_at=timezone.now();self.evidence.save()
                self.company.is_previous_client=kind=='reactivation';self.company.save()
                self.recipient.contact.company=self.company
                self.recipient.campaign=self.campaign
                context=build_context(self.recipient,self.bd,{'sender_name':'Alex'})
                paragraphs=[opening,'Would a short conversation be useful?' if '?' not in opening else 'Regards from the ENTER recruitment team.']
                output={'subject':'Recruitment support for Beacon AI','paragraphs':paragraphs,'evidence':[{'signal_id':str(self.signal.pk),'quote':claim}]}
                with patch('crm.email_ai.urlopen',return_value=self.response(output)) as api:
                    content,usage=generate(context,1,trace={'event_id':'test'})
                self.assertIn(opening,content['body_html'])
                self.assertIn('Hi Taylor',content['body_html']);self.assertIn('Alex',content['body_html'])
                self.assertEqual(context['research']['target_trigger'],kind)
                self.assertEqual(context['research']['claims'][0]['source_url'],self.evidence.source_url)
                self.assertTrue(context['research']['claims'][0]['published_at'])
                payload=json.loads(api.call_args.args[0].data)
                self.assertIn('SECURITY:',payload['systemInstruction']['parts'][0]['text'])
                self.assertNotIn(self.contact.email,str(payload))
                self.assertIn(kind,payload['contents'][0]['parts'][0]['text'])

    def test_no_evidence_blocks_paid_dispatch_and_future_publication_excluded(self):
        from datetime import timedelta
        from crm.email_services import build_context
        self.evidence.published_at=timezone.now()+timedelta(days=1);self.evidence.save()
        context=build_context(self.recipient,self.bd,{})
        self.assertEqual(context['verified_signals'],[])
        with patch('crm.email_ai.urlopen') as api:
            with self.assertRaises(ValidationError):self.draft()
        api.assert_not_called()

    def test_mail_merge_rejects_missing_details_and_escapes_recipient_values(self):
        from crm.email_content import merge
        with self.assertRaises(ValidationError):merge('Hello {{company_name}}','<p>{{hiring_requirement}}</p>',{'company_name':'Beacon AI'})
        result=merge('Hello {{company_name}}','<p>{{first_name}}</p>',{'company_name':'Beacon AI','first_name':'<Another Company>'})
        self.assertIn('&lt;Another Company&gt;',result['body_html'])

    def test_date_uncertain_news_and_unconfirmed_relationship_rejected(self):
        from crm.email_ai import validate_email
        context={'company':{'name':'Beacon AI'},'verified_signals':[{'id':'source','kind':'funding','excerpt':'Beacon AI announced funding.','timing':'date_unconfirmed'}]}
        base={'subject':'Connecting with Beacon AI','paragraphs':['Congratulations on your recent funding.', 'Would recruitment support be useful?'],'evidence':[{'signal_id':'source','quote':'Beacon AI announced funding.'}]}
        with self.assertRaises(ValidationError):validate_email(base,context)
        with self.assertRaises(ValidationError):validate_email({**base,'paragraphs':['As a previous client, I wanted to reconnect.', 'Would recruitment support be useful?']},context)

    def test_other_company_history_and_unreviewed_claims_never_enter_dossier(self):
        from crm.models import OutboundMessage
        from crm.email_services import build_context
        other=Company.objects.create(owner=self.bd,name='Other Fictional Company',domain='other.example')
        contact=Contact.objects.create(company=other,name='Another Person',email=self.contact.email)
        campaign=Campaign.objects.create(owner=self.bd,name='Other company',kind='newsletter')
        recipient=CampaignRecipient.objects.create(campaign=campaign,contact=contact,email=contact.email)
        draft=EmailDraft.objects.create(recipient=recipient,subject='Private other company interaction',body_html='<p>Private</p>')
        from crm.models import EmailAccount
        account=EmailAccount.objects.create(owner=self.bd,email='sender@other.example',provider='mock')
        OutboundMessage.objects.create(draft=draft,account=account,requested_by=self.bd,state='sent',sent_at=timezone.now(),rfc_message_id='<private@other.example>',approved_content={'subject':draft.subject})
        evidence=Evidence.objects.create(company=self.company,source='Unconfirmed',source_url='https://beacon-ai.example/rumor',excerpt='Invented secret funding')
        BusinessSignal.objects.create(company=self.company,evidence=evidence,kind='funding')
        context=build_context(self.recipient,self.bd,{})
        self.assertEqual(context['variables']['previous_interaction'],'')
        self.assertNotIn('Invented secret funding',json.dumps(context))
        self.assertNotIn('Private other company interaction',json.dumps(context))

    def test_research_load_is_free_recipient_scoped_and_never_mutates_draft(self):
        with patch('crm.email_ai.urlopen') as api:
            result=self.client.get('/api/v1/email-drafts/research/',{'recipient_id':str(self.recipient.pk)})
        self.assertEqual(result.status_code,200,result.data)
        self.assertEqual(result.data['research']['decision_maker']['name'],self.contact.name)
        self.assertEqual(result.data['research']['claims'][0]['source_url'],self.evidence.source_url)
        self.assertFalse(EmailDraft.objects.exists());self.assertFalse(AIUsage.objects.exists());api.assert_not_called()
        self.client.force_authenticate(get_user_model().objects.create_user('unrelated-bd'))
        self.assertEqual(self.client.get('/api/v1/email-drafts/research/',{'recipient_id':str(self.recipient.pk)}).status_code,404)

    def test_stale_monitored_vacancy_excluded_from_research(self):
        from datetime import timedelta
        from crm.email_services import build_context
        self.signal.provider='greenhouse';self.signal.last_seen_at=timezone.now()-timedelta(days=3);self.signal.save()
        self.assertEqual(build_context(self.recipient,self.bd,{})['verified_signals'],[])

    def test_speculative_pain_points_and_sales_filler_rejected(self):
        from crm.email_ai import validate_email
        from crm.email_services import build_context
        context=build_context(self.recipient,self.bd,{})
        base={'subject':'Python recruitment support','paragraphs':['I noticed your Python engineering opening. ENTER Recruitment could support this search.', 'Would a brief conversation be useful?'],'evidence':[{'signal_id':str(self.signal.pk),'quote':self.evidence.excerpt}]}
        self.assertEqual(validate_email(base,context),base)
        unwanted=[
            'Finding specialized engineering talent for complex infrastructure roles can often slow down product roadmaps.',
            'Your hiring bottlenecks are delaying roadmaps.',
            'Talent shortages make this a difficult search.',
            'We can unlock your potential with seamless solutions.',
            'Our best-in-class approach will take your team to the next level.',
            'A game-changing solution for engineering recruitment.',
        ]
        for sentence in unwanted:
            with self.subTest(sentence=sentence),self.assertRaises(ValidationError):
                validate_email({**base,'paragraphs':[base['paragraphs'][0],sentence,base['paragraphs'][1]]},context)

    def test_prompt_requires_opportunity_service_and_varied_concise_language(self):
        from crm.email_ai import prepare_gemini_request
        from crm.email_services import build_context
        request=prepare_gemini_request(build_context(self.recipient,self.bd,{}))
        instruction=json.loads(request.data)['systemInstruction']['parts'][0]['text']
        for requirement in ['60-120 words','actual verified business opportunity','ENTER Recruitment by name','service relevant','one simple CTA','Vary the wording','speculative pain points']:
            self.assertIn(requirement,instruction)
