from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.db import transaction, IntegrityError, close_old_connections
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from crm.models import (Company,Contact,Evidence,BusinessSignal,Campaign,CampaignRecipient,
                        EmailDraft,EmailTemplate,EmailApproval)
from crm.email_services import generate_draft,decide,submit_draft
from crm.email_content import sanitize,merge,render_email,validate_content
from crm.email_ai import validate_plan,gemini_plan

class EmailStudioTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.bd=get_user_model().objects.create_user('studio-bd',first_name='Alex',last_name='Recruiter')
        cls.other=get_user_model().objects.create_user('studio-other')
        cls.admin=get_user_model().objects.create_user('studio-admin',role='admin')
        cls.company=Company.objects.create(owner=cls.bd,name='Fictional Studio Labs',domain='studio.example',country='India')
        cls.contact=Contact.objects.create(company=cls.company,name='Jamie Rao',title='CTO',email='jamie@studio.example')
        cls.evidence=Evidence.objects.create(company=cls.company,source='Fictional verified notice',source_url='https://studio.example/jobs',excerpt='Hiring a Python engineer.',verification_status='verified',verified_by=cls.admin,verified_at=timezone.now())
        cls.signal=BusinessSignal.objects.create(company=cls.company,evidence=cls.evidence,kind='niche_hiring',summary='Engineering vacancy',decision_maker=cls.contact)
        cls.campaign=Campaign.objects.create(owner=cls.bd,name='Engineering hiring',kind='active_hiring')
        cls.recipient=CampaignRecipient.objects.create(campaign=cls.campaign,contact=cls.contact,email=cls.contact.email)
    def setUp(self):
        self.client=APIClient();self.client.force_authenticate(self.bd)
    def generate(self,**extra):
        response=self.client.post('/api/v1/email-drafts/generate/',{'recipients':[str(self.recipient.pk)],'confirm_ai_usage':True,**extra},format='json')
        self.assertEqual(response.status_code,200,response.data)
        result=response.data['results'][0]
        self.assertNotIn('error',result,result)
        draft=self.client.get('/api/v1/email-drafts/'+result['id']+'/').data
        if draft['status']=='draft':
            submitted=self.client.post(f"/api/v1/email-drafts/{draft['id']}/submit/",{'expected_revision':draft['revision']},format='json')
            self.assertEqual(submitted.status_code,200,submitted.data)
            draft=submitted.data
        return draft
    def decide(self,draft,decision='approved',**extra):
        current=EmailDraft.objects.get(pk=draft['id'])
        if current.status=='draft':
            submitted=self.client.post(f"/api/v1/email-drafts/{draft['id']}/submit/",{'expected_revision':draft['revision']},format='json')
            if submitted.status_code!=200:return submitted
        return self.client.post(f"/api/v1/email-drafts/{draft['id']}/decision/",{'expected_revision':draft['revision'],'decision':decision,**extra},format='json')
    def template(self,**extra):
        response=self.client.post('/api/v1/email-templates/',{'name':'Fictional outreach','subject':'Hello {{company_name}}','body_html':'<h2>Hi {{first_name}} {{last_name}}</h2><p>{{designation}} | {{hiring_requirement}} | {{business_trigger}} | {{previous_interaction}}</p><p>{{sender_name}}</p>',**extra},format='json')
        self.assertEqual(response.status_code,201,response.data)
        return response.data
    def test_job_draft_uses_reviewed_role_without_provider_metadata(self):
        self.evidence.excerpt='Published vacancy: Machine Learning Engineer - Inference at Fictional Studio Labs. Location: India. Currently listed in the public job API; original posting date is not established.'
        self.evidence.save()
        d=self.generate()
        self.assertIn('Machine Learning Engineer - Inference',d['body_html'])
        self.assertNotIn('public job API',d['body_html']);self.assertNotIn('original posting date',d['body_html'])
    def test_old_publication_excluded_and_aging_snapshot_blocks_approval(self):
        from datetime import timedelta
        d=self.generate()
        self.evidence.published_at=timezone.now()-timedelta(days=100);self.evidence.save()
        self.assertEqual(self.decide(d).status_code,400)
        from crm.email_services import build_context
        context=build_context(self.recipient,self.bd,{})
        self.assertEqual(context['verified_signals'],[])
    def test_mock_grounded_context_usage_and_no_network(self):
        with patch('crm.email_ai.urlopen',side_effect=AssertionError('Network prohibited')):
            d=self.generate(context={'previous_interaction':'You asked for a call next week.'})
        self.assertIn('Hiring a Python engineer.',d['body_html'])
        self.assertIn('Jamie',d['body_html'])
        self.assertIn('You asked for a call next week.',d['body_html'])
        self.assertEqual(len(d['context_snapshot']['verified_signals']),1)
        self.assertEqual(d['context_snapshot']['variables']['sender_name'],'Alex Recruiter')
        self.assertEqual(d['usage']['cost'],'0.00')
        self.assertEqual(d['provider'],'mock')
    def test_unverified_facts_not_used(self):
        self.evidence.verification_status='unverified';self.evidence.verified_at=None;self.evidence.verified_by=None;self.evidence.save()
        d=self.generate()
        self.assertNotIn('Python engineer',d['body_html'])
        self.assertEqual(d['context_snapshot']['verified_signals'],[])
        self.assertEqual(d['context_snapshot']['variables']['business_trigger'],'')
        self.assertIn('no verified business signal',d['context_snapshot']['reason'])
    def test_generation_dedup_preserves_approved_draft(self):
        d=self.generate();self.assertEqual(self.decide(d).status_code,200)
        d2=self.generate(context={'sender_name':'Should not replace existing draft'})
        self.assertEqual(d2['id'],d['id']);self.assertEqual(d2['revision'],1);self.assertEqual(d2['status'],'approved')
        self.assertEqual(EmailDraft.objects.count(),1)
        with self.assertRaises(IntegrityError),transaction.atomic():
            EmailDraft.objects.create(recipient=self.recipient,subject='Duplicate',body_html='<p>Duplicate</p>')
    def test_intentional_regeneration_new_revision_invalidates_approval(self):
        d=self.generate();self.decide(d)
        r=self.client.post(f"/api/v1/email-drafts/{d['id']}/regenerate/",{'expected_revision':1},format='json')
        self.assertEqual(r.status_code,200,r.data);self.assertEqual(r.data['revision'],2);self.assertEqual(r.data['status'],'draft')
        self.assertNotEqual(d['body_html'],r.data['body_html'])
        self.assertEqual(EmailApproval.objects.count(),1)
    def test_edit_approved_requires_reapproval_preserves_snapshot(self):
        d=self.generate();self.decide(d)
        old=EmailApproval.objects.get().content_snapshot['subject']
        r=self.client.patch(f"/api/v1/email-drafts/{d['id']}/",{'expected_revision':1,'subject':'An edited subject'},format='json')
        self.assertEqual(r.status_code,200,r.data);self.assertEqual(r.data['status'],'draft');self.assertEqual(r.data['revision'],2)
        self.assertEqual(EmailApproval.objects.get().content_snapshot['subject'],old)
        self.assertEqual(self.decide(r.data).status_code,200)
        self.assertEqual(EmailApproval.objects.count(),2)
    def test_stale_edit_regenerate_and_decision_rejected(self):
        d=self.generate()
        self.client.patch(f"/api/v1/email-drafts/{d['id']}/",{'expected_revision':1,'subject':'Fresh'},format='json')
        self.assertEqual(self.decide(d).status_code,400)
        self.assertEqual(self.client.patch(f"/api/v1/email-drafts/{d['id']}/",{'expected_revision':1,'subject':'Stale'},format='json').status_code,400)
        self.assertEqual(self.client.post(f"/api/v1/email-drafts/{d['id']}/regenerate/",{'expected_revision':1},format='json').status_code,400)
    def test_rejection_history_and_edit_reopens(self):
        d=self.generate();r=self.decide(d,'rejected',reason='Needs a more specific CTA')
        self.assertEqual(r.status_code,200);self.assertEqual(r.data['status'],'rejected')
        self.assertEqual(r.data['approvals'][0]['reason'],'Needs a more specific CTA')
        self.assertEqual(self.decide(d).status_code,400)
        r=self.client.patch(f"/api/v1/email-drafts/{d['id']}/",{'expected_revision':1,'cta_label':'Learn about ENTER','cta_url':'https://enter.example/'},format='json')
        self.assertEqual(r.data['status'],'draft')
    def test_mail_merge_all_variables_escaped(self):
        t=self.template()
        d=self.generate(template_id=t['id'],context={'sender_name':'Alex Sender','hiring_requirement':'Python & AI engineers','previous_interaction':'Meeting <next> week'})
        self.assertIn('Jamie Rao',d['body_html']);self.assertIn('CTO',d['body_html']);self.assertIn('Python &amp; AI engineers',d['body_html'])
        self.assertIn('Meeting &lt;next&gt; week',d['body_html']);self.assertIn('Alex Sender',d['body_html']);self.assertIn('Niche AI/engineering hiring',d['body_html'])
        self.assertNotIn('{{',d['body_html'])
    def test_unsupported_template_variables_and_attribute_merge_rejected(self):
        for body in ['<p>{{made_up_fact}}</p>','<a href="https://example.com/{{company_name}}">Link</a>','<p>{% dangerous %}</p>']:
            r=self.client.post('/api/v1/email-templates/',{'name':'Bad','subject':'Bad','body_html':body},format='json')
            self.assertEqual(r.status_code,400,r.data)
    def test_html_sanitizer_blocks_scripts_events_and_unsafe_urls(self):
        t=self.template(body_html='<script>alert(1)</script><h2>Heading</h2><p onclick="evil()">Hello</p><img src="https://images.example/pic.png" onerror="evil()" alt="Photo"><a href="javascript:evil()">bad</a><iframe src="https://evil.example"></iframe>')
        self.assertNotIn('<script',t['body_html']);self.assertNotIn('onclick',t['body_html']);self.assertNotIn('onerror',t['body_html']);self.assertNotIn('javascript:',t['body_html']);self.assertNotIn('<iframe',t['body_html'])
        self.assertIn('<h2>Heading</h2>',t['body_html']);self.assertIn('https://images.example/pic.png',t['body_html'])
        d=self.generate(template_id=t['id']);self.assertIn("default-src 'none'",d['preview_html']);self.assertIn('img-src data:',d['preview_html'])
    def test_cta_branding_and_no_subject_header_injection(self):
        t=self.template(cta_label='Meet ENTER',cta_url='https://enter.example/contact',body_html='<p>Hello {{first_name}}</p>')
        d=self.generate(template_id=t['id']);self.assertIn('ENTER Recruitment',d['preview_html']);self.assertIn('https://enter.example/contact',d['preview_html'])
        self.assertEqual(self.client.patch(f"/api/v1/email-drafts/{d['id']}/",{'expected_revision':1,'subject':'Hello\nBcc: attacker@example.com'},format='json').status_code,400)
        self.assertEqual(self.client.patch(f"/api/v1/email-drafts/{d['id']}/",{'expected_revision':1,'cta_url':'javascript:alert(1)'},format='json').status_code,400)
    def test_preview_is_recipient_specific_and_does_not_create_draft(self):
        t=self.template(body_html='<p>Hello {{first_name}} at {{company_name}}</p>')
        r=self.client.post('/api/v1/email-drafts/preview/',{'recipient_id':str(self.recipient.pk),'template_id':t['id']},format='json')
        self.assertEqual(r.status_code,200,r.data);self.assertIn('Jamie',r.data['body_html']);self.assertEqual(EmailDraft.objects.count(),0)
    def test_template_edit_does_not_mutate_existing_draft(self):
        t=self.template(body_html='<p>Hello {{first_name}}</p>');d=self.generate(template_id=t['id']);self.decide(d)
        self.client.patch('/api/v1/email-templates/'+t['id']+'/',{'subject':'Updated {{company_name}}'},format='json')
        r=self.client.get('/api/v1/email-drafts/'+d['id']+'/').data
        self.assertEqual(r['subject'],d['subject']);self.assertEqual(r['status'],'approved')
    def test_bulk_generation_per_recipient_validation(self):
        invalid=Contact.objects.create(company=self.company,name='Invalid',email='invalid@studio.example',email_verification_status='invalid')
        bad=CampaignRecipient.objects.create(campaign=self.campaign,contact=invalid,email=invalid.email)
        r=self.client.post('/api/v1/email-drafts/generate/',{'recipients':[str(self.recipient.pk),str(bad.pk)]},format='json')
        self.assertEqual(r.status_code,200);self.assertTrue(r.data['results'][0]['created']);self.assertIn('error',r.data['results'][1]);self.assertEqual(EmailDraft.objects.count(),1)
    def test_bulk_approval_validates_every_revision(self):
        d=self.generate()
        other_company=Company.objects.create(owner=self.bd,name='Another fictional company',domain='otherstudio.example')
        other_contact=Contact.objects.create(company=other_company,name='Sam Lee',email='sam@otherstudio.example')
        newsletter=Campaign.objects.create(owner=self.bd,name='Newsletter',kind='newsletter')
        other_recipient=CampaignRecipient.objects.create(campaign=newsletter,contact=other_contact,email=other_contact.email)
        other_draft,_=generate_draft(self.bd,other_recipient.pk)
        submit_draft(self.bd,other_draft.pk,other_draft.revision)
        r=self.client.post('/api/v1/email-drafts/bulk-decision/',{'items':[{'id':d['id'],'expected_revision':1,'decision':'approved'},{'id':str(other_draft.pk),'expected_revision':99,'decision':'approved'}]},format='json')
        self.assertEqual(r.status_code,200,r.data);self.assertEqual(r.data['results'][0]['status'],'approved');self.assertIn('error',r.data['results'][1])
        self.assertEqual(EmailApproval.objects.count(),1)
    def test_revoked_evidence_and_changed_company_block_approval(self):
        d=self.generate();self.evidence.verification_status='rejected';self.evidence.verified_at=None;self.evidence.verified_by=None;self.evidence.save()
        self.assertEqual(self.decide(d).status_code,400)
        d=self.client.post(f"/api/v1/email-drafts/{d['id']}/regenerate/",{'expected_revision':1},format='json').data
        self.company.name='Changed name';self.company.save()
        self.assertEqual(self.decide(d).status_code,400)
    def test_contact_email_change_blocks_approval(self):
        d=self.generate();self.contact.email='changed@studio.example';self.contact.save()
        self.assertEqual(self.decide(d).status_code,400)
    def test_ownership_isolation_templates_drafts_and_actions(self):
        t=self.template();d=self.generate();self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get('/api/v1/email-drafts/?search=Studio').data['count'],0)
        self.assertEqual(self.client.get('/api/v1/email-templates/').data['count'],0)
        self.assertEqual(self.client.get(f"/api/v1/email-drafts/{d['id']}/").status_code,404)
        self.assertEqual(self.client.get(f"/api/v1/email-templates/{t['id']}/").status_code,404)
        self.assertEqual(self.decide(d).status_code,404)
        r=self.client.post('/api/v1/email-drafts/generate/',{'recipients':[str(self.recipient.pk)],'template_id':t['id']},format='json')
        self.assertEqual(r.status_code,404)
    def test_company_reassignment_removes_draft_and_history_access(self):
        from crm.models import Lead
        from crm.services import assign
        d=self.generate();self.decide(d)
        lead=Lead.objects.create(company=self.company,contact=self.contact,owner=self.bd)
        assign(lead,self.admin,self.other)
        self.assertEqual(self.client.get(f"/api/v1/email-drafts/{d['id']}/").status_code,404)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(f"/api/v1/email-drafts/{d['id']}/").status_code,404)
    def test_talent_outreach_still_blocked(self):
        BusinessSignal.objects.create(company=self.company,evidence=self.evidence,kind='talent',summary='Research only')
        r=self.client.post('/api/v1/email-drafts/generate/',{'recipients':[str(self.recipient.pk)]},format='json')
        self.assertIn('error',r.data['results'][0]);self.assertEqual(EmailDraft.objects.count(),0)
    def test_discovery_and_campaign_generation_share_unique_draft(self):
        r=self.client.post('/api/v1/email-drafts/from-discovery/',{'signal_id':str(self.signal.pk),'campaign_id':str(self.campaign.pk)},format='json')
        self.assertEqual(r.status_code,200,r.data)
        d=self.generate();self.assertEqual(d['id'],r.data['id']);self.assertEqual(EmailDraft.objects.count(),1)
    def test_auth_csrf_and_limits(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get('/api/v1/email-drafts/').status_code,403)
        self.assertEqual(self.client.get('/api/v1/email-templates/').status_code,403)
        client=APIClient(enforce_csrf_checks=True);client.force_login(self.bd)
        self.assertEqual(client.post('/api/v1/email-drafts/generate/',{},format='json').status_code,403)
        self.client.force_authenticate(self.bd)
        self.assertEqual(self.client.post('/api/v1/email-drafts/generate/',{'recipients':[str(self.recipient.pk)]*51},format='json').status_code,400)
    @override_settings(AI_PROVIDER='gemini',GEMINI_USAGE_APPROVED=False)
    def test_gemini_unapproved_cannot_call_network(self):
        with patch('crm.email_ai.urlopen',side_effect=AssertionError('No paid call')):
            r=self.client.post('/api/v1/email-drafts/generate/',{'recipients':[str(self.recipient.pk)]},format='json')
        self.assertIn('error',r.data['results'][0]);self.assertEqual(EmailDraft.objects.count(),0)
    def test_structured_ai_rejects_invented_evidence(self):
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            validate_plan({'opening_style':'direct','closing_style':'meeting','signal_ids':['invented']},{'verified_signals':[]})

    def test_campaign_contact_search_does_not_filter_parent_name(self):
        r=self.client.get(f'/api/v1/campaigns/{self.campaign.pk}/eligible-contacts/?search=Jamie')
        self.assertEqual(r.status_code,200,r.data);self.assertEqual(r.data['count'],1)

    def test_template_layout_preview_sanitized_without_saving(self):
        r=self.client.post('/api/v1/email-templates/preview/',{'name':'Preview only','kind':'newsletter','subject':'Newsletter for {{company_name}}','body_html':'<h1>ENTER news</h1><p>Hello {{first_name}}</p><script>evil()</script>'},format='json')
        self.assertEqual(r.status_code,200,r.data)
        self.assertIn('ENTER news',r.data['preview_html']);self.assertNotIn('<script',r.data['preview_html'])
        self.assertEqual(EmailTemplate.objects.count(),0)
    @override_settings(AI_PROVIDER='gemini',GEMINI_USAGE_APPROVED=True,GEMINI_API_KEY='fictional-test-key',GEMINI_MODEL='fictional-test-model',GEMINI_DAILY_REQUEST_LIMIT=10,GEMINI_MONTHLY_REQUEST_LIMIT=100,GEMINI_DAILY_BUDGET_USD='0.05',GEMINI_MONTHLY_BUDGET_USD='0.50')
    def test_gemini_adapter_contract_with_mocked_transport(self):
        import json
        from unittest.mock import MagicMock
        reply=MagicMock()
        reply.__enter__.return_value.read.return_value=json.dumps({'candidates':[{'content':{'parts':[{'text':json.dumps({'subject':'Recruitment support','paragraphs':['Hiring a Python engineer.', 'Would support with this search be useful?'],'evidence':[{'signal_id':str(self.signal.pk),'quote':'Hiring a Python engineer.'}]})}]}}], 'usageMetadata':{'promptTokenCount':12,'candidatesTokenCount':7}}).encode()
        with patch('crm.email_ai.urlopen',return_value=reply) as transport:
            d=self.generate()
        self.assertEqual(d['provider'],'gemini');self.assertEqual(d['usage']['input_tokens'],12)
        request=transport.call_args.args[0]
        self.assertIn('fictional-test-model:generateContent',request.full_url)
        self.assertIn('responseJsonSchema',json.loads(request.data)['generationConfig'])
        self.assertIn('Hiring a Python engineer.',d['body_html'])
    def test_bad_structured_types_rejected(self):
        from rest_framework.exceptions import ValidationError
        for plan in [None,{'opening_style':[],'closing_style':'question','signal_ids':[]},{'opening_style':'direct','closing_style':'question','signal_ids':['fabricated']}]:
            with self.assertRaises(ValidationError):validate_plan(plan,{'verified_signals':[]})
    def test_cta_url_does_not_allow_unresolved_merge_fields(self):
        r=self.client.post('/api/v1/email-templates/',{'name':'Bad CTA','subject':'Hello','body_html':'<p>Hello</p>','cta_label':'Read more','cta_url':'https://enter.example/{{company_name}}'},format='json')
        self.assertEqual(r.status_code,400)

    def test_bulk_review_cap_and_forged_status_cannot_approve(self):
        d=self.generate()
        self.assertEqual(self.client.post('/api/v1/email-drafts/bulk-decision/',{'items':[{'id':d['id'],'expected_revision':1,'decision':'approved'}]*26},format='json').status_code,400)
        r=self.client.patch(f"/api/v1/email-drafts/{d['id']}/",{'expected_revision':1,'status':'approved'},format='json')
        self.assertEqual(r.status_code,200);self.assertEqual(r.data['status'],'pending')
        self.assertEqual(EmailApproval.objects.count(),0)

class DraftConcurrencyTests(TransactionTestCase):
    def test_concurrent_generate_creates_one_draft(self):
        bd=get_user_model().objects.create_user('concurrent-draft-bd')
        company=Company.objects.create(owner=bd,name='Concurrent fictional',domain='concurrentdraft.example')
        contact=Contact.objects.create(company=company,name='Sam CTO',email='sam@concurrentdraft.example')
        campaign=Campaign.objects.create(owner=bd,name='Newsletter',kind='newsletter')
        recipient=CampaignRecipient.objects.create(campaign=campaign,contact=contact,email=contact.email)
        def worker():
            close_old_connections()
            try:
                d,created=generate_draft(bd,recipient.pk);return str(d.pk),created
            finally:close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:worker(),range(2)))
        self.assertEqual(len({result[0] for result in results}),1);self.assertEqual(sum(result[1] for result in results),1)

    def test_concurrent_approval_records_one_decision(self):
        from rest_framework.exceptions import APIException
        bd=get_user_model().objects.create_user('concurrent-review-bd')
        company=Company.objects.create(owner=bd,name='Fictional Review',domain='concurrentreview.example')
        contact=Contact.objects.create(company=company,name='Sam CTO',email='sam@concurrentreview.example')
        campaign=Campaign.objects.create(owner=bd,name='Review newsletter',kind='newsletter')
        recipient=CampaignRecipient.objects.create(campaign=campaign,contact=contact,email=contact.email)
        draft,_=generate_draft(bd,recipient.pk)
        submit_draft(bd,draft.pk,draft.revision)
        def worker():
            close_old_connections()
            try:
                decide(bd,draft.pk,1,'approved');return True
            except APIException:return False
            finally:close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:worker(),range(2)))
        self.assertEqual(sum(results),1);self.assertEqual(EmailApproval.objects.count(),1)
