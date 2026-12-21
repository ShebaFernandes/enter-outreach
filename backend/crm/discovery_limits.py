"""Shared durable public-provider limits. No sleeping, immediate retries or proxies."""
from datetime import timedelta, timezone as dt_timezone
from email.utils import parsedate_to_datetime
from django.db import transaction
from django.utils import timezone
from urllib.error import HTTPError
from .delivery import global_settings

class ProviderHeld(Exception):
    def __init__(self,provider,until,reason):self.provider=provider;self.until=until;self.reason=reason

def retry_delay(value,now):
    try:
        seconds=int(value)
    except (TypeError,ValueError):
        try:seconds=int((parsedate_to_datetime(value).astimezone(dt_timezone.utc)-now).total_seconds())
        except (TypeError,ValueError,OverflowError):return None
    return max(0,seconds)

@transaction.atomic
def claim(provider,gap=3600,daily_limit=6):
    settings=global_settings(lock=True);state=dict(settings.discovery_state);s=dict(state.get(provider,{}));now=timezone.now()
    if s.get('next_allowed_at') and timezone.datetime.fromisoformat(s['next_allowed_at'])>now:raise ProviderHeld(provider,s['next_allowed_at'],'Cooldown')
    today=now.date().isoformat()
    calls=s.get('daily_calls',0) if s.get('day')==today else 0
    if calls>=daily_limit:raise ProviderHeld(provider,(now.replace(hour=0,minute=0,second=0,microsecond=0)+timedelta(days=1)).isoformat(),'Daily limit')
    s.update(day=today,daily_calls=calls+1,last_attempt_at=now.isoformat(),next_allowed_at=(now+timedelta(seconds=gap)).isoformat(),status='running')
    state[provider]=s;settings.discovery_state=state;settings.save(update_fields=['discovery_state','updated_at'])
    return s

@transaction.atomic
def finish(provider,status,error=None,headers=None):
    settings=global_settings(lock=True);state=dict(settings.discovery_state);s=dict(state.get(provider,{}));now=timezone.now()
    s['last_status']=status;s['status']='ok' if status in [200,304] and error is None else 'error'
    if s['status']=='ok':s.update(last_success_at=now.isoformat(),failures=0,error='')
    else:
        failures=s.get('failures',0)+1
        # Back off across scheduled runs, not within a request. Honor a longer Retry-After.
        delay=max(3600,min(86400,3600*2**min(failures-1,5)))
        requested=retry_delay(headers.get('Retry-After'),now) if headers else None
        if requested is not None:delay=max(delay,requested)
        s.update(failures=failures,next_allowed_at=(now+timedelta(seconds=delay)).isoformat(),error=(f'HTTP {status}' if status else str(error or 'Unavailable'))[:200])
    state[provider]=s;settings.discovery_state=state;settings.save(update_fields=['discovery_state','updated_at'])
    return s

def call(provider,fn,gap=3600,daily_limit=6):
    claim(provider,gap,daily_limit)
    try:result=fn()
    except HTTPError as e:finish(provider,e.code,headers=e.headers);raise
    except Exception as e:finish(provider,None,error=type(e).__name__);raise
    finish(provider,200)
    return result
