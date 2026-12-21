"""Explicit, bounded provider credit operations; never called by scheduling or page loads."""
import json,ssl
import certifi
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode
from urllib.request import Request, build_opener, HTTPSHandler, HTTPRedirectHandler
from urllib.error import HTTPError
from datetime import timedelta
from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError, PermissionDenied
from .models import ProviderUsage, Company, Contact
from .services import audit

class NoProviderRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        raise ValueError('Provider redirect refused; credentials stay on the approved API host.')

def urlopen(request,timeout=20):
    return build_opener(HTTPSHandler(context=ssl.create_default_context(cafile=certifi.where())),NoProviderRedirect()).open(request,timeout=timeout)

def availability(actor,provider,credits):
    """Read-only guidance. The locked reservation remains the final authority."""
    allowed=getattr(settings,'OPPORTUNITY_PROVIDER_MANUAL_ALLOWLIST',None)
    if allowed is not None and provider not in allowed:return {'available':False,'reason':'This provider requires separately approved manual validation. No credits will be used.','retry_at':None}
    now=timezone.localtime(timezone.now(),timezone.get_fixed_timezone(330));day=now.replace(hour=0,minute=0,second=0,microsecond=0);month=day.replace(day=1)
    qs=ProviderUsage.objects.filter(provider=provider)
    if not getattr(settings,provider.upper()+'_API_KEY',''):return {'available':False,'reason':'Contact provider is not configured. You can add a researched contact manually.','retry_at':None}
    if settings.OPPORTUNITY_PROVIDER_DAILY_REQUESTS<=0 or qs.filter(created_at__gte=day).count()>=settings.OPPORTUNITY_PROVIDER_DAILY_REQUESTS:return {'available':False,'reason':'Today’s contact lookup limit has been reached. No more credits will be used today.','retry_at':(day+timedelta(days=1)).isoformat()}
    spent=sum((u.actual_credits if u.actual_credits is not None else u.reserved_credits) for u in qs.filter(created_at__gte=month))
    if spent+Decimal(credits)>Decimal(str(settings.OPPORTUNITY_PROVIDER_MONTHLY_CREDITS)):return {'available':False,'reason':'The app’s monthly contact credit limit has been reached.','retry_at':((month+timedelta(days=32)).replace(day=1)).isoformat()}
    last=qs.filter(actor=actor,created_at__gte=timezone.now()-timedelta(seconds=60)).order_by('-created_at').first()
    if last:return {'available':False,'reason':'Please wait a moment before another contact request.','retry_at':(last.created_at+timedelta(seconds=60)).isoformat()}
    return {'available':True,'reason':'','retry_at':None}

@transaction.atomic
def reserve(actor,company,provider,operation,credits,confirmed):
    if confirmed is not True:raise ValidationError('Confirm this provider credit request first.')
    allowed=getattr(settings,'OPPORTUNITY_PROVIDER_MANUAL_ALLOWLIST',None)
    if allowed is not None and provider not in allowed:raise ValidationError('Provider is not approved for manual production validation. No request made.')
    key=getattr(settings,provider.upper()+'_API_KEY','')
    if not key:raise ValidationError(f'{provider.title()} API key not configured. No request made.')
    if provider=='predictleads' and not settings.PREDICTLEADS_API_TOKEN:raise ValidationError('PredictLeads API token not configured. No request made.')
    # Global lock serializes quotas across users; reservation commits before network dispatch.
    from .delivery import global_settings
    global_settings(lock=True)
    now=timezone.localtime(timezone.now(),timezone.get_fixed_timezone(330));day=now.replace(hour=0,minute=0,second=0,microsecond=0);month=day.replace(day=1)
    qs=ProviderUsage.objects.filter(provider=provider)
    if settings.OPPORTUNITY_PROVIDER_DAILY_REQUESTS<=0 or qs.filter(created_at__gte=day).count()>=settings.OPPORTUNITY_PROVIDER_DAILY_REQUESTS:raise ValidationError('Provider daily request limit reached.')
    spent=sum((u.actual_credits if u.actual_credits is not None else u.reserved_credits) for u in qs.filter(created_at__gte=month))
    if spent+Decimal(credits)>Decimal(str(settings.OPPORTUNITY_PROVIDER_MONTHLY_CREDITS)):raise ValidationError('Provider monthly credit limit reached.')
    if qs.filter(actor=actor,created_at__gte=timezone.now()-timedelta(seconds=60)).exists():raise ValidationError('Wait 60 seconds between provider requests.')
    return ProviderUsage.objects.create(actor=actor,company=company,provider=provider,operation=operation,reserved_credits=credits)

def request_provider(usage,path,params=None,body=None):
    host={'hunter':'https://api.hunter.io/v2/','theirstack':'https://api.theirstack.com/v1/','predictleads':'https://predictleads.com/api/v3/'}[usage.provider]
    headers={'Accept':'application/json','Authorization':'Bearer '+getattr(settings,usage.provider.upper()+'_API_KEY'),'User-Agent':'ENTER-Outreach/1.0'}
    if usage.provider=='predictleads':
        headers.pop('Authorization',None);headers.update({'X-Api-Key':settings.PREDICTLEADS_API_KEY,'X-Api-Token':settings.PREDICTLEADS_API_TOKEN})
    if body is not None:headers['Content-Type']='application/json'
    url=host+path+('?' + urlencode(params) if params else '')
    try:
        with urlopen(Request(url,headers=headers,data=json.dumps(body).encode() if body is not None else None),timeout=20) as response:
            usage.http_status=response.status;raw=response.read(2_000_001)
            if len(raw)>2_000_000:raise ValueError('Oversized response')
            payload=json.loads(raw)
            if not isinstance(payload,dict):raise ValueError('Invalid provider object')
            if usage.provider=='hunter':
                data=payload.get('data')
                if not isinstance(data,dict):raise ValueError('Invalid Hunter data')
                if usage.operation=='domain-search' and not isinstance(data.get('emails'),list):raise ValueError('Invalid Hunter contacts')
                if usage.operation=='email-verifier' and not isinstance(data.get('status'),str):raise ValueError('Invalid Hunter verification')
            elif not isinstance(payload.get('data'),list):raise ValueError('Invalid discovery data')
            if usage.provider=='predictleads' and (not isinstance(payload.get('included'),list) or any(not isinstance(v,dict) for v in payload['data']+payload['included'])):raise ValueError('Invalid PredictLeads JSON:API response')
            if usage.provider=='hunter':
                value=response.headers.get('X-Credits-Used')
                if value is not None and response.headers.get('X-Credits-Unit') in [None,'credit']:
                    cost=Decimal(value)
                    if cost.is_finite() and cost>=0:usage.actual_credits=cost
            else:usage.actual_credits=Decimal(len(payload.get('data',[])))
        usage.state='succeeded';usage.detail='Provider response received';usage.save()
        audit(usage.actor,'provider_usage',usage,{'provider':usage.provider,'operation':usage.operation,'reserved':str(usage.reserved_credits),'actual':str(usage.actual_credits) if usage.actual_credits is not None else None})
        return payload
    except Exception as exc:
        usage.state='uncertain';usage.http_status=exc.code if isinstance(exc,HTTPError) else usage.http_status
        usage.detail=f'HTTP {usage.http_status}' if usage.http_status else 'Network or invalid response; credits reserved. No retry.'
        usage.save();audit(usage.actor,'provider_failure',usage,{'provider':usage.provider,'status':usage.http_status})
        raise ValidationError(('Hunter provider error: ' if usage.provider=='hunter' else '')+usage.detail) from None

def find_contacts(company,actor,confirmed):
    check_company(company,actor)
    if not company.domain or company.domain.endswith('.example'):raise ValidationError('Real company domain required.')
    if saved_hunter_contacts(company):return {'created':0,'cached':True,'credits':'0','contact_ids':[str(c.pk) for c in saved_hunter_contacts(company)]}
    key,usage,cached=claim_operation(actor,company,'hunter','domain-search',hunter_params(company),'5',confirmed)
    if cached is not None:return {**cached,'created':0,'cached':True,'credits':'0'}
    try:
        payload=request_provider(usage,'domain-search',hunter_params(company))
        entries=payload.get('data',{}).get('emails',[])
        if not isinstance(entries,list):raise ValidationError('Unexpected Hunter response.')
        created=0;ids=[];reasons={}
        def reject(reason):reasons[reason]=reasons.get(reason,0)+1
        for index,row in enumerate(entries):
            if index>=5:reject('result_limit');continue
            if not isinstance(row,dict):reject('invalid_record');continue
            email=str(row.get('value') or '').strip().lower();name=' '.join(str(row.get(k) or '').strip() for k in ['first_name','last_name']).strip()
            if row.get('type')=='generic' or email.split('@')[0] in ['info','hello','support','sales','contact','jobs','careers','admin','noreply','no-reply']:reject('generic_address');continue
            if not name:reject('missing_name');continue
            if not email:reject('missing_email');continue
            from django.core.validators import validate_email
            from django.core.exceptions import ValidationError as DV
            try:validate_email(email)
            except DV:reject('invalid_email');continue
            if email.split('@')[-1]!=company.domain.lower():reject('domain_mismatch');continue
            from .models import Suppression
            if Suppression.objects.filter(email__iexact=email).exists():reject('suppressed');continue
            sources=row.get('sources') or [];url=next((v.get('uri','') for v in sources if isinstance(v,dict) and str(v.get('uri','')).startswith('https://')),'')
            with transaction.atomic():
                locked=Company.objects.select_for_update().get(pk=company.pk);check_company(locked,actor)
                c,new=Contact.objects.get_or_create(company=company,email__iexact=email,defaults={'email':email,'name':name[:200],'title':str(row.get('position') or '')[:200],'source':'Hunter domain search','source_url':url[:1000]})
                if new:audit(actor,'hunter_contact_found',c,{'usage':str(usage.pk),'seniority':row.get('seniority'),'department':row.get('department'),'confidence':row.get('confidence'),'decision_maker':row.get('decision_maker') is True,'sources':sources[:5]});created+=1
                ids.append(str(c.pk))
        usage.refresh_from_db()
        diagnostics={'provider_returned':len(entries),'accepted':len(ids),'rejected':sum(reasons.values()),'rejection_reasons':reasons,'actual_credits':str(usage.actual_credits) if usage.actual_credits is not None else None}
        outcome='no_provider_results' if not entries else 'application_filtered' if not ids else 'contacts_found'
        audit(actor,'hunter_search_diagnostics',company,{'usage_id':str(usage.pk),'outcome':outcome,**diagnostics})
        result={'outcome':outcome,'diagnostics':diagnostics,'created':created,'usage_id':str(usage.pk),'contact_ids':ids,'credits':str(usage.actual_credits) if usage.actual_credits is not None else 'unknown; reserved '+str(usage.reserved_credits)}
        finish_operation(key,result,hours=168 if ids else 24)
        return result
    except Exception:
        usage.refresh_from_db()
        audit(actor,'hunter_search_diagnostics',company,{'usage_id':str(usage.pk),'outcome':'provider_error','provider_returned':None,'accepted':0,'rejected':0,'rejection_reasons':{},'actual_credits':str(usage.actual_credits) if usage.actual_credits is not None else None})
        finish_operation(key);raise

def fresh_verification(contact):
    return contact.email_verification_provider=='hunter' and contact.email_verification_status=='verified' and contact.email_verified_at and timezone.now()-timedelta(days=30)<=contact.email_verified_at<=timezone.now()

def verify_email(company,contact,actor,confirmed):
    check_company(company,actor)
    if contact.company_id!=company.pk:raise ValidationError('Contact/company mismatch.')
    if contact.email.endswith('.example') or contact.email.split('@')[-1]!=company.domain:raise ValidationError('Real professional company email required.')
    from .models import Suppression
    if Suppression.objects.filter(email__iexact=contact.email).exists():raise ValidationError('Contact is suppressed. No verification request made.')
    if fresh_verification(contact):return {'status':'verified','cached':True,'credits':'0'}
    original=contact.email
    key,usage,cached=claim_operation(actor,company,'hunter','email-verifier',{'email':original},'1',confirmed)
    if cached is not None:return {**cached,'cached':True,'credits':'0'}
    try:
        payload=request_provider(usage,'email-verifier',{'email':original})
        data=payload.get('data',{});status=data.get('status','unknown')
        if data.get('email',original).lower()!=original.lower():raise ValidationError('Provider verification address mismatch; result discarded.')
        if status=='valid' and data.get('result') in ['deliverable',None] and not data.get('accept_all',False) and not data.get('disposable',False) and not data.get('webmail',False):result='verified'
        elif status in ['accept_all','accept-all'] or data.get('accept_all'):result='accept_all'
        elif status in ['invalid','disposable']:result='invalid'
        else:result='unknown'
        with transaction.atomic():
            locked=Company.objects.select_for_update().get(pk=company.pk);check_company(locked,actor)
            c=Contact.objects.select_for_update().get(pk=contact.pk)
            if c.email!=original:raise ValidationError('Contact changed during verification; result discarded.')
            c.email_verification_status=result;c.email_verification_provider='hunter';c.email_verified_at=timezone.now();c.save()
            audit(actor,'hunter_email_verification',c,{'result':result,'usage':str(usage.pk),'email':original})
        output={'status':result,'usage_id':str(usage.pk),'credits':str(usage.actual_credits) if usage.actual_credits is not None else 'unknown; reserved 1'}
        finish_operation(key,output,hours=24 if result in ['unknown','accept_all'] else 720)
        return output
    except Exception:
        finish_operation(key);raise

# Durable request reuse shares the existing global settings row. No new model,
# worker or scheduled credit consumption; claims commit before provider dispatch.
def operation_key(actor,company,provider,operation,params):
    import hashlib
    identity=str(company.pk) if company else 'owner:'+str(actor.pk)
    account=hashlib.sha256((getattr(settings,provider.upper()+'_API_KEY','')+'|'+(getattr(settings,'PREDICTLEADS_API_TOKEN','') if provider=='predictleads' else '')).encode()).hexdigest()
    value=json.dumps([identity,provider,operation,params,account],sort_keys=True,default=str)
    return 'provider-operation:'+hashlib.sha256(value.encode()).hexdigest()

def check_company(company,actor):
    if not actor.is_administrator and company.owner_id!=actor.pk:raise PermissionDenied('Company unavailable.')

def cached_operation(key):
    from .delivery import global_settings
    value=global_settings().discovery_state.get(key,{})
    if value.get('state')=='complete' and value.get('expires_at','')>timezone.now().isoformat():return value.get('result',{})
    return None

@transaction.atomic
def claim_operation(actor,company,provider,operation,params,credits,confirmed):
    from .delivery import global_settings
    if company:
        company=Company.objects.select_for_update().get(pk=company.pk);check_company(company,actor)
    config=global_settings(lock=True);key=operation_key(actor,company,provider,operation,params)
    value=config.discovery_state.get(key,{})
    if value.get('state')=='complete' and value.get('expires_at','')>timezone.now().isoformat():return key,None,value.get('result',{})
    if value.get('state') in ['running','uncertain']:raise ValidationError('This provider request is already in progress or has an uncertain result. Review its usage record; no duplicate request or automatic retry was made.')
    usage=reserve(actor,company,provider,operation,Decimal(credits),confirmed)
    data=dict(config.discovery_state);data[key]={'state':'running','usage_id':str(usage.pk),'at':timezone.now().isoformat()};config.discovery_state=data;config.save(update_fields=['discovery_state','updated_at'])
    return key,usage,None

@transaction.atomic
def finish_operation(key,result=None,hours=24):
    from .delivery import global_settings
    config=global_settings(lock=True);data=dict(config.discovery_state);value=dict(data.get(key,{}))
    value.update(state='complete' if result is not None else 'uncertain')
    if result is not None:value.update(result=result,expires_at=(timezone.now()+timedelta(hours=hours)).isoformat())
    data[key]=value;config.discovery_state=data;config.save(update_fields=['discovery_state','updated_at'])

def ranked_contacts(company):
    import re
    from .models import AuditEvent,Suppression
    kinds=set(company.signals.filter(is_active=True,evidence__verification_status='verified').values_list('kind',flat=True))
    profile=AuditEvent.objects.filter(action='provider_company_profile',entity_type='crm.Company',entity_id=str(company.pk)).first()
    size=(profile.metadata if profile else {}).get('employee_count')
    small=isinstance(size,(int,float)) and not isinstance(size,bool) and 0<size<=50
    large=isinstance(size,(int,float)) and size>=200
    # Provider authority is advisory only; never substitutes for manual selection.
    hints={}
    for event in AuditEvent.objects.filter(action='hunter_contact_found',entity_id__in=[str(pk) for pk in company.contacts.values_list('pk',flat=True)]):
        hints.setdefault(event.entity_id,event.metadata.get('decision_maker') is True)
    technical=bool(kinds & {'niche_hiring','long_open'})
    hiring=technical or 'reactivation' in kinds
    output=[]
    for c in company.contacts.all():
        title=c.title.lower();score=0;reason='Role needs review'
        founder=bool(re.search(r'founder|chief executive|\bceo\b',title))
        cto=bool(re.search(r'\bcto\b|chief (?:technology|technical|product and technology) officer|\bcpto\b',title))
        engineering=bool(re.search(r'(?:head|director|vp|vice president|manager|lead).*(?:engineering|technology)|(?:engineering|technology).*(?:head|director|leader|manager|lead)',title))
        talent=bool(re.search(r'(?:head|director|vp|vice president|lead|manager).*(?:talent|recruit)|(?:talent acquisition|recruitment).*(?:head|director|lead|manager)',title))
        hr=bool(re.search(r'(?:\bhr\b|human resources|people).*(?:head|director|chief|officer|manager|lead)|(?:head|director|chief|manager|lead).*(?:\bhr\b|human resources|people)|\bchro\b',title))
        executive=bool(re.search(r'chief|\bceo\b|president|executive',title))
        if founder or executive:score,reason=65,'Company executive'
        if hr:score,reason=80,'HR leadership alternative'
        if talent:score,reason=100 if hiring and not technical else 95 if technical else 85,'Talent acquisition / recruitment leader'
        if engineering:score,reason=105 if technical else 90 if hiring else 80,'Engineering hiring leader'
        if cto:score,reason=103 if technical else 90,'Technology decision-maker'
        if (founder or executive) and ('funding' in kinds or small):
            score,reason=(110 if small else 100),'Founder / executive · early-stage or funding opportunity'
        if founder and large and 'funding' not in kinds:score,reason=65,'Founder · prefer operational hiring leader at this size'
        if hints.get(str(c.pk)):score+=3;reason+=' · Hunter authority signal'
        if not c.source_url or not c.title:score-=30;reason+=' · source/title needs review'
        if c.email.split('@')[-1].lower()!=company.domain or c.email.split('@')[0].lower() in ['info','hello','support','sales','contact','jobs','careers','admin','noreply','no-reply'] or Suppression.objects.filter(email__iexact=c.email).exists():score=-100;reason='Not eligible for outreach'
        output.append((c,score,reason))
    return sorted(output,key=lambda row:(-row[1],row[0].name.casefold(),str(row[0].pk)))

def hunter_params(company):
    # Rank authority locally: Hunter's unknown decision-maker/seniority labels
    # must not exclude suitable heads, directors or managers. One request only.
    return {'domain':company.domain,'limit':5,'type':'personal','department':'executive,it,hr,management,product,research','provenance':'found'}

def saved_hunter_contacts(company):
    return [c for c,score,_ in ranked_contacts(company) if score>0 and c.source=='Hunter domain search' and c.updated_at>=timezone.now()-timedelta(days=7)]

def contact_search_gate(company,actor):
    check_company(company,actor)
    if saved_hunter_contacts(company) or cached_operation(operation_key(actor,company,'hunter','domain-search',hunter_params(company))) is not None:
        return {'available':True,'cached':True,'reason':'Saved contact search available; no credits required.','retry_at':None}
    return availability(actor,'hunter','5')


def hunter_search_summary(company):
    """Only aggregate diagnostics; never return raw payloads or rejected identities."""
    from .models import AuditEvent
    event=AuditEvent.objects.filter(action='hunter_search_diagnostics',entity_type='crm.Company',entity_id=str(company.pk)).first()
    if not event:return None
    fields=['outcome','provider_returned','accepted','rejected','rejection_reasons','actual_credits']
    return {k:event.metadata.get(k) for k in fields}
