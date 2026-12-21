"""Official PredictLeads v3 discovery; explicit per-request credits, no crawling.
Schema: docs.predictleads.com/schemas/open_api_schema.json (public v3 schema).
CompanyLite is NOT headquarters evidence. Unknown HQ remains a review candidate.
"""
import re
from datetime import timedelta
from django.db import transaction
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from rest_framework.exceptions import ValidationError,PermissionDenied
from .models import Company,BusinessSignal,Evidence,AuditEvent
from .services import audit
from .normalization import normalize_domain,india_based,us_based
from .discovery import DiscoveryInput,ingest
from .news_discovery import published
from .free_discovery import technical_role
from .contact_providers import claim_operation,finish_operation

SOURCES={'funding':'financing_events','hiring':'job_openings','leadership':'news_events','expansion':'news_events'}
def query(kind):
    if kind not in SOURCES:raise ValidationError('Choose funding, hiring, leadership or expansion.')
    since=(timezone.now()-timedelta(days=30)).date().isoformat()
    params={'limit':5,'company_location':'United States' if kind=='expansion' else 'India'}
    if kind=='hiring':params.update(active_only='true',location='India',found_at_from=since,title='engineer')
    elif kind=='funding':params.update(first_seen_at_from=since)
    else:params.update(found_at_from=since,categories='hires,promotes' if kind=='leadership' else 'expands_offices_to,expands_offices_in')
    return 'discover/'+SOURCES[kind],params

def related(record,relation,index):
    data=(record.get('relationships',{}).get(relation,{}) or {}).get('data')
    return index.get((data.get('type'),data.get('id')),{}) if isinstance(data,dict) else {}

def headquarters(attributes):
    countries={str(v.get('country') or '').strip() for v in attributes.get('location_data',[]) if isinstance(v,dict) and v.get('category')=='headquarters' and not v.get('fuzzy_match',False)}
    if len(countries)!=1:return ''
    country=countries.pop()
    return 'India' if india_based(country) else 'United States' if us_based(country) else 'Other'

def normalized_rows(payload,kind):
    """Resolve JSON:API relationships; never infer dates/HQ from detection/location."""
    if not isinstance(payload,dict) or not isinstance(payload.get('data'),list) or not isinstance(payload.get('included'),list):raise ValidationError('Malformed PredictLeads JSON:API response.')
    if len(payload['data'])>5:raise ValidationError('Provider exceeded the approved five-record response limit.')
    if any(not isinstance(v,dict) for v in payload['data']+payload['included']):raise ValidationError('Malformed PredictLeads records.')
    index={(v.get('type'),v.get('id')):v for v in payload['included']};rows=[];skipped=0
    for item in payload['data']:
        try:
            a=item.get('attributes') or {}
            expected={'funding':'financing_event','hiring':'job_opening','leadership':'news_event','expansion':'news_event'}[kind]
            if item.get('type')!=expected:raise ValueError()
            company=related(item,'company' if kind in ['funding','hiring'] else 'company1',index)
            ca=company.get('attributes') or {};domain=normalize_domain(ca.get('domain'));name=ca.get('company_name')
            if not domain or not isinstance(name,str) or not name.strip() or domain.endswith('.example'):raise ValueError()
            country=headquarters(ca)
            if country=='Other' or (country=='United States' and kind!='expansion') or (country=='India' and kind=='expansion'):raise ValueError()
            source='';date=None;signal_kind='';text=''
            if kind=='hiring':
                title=a.get('title');locations=a.get('location_data') or [];last=published(a.get('last_seen_at'))
                if a.get('status')=='closed' or not technical_role(title) or not last or last<timezone.now()-timedelta(days=5) or not any(isinstance(v,dict) and india_based(v.get('country')) for v in locations):raise ValueError()
                source=a.get('url','');date=published(a.get('posted_at'));signal_kind='niche_hiring'
                text=f'Published vacancy: {title} at {name}. Job location: {a.get("location") or "India"}. Requirement: {str(a.get("description") or "See employer vacancy")[:2500]}. Original posting date: {date.date().isoformat() if date else "unknown"}. Provider observation dates do not establish continuous 30-day availability.'
            elif kind=='funding':
                source=next((v for v in a.get('source_urls',[]) if isinstance(v,str) and v.startswith('https://')),'')
                date=published(a.get('effective_date'));financing=str(a.get('financing_type_normalized') or a.get('financing_type') or '')
                if not date or date<timezone.now()-timedelta(days=30) or not re.search(r'seed|series|angel|venture|equity|bridge',financing,re.I) or re.search(r'loan|grant|debt|credit',financing,re.I):raise ValueError()
                signal_kind='funding';text=f'Funding announcement: {name}; {financing}; amount {a.get("amount") or "not reported"}; effective date {date.date().isoformat()}. Funding does not establish active hiring.'
            else:
                article=related(item,'most_relevant_source',index).get('attributes') or {}
                source=article.get('url','');date=published(a.get('effective_date')) if a.get('effective_date') else published(article.get('published_at'))
                summary=str(a.get('summary') or a.get('headline') or a.get('article_sentence') or '')
                if not date or date<timezone.now()-timedelta(days=90) or a.get('planning') is True or re.search(r'\b(?:plans? to|intends? to|will open|proposed)\b',summary,re.I):raise ValueError()
                if kind=='leadership':
                    title=str(a.get('job_title') or '')
                    if a.get('category') not in ['hires','promotes'] or not re.search(r'\bCTO\b|chief (?:technology|technical) officer|head of engineering',title,re.I):raise ValueError()
                    signal_kind='leadership';text=f'Leadership announcement: {summary}. Named role: {title}. Effective/publication date: {date.date().isoformat()}.'
                else:
                    if a.get('category') not in ['expands_offices_to','expands_offices_in'] or not any(isinstance(v,dict) and india_based(v.get('country')) and not v.get('fuzzy_match',False) for v in a.get('location_data',[])):raise ValueError()
                    signal_kind='india_expansion';text=f'Potential US → India expansion announcement: {summary}. Structured expansion location: India. Verify US headquarters and actual expansion at the original source; an India vacancy alone does not qualify.'
            if not isinstance(source,str) or not source.startswith('https://'):raise ValueError()
            rows.append({'company_name':name[:200],'domain':domain,'country':country,'kind':signal_kind,'source':'PredictLeads official API','source_url':source,'evidence':(text+' Company headquarters: '+(country or 'unconfirmed; provider company-location filter is not headquarters proof')+'. Source evidence requires review.')[:9500],'date':date,'provider_id':str(item['id'])[:200]})
        except (ValueError,TypeError,KeyError,AttributeError,DjangoValidationError):skipped+=1
    return rows,skipped

@transaction.atomic
def save_row(actor,row,kind):
    # Country is never changed on an existing company merely from new API data.
    existing=Company.objects.filter(domain=row['domain']).first()
    if existing and not actor.is_administrator and existing.owner_id!=actor.pk:raise PermissionDenied('Company belongs to another owner.')
    if existing and row['country'] and existing.country and not (india_based(existing.country) and row['country']=='India' or us_based(existing.country) and row['country']=='United States'):raise ValidationError('Existing headquarters conflicts with provider record.')
    values={k:v for k,v in row.items() if k not in ['date','provider_id']}
    d=DiscoveryInput(data=values);d.is_valid(raise_exception=True);signal,counts=ingest(d.validated_data,actor)
    BusinessSignal.objects.filter(pk=signal.pk).update(provider='predictleads',provider_id=row['provider_id'])
    if counts['signals_created'] and row['date']:Evidence.objects.filter(pk=signal.evidence_id).update(published_at=row['date'])
    c=signal.company
    if not row['country']:
        if not AuditEvent.objects.filter(action='provider_headquarters_review',entity_type='crm.Company',entity_id=str(c.pk)).exists():audit(actor,'provider_headquarters_review',c,{'provider':'PredictLeads','source_url':row['source_url'],'requested_company_location':'United States' if kind=='expansion' else 'India','headquarters':'unknown; CompanyLite is not proof'})
    else:
        from .opportunity_discovery import save_provider_profile
        save_provider_profile(actor,c,'PredictLeads',row['country'],None,row['source_url'])
    return counts

def discover(actor,kind,confirmed):
    from .contact_providers import request_provider
    path,params=query(kind)
    key,usage,cached=claim_operation(actor,None,'predictleads',kind+'-discovery',{'kind':kind,'market':params['company_location'],'version':1},'5',confirmed)
    if cached is not None:return {**cached,'cached':True,'credits':'0'}
    try:
        payload=request_provider(usage,path,params=params);rows,skipped=normalized_rows(payload,kind)
        result={'provider':'PredictLeads','companies_created':0,'contacts_created':0,'signals_created':0,'duplicates':0,'skipped':skipped,'usage_id':str(usage.pk),'credits':str(usage.actual_credits) if usage.actual_credits is not None else 'unknown; reserved 5'}
        for row in rows:
            try:
                counts=save_row(actor,row,kind)
                for k,v in counts.items():result[k]+=v
            except (ValidationError,PermissionDenied):result['skipped']+=1
        finish_operation(key,result,hours=24);audit(actor,'predictleads_discovery',usage,result);return result
    except Exception:
        finish_operation(key);raise
