"""Permitted job discovery and previous-client import. Paid search is explicit only."""
import csv,io,re
from decimal import Decimal
from django.db import transaction
from rest_framework import serializers
from rest_framework.exceptions import ValidationError,PermissionDenied
from .models import Company,BusinessSignal
from .normalization import normalize_domain
from .services import audit

def lever(company,actor,result):
    from .discovery_providers import fetch_json,process_jobs
    board=company['board']
    if not re.fullmatch(r'[a-zA-Z0-9_-]+',board):raise ValueError('Invalid Lever board')
    payload=fetch_json(f'https://api.lever.co/v0/postings/{board}?mode=json')
    if not isinstance(payload,list) or any(not isinstance(v,dict) for v in payload):raise ValueError('Unexpected Lever response')
    jobs=[{'id':v.get('id'),'title':v.get('text',''),'absolute_url':v.get('hostedUrl',''),'location':{'name':(v.get('categories') or {}).get('location','')}} for v in payload]
    return process_jobs(company,actor,result,jobs,'Lever public job API','Lever')

@transaction.atomic
def import_clients(text,actor):
    from .selectors import visible
    if len(text.encode())>1_000_000:raise ValidationError('CSV limit: 1 MB.')
    reader=csv.DictReader(io.StringIO(text.lstrip('\ufeff')),strict=True)
    allowed={'company_name','domain','greenhouse_board','lever_board','country','sector'}
    if not reader.fieldnames or not {'company_name','domain'}.issubset(reader.fieldnames) or len(reader.fieldnames)!=len(set(reader.fieldnames)) or not set(reader.fieldnames)<=allowed:raise ValidationError('Headers: company_name,domain; optional greenhouse_board,lever_board,country,sector.')
    created=updated=0
    try:
        for number,row in enumerate(reader,2):
            if number>501:raise ValidationError('500-row limit.')
            if None in row:raise ValidationError(f'Row {number}: extra columns.')
            class Input(serializers.Serializer):
                company_name=serializers.CharField(max_length=200)
                domain=serializers.CharField(max_length=300)
                country=serializers.CharField(max_length=100,required=False,allow_blank=True,default='')
                sector=serializers.CharField(max_length=100,required=False,allow_blank=True,default='')
                greenhouse_board=serializers.RegexField(r'^[a-zA-Z0-9_-]*$',max_length=100,required=False,allow_blank=True,default='')
                lever_board=serializers.RegexField(r'^[a-zA-Z0-9_-]*$',max_length=100,required=False,allow_blank=True,default='')
            d=Input(data={k:v or '' for k,v in row.items()});d.is_valid(raise_exception=True);v=d.validated_data
            try:domain=normalize_domain(v['domain'])
            except Exception:raise ValidationError(f'Row {number}: invalid domain.')
            company,new=Company.objects.get_or_create(domain=domain,defaults={'name':v['company_name'],'owner':actor})
            if not actor.is_administrator and company.owner_id!=actor.pk:raise PermissionDenied('Company unavailable; ownership review required.')
            company.is_previous_client=True
            for name in ['country','sector','greenhouse_board','lever_board']:
                if v[name]:setattr(company,name,v[name])
            company.save();audit(actor,'previous_client_import',company);created+=new;updated+=not new
            match_reactivation(company,actor)
    except csv.Error:raise ValidationError('Malformed CSV.')
    if not created and not updated:raise ValidationError('CSV has no rows.')
    return {'created':created,'updated':updated}

def match_reactivation(company,actor,result=None):
    from .discovery import DiscoveryInput,ingest
    from .discovery_providers import add_counts
    if not company.is_previous_client:return
    active_keys=BusinessSignal.objects.filter(company=company,kind='niche_hiring',is_active=True).values('source_key')
    BusinessSignal.objects.filter(company=company,kind='reactivation',is_active=True).exclude(source_key__in=active_keys).update(is_active=False)
    signals=BusinessSignal.objects.filter(company=company,kind='niche_hiring',is_active=True).select_related('evidence')
    for signal in signals:
        d=DiscoveryInput(data={'company_name':company.name,'domain':company.domain,'kind':'reactivation','source':signal.evidence.source,'source_url':signal.evidence.source_url,'evidence':'Previous ENTER client; current published hiring signal. '+signal.evidence.excerpt,'detected_at':signal.detected_at})
        d.is_valid(raise_exception=True);obj,counts=ingest(d.validated_data,actor)
        BusinessSignal.objects.filter(pk=obj.pk).update(provider=signal.provider,provider_id=signal.provider_id,is_active=True,last_seen_at=signal.last_seen_at,first_seen_at=signal.first_seen_at)
        if result is not None:
            add_counts(result,counts)
            if counts['signals_created'] and 'opportunity_ids' in result:result['opportunity_ids'].append(str(obj.pk))

def theirstack_request():
    """India job location; company HQ is checked separately on each result."""
    seen=[int(v) for v in BusinessSignal.objects.filter(provider='theirstack').exclude(provider_id='').values_list('provider_id',flat=True) if v.isdigit()]
    return {'page':0,'limit':5,'posted_at_max_age_days':30,
        'job_title_or':['AI Engineer','ML Engineer','LLM Engineer','Machine Learning Engineer','AI Research Engineer','Generative AI Engineer','MLOps Engineer','AI Infrastructure Engineer','Software Development Engineer','Software Engineer','Python Engineer','Backend Engineer','Back-End Engineer','Frontend Engineer','Front-End Engineer','Fullstack Engineer','Full-Stack Engineer','Full Stack Engineer','Engineering Manager','Head of Engineering','Director of Engineering','CTO'],
        'company_country_code_or':['IN'],'is_closed':False,'job_country_code_or':['IN'],'job_id_not':list(dict.fromkeys(seen))}

def headquarters_country(profile):
    from .normalization import india_based,us_based
    code=str(profile.get('country_code') or '').strip().upper();country=str(profile.get('country') or '').strip()
    if code and country and ((code=='IN' and not india_based(country)) or (code=='US' and not us_based(country))):return None
    if code=='IN' or (not code and india_based(country)):return 'India'
    if code=='US' or (not code and us_based(country)):return 'United States'
    return None

def provider_company_allowed(domain,country):
    from .normalization import india_based,confirmed_us_india_expansion
    existing=Company.objects.filter(domain=domain).first()
    if existing and not existing.country:return False
    if existing and existing.country and ((india_based(existing.country))!=(country=='India')):return False
    return country=='India' or bool(existing and confirmed_us_india_expansion(existing))

def save_provider_profile(actor,company,provider,country,employee_count,source_url,industry=None):
    from .models import AuditEvent
    previous=AuditEvent.objects.filter(action='provider_company_profile',entity_type='crm.Company',entity_id=str(company.pk)).first()
    size=employee_count if isinstance(employee_count,int) and not isinstance(employee_count,bool) and employee_count>0 else ((previous.metadata.get('employee_count')) if previous else None)
    metadata={'provider':provider,'headquarters_country':country,'employee_count':size,'source_url':source_url}
    if isinstance(industry,str) and industry.strip():metadata['industry']=industry[:200]
    elif previous and previous.metadata.get('industry'):metadata['industry']=previous.metadata['industry']
    if not previous or previous.metadata!=metadata:audit(actor,'provider_company_profile',company,metadata)
    if country=='India' and not AuditEvent.objects.filter(action='confirm_india_base',entity_type='crm.Company',entity_id=str(company.pk)).exists():audit(actor,'confirm_india_base',company,{'source_url':source_url,'method':provider+' explicit company headquarters field; separate from job location','country':country})

def broader_discovery(actor,confirmed):
    from .contact_providers import claim_operation,finish_operation,request_provider
    from .discovery_providers import base_row,add_counts,observe_job
    from .discovery import ingest
    from .free_discovery import technical_role
    from .news_discovery import published
    from .normalization import normalize_domain
    params=theirstack_request()
    # Imported IDs change the search filters; a stable owner/operation key also
    # prevents two clicks from spending again just because the first imported IDs.
    key,usage,cached=claim_operation(actor,None,'theirstack','jobs-search',{'market':'India','version':2},'5',confirmed)
    if cached is not None:return {**cached,'cached':True,'credits':'0'}
    try:
        payload=request_provider(usage,'jobs/search',body=params)
        rows=payload.get('data',[])
        if not isinstance(rows,list):raise ValidationError('Unexpected TheirStack response.')
        result={'companies_created':0,'contacts_created':0,'signals_created':0,'duplicates':0,'skipped':0,'skip_reasons':{},'usage_id':str(usage.pk)}
        def skip(reason):result['skipped']+=1;result['skip_reasons'][reason]=result['skip_reasons'].get(reason,0)+1
        for row in rows[:5]:
            if not isinstance(row,dict):skip('malformed');continue
            if row.get('closed_at'):skip('closed');continue
            c=row.get('company_object') or {}
            if not isinstance(c,dict):skip('missing_headquarters');continue
            country=headquarters_country(c)
            locations=row.get('locations') or []
            india_job=any(isinstance(v,dict) and v.get('country_code')=='IN' for v in locations) if locations else row.get('country_code')=='IN' or str(row.get('country','')).lower() in ['india','in']
            domain=c.get('domain');name=c.get('name') or row.get('company');url=row.get('url');title=row.get('job_title')
            if not all(isinstance(v,str) and v for v in [domain,name,url,title]) or not technical_role(title):skip('irrelevant_or_missing_identity');continue
            try:domain=normalize_domain(domain)
            except Exception:skip('invalid_domain');continue
            if not country or not india_job:skip('headquarters_or_india_job_unconfirmed');continue
            if not provider_company_allowed(domain,country):skip('US_expansion_requires_verified_evidence' if country=='United States' else 'headquarters_conflict');continue
            try:
                text=f'Published vacancy: {title} at {name}. Company headquarters: {country}. Job location: {row.get("location") or "India (provider job geography)"}. Hiring requirement: {str(row.get("description") or "See original vacancy for full requirements")[:4000]}. Provider job ID: {row.get("id","")}. Provider posting date: {row.get("date_posted") or "Not provided"}. Unverified provider data; confirm the current vacancy at the original source.'
                values=base_row({'name':name,'domain':domain,'country':country},'niche_hiring','TheirStack jobs API',url,text)
                signal,counts=ingest(values,actor);signal=observe_job(actor,signal,values)
                BusinessSignal.objects.filter(pk=signal.pk).update(provider='theirstack',provider_id=str(row.get('id',''))[:200]);add_counts(result,counts)
                date=published(row.get('date_posted'))
                if date and counts['signals_created']:
                    from .models import Evidence
                    Evidence.objects.filter(pk=signal.evidence_id).update(published_at=date)
                save_provider_profile(actor,signal.company,'TheirStack',country,c.get('employee_count'),url,c.get('industry'))
                match_reactivation(signal.company,actor,result)
            except (ValidationError,PermissionDenied):skip('identity_or_ownership_requires_review')
        result['credits']=str(usage.actual_credits) if usage.actual_credits is not None else 'unknown; reserved 5'
        record_broader_result(actor,usage,result);finish_operation(key,result,hours=24)
        return result
    except Exception:
        finish_operation(key);raise

@transaction.atomic
def record_broader_result(actor,usage,result):
    from .models import DiscoverySchedule
    from django.utils import timezone
    schedule,_=DiscoverySchedule.objects.select_for_update().get_or_create(owner=actor)
    previous=schedule.last_result or {};now=timezone.now().isoformat()
    reports=[r for r in previous.get('source_reports',[]) if r.get('provider')!='TheirStack']
    reports.append({'provider':'TheirStack','status':'ok','jobs_observed':result['signals_created'],'jobs_available':int(usage.actual_credits or usage.reserved_credits)})
    schedule.last_result={**previous,**result,'source_reports':reports,'last_success':now,'provider_success':{**previous.get('provider_success',{}),'TheirStack':now}}
    schedule.save(update_fields=['last_result','updated_at'])
    audit(actor,'broader_discovery',usage,result)
