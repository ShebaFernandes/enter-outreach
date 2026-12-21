"""Small database ledger: reserve before dispatch, retain uncertain costs, never retry."""
from datetime import timedelta
from decimal import Decimal, InvalidOperation, ROUND_UP
from zoneinfo import ZoneInfo
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from .models import AIUsage

def money(name):
    try:
        value = Decimal(str(getattr(settings, name)))
        if not value.is_finite() or value < 0: raise ValueError()
        return value
    except (InvalidOperation, ValueError):
        raise ValidationError('Invalid Gemini cost configuration; drafting is blocked.')

def price(input_tokens, output_tokens):
    value = (Decimal(input_tokens)*money('GEMINI_INPUT_USD_PER_MILLION') + Decimal(output_tokens)*money('GEMINI_OUTPUT_USD_PER_MILLION'))/1000000
    return value.quantize(Decimal('0.00000001'), rounding=ROUND_UP)

def limits():
    for name in ['GEMINI_DAILY_REQUEST_LIMIT','GEMINI_MONTHLY_REQUEST_LIMIT','GEMINI_MIN_INTERVAL_SECONDS','GEMINI_MAX_INPUT_TOKENS','GEMINI_MAX_OUTPUT_TOKENS']:
        if type(getattr(settings,name)) is not int or getattr(settings,name)<0:
            raise ValidationError('Invalid Gemini usage configuration; drafting is blocked.')
    if not 1 <= settings.GEMINI_MAX_OUTPUT_TOKENS <= 1000 or not 1000 <= settings.GEMINI_MAX_INPUT_TOKENS <= 12000:
        raise ValidationError('Gemini pilot token limits are outside the supported bounds.')
    if money('GEMINI_INPUT_USD_PER_MILLION') == 0 or money('GEMINI_OUTPUT_USD_PER_MILLION') == 0:
        raise ValidationError('Configure nonzero Gemini price estimates before activation.')
    return price(settings.GEMINI_MAX_INPUT_TOKENS, settings.GEMINI_MAX_OUTPUT_TOKENS)

def periods():
    now = timezone.localtime(timezone.now(), ZoneInfo(settings.OUTREACH_DAY_TIME_ZONE))
    return now.replace(hour=0,minute=0,second=0,microsecond=0), now.replace(day=1,hour=0,minute=0,second=0,microsecond=0)

def totals(since):
    rows = AIUsage.objects.filter(created_at__gte=since).exclude(state='cancelled')
    costs = rows.values_list('estimated_cost','reserved_cost')
    return rows.count(), sum((actual if actual is not None else reserved for actual,reserved in costs), Decimal(0))

@transaction.atomic
def reserve(actor, recipient, reply=None):
    allowed=getattr(settings,'OPPORTUNITY_PROVIDER_MANUAL_ALLOWLIST',None)
    if allowed is not None and 'gemini' not in allowed:
        raise ValidationError('Gemini is not approved for manual production validation. No request made.')
    from .delivery import global_settings
    global_settings(lock=True)  # Same short, shared lock serializes all budget reservations.
    if reply is not None and AIUsage.objects.filter(reply=reply).exists():
        raise ValidationError('This reply already has an AI attempt; no automatic or duplicate retry.')
    ceiling = limits()
    if ceiling > money('GEMINI_MAX_REQUEST_COST_USD'):
        raise ValidationError('Gemini request ceiling exceeds the configured per-request budget.')
    day,month = periods()
    for since,count_limit,budget in [(day,settings.GEMINI_DAILY_REQUEST_LIMIT,money('GEMINI_DAILY_BUDGET_USD')),(month,settings.GEMINI_MONTHLY_REQUEST_LIMIT,money('GEMINI_MONTHLY_BUDGET_USD'))]:
        count,cost = totals(since)
        if count >= count_limit or cost+ceiling > budget:
            raise ValidationError('Gemini request or estimated spending limit reached. No API call made.')
    if AIUsage.objects.filter(recipient=recipient,state='reserved').exists():
        raise ValidationError('A Gemini request is already in progress for this recipient. Do not retry.')
    if AIUsage.objects.filter(actor=actor,created_at__gt=timezone.now()-timedelta(seconds=settings.GEMINI_MIN_INTERVAL_SECONDS)).exclude(state='cancelled').exists():
        raise ValidationError('Please wait before making another Gemini request.')
    return AIUsage.objects.create(actor=actor,recipient=recipient,reply=reply,model=settings.GEMINI_MODEL,reserved_cost=ceiling)

def settle(event, trace, succeeded):
    # Called after the draft transaction exits, so failed generation cannot erase usage.
    values={'state':'succeeded' if succeeded else 'uncertain','http_status':trace.get('http_status')}
    if not trace.get('attempted'):
        values.update(state='cancelled',estimated_cost=Decimal(0),note='No provider request attempted.')
    elif trace.get('tokens') is not None:
        incoming,outgoing,thinking=trace['tokens']
        values.update(input_tokens=incoming,output_tokens=outgoing,thinking_tokens=thinking,estimated_cost=trace['cost'],note='Estimated from provider token usage; not a billing invoice.')
    else:
        values['note']='Usage unknown; full reservation retained. No automatic retry.'
    AIUsage.objects.filter(pk=event.pk).update(**values,updated_at=timezone.now())

def summary():
    day,month=periods();daily,daily_cost=totals(day);monthly,monthly_cost=totals(month)
    return {'daily_requests':daily,'monthly_requests':monthly,'daily_estimated_or_reserved_usd':str(daily_cost),
            'monthly_estimated_or_reserved_usd':str(monthly_cost),'daily_request_limit':settings.GEMINI_DAILY_REQUEST_LIMIT,
            'monthly_request_limit':settings.GEMINI_MONTHLY_REQUEST_LIMIT,'daily_budget_usd':str(money('GEMINI_DAILY_BUDGET_USD')),
            'monthly_budget_usd':str(money('GEMINI_MONTHLY_BUDGET_USD')),'request_ceiling_usd':str(limits())}
