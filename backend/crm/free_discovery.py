"""Free India discovery: a public RSS feed and documented employer job-board APIs.
No AI, enrichment, credentials, email services or arbitrary network destinations.
"""
import json,re,ssl,uuid
from zoneinfo import ZoneInfo
from django.conf import settings
from django.utils.dateparse import parse_datetime
from datetime import timedelta
from html.parser import HTMLParser
from urllib.parse import urlsplit
from urllib.request import Request,build_opener,HTTPSHandler,HTTPRedirectHandler
from urllib.error import HTTPError,URLError
from xml.etree import ElementTree as ET
import certifi
from django.db import transaction
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.exceptions import ValidationError,PermissionDenied
from .models import Company,Evidence,BusinessSignal,Lead,LeadStatusHistory,AuditEvent
from .normalization import source_key,india_based
from .services import audit
from .delivery import global_settings
from .discovery_limits import call,ProviderHeld
from .news_discovery import published

FEED='https://entrackr.com/rss'
# A verified starter board, not a claim of all-India coverage. More boards can be
# registered through existing reviewed company records with India-base evidence.
STARTER={'name':'Razorpay','domain':'razorpay.com','country':'India','greenhouse_board':'razorpaysoftwareprivatelimited','base_url':'https://razorpay.com/about/','base_evidence':'Official about page labels its Bangalore office as headquarters.'}
INDIA_CITY=r'(?:India|Bengaluru|Bangalore|Hyderabad|Chennai|Mumbai|Delhi(?: NCR)?|New Delhi|Gurugram|Gurgaon|Pune|Noida|Ahmedabad|Kolkata|Jaipur|Kochi|Coimbatore)'
# Require a technical occupation, not simply an AI word in a sales/product title.
ROLE=re.compile(r'\b(?:(?:AI|ML|LLM|machine learning|generative AI|AI research|software(?: development)?|python|backend|back.end|front.end|frontend|full.stack|platform|data|security|cloud|devops|site reliability|embedded|firmware|computer vision|MLOps|ML ops|AI infrastructure|ML infrastructure)\s+(?:(?:senior|lead|staff|principal)\s+)?engineer\w*|(?:AI|ML|machine learning)\s+(?:scientist|researcher)|(?:engineering|AI|ML|machine learning)\s+(?:manager|lead|director|head)|(?:head|director|VP|vice president)\s+(?:of\s+)?(?:AI\s+|ML\s+|software\s+)?engineering|(?:principal\s+)?data scientist|(?:AI|ML|software|security)\s+architect|chief (?:technology|technical) officer|CTO)\b',re.I)
UNRELATED_ROLE=re.compile(r'\b(?:sales|account executive|recruiter|recruitment|talent acquisition|marketing|business development|product manager|customer success|support engineer|solutions engineer)\b',re.I)

def technical_role(title):
 return isinstance(title,str) and not UNRELATED_ROLE.search(title) and bool(ROLE.search(title))

class NoRedirect(HTTPRedirectHandler):
 def redirect_request(self,req,fp,code,msg,headers,newurl):raise ValueError('Redirect refused; source requires review')

def download(url):
 p=urlsplit(url)
 from .free_company_discovery import permitted_url
 extended=bool(getattr(settings,'FREE_BROAD_DISCOVERY_ENABLED',False)) and permitted_url(url)
 if p.scheme!='https' or p.username or p.password or p.port or p.fragment or (p.query and not extended):raise ValueError('Unsupported free-source URL')
 permitted=(p.hostname=='entrackr.com' and p.path=='/rss') or (p.hostname=='boards-api.greenhouse.io' and re.fullmatch(r'/v1/boards/[\w-]+/jobs',p.path)) or (p.hostname=='api.lever.co' and re.fullmatch(r'/v0/postings/[\w-]+',p.path))
 if not (permitted or extended):raise ValueError('Destination is not an approved free source')
 opener=build_opener(HTTPSHandler(context=ssl.create_default_context(cafile=certifi.where())),NoRedirect())
 with opener.open(Request(url,headers={'User-Agent':'ENTER-Outreach/1.0','Accept':'application/json,application/rss+xml'}),timeout=15) as response:raw=response.read(2_000_001)
 if len(raw)>2_000_000:raise ValueError('Source exceeds 2 MB')
 return raw
class Text(HTMLParser):
 def __init__(self):super().__init__();self.parts=[];self.skip=0
 def handle_starttag(self,t,a):
  if t in ['script','style']:self.skip+=1
 def handle_endtag(self,t):
  if t in ['script','style']:self.skip=max(0,self.skip-1)
 def handle_data(self,data):
  if not self.skip:self.parts.append(data)
def plain(value):
 p=Text();p.feed(value);return re.sub(r'\s+',' ',' '.join(p.parts)).strip()

def funding_candidates(raw):
 if b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():raise ValueError('Unsafe XML')
 root=ET.fromstring(raw);rows=[];skipped=0
 for item in root.findall('.//item')[:50]:
  title=plain(item.findtext('title',''));date=published(item.findtext('pubDate',''));url=item.findtext('link','').strip();text=plain(item.findtext('description',''))
  if not date or date<timezone.now()-timedelta(days=30) or date>timezone.now()+timedelta(minutes=5):skipped+=1;continue
  if urlsplit(url).hostname!='entrackr.com' or urlsplit(url).scheme!='https':skipped+=1;continue
  if re.search(r'\b(?:plans?|seeks?|targets?|may|eyes?|to raise|rumou?r|acquir\w*|IPO|DRHP)\b',title,re.I):skipped+=1;continue
  # The base must describe the company at the start, never its investor or job.
  base=re.match(r'^('+INDIA_CITY+r')(?:\s*(?:and|&|/)\s*'+INDIA_CITY+r')?[ -]based\b',text,re.I)
  opening=re.split(r'\bhas raised\b',text[:500],maxsplit=1,flags=re.I)
  if not base or len(opening)!=2:skipped+=1;continue
  match=re.match(r'^(?:Exclusive:\s*)?(.{2,110}?)\s+(?:raises|raised|secures|bags)\b',title,re.I)
  if match:
   name=re.sub(r'^.*\b(?:startup|brand|platform|firm)\s+','',match[1],flags=re.I)
   name=re.sub(r'^(?:Y Combinator-backed|YC-backed)\s+','',name,flags=re.I).strip()
  else:
   # Investor-led headlines: identify the recipient from the explicit company
   # sentence, and require that same name in the headline. No investor adoption.
   if not re.search(r'\b(?:leads|invests)\b',title,re.I):skipped+=1;continue
   body=re.match(r'^.*\b(?:startup|brand|platform|firm|company)\s+(.{2,110}?)\s*$',opening[0],re.I)
   name=body[1].strip() if body else ''
  if len(name)<2 or not re.search(r'(?<!\w)'+re.escape(name)+r'(?!\w)',opening[0],re.I) or not re.search(r'(?<!\w)'+re.escape(name)+r'(?!\w)',title,re.I):skipped+=1;continue
  rows.append({'name':name,'url':url,'title':title,'date':date,'base':base[0], 'text':text[:550]})
 return rows,skipped

@transaction.atomic
def save_funding(actor,row):
 global_settings(lock=True)  # Serialize identity checks across owners, not just one user.
 get_user_model().objects.select_for_update().get(pk=actor.pk)
 key=source_key(row['url'])
 existing=list(BusinessSignal.objects.filter(company__canonical_company__isnull=True,kind='funding',source_key=key).select_related('company'))
 if existing:
  if len({s.company_id for s in existing})!=1:raise ValidationError('Source identity is ambiguous; authorised reconciliation is required.')
  if existing[0].company.owner_id!=actor.pk:raise PermissionDenied('Existing source requires authorised ownership review. No duplicate company was created.')
  return {'companies_created':0,'signals_created':0,'duplicates':1}
 # A name match alone is never permission to take over another user's company.
 matches=Company.objects.filter(canonical_company__isnull=True,name__iexact=row['name'])
 if matches.count()>1:raise ValidationError('Company identity is ambiguous')
 company=matches.first();new=company is None
 if company and company.owner_id!=actor.pk:raise PermissionDenied('Existing company requires authorised ownership review. No duplicate company was created.')
 if company and not india_based(company.country):raise ValidationError('Existing company base is foreign or unconfirmed')
 if new:
  # A missing domain is intentional. Never guess a website from a company name.
  company=Company.objects.create(owner=actor,name=row['name'],country='India')
  audit(actor,'free_discovery_company',company)
 evidence=Evidence.objects.create(company=company,source='Entrackr RSS',source_url=row['url'],excerpt=f"Funding announcement: {row['title']}. {row['text']} Company base reported as {row['base']}. Official website and funding details require review.",published_at=row['date'])
 BusinessSignal.objects.create(company=company,evidence=evidence,kind='funding',source_key=key,summary=evidence.excerpt[:1000],provider='entrackr',provider_id=key,first_seen_at=timezone.now(),last_seen_at=timezone.now())
 lead,created=Lead.objects.get_or_create(company=company,defaults={'owner':actor})
 if created:LeadStatusHistory.objects.create(lead=lead,actor=actor,to_status=lead.status,reason='Free funding discovery')
 audit(actor,'confirm_india_base',company,{'source_url':row['url'],'method':'explicit RSS company-base statement','excerpt':row['base']})
 return {'companies_created':int(new),'signals_created':1,'duplicates':0}

def funding_snapshot():
 config=global_settings();cache=config.discovery_state.get('free-funding-snapshot',{});now=timezone.now()
 until=aware_date(cache.get('expires_at'))
 if until and until>now:
  return [{**r,'date':aware_date(r['date'])} for r in cache.get('rows',[])],cache.get('skipped',0)
 rows,skipped=call('free-feed:entrackr',lambda:funding_candidates(download(FEED)),gap=3600,daily_limit=4)
 with transaction.atomic():
  config=global_settings(lock=True);data=dict(config.discovery_state)
  data['free-funding-snapshot']={'expires_at':(now+timedelta(hours=1)).isoformat(),'rows':[{**r,'date':r['date'].isoformat()} for r in rows[:15]],'skipped':skipped}
  config.discovery_state=data;config.save(update_fields=['discovery_state','updated_at'])
 return rows[:15],skipped

def funding(actor):
 rows,skipped=funding_snapshot()
 BusinessSignal.objects.filter(company__owner=actor,company__canonical_company__isnull=True,provider='entrackr',kind='funding',evidence__published_at__lt=timezone.now()-timedelta(days=30)).update(is_active=False)
 result={'provider':'Entrackr RSS','status':'ok','companies_created':0,'signals_created':0,'duplicates':0,'skipped':skipped,'issues':[],'opportunity_ids':[]}
 for row in rows[:15]:
  try:
   counts=save_funding(actor,row)
   for k,v in counts.items():result[k]+=v
   if counts['signals_created']:
    result['opportunity_ids'].extend(str(pk) for pk in BusinessSignal.objects.filter(company__owner=actor,kind='funding',source_key=source_key(row['url'])).values_list('pk',flat=True))
  except PermissionDenied:
   result['skipped']+=1;result['issues'].append({'code':'ownership_review_required','detail':'Existing company/source needs authorised ownership review; no duplicate created.'})
  except ValidationError:
   result['skipped']+=1;result['issues'].append({'code':'identity_review_required','detail':'Company identity or headquarters requires review; no company created.'})
 if result['issues']:result['detail']='Some candidates were held for identity/ownership review; no duplicates created.'
 return result

@transaction.atomic
def starter_company(actor):
 global_settings(lock=True)
 get_user_model().objects.select_for_update().get(pk=actor.pk)
 company,new=Company.objects.get_or_create(domain=STARTER['domain'],defaults={'owner':actor,'name':STARTER['name'],'country':'India','greenhouse_board':STARTER['greenhouse_board']})
 if company.canonical_company_id:raise ValidationError('Starter identity is retained history; review the canonical company configuration.')
 if company.owner_id!=actor.pk:raise PermissionDenied('Company requires authorised ownership review; no request or reassignment was made.')
 if not india_based(company.country):raise ValidationError('Starter company country requires review')
 if not AuditEvent.objects.filter(action='confirm_india_base',entity_type='crm.Company',entity_id=str(company.pk)).exists():audit(actor,'confirm_india_base',company,{'source_url':STARTER['base_url'],'excerpt':STARTER['base_evidence'],'method':'Reviewed official headquarters statement'})
 return company

def job_boards(actor):
 """Only owned canonical boards; the public starter is checked separately before fetching."""
 from .workspace_views import india_companies
 boards=[(None,STARTER['domain'],'Greenhouse',STARTER['greenhouse_board'])]
 for company in india_companies(Company.objects.filter(owner=actor,canonical_company__isnull=True)).exclude(domain=STARTER['domain']):
  for provider,board in [('Greenhouse',company.greenhouse_board),('Lever',company.lever_board)]:
   if board:boards.append((company,company.domain,provider,board))
 return boards

def jobs(actor):
 from .discovery import ingest,DiscoveryInput
 from .discovery_providers import observe_job
 from .opportunity_discovery import match_reactivation
 # No writes or fabricated company records if the starter API fails.
 boards=job_boards(actor)
 result={'provider':'Employer job APIs','status':'ok','companies_created':0,'signals_created':0,'duplicates':0,'jobs_observed':0,'boards':[],'contacts_created':0,'opportunity_ids':[]}
 # Rotate additional registered boards so bounded checks do not starve later entries.
 extra=boards[1:];cursor=state(actor).get('board_cursor',0)%max(1,len(extra))
 selected=boards[:1]+(extra[cursor:]+extra[:cursor])[:4]
 if extra:update(actor,board_cursor=(cursor+4)%len(extra))
 for company,domain,provider,board in selected:
  try:
   if domain==STARTER['domain']:
    existing=Company.objects.filter(domain=domain).first()
    if existing and existing.owner_id!=actor.pk:raise PermissionDenied('Company ownership requires review')
    if existing and (existing.canonical_company_id or not india_based(existing.country)):raise ValidationError('Company identity or headquarters requires review')
   if not re.fullmatch(r'[\w-]{1,100}',board):raise ValueError('Invalid board')
   url=f'https://boards-api.greenhouse.io/v1/boards/{board}/jobs' if provider=='Greenhouse' else f'https://api.lever.co/v0/postings/{board}'
   payload=call('free-board:'+provider+':'+board,lambda:json.loads(download(url)),gap=3600,daily_limit=4)
   records=payload.get('jobs') if provider=='Greenhouse' and isinstance(payload,dict) else payload
   if not isinstance(records,list) or any(not isinstance(j,dict) for j in records):raise ValueError('Malformed jobs response')
   if company is None and domain==STARTER['domain']:
    company=Company.objects.filter(domain=domain).first()
    if company and (company.owner_id!=actor.pk or not india_based(company.country)):raise ValidationError('Existing company identity requires review')
   relevant=[];current=[];out_of_scope=[]
   for j in records:
    title=j.get('title','') if provider=='Greenhouse' else j.get('text','')
    loc=(j.get('location') or {}).get('name','') if provider=='Greenhouse' else (j.get('categories') or {}).get('location','')
    link=j.get('absolute_url','') if provider=='Greenhouse' else j.get('hostedUrl','')
    if not isinstance(title,str) or not isinstance(loc,str) or not isinstance(link,str):continue
    host=urlsplit(link).hostname or ''
    if urlsplit(link).scheme!='https' or not (host.endswith('.greenhouse.io') or host.endswith('.lever.co')):continue
    current.append(source_key(link))
    if not technical_role(title) or not re.search(r'\b'+INDIA_CITY+r'\b',loc,re.I):
     out_of_scope.append(source_key(link));continue
    relevant.append((j,title,loc,link))
   if domain==STARTER['domain'] and relevant:
    existed=Company.objects.filter(domain=domain).exists();company=starter_company(actor);result['companies_created']+=int(not existed)
   if company is not None:
    for j,title,loc,link in relevant[:15]:
     values={'company_name':company.name,'domain':company.domain,'country':company.country,'kind':'niche_hiring','source':provider+' public job API','source_url':link,'evidence':f'Published vacancy: {title} at {company.name}. Company headquarters record: {company.country}. Job location: {loc}. Currently listed in the employer public job API; original posting date is not established.'}
     d=DiscoveryInput(data=values);d.is_valid(raise_exception=True);signal,counts=ingest(d.validated_data,actor);signal=observe_job(actor,signal,d.validated_data)
     BusinessSignal.objects.filter(pk=signal.pk).update(provider=provider.lower(),provider_id=str(j.get('id',''))[:200])
     if counts['signals_created']:result['opportunity_ids'].append(str(signal.pk))
     result['signals_created']+=counts['signals_created'];result['duplicates']+=counts['duplicates'];result['jobs_observed']+=1
     if timezone.now()-signal.first_seen_at>=timedelta(days=30):
      long={**d.validated_data,'kind':'long_open','evidence':d.validated_data['evidence']+' Continuously observed in this monitoring period for at least 30 days.'}
      older,c=ingest(long,actor);BusinessSignal.objects.filter(pk=older.pk).update(first_seen_at=signal.first_seen_at,last_seen_at=signal.last_seen_at,is_active=True,provider=provider.lower(),provider_id=str(j.get('id',''))[:200]);result['signals_created']+=c['signals_created'];result['duplicates']+=c['duplicates']
      if c['signals_created']:result['opportunity_ids'].append(str(older.pk))
     else:BusinessSignal.objects.filter(company=company,kind='long_open',source_key=signal.source_key).update(is_active=False)
    BusinessSignal.objects.filter(company=company,provider=provider.lower(),kind__in=['niche_hiring','long_open']).exclude(source_key__in=current).update(is_active=False)
    # A still-listed product/sales vacancy is out of scope, not a closed job.
    excluded=BusinessSignal.objects.filter(company=company,provider=provider.lower(),kind__in=['niche_hiring','long_open'],source_key__in=out_of_scope,is_active=True)
    for signal in excluded:
     signal.is_active=False;signal.save(update_fields=['is_active','updated_at'])
     audit(actor,'free_job_out_of_scope',signal,{'reason':'Current vacancy is outside India AI/software engineering target; not a claim that the vacancy closed.'})
    match_reactivation(company,actor,result)
   result['boards'].append({'provider':provider,'board':board,'status':'ok','matches':len(relevant)})
  except ProviderHeld as e:result['boards'].append({'provider':provider,'board':board,'status':'cooldown','detail':e.reason})
  except PermissionDenied:result['boards'].append({'provider':provider,'board':board,'status':'error','code':'ownership_review_required','detail':'Company belongs to another owner. Authorised ownership reconciliation is required; no automatic reassignment.'})
  except ValidationError:result['boards'].append({'provider':provider,'board':board,'status':'error','code':'identity_review_required','detail':'Company identity or headquarters requires review; no automatic changes.'})
  except HTTPError as e:result['boards'].append({'provider':provider,'board':board,'status':'error','code':'source_http_error','detail':f'Job source returned HTTP {e.code}. No automatic retry or paid fallback.'})
  except (URLError,TimeoutError):result['boards'].append({'provider':provider,'board':board,'status':'error','code':'source_connection_error','detail':'Could not connect securely to the job source. No automatic retry or paid fallback.'})
  except (ValueError,TypeError,KeyError):result['boards'].append({'provider':provider,'board':board,'status':'error','code':'source_format_error','detail':'Job source URL or response format is unsupported. Review the board configuration.'})
  except Exception:result['boards'].append({'provider':provider,'board':board,'status':'error','code':'processing_error','detail':'Job records could not be processed. Review server logs; no automatic retry or paid fallback.'})
 if not any(b['status']=='ok' for b in result['boards']):result['status']='unavailable'
 return result

def key(actor):return 'free-discovery:'+str(actor.pk)
def state(actor):return global_settings().discovery_state.get(key(actor),{})
@transaction.atomic
def update(actor,**values):
 config=global_settings(lock=True);all_state=dict(config.discovery_state);current=dict(all_state.get(key(actor),{}));current.update(values);all_state[key(actor)]=current;config.discovery_state=all_state;config.save(update_fields=['discovery_state','updated_at']);return current
def aware_date(value):
 try:
  result=parse_datetime(value) if isinstance(value,str) else None
  return result if result and timezone.is_aware(result) else None
 except (ValueError,TypeError):return None

def daily_due(now,time_ist='09:00'):
 if not isinstance(time_ist,str) or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',time_ist):raise ValidationError('Use a valid IST time, HH:MM.')
 local=now.astimezone(ZoneInfo('Asia/Kolkata'));hour,minute=map(int,time_ist.split(':'))
 due=local.replace(hour=hour,minute=minute,second=0,microsecond=0)
 return due if due>local else due+timedelta(days=1)

@transaction.atomic
def claim_run(actor,scheduled=False):
 config=global_settings(lock=True);s=dict(config.discovery_state.get(key(actor),{}));now=timezone.now()
 if not get_user_model().objects.filter(pk=actor.pk,is_active=True).exists():return None
 lease=aware_date(s.get('lease_until'))
 recovering=s.get('running') and (not lease or lease<=now)
 if scheduled and (not s.get('enabled') or (not recovering and (not aware_date(s.get('next_run_at')) or aware_date(s['next_run_at'])>now))):return None
 if s.get('running') and lease and lease>now:return None
 allowed=aware_date(s.get('next_allowed_at'))
 if allowed and allowed>now:return None
 run_id=str(uuid.uuid4());time_ist=s.get('time_ist','09:00')
 history=list(s.get('history',[]))
 if s.get('running'):
  history=(history+[{'at':now.isoformat(),'status':'interrupted','detail':'Expired discovery lease recovered; provider cooldowns still apply.','paid_requests':0}])[-10:]
 update(actor,last_attempt_at=now.isoformat(),next_allowed_at=(now+timedelta(hours=1)).isoformat(),next_run_at=daily_due(now,time_ist).isoformat() if s.get('enabled') else None,running=True,run_id=run_id,lease_until=(now+timedelta(minutes=15)).isoformat(),history=history)
 return run_id

def run(actor,scheduled=False):
 if not actor.is_active:raise PermissionDenied('Account inactive')
 run_id=claim_run(actor,scheduled)
 if not run_id:return {**state(actor),'held':True}
 reports=[]
 sources=[('Entrackr RSS',funding),('Employer job APIs',jobs)]
 if getattr(settings,'FREE_BROAD_DISCOVERY_ENABLED',False):
  from .free_company_discovery import jobicy,jobicy_status,broad_news
  sources.extend([('Jobicy vacancy monitoring',jobicy_status),('Jobicy public jobs',jobicy),('GDELT company news',broad_news)])
 for label,fn in sources:
  current=state(actor)
  if current.get('run_id')!=run_id or not get_user_model().objects.filter(pk=actor.pk,is_active=True).exists():break
  try:reports.append(call('free-source:'+str(actor.pk)+':'+label,lambda:fn(actor),gap=3600,daily_limit=4))
  except ProviderHeld as e:reports.append({'provider':label,'status':'cooldown','detail':e.reason})
  except HTTPError as e:reports.append({'provider':label,'status':'error','detail':f'Source returned HTTP {e.code}; no automatic retry or paid fallback.'})
  except Exception:reports.append({'provider':label,'status':'error','detail':'Source unavailable or changed. No automatic retry or paid fallback.'})
 failures=[{'provider':r['provider'],'detail':r.get('detail') or r.get('status')} for r in reports if r.get('status')!='ok']
 for r in reports:
  failures.extend({'provider':r['provider'],'detail':i.get('detail') or i.get('code','Review required')} for i in r.get('issues',[]))
  failures.extend({'provider':b.get('provider',r['provider']),'board':b.get('board'),'detail':b.get('detail') or b['status']} for b in r.get('boards',[]) if b.get('status')!='ok')
 result={'at':timezone.now().isoformat(),'status':'partial' if failures and any(r.get('status')=='ok' for r in reports) else 'failed' if failures or not reports else 'completed','reports':reports,'opportunity_ids':list(dict.fromkeys(pk for r in reports for pk in r.get('opportunity_ids',[]))),'failure_reasons':failures,'companies_created':sum(r.get('companies_created',0) for r in reports),'signals_created':sum(r.get('signals_created',0) for r in reports),'duplicates':sum(r.get('duplicates',0) for r in reports),'paid_requests':0}
 with transaction.atomic():
  global_settings(lock=True);current=state(actor)
  if current.get('run_id')!=run_id:return {**current,'held':True}
  values={'scheduler_error':'','running':False,'lease_until':None,'last_run_at':result['at'],'last_result':result,'history':(current.get('history',[])+[result])[-10:]}
  if result['status']=='completed':values['last_success_at']=result['at']
  s=update(actor,**values)
  audit(actor,'free_discovery_run',global_settings(),{'companies_created':result['companies_created'],'signals_created':result['signals_created'],'paid_requests':0,'run_id':run_id,'status':result['status']})
 return s

@transaction.atomic
def schedule(actor,enabled,time_ist=None):
 if not actor.is_active:raise PermissionDenied('Account inactive')
 global_settings(lock=True);current=state(actor);time_ist=time_ist if time_ist is not None else current.get('time_ist','09:00')
 due=daily_due(timezone.now(),time_ist)
 return update(actor,scheduler_error='',enabled=enabled,time_ist=time_ist,time_zone='Asia/Kolkata',next_run_at=due.isoformat() if enabled else None)

def tick(limit=25):
 # Only independently enabled free-source schedules run while delivery is paused.
 config=global_settings();now=timezone.now();owners=[]
 for k,s in config.discovery_state.items():
  if not k.startswith('free-discovery:') or not k.split(':',1)[1].isdigit() or not isinstance(s,dict) or not s.get('enabled'):continue
  due=aware_date(s.get('next_run_at'))
  if not due:
   actor=get_user_model().objects.filter(pk=k.split(':',1)[1],is_active=True).first()
   if actor:
    try:schedule(actor,True,s.get('time_ist','09:00'));update(actor,scheduler_error='Invalid due timestamp repaired; next IST run scheduled.')
    except ValidationError:update(actor,enabled=False,scheduler_error='Invalid daily time; review schedule settings.')
   continue
  expired=s.get('running') and (not aware_date(s.get('lease_until')) or aware_date(s.get('lease_until'))<=now)
  if due<=now or expired:owners.append(k.split(':',1)[1])
 processed=0
 for actor in get_user_model().objects.filter(pk__in=owners,is_active=True).order_by('pk')[:limit]:
  try:processed+=int(not run(actor,scheduled=True).get('held',False))
  except Exception:update(actor,scheduler_error='Discovery failed before completion; lease/cooldown prevents overlapping retries.')
 return processed
