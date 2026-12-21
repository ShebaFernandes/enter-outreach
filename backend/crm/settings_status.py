"""Read-only settings summaries. Never call providers or reserve credits."""
from decimal import Decimal
from django.conf import settings
from django.utils import timezone
from .models import ProviderUsage, AIUsage
from .contact_providers import availability
from .ai_status import status as ai_status


def integration_status(actor):
    now=timezone.localtime(timezone.now(),timezone.get_fixed_timezone(330))
    month=now.replace(day=1,hour=0,minute=0,second=0,microsecond=0)
    result=[]
    for key,name,purpose in [('hunter','Hunter','Decision-maker discovery and email verification'),('theirstack','TheirStack','AI and engineering hiring discovery'),('predictleads','PredictLeads','Optional business signals')]:
        configured=bool(getattr(settings,key.upper()+'_API_KEY','')) and (key!='predictleads' or bool(settings.PREDICTLEADS_API_TOKEN))
        gate=availability(actor,key,'1')
        scoped=ProviderUsage.objects.filter(provider=key)
        history=scoped if actor.is_administrator else scoped.filter(actor=actor)
        last=history.order_by('-created_at').first()
        success=history.filter(state='succeeded').order_by('-created_at').first()
        # Shared app limits are global; no contact details or raw provider payloads.
        spent=sum((u.actual_credits if u.actual_credits is not None else u.reserved_credits) for u in scoped.filter(created_at__gte=month))
        budget=Decimal(str(settings.OPPORTUNITY_PROVIDER_MONTHLY_CREDITS))
        state='disabled' if not configured else 'operational' if gate['available'] and success and last and last.state=='succeeded' else 'configured'
        result.append({'id':key,'name':name,'purpose':purpose,'configured':configured,'state':state,'manual_available':gate['available'] and configured,'last_success_at':success.created_at if success else None,'last_attempt_state':last.state if last else None,'daily_request_limit':settings.OPPORTUNITY_PROVIDER_DAILY_REQUESTS,'monthly_credit_limit':str(budget),'monthly_used_or_reserved':str(spent),'app_credits_remaining':str(max(Decimal(0),budget-spent)),'provider_credit_balance':None,'automatic_enabled':False})
    ai=ai_status();reply=ai_status(reply=True)
    configured=bool(settings.GEMINI_API_KEY)
    scoped=AIUsage.objects.all()
    history=scoped if actor.is_administrator else scoped.filter(actor=actor)
    success=history.filter(state='succeeded').order_by('-created_at').first()
    cost=sum((u.estimated_cost if u.estimated_cost is not None else u.reserved_cost) for u in scoped.filter(created_at__gte=month).exclude(state='cancelled'))
    result.insert(2,{'id':'gemini','name':'Gemini','purpose':'Email personalisation and reply analysis','configured':configured,'state':'simulated' if 'simulated' in [ai['state'],reply['state']] else 'operational' if ai['state']=='live' and success else 'configured' if configured else 'disabled','manual_available':ai['state']=='live','drafting_state':ai['state'],'reply_state':reply['state'],'last_success_at':success.created_at if success else None,'daily_request_limit':settings.GEMINI_DAILY_REQUEST_LIMIT,'monthly_request_limit':settings.GEMINI_MONTHLY_REQUEST_LIMIT,'daily_budget_usd':str(settings.GEMINI_DAILY_BUDGET_USD),'monthly_budget_usd':str(settings.GEMINI_MONTHLY_BUDGET_USD),'monthly_used_or_reserved_usd':str(cost),'provider_credit_balance':None,'automatic_enabled':False})
    return result
