"""Company-centric Opportunities: scoped queries, readiness and evidence-backed actions."""
from datetime import timedelta
from django.db import transaction
from django.db.models import Q, Exists, OuterRef, Case, When, Value, CharField, IntegerField
from django.db.models.functions import Concat, Cast
from django.utils import timezone
from rest_framework.exceptions import ValidationError, PermissionDenied
from .models import Company, Contact, BusinessSignal, Evidence, Lead, AuditEvent, Suppression, CampaignRecipient
from .selectors import visible
from .services import audit, transition, rescore

KINDS=['funding','niche_hiring','long_open','leadership','india_expansion','reactivation']
GENERIC={'info','hello','support','sales','contact','careers','jobs','admin','noreply','no-reply'}

# Advisory source signals; never a substitute for evidence review or lead qualification.
AGENCY_PATTERN=r'\b(staffing|recruitment agency|recruiting agency|human resources services|our client|on behalf of.{0,60}client|hiring for.{0,40}client)\b'
DIRECT_PATTERN=r'(our own.{0,50}(product|platform|AI|ecosystem)|our (product|engineering) team|employer public job API)'

def employer_assessment(company):
    import re
    facts=list(company.signals.filter(is_active=True,kind__in=['niche_hiring','long_open','reactivation']).filter(current_signal_query()).select_related('evidence'))
    text='\n'.join(s.evidence.excerpt for s in facts)
    profile=AuditEvent.objects.filter(action='provider_company_profile',entity_type='crm.Company',entity_id=str(company.pk)).first()
    industry=str((profile.metadata if profile else {}).get('industry') or company.sector or '')
    reasons=[];classification='needs_review';priority=1
    if re.search(AGENCY_PATTERN,industry+' '+text,re.I):
        classification='possible_intermediary';priority=2;reasons.append('Recruitment/staffing or client-advertising evidence: confirm the direct employer and mandate before outreach.')
    elif re.search(r'\b(HR|recruitment|talent solutions|protalent)\b',company.name,re.I):
        classification='needs_review';priority=1;reasons.append('Company name suggests recruitment services; identity and employer responsibility need manual review.')
    elif facts and (any(s.provider in ['greenhouse','lever'] for s in facts) or re.search(DIRECT_PATTERN,text,re.I)):
        classification='direct_employer_candidate';priority=0;reasons.append('Employer-board or own-product hiring evidence supports prioritising this company; source review is still required.')
    else:reasons.append('Direct-employer hiring responsibility is not established by the saved evidence.')
    # Conflicting title headings are a source-quality warning, not a reason to delete.
    def conflicting_headings(excerpt):
        titles=re.findall(r"(?:we['’]re hiring|job title)\s*[:!|–-]+\s*([^\n<]{3,100})",excerpt,re.I)
        return len({re.sub(r'[^a-z ]','',t.lower()).strip(' |') for t in titles})>1
    if any(conflicting_headings(s.evidence.excerpt) for s in facts):
        reasons.append('The vacancy contains conflicting title headings; confirm the actual role at the source.')
        if classification=='direct_employer_candidate':classification='needs_review';priority=1
    return {'classification':classification,'priority':priority,'relevance':{'direct_employer_candidate':'Priority employer candidate','possible_intermediary':'Intermediary — manual review','needs_review':'Needs manual review'}[classification],
        'hiring':'Relevant hiring signal saved; confirm it is open and identify the end employer.' if facts else 'No current relevant hiring requirement established. Funding alone does not establish hiring.',
        'note':' '.join(reasons),'headquarters':company.country or 'Unconfirmed','links':[{'label':s.evidence.source,'url':s.evidence.source_url} for s in facts[:3]],'automatic_qualification':False}

def prioritised_companies(qs):
    agency=Evidence.objects.filter(company_id=OuterRef('pk'),excerpt__iregex=AGENCY_PATTERN.replace(r'\b',r'\y'))
    agency_profile=AuditEvent.objects.filter(action='provider_company_profile',entity_type='crm.Company',entity_id=Cast(OuterRef('pk'),CharField()),metadata__industry__iregex=AGENCY_PATTERN.replace(r'\b',r'\y'))
    direct=BusinessSignal.objects.filter(company_id=OuterRef('pk'),kind__in=['niche_hiring','long_open','reactivation']).filter(current_signal_query()).filter(Q(provider__in=['greenhouse','lever'])|Q(evidence__excerpt__iregex=DIRECT_PATTERN))
    # Multiple headings in one vacancy warrant review; separate job records do not.
    headings=r"(?s)(we['’]re hiring|job title)\s*[:!|–-]+.+(we['’]re hiring|job title)\s*[:!|–-]+"
    heading_review=BusinessSignal.objects.filter(company_id=OuterRef('pk'),kind__in=['niche_hiring','long_open','reactivation'],evidence__excerpt__iregex=headings).filter(current_signal_query())
    return qs.annotate(employer_intermediary=Exists(agency)|Exists(agency_profile),employer_heading_review=Exists(heading_review),employer_direct=Exists(direct)).annotate(business_priority=Case(When(Q(employer_intermediary=True)|Q(sector__iregex=AGENCY_PATTERN.replace(r'\b',r'\y')),then=Value(2)),When(Q(employer_heading_review=True)|Q(name__iregex=r'\y(HR|recruitment|talent solutions|protalent)\y'),then=Value(1)),When(employer_direct=True,then=Value(0)),default=Value(1),output_field=IntegerField()))

def current_signal_query(now=None):
    """Funding is recent for 30 days; undated funding is never assumed recent.
    Other signals retain the established 90-day review window. Observation dates
    describe monitoring, never an invented vacancy publication date.
    """
    now=now or timezone.now()
    dated=Q(evidence__published_at__lte=now)
    funding=Q(kind='funding',evidence__published_at__gte=now-timedelta(days=30))&dated
    other=(~Q(kind='funding'))&((Q(evidence__published_at__gte=now-timedelta(days=90))&dated)|Q(evidence__published_at__isnull=True,detected_at__gte=now-timedelta(days=90),detected_at__lte=now))
    return Q(is_active=True)&(funding|other)

def company_query(actor):
    now=timezone.now()
    verified=BusinessSignal.objects.filter(company_id=OuterRef('pk'),kind__in=KINDS,is_active=True,
        evidence__verification_status='verified',detected_at__lte=now,evidence__detected_at__lte=now).filter(current_signal_query(now))
    primary=Contact.objects.filter(pk=OuterRef('leads__contact_id'),company_id=OuterRef('pk'),decision_maker_confirmed=True,
        email_verification_status='verified',email_verification_provider='hunter',email_verified_at__gte=now-timedelta(days=30),email__iendswith=Concat(Value('@'),OuterRef('domain'))).exclude(title='').exclude(source_url='')
    primary=primary.exclude(email__iregex=r'^(info|hello|support|sales|contact|careers|jobs|admin|noreply|no-reply)@').exclude(email__iendswith='.example')
    current=BusinessSignal.objects.filter(company_id=OuterRef('pk'),kind__in=KINDS,is_active=True).filter(current_signal_query(now))
    qs=visible(Company.objects.all(),actor)
    return qs.annotate(reviewed=Exists(verified),current_signal=Exists(current),handed_off=Exists(CampaignRecipient.objects.filter(contact__company_id=OuterRef('pk'))),eligible_contact=Exists(primary),
        has_verified_contact=Exists(Contact.objects.filter(company_id=OuterRef('pk'),email_verification_status='verified',email_verification_provider='hunter',email_verified_at__gte=now-timedelta(days=30))),
        blocked=Exists(Suppression.objects.filter(email__iexact=OuterRef('leads__contact__email'))),
        talent_restricted=Exists(BusinessSignal.objects.filter(company_id=OuterRef('pk'),kind='talent')),
        contacted=Exists(CampaignRecipient.objects.filter(contact__company_id=OuterRef('pk'),email_drafts__delivery__state='sent')),
    ).annotate(ready=Case(When(reviewed=True,eligible_contact=True,blocked=False,talent_restricted=False,leads__status='qualified',then=Value(True)),default=Value(False))).annotate(
        opportunity_status=Case(When(leads__status='disqualified',then=Value('disqualified')),
            When(handed_off=True,then=Value('in_outreach')),When(reviewed=False,then=Value('needs_review')),When(ready=True,then=Value('ready')),
            When(leads__status='qualified',then=Value('qualified')),When(leads__contact__isnull=True,then=Value('needs_contact')),
            default=Value('discovered'),output_field=CharField())).prefetch_related('leads__contact','signals__evidence','contacts')

def readiness(company):
    reasons=[]
    lead=next(iter(company.leads.all()),None)
    if not company.reviewed:reasons.append('Review relevant evidence')
    if not lead or lead.status!='qualified':reasons.append('Qualify opportunity')
    if not lead or not lead.contact_id:reasons.append('Select a primary contact')
    elif not company.eligible_contact:reasons.append('Confirm decision-maker and verify professional email')
    if company.blocked:reasons.append('Contact is suppressed')
    if company.talent_restricted:reasons.append('Candidate outreach restricted')
    return {'ready':company.ready,'reasons':reasons}

def workflow(company):
    """Presentation derived from the same readiness annotations used by handoff."""
    lead=next(iter(company.leads.all()),None)
    contact=lead.contact if lead and lead.contact_id else None
    campaign=CampaignRecipient.objects.filter(contact__company=company).order_by('created_at').values_list('campaign_id',flat=True).first()
    checks=[{'label':'Evidence reviewed','done':company.reviewed},{'label':'Decision-maker selected','done':bool(contact and contact.decision_maker_confirmed and contact.title and contact.source_url)},
            {'label':'Email eligible','done':company.eligible_contact and not company.blocked and not company.talent_restricted},{'label':'BD qualified','done':bool(lead and lead.status=='qualified')}]
    if campaign:action='view_campaign'
    elif not company.reviewed:action='review_evidence'
    elif not contact:action='find_contact' if not company.contacts.all() else 'select_contact'
    elif not contact.decision_maker_confirmed or not contact.title or not contact.source_url:action='select_contact'
    elif company.blocked or company.talent_restricted or contact.email.rsplit('@',1)[-1].lower()!=company.domain or contact.email.split('@')[0].lower() in GENERIC or contact.email_verification_status in ['invalid','accept_all']:action='review_contact'
    elif not company.eligible_contact:action='verify_email'
    elif not lead or lead.status!='qualified':action='qualify'
    else:action='prepare_outreach'
    return {'action':action,'campaign_id':str(campaign) if campaign else None,'checks':checks,'historical':not company.current_signal and bool(company.signals.all())}

def lock_company(company,actor):
    company=Company.objects.select_for_update().get(pk=company.pk)
    if not actor.is_administrator and company.owner_id!=actor.pk:raise PermissionDenied('Company ownership changed.')
    return company

def rescore_company(company,actor):
    for lead in Lead.objects.filter(company=company):rescore(lead,actor)

@transaction.atomic
def review_evidence(company,actor,evidence_id,status,note):
    if not actor.is_administrator:raise PermissionDenied('Administrator evidence review required.')
    company=lock_company(company,actor)
    evidence=Evidence.objects.select_for_update().filter(company=company,pk=evidence_id).first()
    if not evidence:raise ValidationError('Evidence not found for this company.')
    if status not in ['verified','rejected','unverified'] or not note.strip():raise ValidationError('Review status and supporting review note required.')
    if status=='verified' and (not evidence.excerpt.strip() or not evidence.source_url):raise ValidationError('Source evidence required.')
    evidence.verification_status=status;evidence.verified_by=actor if status=='verified' else None;evidence.verified_at=timezone.now() if status=='verified' else None
    evidence.save();audit(actor,'evidence_review',evidence,{'status':status,'note':note});rescore_company(company,actor)

@transaction.atomic
def qualify(company,actor,status):
    company=lock_company(company,actor)
    lead,_=Lead.objects.get_or_create(company=company,defaults={'owner':company.owner})
    if status=='qualified' and not company_query(actor).get(pk=company.pk).reviewed:raise ValidationError('Review source evidence before qualification.')
    if status not in ['qualified','disqualified','qualifying']:raise ValidationError('Invalid qualification action.')
    if lead.status!=status:
        if status=='qualified' and lead.status!='qualifying':lead=transition(lead,actor,'qualifying','Opportunity review')
        lead=transition(lead,actor,status,'Opportunity review')
    rescore(lead,actor)

@transaction.atomic
def select_contact(company,actor,contact_id,confirmed):
    company=lock_company(company,actor)
    contact=Contact.objects.filter(company=company,pk=contact_id).first()
    if not contact:raise ValidationError('Contact must belong to this company.')
    if confirmed and (not contact.title.strip() or not contact.source_url):raise ValidationError('Designation and source URL required to confirm decision-maker.')
    contact.decision_maker_confirmed=confirmed;contact.save(update_fields=['decision_maker_confirmed','updated_at'])
    lead,_=Lead.objects.get_or_create(company=company,defaults={'owner':company.owner})
    lead.contact=contact;lead.save(update_fields=['contact','updated_at']);audit(actor,'primary_contact',contact,{'confirmed':confirmed})
