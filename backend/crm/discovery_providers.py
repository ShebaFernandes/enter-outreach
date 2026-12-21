"""Bounded public-data pilot. No keys, scraping, AI calls, contacts or sending."""
import json
import re
from datetime import timedelta
from urllib.parse import urlencode
from urllib.request import Request,urlopen
from urllib.error import HTTPError,URLError
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied,ValidationError
from .models import BusinessSignal,Company,Evidence
from .discovery import DiscoveryInput,ingest
from .services import audit

GH_SOURCE='Greenhouse public job API'

def fetch_json(url):
    request=Request(url,headers={'User-Agent':'ENTER-Outreach-local-pilot/1.0','Accept':'application/json'})
    with urlopen(request,timeout=15) as response:
        raw=response.read(2_000_001)
    if len(raw)>2_000_000:raise ValueError('Response exceeds the pilot size limit')
    return json.loads(raw)

def base_row(company,kind,source,url,text):
    data=DiscoveryInput(data={'company_name':company['name'],'domain':company['domain'],'country':company.get('country',''),
        'sector':company.get('sector','AI / Technology'),'kind':kind,'source':source,'source_url':url,'evidence':text[:10000],
        'detected_at':timezone.now().isoformat()})
    data.is_valid(raise_exception=True)
    return data.validated_data

def add_counts(result,counts):
    for key in ['companies_created','contacts_created','signals_created','duplicates']:
        result[key]+=counts[key]

@transaction.atomic
def observe_job(actor,signal,row):
    Company.objects.select_for_update().get(pk=signal.company_id)
    signal=BusinessSignal.objects.select_for_update().select_related('evidence').get(pk=signal.pk)
    now=timezone.now()
    # A changed role at a reused URL must not inherit the old vacancy's age.
    def role_title(text):
        match=re.search(r'Published vacancy:\s*(.+?)\s+at\s',text,re.I)
        return match.group(1).strip().casefold() if match else None
    old_title,new_title=role_title(signal.evidence.excerpt),role_title(row['evidence'])
    changed_role=bool(old_title and new_title and old_title!=new_title)
    # Closed/reappearing roles and monitoring gaps reset the observation window.
    if changed_role or not signal.is_active or not signal.last_seen_at or now-signal.last_seen_at>timedelta(days=2):
        signal.first_seen_at=now
    signal.last_seen_at=now;signal.is_active=True
    if signal.evidence.excerpt!=row['evidence']:
        Evidence.objects.filter(pk=signal.evidence_id).update(excerpt=row['evidence'],verification_status='unverified',verified_at=None,verified_by=None,updated_at=now)
        signal.summary=row['evidence'][:1000]
        audit(actor,'discovery_evidence_changed',signal)
    signal.save(update_fields=['first_seen_at','last_seen_at','is_active','summary','updated_at'])
    return signal

def greenhouse(company,actor,result):
    board=company['board']
    if not re.fullmatch(r'[a-z0-9_-]+',board):raise ValueError('Invalid board token')
    payload=fetch_json(f'https://boards-api.greenhouse.io/v1/boards/{board}/jobs')
    jobs=payload.get('jobs')
    if not isinstance(jobs,list) or any(not isinstance(j,dict) for j in jobs):raise ValueError('Unexpected jobs response')
    return process_jobs(company,actor,result,jobs,GH_SOURCE,'Greenhouse')

def process_jobs(company,actor,result,jobs,source,provider):
    from .free_discovery import technical_role
    relevant=[j for j in jobs if technical_role(j.get('title','')) and j.get('absolute_url')]
    current_urls=[]
    from .normalization import canonical_source
    for job in jobs:
        if job.get('absolute_url'):current_urls.append(canonical_source(job['absolute_url']))
    relevant_urls={canonical_source(job['absolute_url']) for job in relevant}
    # Keep already tracked roles in the sample so a changing feed order does not lose observations.
    tracked=set(BusinessSignal.objects.filter(company__domain=company['domain'],evidence__source=source).values_list('evidence__source_url',flat=True))
    relevant.sort(key=lambda j:(canonical_source(j['absolute_url']) not in tracked,str(j.get('id',''))))
    imported=0
    for job in relevant[:settings.DISCOVERY_GREENHOUSE_MAX_JOBS]:
        text=f"Published vacancy: {job.get('title','')} at {company['name']}. Location: {job.get('location',{}).get('name','Not provided')}. Currently listed in the public job API; original posting date is not established."
        row=base_row(company,'niche_hiring',source,job['absolute_url'],text)
        try:signal,counts=ingest(row,actor)
        except PermissionDenied:result['unavailable']+=1;continue
        add_counts(result,counts);signal=observe_job(actor,signal,row);imported+=1
        BusinessSignal.objects.filter(pk=signal.pk).update(provider=provider.lower(),provider_id=str(job.get('id',''))[:200])
        if timezone.now()-signal.first_seen_at>=timedelta(days=30):
            long_row={**row,'kind':'long_open','evidence':text+' Observed listed for at least 30 days in this local monitoring period; this does not establish hiring difficulty.'}
            long_signal,long_counts=ingest(long_row,actor);add_counts(result,long_counts)
            BusinessSignal.objects.filter(pk=long_signal.pk).update(first_seen_at=signal.first_seen_at,last_seen_at=signal.last_seen_at,is_active=True)
        else:
            BusinessSignal.objects.filter(company=signal.company,kind='long_open',evidence__source=source,source_key=signal.source_key).update(is_active=False)
    with transaction.atomic():
        qs=BusinessSignal.objects.filter(company__domain=company['domain'],evidence__source=source,is_active=True)
        if not actor.is_administrator:qs=qs.filter(company__owner=actor)
        out_of_scope=qs.filter(evidence__source_url__in=set(current_urls)-relevant_urls).update(is_active=False,updated_at=timezone.now())
        if out_of_scope:audit(actor,'discovery_jobs_out_of_scope',Company.objects.get(domain=company['domain']),{'signals_held':out_of_scope,'reason':'Still listed but outside technical-role scope; not a closure claim.'})
        closed=qs.exclude(evidence__source_url__in=current_urls).update(is_active=False,updated_at=timezone.now())
        if closed:audit(actor,'discovery_jobs_closed',Company.objects.get(domain=company['domain']),{'signals_closed':closed})
    from .opportunity_discovery import match_reactivation
    from .opportunities import rescore_company
    obj=Company.objects.filter(domain=company['domain']).first()
    if obj:
        match_reactivation(obj,actor,result)
        rescore_company(obj,actor)
    return {'provider':provider,'company':company['name'],'status':'ok','jobs_available':len(jobs),'jobs_observed':imported,'signals_closed':closed}

def headline_kinds(title):
    kinds=[]
    if re.search(r'\b(funding|fundraise|fundraising|raised|raises|series [a-z])\b',title,re.I):kinds.append('funding')
    if re.search(r'\b(appoints?|appointed|names|joins|hired)\b',title,re.I) and re.search(r'\b(CTO|chief (?:product and )?technology officer|head of engineering|engineering leader)\b',title,re.I):kinds.append('leadership')
    if re.search(r'\b(India|Bengaluru|Bangalore|Hyderabad)\b',title,re.I) and re.search(r'\b(expands?|expansion|expanding|grows|opens?|office|centre|center)\b',title,re.I):kinds.append('india_expansion')
    return kinds

def gdelt(companies,actor,result):
    if not companies:return {'provider':'GDELT','status':'not_configured','detail':'No company identities configured'}
    terms=' OR '.join('"'+c['name'].replace('"','')+'"' for c in companies[:5])
    query=f'({terms}) (funding OR raises OR appointed OR CTO OR India)'
    params={'query':query,'mode':'artlist','format':'json','maxrecords':min(settings.DISCOVERY_GDELT_MAX_ARTICLES,50),'timespan':'3months','sort':'datedesc'}
    from .discovery_limits import call
    payload=call('gdelt',lambda:fetch_json('https://api.gdeltproject.org/api/v2/doc/doc?'+urlencode(params)),gap=3600,daily_limit=6)
    articles=payload.get('articles',[])
    if not isinstance(articles,list):raise ValueError('Unexpected news response')
    candidates=0
    for article in articles[:settings.DISCOVERY_GDELT_MAX_ARTICLES]:
        title=article.get('title','');url=article.get('url','')
        if not isinstance(title,str) or not isinstance(url,str):continue
        for company in companies:
            if not re.search(r'(?<!\w)'+re.escape(company['name'])+r'(?!\w)',title,re.I):continue
            for kind in headline_kinds(title):
                if kind=='india_expansion' and company.get('country','').lower() not in ['united states','us','usa']:continue
                text=f"Potential {kind.replace('_',' ')} signal. News headline: {title}. GDELT first-seen value: {article.get('seendate','not provided')}. Unverified news metadata; confirm the company identity and original announcement before outreach."
                try:
                    row=base_row(company,kind,'GDELT news metadata',url,text)
                    signal,counts=ingest(row,actor);add_counts(result,counts);candidates+=1
                    BusinessSignal.objects.filter(pk=signal.pk).update(provider='gdelt',provider_id=signal.source_key)
                except PermissionDenied:result['unavailable']+=1
                except ValidationError:continue
    return {'provider':'GDELT','status':'ok','articles_returned':len(articles),'potential_signals':candidates}

def failure(provider,exc,company=None):
    detail=f'HTTP {exc.code}' if isinstance(exc,HTTPError) else ('Network/TLS/timeout error' if isinstance(exc,(URLError,TimeoutError)) else 'Invalid or unavailable provider response')
    return {'provider':provider,'company':company,'status':'error','detail':detail+'; no automatic retry or mock fallback.'}

def run_live(actor):
    result={'companies_created':0,'contacts_created':0,'signals_created':0,'duplicates':0,'unavailable':0,'mode':'live','source_reports':[]}
    companies=list(settings.DISCOVERY_COMPANIES[:3])
    from .selectors import visible
    for c in visible(Company.objects.all(),actor).exclude(greenhouse_board='')[:10]:
        if not any(v['domain']==c.domain for v in companies):companies.append({'name':c.name,'domain':c.domain,'board':c.greenhouse_board,'country':c.country})
    for company in companies:
        try:report=greenhouse(company,actor,result)
        except (HTTPError,URLError,TimeoutError,ValueError,KeyError,TypeError,ValidationError) as exc:report=failure('Greenhouse',exc,company['name'])
        result['source_reports'].append(report)
    from .opportunity_discovery import lever
    lever_companies=list(settings.DISCOVERY_LEVER_COMPANIES)
    for c in visible(Company.objects.all(),actor).exclude(lever_board='')[:10]:
        if not any(v['domain']==c.domain for v in lever_companies):lever_companies.append({'name':c.name,'domain':c.domain,'board':c.lever_board,'country':c.country})
    for company in lever_companies[:10]:
        try:report=lever(company,actor,result)
        except (HTTPError,URLError,TimeoutError,ValueError,KeyError,TypeError,ValidationError) as exc:report=failure('Lever',exc,company['name'])
        result['source_reports'].append(report)
    news_companies=list(companies+lever_companies)
    for c in visible(Company.objects.all(),actor).exclude(domain__iendswith='.example')[:20]:
        if not any(v['domain']==c.domain for v in news_companies):news_companies.append({'name':c.name,'domain':c.domain,'country':c.country})
    from .discovery_limits import ProviderHeld
    try:report=gdelt(news_companies,actor,result)
    except ProviderHeld as exc:report={'provider':'GDELT','status':'cooldown','next_allowed_at':exc.until,'detail':exc.reason}
    except (HTTPError,URLError,TimeoutError,ValueError,KeyError,TypeError,ValidationError) as exc:report=failure('GDELT',exc)
    result['source_reports'].append(report)
    if settings.DISCOVERY_NEWS_SOURCES:
        from .news_discovery import run_news
        news=run_news(actor)
        add_counts(result,news)
        result['source_reports'].extend(news['source_reports'])
    return result
