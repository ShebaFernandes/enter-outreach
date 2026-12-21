from datetime import timedelta
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.db import connection, IntegrityError, transaction
from django.utils import timezone
from rest_framework.test import APIClient
from crm.models import Company, Contact, Evidence, BusinessSignal, Lead, LeadStatusHistory, AuditEvent
from crm import services

class FoundationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.a = User.objects.create_user('alex', password='Local-Test-Password-456')
        cls.b = User.objects.create_user('blair', password='Local-Test-Password-456')
        cls.admin = User.objects.create_user('manager', role='admin', password='Local-Test-Password-456')
        cls.company = Company.objects.create(name='Fictional Orbit', domain='WWW.Orbit.example', owner=cls.a)
        cls.other = Company.objects.create(name='Fictional Other', domain='other.example', owner=cls.b)
        cls.contact = Contact.objects.create(company=cls.company, name='Fictional Pat', email='pat@orbit.example')
        cls.lead = Lead.objects.create(company=cls.company, contact=cls.contact, owner=cls.a)
        cls.evidence = Evidence.objects.create(company=cls.company, source='Fictional notice', source_url='https://orbit.example/jobs', excerpt='Fictional hiring announcement')
        cls.signal = BusinessSignal.objects.create(company=cls.company, evidence=cls.evidence, kind='niche_hiring', summary='Fictional hiring')
    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.a)
    def test_postgres_and_migrations(self):
        self.assertEqual(connection.vendor, 'postgresql')
        self.assertEqual(connection.settings_dict['NAME'], 'test_enter_outreach_phase1')
        with connection.cursor() as cur:
            cur.execute("SELECT count(*) FROM django_migrations WHERE app IN ('accounts','crm') AND name='0001_initial'")
            self.assertEqual(cur.fetchone()[0], 2)
    def test_domain_normalization_duplicate(self):
        self.assertEqual(self.company.domain, 'orbit.example')
        r = self.client.post('/api/v1/companies/', {'name':'Duplicate','domain':'https://www.orbit.example/jobs'})
        self.assertEqual(r.status_code, 400)
    def test_constraints(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Contact.objects.create(company=self.company, name='Duplicate', email='PAT@ORBIT.EXAMPLE')
        with self.assertRaises(IntegrityError), transaction.atomic():
            Lead.objects.create(company=self.company, owner=self.a)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Evidence.objects.create(company=self.company, source='x', source_url='https://orbit.example', excerpt='x', verification_status='verified')
    def test_anonymous_denied(self):
        self.client.force_authenticate(None)
        for route in ['companies','contacts','evidence','signals','leads','auth/me']:
            self.assertEqual(self.client.get('/api/v1/'+route+'/').status_code, 403)
    def test_related_isolation(self):
        self.client.force_authenticate(self.b)
        for route, obj in [('companies',self.company),('contacts',self.contact),('evidence',self.evidence),('signals',self.signal),('leads',self.lead)]:
            self.assertEqual(self.client.get(f'/api/v1/{route}/{obj.pk}/').status_code, 404)
            response = self.client.get(f'/api/v1/{route}/', {'search':'Orbit','company':str(self.company.pk),'owner':self.a.pk})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data['count'], 0)
        for action in ['rescore','transition','assign']:
            self.assertEqual(self.client.post(f'/api/v1/leads/{self.lead.pk}/{action}/',{}).status_code,404)
        self.assertEqual(self.client.get(f'/api/v1/leads/{self.lead.pk}/history/').status_code,404)
    def test_cannot_link_other_company(self):
        r=self.client.post('/api/v1/contacts/',{'company':str(self.other.pk),'name':'Bad link','email':'fake@example.com'})
        self.assertEqual(r.status_code,400)
        r=self.client.post('/api/v1/leads/',{'company':str(self.other.pk),'contact':str(self.contact.pk)})
        self.assertEqual(r.status_code,400)
    def test_status_transition_and_audit(self):
        url=f'/api/v1/leads/{self.lead.pk}/transition/'
        self.assertEqual(self.client.post(url,{'status':'qualified','reason':'skip'}).status_code,400)
        self.assertEqual(self.client.post(url,{'status':'qualifying','reason':'Review evidence'}).status_code,200)
        self.assertEqual(LeadStatusHistory.objects.get().from_status,'discovered')
        self.assertEqual(AuditEvent.objects.get().action,'transition')
    def test_assignment_transfers_access(self):
        url=f'/api/v1/leads/{self.lead.pk}/assign/'
        self.assertEqual(self.client.post(url,{'owner':self.b.pk}).status_code,403)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.post(url,{'owner':self.b.pk}).status_code,200)
        self.client.force_authenticate(self.a)
        self.assertEqual(self.client.get(f'/api/v1/companies/{self.company.pk}/').status_code,404)
        self.client.force_authenticate(self.b)
        self.assertEqual(self.client.get(f'/api/v1/contacts/{self.contact.pk}/').status_code,200)
    def test_score_verified_only_and_deduplication(self):
        self.assertEqual(services.rescore(self.lead,self.a).score,0)
        self.evidence.verification_status='verified'
        self.evidence.verified_at=timezone.now()
        self.evidence.verified_by=self.admin
        self.evidence.save()
        other_evidence=Evidence.objects.create(company=self.company,source='Second fictional source',source_url='https://orbit.example/another-job',excerpt='Related claim',verification_status='verified',verified_at=timezone.now(),verified_by=self.admin)
        BusinessSignal.objects.create(company=self.company,evidence=other_evidence,kind='niche_hiring',summary='Repeated claim')
        self.assertEqual(services.rescore(self.lead,self.a).score,25)
        self.evidence.detected_at=timezone.now()-timedelta(days=100)
        self.evidence.save()
        other_evidence.detected_at=timezone.now()-timedelta(days=100)
        other_evidence.save()
        self.assertEqual(services.rescore(self.lead,self.a).score,0)
    def test_verification_admin_and_edit_invalidates(self):
        url=f'/api/v1/evidence/{self.evidence.pk}/'
        self.assertEqual(self.client.patch(url,{'verification_status':'verified'}).status_code,400)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.patch(url,{'verification_status':'verified'}).status_code,200)
        self.client.force_authenticate(self.a)
        self.assertEqual(self.client.patch(url,{'excerpt':'Changed fictional claim'}).status_code,200)
        self.evidence.refresh_from_db()
        self.assertEqual(self.evidence.verification_status,'unverified')
    def test_validation_and_filters(self):
        self.assertEqual(self.client.get('/api/v1/contacts/?company=bad-uuid').status_code,400)
        self.assertEqual(self.client.post('/api/v1/companies/',{'name':'Invalid','domain':'hello@bad.example'}).status_code,400)
        self.assertEqual(self.client.post('/api/v1/signals/',{'company':str(self.company.pk),'evidence':str(self.evidence.pk),'kind':'talent','summary':'No consent'}).status_code,400)
    def test_create_is_audited(self):
        r=self.client.post('/api/v1/companies/',{'name':'Fictional Nimbus','domain':'nimbus.example'})
        self.assertEqual(r.status_code,201)
        self.assertEqual(AuditEvent.objects.get().actor,self.a)
    def test_csrf_login_session_logout(self):
        client=APIClient(enforce_csrf_checks=True)
        self.assertEqual(client.post('/api/v1/auth/login/',{'username':'alex','password':'Local-Test-Password-456'}).status_code,403)
        token=client.get('/api/v1/auth/csrf/').data['csrfToken']
        self.assertEqual(client.post('/api/v1/auth/login/',{'username':'alex','password':'Local-Test-Password-456'},HTTP_X_CSRFTOKEN=token).status_code,200)
        self.assertEqual(client.get('/api/v1/auth/me/').status_code,200)
        self.assertEqual(client.post('/api/v1/companies/',{'name':'No CSRF'}).status_code,403)
        token=client.get('/api/v1/auth/csrf/').data['csrfToken']
        self.assertEqual(client.post('/api/v1/auth/logout/',HTTP_X_CSRFTOKEN=token).status_code,204)
        self.assertEqual(client.get('/api/v1/auth/me/').status_code,403)
    def test_health(self):
        self.assertEqual(self.client.get('/api/v1/health/ready/').status_code,200)
        self.assertEqual(self.client.get('/api/v1/health/live/').status_code,200)
    def test_quick_create_and_dashboard(self):
        payload={'company_name':'Fictional Swift','domain':'swift.example','contact_name':'Fictional Drew','email':'drew@swift.example'}
        result=self.client.post('/api/v1/leads/quick-create/',payload)
        self.assertEqual(result.status_code,201)
        self.assertEqual(AuditEvent.objects.count(),3)
        self.assertEqual(LeadStatusHistory.objects.count(),1)
        self.assertEqual(self.client.post('/api/v1/leads/quick-create/',payload).status_code,400)
        self.assertEqual(Company.objects.filter(domain='swift.example').count(),1)
        response=self.client.get('/api/v1/dashboard/')
        self.assertEqual(response.data['leads'],2)
        self.assertEqual(response.data['emails_sent'],0)
        self.assertFalse(response.data['sending_enabled'])
    def test_cross_company_relationships(self):
        other_contact=Contact.objects.create(company=self.other,name='Other person',email='person@other.example')
        self.client.force_authenticate(self.admin)
        response=self.client.patch(f'/api/v1/leads/{self.lead.pk}/',{'contact':str(other_contact.pk)})
        self.assertEqual(response.status_code,400)
        response=self.client.post('/api/v1/signals/',{'company':str(self.other.pk),'evidence':str(self.evidence.pk),'kind':'funding','summary':'Wrong relationship'})
        self.assertEqual(response.status_code,400)
    def test_audit_admin_only(self):
        services.audit(self.a,'review',self.lead)
        self.assertEqual(self.client.get('/api/v1/audit-events/').status_code,403)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.get('/api/v1/audit-events/').data['count'],1)
    def test_schema_authenticated(self):
        self.client.force_login(self.a)
        response=self.client.get('/api/v1/schema/')
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()['openapi'],'3.0.3')
