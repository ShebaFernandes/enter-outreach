"""Manual/CSV ingestion plus bounded, explicitly configured discovery providers."""
import calendar
import csv
import io
from datetime import timedelta, datetime, timezone as dt_timezone
from django.contrib.auth import get_user_model
from django.db import transaction
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from django.conf import settings
from rest_framework import serializers
from rest_framework.exceptions import ValidationError, PermissionDenied
from .models import Company, Contact, Evidence, BusinessSignal, Lead, LeadStatusHistory, DiscoverySchedule
from .normalization import normalize_domain, canonical_source, source_key
from .services import audit

class DiscoveryInput(serializers.Serializer):
    company_name = serializers.CharField(max_length=200)
    domain = serializers.CharField(max_length=300)
    country = serializers.CharField(max_length=100, required=False, default='', allow_blank=True)
    sector = serializers.CharField(max_length=100, required=False, default='', allow_blank=True)
    kind = serializers.ChoiceField(choices=BusinessSignal.Kind.choices)
    source = serializers.CharField(max_length=200)
    source_url = serializers.URLField(max_length=1000)
    evidence = serializers.CharField(max_length=10000)
    detected_at = serializers.DateTimeField(default=timezone.now)
    contact_name = serializers.CharField(max_length=200,required=False,default='',allow_blank=True)
    title = serializers.CharField(max_length=200, required=False, default='', allow_blank=True)
    email = serializers.EmailField(required=False,default='',allow_blank=True)
    email_verification_status = serializers.ChoiceField(choices=['unverified', 'unknown'], default='unverified', required=False)
    def validate(self,attrs):
        if bool(attrs.get('contact_name')) != bool(attrs.get('email')):
            raise ValidationError('Provide both contact name and email, or leave both blank. Never guess a contact.')
        return attrs
    def validate_domain(self, value):
        try:
            return normalize_domain(value)
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages)
    def validate_source_url(self, value):
        try:
            return canonical_source(value)
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages)
    def validate_detected_at(self, value):
        if value > timezone.now():
            raise ValidationError('Detection cannot be in the future.')
        return value
    def validate_email(self, value):
        return value.strip().lower()

@transaction.atomic
def ingest(row, actor, mock=False):
    # A user lock serializes manual/run/import operations for this owner.
    get_user_model().objects.select_for_update().get(pk=actor.pk)
    company, created_company = Company.objects.get_or_create(domain=row['domain'], defaults={
        'name': row['company_name'], 'country': row['country'], 'sector': row['sector'], 'owner': actor})
    company = Company.objects.select_for_update().get(pk=company.pk)
    if company.canonical_company_id:
        raise ValidationError('This company is retained identity history. Use the canonical company.')
    if not actor.is_administrator and company.owner_id != actor.pk:
        raise PermissionDenied('Company unavailable; ask an administrator to review ownership.')
    if created_company:
        audit(actor, 'discovery_company', company)
    contact=None;created_contact=False
    if row.get('email'):
        contact, created_contact = Contact.objects.get_or_create(company=company, email__iexact=row['email'], defaults={
            'email': row['email'], 'name': row['contact_name'], 'title': row['title'],
            'email_verification_status': 'mock_verified' if mock else row['email_verification_status']})
    if created_contact:
        audit(actor, 'discovery_contact', contact)
    key = source_key(row['source_url'])
    signal = BusinessSignal.objects.filter(company=company, kind=row['kind'], source_key=key).first()
    created_signal = signal is None
    if signal is None:
        evidence, created_evidence = Evidence.objects.get_or_create(company=company, source_url=row['source_url'], excerpt=row['evidence'], defaults={
            'source': row['source'], 'detected_at': row['detected_at']})
        if created_evidence:
            audit(actor, 'discovery_evidence', evidence)
        signal = BusinessSignal.objects.create(company=company, evidence=evidence, kind=row['kind'],
            summary=row['evidence'][:1000], detected_at=row['detected_at'], decision_maker=contact)
        audit(actor, 'discovery_signal', signal, {'mock': mock, 'talent_outreach_disabled': row['kind'] == 'talent'})
    elif contact and not signal.decision_maker_id:
        signal.decision_maker=contact;signal.save(update_fields=['decision_maker','updated_at'])
        audit(actor,'discovery_link_contact',signal)
    lead, created_lead = Lead.objects.get_or_create(company=company, defaults={'contact': contact, 'owner': company.owner})
    if created_lead:
        LeadStatusHistory.objects.create(lead=lead, actor=actor, to_status=lead.status, reason='Discovery import')
        audit(actor, 'discovery_lead', lead)
    elif contact and lead.contact_id is None:
        lead.contact=contact;lead.save(update_fields=['contact','updated_at'])
    return signal, {'companies_created': int(created_company), 'contacts_created': int(created_contact),
                    'signals_created': int(created_signal), 'duplicates': int(not created_signal)}

def mock_rows():
    # Stable dates and URLs make repeated and scheduled runs idempotent.
    names = ['Aster AI', 'Birch Engineering', 'Cobalt Robotics', 'Delta Cloud', 'Elm Systems', 'Fjord Analytics', 'Grove Talent']
    rows = []
    for index, (kind, label) in enumerate(BusinessSignal.Kind.choices):
        domain = names[index].split()[0].lower()+'.example'
        rows.append({'company_name': names[index]+' (fictional)', 'domain': domain,
            'country': 'United States' if index % 2 else 'India', 'sector': 'Technology', 'kind': kind,
            'source': 'ENTER fictional mock feed', 'source_url': f'https://{domain}/demo/{kind}',
            'evidence': f'Fictional demonstration only: {label}. Not a verified real-world event.',
            'detected_at': datetime(2026,12,1,tzinfo=dt_timezone.utc),
            'contact_name': f'Fictional Decision-maker {index+1}', 'title': 'CTO' if kind == 'leadership' else 'Engineering Director',
            'email': f'decision@{domain}', 'email_verification_status': 'unverified'})
    return rows

@transaction.atomic
def run_mock_discovery(actor):
    result = {'companies_created': 0, 'contacts_created': 0, 'signals_created': 0, 'duplicates': 0, 'unavailable': 0}
    for row in mock_rows():
        try:
            _, counts = ingest(row, actor, mock=True)
        except PermissionDenied:
            result['unavailable'] += 1
            continue
        for key, value in counts.items():
            result[key] += value
    return result

def run_discovery(actor):
    if settings.DISCOVERY_PROVIDER=='mock':return run_mock_discovery(actor)
    if settings.DISCOVERY_PROVIDER!='live':raise ValidationError('Unknown discovery provider configuration.')
    # Claim a bounded run before network requests, using the existing schedule record.
    with transaction.atomic():
        get_user_model().objects.select_for_update().get(pk=actor.pk)
        schedule,_=DiscoverySchedule.objects.get_or_create(owner=actor)
        now=timezone.now()
        if schedule.last_run_at and (now-schedule.last_run_at).total_seconds()<settings.DISCOVERY_MIN_RUN_SECONDS:
            return {'companies_created':0,'contacts_created':0,'signals_created':0,'duplicates':0,
                    'mode':'live','held':True,'detail':'Discovery cooldown: at most one run per hour. No API requests made.'}
        schedule.last_run_at=now;schedule.last_result={**schedule.last_result,'mode':'live','running':True}
        schedule.save(update_fields=['last_run_at','last_result','updated_at'])
    from .discovery_providers import run_live
    try:result=run_live(actor)
    except Exception:
        result={'companies_created':0,'contacts_created':0,'signals_created':0,'duplicates':0,'mode':'live','source_reports':[{'provider':'Scheduler','status':'error','detail':'Discovery failed; check local logs. No automatic retry.'}]}
    with transaction.atomic():
        schedule=DiscoverySchedule.objects.select_for_update().get(owner=actor)
        previous_success=schedule.last_result.get('provider_success',{})
        for report in result.get('source_reports',[]):
            if report.get('status')=='ok':previous_success[report['provider']]=timezone.now().isoformat()
        result['provider_success']=previous_success
        result['last_success']=timezone.now().isoformat() if result.get('companies_created') or result.get('signals_created') or any(v.get('status')=='ok' for v in result.get('source_reports',[])) else schedule.last_result.get('last_success')
        schedule.last_result=result
        if schedule.enabled:schedule.next_run_at=next_due(timezone.now(),schedule.frequency)
        schedule.save(update_fields=['last_result','next_run_at','updated_at'])
        audit(actor,'live_discovery',schedule,result)
    return result

def parse_csv(text):
    if len(text.encode('utf-8')) > 1_000_000:
        raise ValidationError('CSV limit is 1 MB.')
    try:
        reader = csv.DictReader(io.StringIO(text.lstrip('\ufeff')), strict=True)
        fields = set(DiscoveryInput().fields)
        required = {key for key, field in DiscoveryInput().fields.items() if field.required}
        if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames) or not required.issubset(reader.fieldnames):
            raise ValidationError({'headers': 'Unique headers required: '+', '.join(sorted(required))})
        if not set(reader.fieldnames).issubset(fields):
            raise ValidationError({'headers': 'Unknown columns: '+', '.join(sorted(set(reader.fieldnames)-fields))})
        rows, errors = [], []
        for number, raw in enumerate(reader, start=2):
            if number > 501:
                raise ValidationError('CSV limit is 500 data rows.')
            if None in raw:
                errors.append({'row': number, 'errors': 'Too many columns.'}); continue
            data = DiscoveryInput(data={k:v for k,v in raw.items() if v not in ['',None]})
            if data.is_valid():
                rows.append((number, data.validated_data))
            else:
                errors.append({'row': number, 'errors': data.errors})
        if not rows and not errors:
            raise ValidationError('CSV has no data rows.')
        return rows, errors
    except (csv.Error, UnicodeError):
        raise ValidationError('CSV must be valid UTF-8 with properly quoted fields.')

@transaction.atomic
def import_csv(text, actor):
    rows, errors = parse_csv(text)
    if errors:
        raise ValidationError({'detail': 'Nothing imported. Correct these rows and try again.', 'rows': errors})
    result = {'companies_created': 0, 'contacts_created': 0, 'signals_created': 0, 'duplicates': 0}
    # All or nothing, including ownership conflicts; no partially imported files.
    for _, row in rows:
        _, counts = ingest(row, actor)
        for key, value in counts.items():
            result[key] += value
    return result

def next_due(now, frequency):
    if frequency == 'monthly':
        month = now.month % 12 + 1
        year = now.year + (now.month == 12)
        return now.replace(year=year, month=month, day=min(now.day, calendar.monthrange(year,month)[1]))
    return now + timedelta(days=7 if frequency == 'weekly' else 1)

def tick_schedule(schedule_id):
    owner_id = DiscoverySchedule.objects.values_list('owner_id', flat=True).get(pk=schedule_id)
    with transaction.atomic():
        owner=get_user_model().objects.select_for_update().get(pk=owner_id)
        schedule=DiscoverySchedule.objects.select_for_update(skip_locked=True).filter(pk=schedule_id).first()
        now=timezone.now()
        if not schedule or not schedule.enabled or schedule.next_run_at>now or not owner.is_active:return None
        # Commit the claim before any provider request. A second worker sees a future due date.
        schedule.next_run_at=next_due(now,schedule.frequency)
        schedule.save(update_fields=['next_run_at','updated_at'])
    try:result=run_discovery(owner)
    except Exception:
        result={'error':'Scheduled discovery failed; no immediate retry.','source_reports':[{'provider':'Scheduler','status':'error','detail':'Scheduled discovery failed.'}]}
    with transaction.atomic():
        schedule=DiscoverySchedule.objects.select_for_update().get(pk=schedule_id)
        if not result.get('held'):
            schedule.last_result=result
            schedule.last_run_at=now
            schedule.save(update_fields=['last_result','last_run_at','updated_at'])
        audit(owner,'scheduled_discovery',schedule,result)
    return result
