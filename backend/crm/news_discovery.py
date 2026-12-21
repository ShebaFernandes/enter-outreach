"""Small public RSS/official-newsroom reader. No crawling, login, proxies or paid APIs."""
import hashlib,json,re
from datetime import datetime,timezone as dt_timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urlsplit,urljoin
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree as ET
from django.conf import settings
from django.utils import timezone
from django.db import transaction
from rest_framework.exceptions import ValidationError,PermissionDenied
from .discovery_limits import call,ProviderHeld
from .models import BusinessSignal,Evidence,Company
from .discovery import ingest
from .discovery_providers import base_row,add_counts,headline_kinds,failure
from .services import audit

AGENT='ENTER-Outreach/1.0'
class Metadata(HTMLParser):
    def __init__(self):
        super().__init__();self.meta={};self.title='';self.h1='';self.links=[];self._title=False;self._h1=False;self._link=None;self._skip=0;self._ld=False;self._json=''
    def handle_starttag(self,tag,attrs):
        d=dict(attrs)
        if tag in ['script','style']:self._skip+=1
        if tag=='script' and d.get('type')=='application/ld+json':self._ld=True;self._json=''
        if tag=='time' and d.get('datetime'):self.meta.setdefault('datePublished',d['datetime'])
        if tag=='meta' and d.get('content'):self.meta[d.get('property') or d.get('name') or '']=d['content']
        if tag=='title':self._title=True
        if tag=='h1':self._h1=True
        if tag=='a':self._link=[d.get('href',''),'']
    def handle_endtag(self,tag):
        if tag=='script' and self._ld:
            self._ld=False
            try:
                def visit(obj,depth=0):
                    if depth>12:return
                    if isinstance(obj,dict):
                        if obj.get('datePublished'):self.meta.setdefault('datePublished',obj['datePublished'])
                        for v in obj.values():visit(v,depth+1)
                    elif isinstance(obj,list):
                        for v in obj[:100]:visit(v,depth+1)
                visit(json.loads(self._json))
            except (ValueError,RecursionError):pass
        if tag in ['script','style']:self._skip=max(0,self._skip-1)
        if tag=='title':self._title=False
        if tag=='h1':self._h1=False
        if tag=='a' and self._link:self.links.append(self._link);self._link=None
    def handle_data(self,text):
        if self._ld:self._json=(self._json+text)[:100000]
        if self._skip:return
        if self._title:self.title+=text
        if self._h1:self.h1+=text
        if self._link:self._link[1]+=text

def plain(text):
    p=Metadata();p.feed('<h1>'+str(text)+'</h1>');return ' '.join(p.h1.split())[:600]

def published(value):
    if not value:return None
    try:date=parsedate_to_datetime(value)
    except (ValueError,TypeError):
        try:date=datetime.fromisoformat(value.replace('Z','+00:00'))
        except (ValueError,TypeError):return None
    if date.tzinfo is None:date=date.replace(tzinfo=dt_timezone.utc)
    return date if date<=timezone.now() else None

def download(url,accept):
    if urlsplit(url).scheme!='https':raise ValueError('HTTPS source required')
    with urlopen(Request(url,headers={'User-Agent':AGENT,'Accept':accept}),timeout=12) as response:
        # Do not follow a configured source to an unrelated host.
        if urlsplit(response.geturl()).hostname!=urlsplit(url).hostname:raise ValueError('Unexpected redirect host')
        raw=response.read(1_000_001)
    if len(raw)>1_000_000:raise ValueError('Source exceeds 1 MB')
    return raw

def allowed(url):
    parts=urlsplit(url);robots=parts.scheme+'://'+parts.netloc+'/robots.txt'
    try:raw=download(robots,'text/plain')
    except HTTPError as e:
        if e.code==404:return True
        return False
    policy=RobotFileParser();policy.parse(raw.decode(errors='replace').splitlines());return policy.can_fetch(AGENT,url)

def read_source(source):
    url=source['url']
    if source['format']!='rss' and not allowed(url):raise ValueError('Robots policy unavailable or disallows source')
    raw=download(url,'application/rss+xml,application/xml' if source['format']=='rss' else 'text/html')
    if source['format']=='rss':
        if b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():raise ValueError('Unsafe XML declarations')
        root=ET.fromstring(raw)
        items=root.findall('.//item')
        return [{'title':plain(i.findtext('title','')),'url':i.findtext('link',''),'summary':plain(i.findtext('description','')),'published_at':published(i.findtext('pubDate',''))} for i in items[:50]]
    p=Metadata();p.feed(raw.decode(errors='replace'))
    if 'noindex' in p.meta.get('robots','').lower() or 'nosnippet' in p.meta.get('robots','').lower():raise ValueError('Source excludes metadata indexing')
    if source['format']=='newsroom':
        return [{'title':plain(title),'url':urljoin(url,href),'summary':'Announcement linked from the company’s official newsroom.','published_at':None} for href,title in p.links if href and title.strip()][:300]
    return [{'title':plain(p.meta.get('og:title') or p.h1 or p.title),'url':url,'summary':plain(p.meta.get('description','')),'published_at':published(p.meta.get('article:published_time') or p.meta.get('datePublished'))}]

@transaction.atomic
def ingest_article(company,article,source,actor,kind):
    url=article['url'];date=article.get('published_at')
    text=f"Candidate announcement: {article['title']}. {article.get('summary','')}"[:850]
    if date:text+=f" Published {date.date().isoformat()}."
    text+=' Company identity and announcement require review; detection date is not publication date.'
    row=base_row(company,kind,source['label'],url,text)
    signal,counts=ingest(row,actor)
    # A matching source URL/kind remains one signal even when feed summaries change.
    BusinessSignal.objects.filter(pk=signal.pk).update(provider='news',provider_id=signal.source_key)
    if date and counts['signals_created']:Evidence.objects.filter(pk=signal.evidence_id).update(published_at=date)
    return counts

def run_news(actor):
    result={'companies_created':0,'contacts_created':0,'signals_created':0,'duplicates':0,'unavailable':0,'source_reports':[]}
    for source in settings.DISCOVERY_NEWS_SOURCES[:5]:
        key='news:'+hashlib.sha256(source['url'].encode()).hexdigest()[:16]
        try:
            articles=call(key,lambda:read_source(source),gap=3600,daily_limit=4)
            candidates=0;unresolved=0
            for article in articles:
                kinds=headline_kinds(article['title']+' '+article.get('summary',''))
                if not kinds:continue
                identities=source.get('companies',settings.DISCOVERY_NEWS_COMPANIES)
                matched=False
                for company in identities:
                    if not re.search(r'(?<!\w)'+re.escape(company['name'])+r'(?!\w)',article['title'],re.I):continue
                    matched=True
                    for kind in kinds:
                        if kind=='india_expansion' and company.get('country','').lower() not in ['united states','us','usa']:continue
                        try:add_counts(result,ingest_article(company,article,source,actor,kind));candidates+=1
                        except PermissionDenied:result['unavailable']+=1
                        except ValidationError:continue
                if not matched:unresolved+=1
            result['source_reports'].append({'provider':'News','source':source['label'],'status':'ok','articles_returned':len(articles),'potential_signals':candidates,'identity_unresolved':unresolved})
        except ProviderHeld as e:
            result['source_reports'].append({'provider':'News','source':source['label'],'status':'cooldown','next_allowed_at':e.until,'detail':e.reason})
        except Exception as e:
            report=failure('News',e);report['source']=source['label'];result['source_reports'].append(report)
    return result
