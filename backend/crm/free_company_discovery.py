"""Bounded keyless company discovery; candidates remain unverified until review.
Jobicy public job feed/status (no auth) and the existing GDELT DOC news API.
Never fetch article pages, infer domains/HQ from job geography, enrich contacts or send.
"""
import hashlib,json,re,unicodedata
from datetime import timedelta
from urllib.parse import urlencode,urlsplit,parse_qs
from django.db import transaction
from django.utils import timezone
from django.contrib.auth import get_user_model
from rest_framework.exceptions import ValidationError,PermissionDenied
from .models import Company,Evidence,BusinessSignal,Lead,LeadStatusHistory,AuditEvent
from .normalization import canonical_source,source_key
from .delivery import global_settings
from .services import audit
from .discovery_limits import call
from .news_discovery import published

JOBICY_INDIA_KEYWORDS={'count':50,'industry':'engineering,data-science','tag':'India'}

NEWS_QUERY='(India OR Bengaluru OR Bangalore OR Hyderabad) (CTO OR "chief technology officer" OR "engineering centre" OR "engineering center" OR "AI engineer" OR "machine learning engineer" OR "software engineer")'

def permitted_url(url):
 p=urlsplit(url)
 if p.scheme!='https' or p.username or p.password or p.port or p.fragment:return False
 q=parse_qs(p.query,keep_blank_values=True)
 if any(len(v)!=1 for v in q.values()):return False
 if p.hostname=='jobicy.com' and p.path=='/api/jobs':
  return q=={k:[str(v)] for k,v in JOBICY_INDIA_KEYWORDS.items()} or q=={'get':['locations']} or (set(q)=={'jobId'} and re.fullmatch(r'[1-9]\d{0,15}',q['jobId'][0]) is not None) or (set(q)=={'count','geo'} and q['count']==['50'] and re.fullmatch(r'[a-z-]{2,40}',q['geo'][0]) is not None)
 if p.hostname=='jobicy.com' and p.path=='/api/jobs/status':return set(q)=={'ids'} and re.fullmatch(r'\d+(?:,\d+){0,49}',q['ids'][0]) is not None
 if p.hostname=='api.gdeltproject.org' and p.path=='/api/v2/doc/doc':
  return q=={'query':[NEWS_QUERY],'mode':['artlist'],'format':['json'],'maxrecords':['50'],'timespan':['7d'],'sort':['datedesc']}
 return False

def download_json(url):
 if not permitted_url(url):raise ValueError('Unapproved free discovery destination or filters')
 from .free_discovery import download
 payload=json.loads(download(url))
 if not isinstance(payload,(dict,list)):raise ValueError('Malformed public source response')
 if isinstance(payload,dict) and (payload.get('success') is False or payload.get('total_request_cost')):raise ValueError('Source response is not a successful free public response')
 return payload

def clean_name(value):
 name=' '.join(unicodedata.normalize('NFKC',str(value)).split()).strip(' ,.:;|–-')
 if not 2<=len(name)<=160 or re.search(r'[<>@/\\]|https?:',name):raise ValidationError('Company identity requires review')
 if re.search(r'^(?:how|why|top|these|best|jobs?|hiring|India|Indian startups?)\b',name,re.I):raise ValidationError('Headline does not identify a company')
 return name

@transaction.atomic
def save_candidate(actor,name,kind,url,text,provider,provider_id='',date=None,country=''):
 # Same singleton -> user locking order as reconciliation/free funding ingestion.
 global_settings(lock=True);get_user_model().objects.select_for_update().get(pk=actor.pk)
 if not actor.is_active:raise PermissionDenied('Inactive discovery owner')
 name=clean_name(name);url=canonical_source(url)
 from django.core.validators import URLValidator
 from django.core.exceptions import ValidationError as DjangoValidationError
 try:URLValidator(schemes=['https'])(url)
 except DjangoValidationError:raise ValidationError('Invalid public source URL')
 if len(url)>1000:raise ValidationError('Source URL exceeds limit')
 key=source_key(url)
 matches=BusinessSignal.objects.filter(kind=kind,source_key=key,company__canonical_company__isnull=True).select_related('company')
 if matches.values('company_id').distinct().count()>1:raise ValidationError('Source identity is ambiguous')
 existing=matches.first()
 if existing:
  if existing.company.owner_id!=actor.pk:raise PermissionDenied('Existing source belongs to another owner')
  if existing.company.name.casefold()!=name.casefold():raise ValidationError('Source company identity changed; review required')
  return existing,{'companies_created':0,'signals_created':0,'duplicates':1}
 companies=Company.objects.filter(canonical_company__isnull=True,name__iexact=name)
 if companies.count()>1:raise ValidationError('Company identity is ambiguous; no automatic merge')
 c=companies.first();new=c is None
 if c and c.owner_id!=actor.pk:raise PermissionDenied('Company ownership requires review')
 from .normalization import india_based,confirmed_us_india_expansion
 if c and c.country and not india_based(c.country) and not confirmed_us_india_expansion(c):raise ValidationError('Foreign headquarters requires a reviewed India expansion exception')
 # Reusing a single owned name records candidate evidence, not a verified identity
 # assertion. Never link aliases, alter existing HQ/domain or select a contact.
 if new:
  c=Company.objects.create(owner=actor,name=name,country=country)
  audit(actor,'free_company_candidate',c,{'provider':provider,'source_url':url,'identity_unverified':True})
  audit(actor,'provider_headquarters_review',c,{'provider':provider,'source_url':url,'reason':'Company identity/headquarters needs review. India job eligibility or news geography is not headquarters evidence.'})
 e=Evidence.objects.create(company=c,source=provider+' public source',source_url=url,excerpt=text[:1500],published_at=date)
 s=BusinessSignal.objects.create(company=c,evidence=e,kind=kind,source_key=key,summary=text[:1000],provider=provider.lower(),provider_id=str(provider_id)[:200])
 lead,created=Lead.objects.get_or_create(company=c,defaults={'owner':actor})
 if created:LeadStatusHistory.objects.create(lead=lead,actor=actor,to_status=lead.status,reason='Free public source candidate; manual review required')
 audit(actor,'free_candidate_signal',s,{'provider':provider,'kind':kind,'unverified':True})
 return s,{'companies_created':int(new),'signals_created':1,'duplicates':0}

def result(label):return {'provider':label,'status':'ok','companies_created':0,'signals_created':0,'duplicates':0,'contacts_created':0,'opportunity_ids':[],'skipped':0,'issues':[]}
def add(report,s,counts):
 for k in ['companies_created','signals_created','duplicates']:report[k]+=counts[k]
 if counts['signals_created']:report['opportunity_ids'].append(str(s.pk))
def issue(report,reason):report['skipped']+=1;report['issues'].append({'code':'review_required','detail':reason})

def india_jobicy_location():
 config=global_settings();cache=config.discovery_state.get('jobicy-location-cache',{})
 from .free_discovery import aware_date
 expiry=aware_date(cache.get('expires_at'))
 if expiry and expiry>timezone.now():return cache.get('slug')
 payload=call('free-jobicy-locations',lambda:download_json('https://jobicy.com/api/jobs?get=locations'),gap=86400,daily_limit=1)
 rows=payload.get('locations',payload.get('data',[])) if isinstance(payload,dict) else payload
 if not isinstance(rows,list):raise ValueError('Jobicy location taxonomy changed')
 slug=next((r.get('geoSlug') for r in rows if isinstance(r,dict) and str(r.get('geoName','')).lower()=='india'),None)
 if slug and not re.fullmatch(r'[a-z-]{2,40}',slug):raise ValueError('Invalid taxonomy slug')
 with transaction.atomic():
  cfg=global_settings(lock=True);state=dict(cfg.discovery_state);state['jobicy-location-cache']={'slug':slug,'expires_at':(timezone.now()+timedelta(days=7)).isoformat()};cfg.discovery_state=state;cfg.save(update_fields=['discovery_state','updated_at'])
 return slug

def jobicy(actor):
 from .free_discovery import technical_role,plain
 from .discovery_providers import observe_job
 from .opportunity_discovery import match_reactivation
 report=result('Jobicy public jobs');slug=india_jobicy_location()
 # A supported keyword search avoids inventing a missing location slug. This
 # is NOT an unfiltered feed: every returned role must still explicitly list India.
 query={'count':50,'geo':slug} if slug else JOBICY_INDIA_KEYWORDS
 report['search_method']='India location' if slug else 'India keyword; strict vacancy-location validation'
 payload=call('free-jobicy-jobs',lambda:download_json('https://jobicy.com/api/jobs?'+urlencode(query)),gap=3600,daily_limit=4)
 rows=payload.get('jobs') if isinstance(payload,dict) else None
 if not isinstance(rows,list):raise ValueError('Malformed Jobicy jobs response')
 for row in rows[:50]:
  if not isinstance(row,dict):continue
  title=plain(row.get('jobTitle',''));geo=plain(row.get('jobGeo',''));url=row.get('url','');date=published(row.get('pubDate')) if isinstance(row.get('pubDate'),str) else None;expiry=published(row.get('expiryDate')) if isinstance(row.get('expiryDate'),str) else None
  if not technical_role(title) or not re.search(r'\bIndia\b',geo,re.I) or not date or date<timezone.now()-timedelta(days=7) or date>timezone.now()+timedelta(minutes=5) or (expiry and expiry<=timezone.now()):report['skipped']+=1;continue
  if not isinstance(url,str):report['skipped']+=1;continue
  p=urlsplit(url)
  if p.scheme!='https' or p.hostname!='jobicy.com' or not p.path.startswith('/jobs/') or not str(row.get('id','')).isdigit():report['skipped']+=1;continue
  try:
   text=f'Published vacancy: {title} at {row.get("companyName","")}. Job eligibility: {geo}; this does not establish company headquarters. {plain(row.get("jobExcerpt", ""))[:400]} Jobicy publication date is supplied, not a 30-day observation history. Confirm direct employer, HQ and vacancy at the original source before outreach.'
   s,counts=save_candidate(actor,row.get('companyName',''),'niche_hiring',url,text,'Jobicy',row['id'],date)
   add(report,s,counts)
   # A returning listing after an unknown/closed status starts a fresh monitoring period.
   if not s.is_active:BusinessSignal.objects.filter(pk=s.pk).update(first_seen_at=timezone.now());s.refresh_from_db()
   values={'evidence':text,'source_url':url}
   s=observe_job(actor,s,values)
   match_reactivation(s.company,actor,report)
  except (ValidationError,PermissionDenied):issue(report,'Company/source identity or ownership requires review; no automatic reassignment.')
 report['provider_returned']=len(rows[:50])
 report['detail']='New employer candidates; company headquarters remain unverified. Jobicy attribution and public listing links retained. No paid ATS links.' if report['signals_created'] or report['duplicates'] else 'Search completed, but no India-eligible technical vacancies matched. An India keyword mention alone is not vacancy-location or headquarters evidence.'
 return report

def jobicy_status(actor):
 from .free_discovery import state,update
 from .opportunity_discovery import match_reactivation
 report=result('Jobicy vacancy monitoring')
 qs=BusinessSignal.objects.filter(company__owner=actor,company__canonical_company__isnull=True,kind='niche_hiring',provider='jobicy').exclude(provider_id='').order_by('pk')
 signals=list(qs);cursor=state(actor).get('jobicy_status_cursor',0)%max(1,len(signals));selected=(signals[cursor:]+signals[:cursor])[:50]
 selected=[s for s in selected if s.provider_id.isdigit()]
 if not selected:report['detail']='No saved public vacancies to monitor yet.';return report
 # Daily bounded monitoring can rotate stored IDs without treating feed absence as closure.
 update(actor,jobicy_status_cursor=(cursor+50)%len(signals))
 ids=','.join(dict.fromkeys(s.provider_id for s in selected))
 payload=call('free-jobicy-status:'+str(actor.pk),lambda:download_json('https://jobicy.com/api/jobs/status?'+urlencode({'ids':ids})),gap=3600,daily_limit=4)
 rows=payload.get('jobs') if isinstance(payload,dict) else None
 if not isinstance(rows,list):raise ValueError('Malformed Jobicy status response')
 statuses={str(r.get('id')):r.get('status') for r in rows if isinstance(r,dict)}
 confirmations=0
 for s in selected:
  status=statuses.get(s.provider_id,'unknown');now=timezone.now()
  if status!='active':
   BusinessSignal.objects.filter(pk=s.pk).update(is_active=False)
   BusinessSignal.objects.filter(company=s.company,source_key=s.source_key,kind__in=['long_open','reactivation']).update(is_active=False)
   # No false job-closed claim: unknown is recorded separately, never a bounce/suppression.
   if s.is_active:audit(actor,'public_job_status',s,{'status':'closed' if status=='closed' else 'unknown','source':'Jobicy public status'})
   continue
  first=s.first_seen_at if s.is_active and s.last_seen_at and now-s.last_seen_at<=timedelta(days=2) else now
  BusinessSignal.objects.filter(pk=s.pk).update(is_active=True,first_seen_at=first,last_seen_at=now)
  s.refresh_from_db()
  if now-first>=timedelta(days=30):
   # Status alone cannot detect a rewritten role at a reused listing ID.
   # Confirm a maximum of three old listings per run through the free detail API.
   if confirmations>=3:continue
   confirmations+=1
   detail=call('free-jobicy-detail:'+s.provider_id,lambda:download_json('https://jobicy.com/api/jobs?'+urlencode({'jobId':s.provider_id})),gap=86400,daily_limit=1)
   jobs=detail.get('jobs',[]) if isinstance(detail,dict) else []
   job=next((j for j in jobs if isinstance(j,dict) and str(j.get('id'))==s.provider_id),None)
   old=re.search(r'Published vacancy:\s*(.+?)\s+at\s',s.evidence.excerpt,re.I)
   current_title=str((job or {}).get('jobTitle','')).strip()
   unchanged=bool(job and old and old[1].casefold()==current_title.casefold() and str(job.get('companyName','')).casefold()==s.company.name.casefold() and isinstance(job.get('url'),str) and job['url'].startswith('https://jobicy.com/jobs/') and source_key(job['url'])==s.source_key)
   if not unchanged:
    BusinessSignal.objects.filter(pk=s.pk).update(first_seen_at=now)
    BusinessSignal.objects.filter(company=s.company,source_key=s.source_key,kind='long_open').update(is_active=False)
    issue(report,'Stored vacancy changed or could not be confirmed. No 30-day claim was created.')
    continue
   text=s.evidence.excerpt+' Continuously observed active for at least 30 days by ENTER; original posting date is separate.'
   older,counts=save_candidate(actor,s.company.name,'long_open',s.evidence.source_url,text,'Jobicy',s.provider_id)
   BusinessSignal.objects.filter(pk=older.pk).update(is_active=True,first_seen_at=first,last_seen_at=now)
   add(report,older,counts)
  else:BusinessSignal.objects.filter(company=s.company,source_key=s.source_key,kind='long_open').update(is_active=False)
  match_reactivation(s.company,actor,report)
 report['jobs_observed']=len(selected);report['detail']='Feed absence is not closure. Unknown statuses break continuous observation; no historical age is invented.'
 return report

def news_identity(title):
 # Conservative named-company headlines; no LLM, lists or invented domains.
 patterns=[('leadership',r'^(.{2,160}?)\s+(?:appoints|names|hires)\b.*\b(?:CTO|chief technology officer)\b'),('leadership',r'^.{2,100}?\s+joins\s+(.{2,160}?)\s+as\s+(?:CTO|chief technology officer)\b'),('india_expansion',r'^(.{2,160}?)\s+(?:opens|launches|establishes|expands)\b.*\b(?:India|Bengaluru|Bangalore|Hyderabad|Pune)\b'),('niche_hiring',r'^(.{2,160}?)\s+(?:is hiring|hires|hiring|recruits)\b')]
 for kind,pattern in patterns:
  m=re.search(pattern,title,re.I)
  if m:
   name=re.sub(r'^(?:US|U\.S\.|United States|India|Indian)[ -](?:based|headquartered)\s+','',m[1],flags=re.I)
   name=re.sub(r"^India['’]s\s+",'',name,flags=re.I)
   if kind=='niche_hiring':
    from .free_discovery import technical_role
    if not technical_role(title):continue
   if kind=='india_expansion' and not re.search(r'\b(engineering|technology|development|research|R&D)\b',title,re.I):continue
   return clean_name(name),kind
 return None

def broad_news(actor):
 report=result('GDELT company news')
 url='https://api.gdeltproject.org/api/v2/doc/doc?'+urlencode({'query':NEWS_QUERY,'mode':'artlist','format':'json','maxrecords':50,'timespan':'7d','sort':'datedesc'})
 # One shared daily snapshot rather than repeatedly querying a rate-limited API.
 # Existing Retry-After/backoff state is preserved; no endpoint/proxy bypass.
 from .free_discovery import aware_date
 cache=global_settings().discovery_state.get('free-gdelt-news-snapshot',{})
 until=aware_date(cache.get('expires_at'))
 if until and until>timezone.now():
  payload={'articles':cache.get('articles',[])};report['cached']=True
 else:
  payload=call('free-gdelt-company-news',lambda:download_json(url),gap=86400,daily_limit=1)
  if isinstance(payload,dict) and isinstance(payload.get('articles'),list):
   articles=[{k:str(row.get(k,''))[:1000] for k in ['title','url','seendate','sourcecountry']} for row in payload['articles'][:50] if isinstance(row,dict)]
   with transaction.atomic():
    cfg=global_settings(lock=True);data=dict(cfg.discovery_state);data['free-gdelt-news-snapshot']={'expires_at':(timezone.now()+timedelta(days=1)).isoformat(),'articles':articles};cfg.discovery_state=data;cfg.save(update_fields=['discovery_state','updated_at'])
 rows=payload.get('articles') if isinstance(payload,dict) else None
 if not isinstance(rows,list):raise ValueError('Malformed GDELT response')
 for row in rows[:50]:
  if not isinstance(row,dict) or not isinstance(row.get('title'),str):continue
  title=row['title'];url=row.get('url','')
  if not isinstance(url,str):report['skipped']+=1;continue
  india_in_title=bool(re.search(r'\b(India|Indian|Bengaluru|Bangalore|Hyderabad|Pune)\b',title,re.I))
  india_publisher=str(row.get('sourcecountry','')).casefold()=='india'
  if not (india_in_title or india_publisher):report['skipped']+=1;continue
  try:
   identity=news_identity(title)
   if not identity:report['skipped']+=1;continue
   name,kind=identity
   if kind=='india_expansion' and not india_in_title:report['skipped']+=1;continue
   # Company US HQ is not inferred from a US publisher or a job in India.
   country='United States' if kind=='india_expansion' and re.search(r'\b(?:US|U\.S\.|United States)[ -](?:based|headquartered)\b',title,re.I) else ''
   text=f'Candidate news headline: {title}. GDELT first seen: {row.get("seendate","unknown")}; this is not the announcement or event date. Company identity, headquarters, original publication date and event require manual verification. Publisher geography and search matching do not establish company headquarters. No article page was scraped.'
   s,counts=save_candidate(actor,name,kind,url,text,'GDELT',date=None,country=country)
   add(report,s,counts)
  except (ValidationError,PermissionDenied):issue(report,'Company/source identity or ownership requires review; no automatic reassignment.')
 report['detail']='Named new-company candidates only. First-seen dates are never used as funding/event dates; expansion remains unverified.'
 return report
