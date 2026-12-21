"""Public capability state without credentials, provider calls or reservations."""
import re
from django.conf import settings
from rest_framework.exceptions import ValidationError


def status(reply=False):
    provider=settings.REPLY_AI_PROVIDER if reply else settings.AI_PROVIDER
    def unavailable(reason):return {'state':'unavailable','label':'AI unavailable','reason':reason}
    if provider=='mock':
        if not getattr(settings,'AI_SIMULATION_ALLOWED',True):return unavailable('Simulated AI is not available in production. Templates and manual editing remain available.')
        return {'state':'simulated','label':'Simulated AI','reason':'Local simulation only. No Gemini request or provider credits.'}
    if provider!='gemini':return unavailable('Gemini is not enabled. Templates and manual editing remain available.')
    if not settings.GEMINI_API_KEY or not re.fullmatch(r'[a-zA-Z0-9._-]+',settings.GEMINI_MODEL):return unavailable('Gemini credentials or model configuration are missing or invalid.')
    allowlist=getattr(settings,'OPPORTUNITY_PROVIDER_MANUAL_ALLOWLIST',None)
    if not settings.GEMINI_USAGE_APPROVED or (allowlist is not None and 'gemini' not in allowlist):return unavailable('Live Gemini validation requires separate approval. No provider request will be made.')
    from .ai_usage import limits,money
    try:
        if any(getattr(settings,n)<=0 for n in ['GEMINI_DAILY_REQUEST_LIMIT','GEMINI_MONTHLY_REQUEST_LIMIT']):return unavailable('Gemini request limits are zero.')
        if any(money(n)<=0 for n in ['GEMINI_DAILY_BUDGET_USD','GEMINI_MONTHLY_BUDGET_USD']):return unavailable('Gemini spending limits are zero.')
        if limits()>money('GEMINI_MAX_REQUEST_COST_USD'):return unavailable('Gemini request estimate exceeds the approved ceiling.')
    except (ValidationError,TypeError,ValueError):return unavailable('Gemini budget configuration needs review.')
    return {'state':'live','label':'Gemini','reason':'Live provider; each request requires explicit confirmation and the shared budget checks.'}
