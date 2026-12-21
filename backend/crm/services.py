"""Business mutations are transactional; audit and data succeed together."""
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError, PermissionDenied
from .models import Company, Lead, LeadStatusHistory, AuditEvent, Evidence, BusinessSignal

TRANSITIONS = {
    'discovered': {'qualifying', 'disqualified'},
    'qualifying': {'qualified', 'disqualified'},
    'qualified': {'qualifying', 'disqualified'},
    'disqualified': {'qualifying'},
}
WEIGHTS = {'funding': 25, 'niche_hiring': 25, 'long_open': 20, 'leadership': 15,
           'india_expansion': 25, 'reactivation': 30, 'talent': 15}

def audit(actor, action, obj, metadata=None):
    AuditEvent.objects.create(actor=actor, action=action, entity_type=obj._meta.label,
                              entity_id=str(obj.pk), metadata=metadata or {})

@transaction.atomic
def persist(serializer, actor):
    obj = serializer.save()
    obj.full_clean()
    if isinstance(obj, Lead):
        LeadStatusHistory.objects.create(lead=obj, from_status='', to_status=obj.status, actor=actor, reason='Lead created')
    audit(actor, 'create', obj)
    if isinstance(obj,(Evidence,BusinessSignal)):
        for lead in Lead.objects.filter(company=obj.company):rescore(lead,actor)
    return obj

@transaction.atomic
def update(serializer, actor):
    obj = serializer.save()
    obj.full_clean()
    audit(actor, 'update', obj, {'fields': sorted(serializer.validated_data)})
    if isinstance(obj,(Evidence,BusinessSignal)):
        for lead in Lead.objects.filter(company=obj.company):rescore(lead,actor)
    return obj

def locked_lead(lead, actor):
    # Company first everywhere avoids inconsistent lock order during reassignment.
    company = Company.objects.select_for_update().get(pk=lead.company_id)
    if not actor.is_administrator and company.owner_id != actor.pk:
        raise PermissionDenied()
    if company.canonical_company_id:
        raise ValidationError('Retained identity history is read-only. Use the canonical company.')
    return Lead.objects.select_for_update(of=('self',)).select_related('company', 'contact').get(pk=lead.pk)

@transaction.atomic
def transition(lead, actor, target, reason):
    lead = locked_lead(lead, actor)
    if target not in TRANSITIONS[lead.status]:
        raise ValidationError({'status': 'This status transition is not permitted.'})
    previous = lead.status
    lead.status = target
    lead.save(update_fields=['status', 'updated_at'])
    LeadStatusHistory.objects.create(lead=lead, actor=actor, from_status=previous, to_status=target, reason=reason)
    audit(actor, 'transition', lead, {'from': previous, 'to': target, 'reason': reason})
    return lead

@transaction.atomic
def assign(lead, actor, owner):
    if not actor.is_administrator:
        raise PermissionDenied('Only administrators can reassign a lead and its company.')
    if not owner.is_active or owner.role != 'bd':
        raise ValidationError({'owner': 'Choose an active BD user.'})
    lead = locked_lead(lead, actor)
    previous = lead.owner_id
    Company.objects.filter(pk=lead.company_id).update(owner=owner, updated_at=timezone.now())
    lead.owner = owner
    lead.save(update_fields=['owner', 'updated_at'])
    audit(actor, 'assign', lead, {'from_owner': previous, 'to_owner': owner.pk, 'company_transferred': True})
    return lead

@transaction.atomic
def rescore(lead, actor):
    lead = locked_lead(lead, actor)
    now = timezone.now()
    signals = BusinessSignal.objects.filter(company=lead.company,is_active=True, evidence__verification_status=Evidence.Verification.VERIFIED,
                                             detected_at__lte=now, evidence__detected_at__lte=now).select_related('evidence')
    eligible = {}
    for signal in signals:
        age = max((now - signal.detected_at).days, (now - signal.evidence.detected_at).days, (now-signal.evidence.published_at).days if signal.evidence.published_at else 0)
        if age > 90:
            continue
        if signal.kind == 'talent' and (signal.candidate_consent_revoked or not signal.candidate_consent_reference or not signal.candidate_consent_expires_at or signal.candidate_consent_expires_at <= now):
            continue
        points = WEIGHTS[signal.kind] if age <= 30 else WEIGHTS[signal.kind] // 2
        old = eligible.get(signal.kind)
        if old is None or points > old['points']:
            eligible[signal.kind] = {'points': points, 'signal_id': str(signal.pk), 'evidence_id': str(signal.evidence_id)}
    lead.score = min(100, sum(item['points'] for item in eligible.values()))
    lead.score_breakdown = {'rule_version': '1', 'calculated_at': now.isoformat(), 'signals': eligible}
    lead.save(update_fields=['score', 'score_breakdown', 'updated_at'])
    audit(actor, 'rescore', lead, {'score': lead.score, 'rule_version': '1'})
    return lead
