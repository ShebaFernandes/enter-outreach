"""Explicit, reversible company handover. No providers, deletions or FK reparenting.

Phase 1 deliberately refuses companies with contacts/email history. Such records
need a separate reviewed plan rather than an automatic merge of approval contexts.
"""
import hashlib
import json
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from rest_framework.exceptions import ValidationError, PermissionDenied
from . import models
from .delivery import global_settings
from .services import audit

PROTECTED = ['Contact', 'EmailDraft', 'EmailApproval', 'EmailTemplate', 'Campaign',
             'CampaignRecipient', 'OutboundMessage', 'InboxReply', 'ProviderUsage',
             'AIUsage', 'Suppression', 'Notification', 'EmailAccount', 'ConversationRead']


def serial(value):
    return json.loads(json.dumps(value, cls=DjangoJSONEncoder, sort_keys=True))


def digest(value):
    return hashlib.sha256(json.dumps(serial(value), sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def table_state(qs):
    rows=list(qs.order_by('pk').values())
    return {'count':len(rows), 'sha256':digest(rows)}


def protected_state():
    return {name:table_state(getattr(models,name).objects.all()) for name in PROTECTED}


def affected_rows(ids):
    """Full affected graph fingerprint; never includes credentials or unrelated mail."""
    leads=models.Lead.objects.filter(company_id__in=ids)
    result=serial({
        'Company':list(models.Company.objects.filter(pk__in=ids).order_by('pk').values()),
        'Lead':list(leads.order_by('pk').values()),
        'Evidence':list(models.Evidence.objects.filter(company_id__in=ids).order_by('pk').values()),
        'BusinessSignal':list(models.BusinessSignal.objects.filter(company_id__in=ids).order_by('pk').values()),
        'LeadStatusHistory':list(models.LeadStatusHistory.objects.filter(lead__in=leads).order_by('pk').values()),
    })
    # Allows the read-only pre-deployment inspector to use the old model too.
    for row in result['Company']:row.setdefault('canonical_company_id',None)
    return result


def safety():
    if not global_settings().paused or settings.EMAIL_SEND_ENABLED or settings.REAL_EMAIL_SENDING_APPROVED:
        raise ValidationError('Reconciliation requires global pause ON and both real-sending flags OFF.')


def identity_history(company, actor):
    """Read-only source history. Existing child IDs, reviewers and actors are retained."""
    from .selectors import visible
    from .discovery_views import DiscoveryOutput
    aliases=visible(company.identity_aliases.all(),actor).order_by('created_at','pk')
    return [{
        'company_id':str(alias.pk), 'name':alias.name, 'owner_id':alias.owner_id,
        'signals':DiscoveryOutput(alias.signals.select_related('evidence'),many=True).data,
        'lead_history':list(models.LeadStatusHistory.objects.filter(lead__company=alias).order_by('created_at').values('id','lead_id','actor_id','from_status','to_status','reason','created_at')),
        'audit_history':list(models.AuditEvent.objects.filter(entity_type='crm.Company',entity_id=str(alias.pk)).order_by('created_at').values('id','actor_id','action','metadata','created_at')),
    } for alias in aliases]


def prepare(spec):
    """Pure DB reads. Never auto-select records by company name."""
    safety()
    if set(spec)!={'version','source_owner','target_owner','actor','companies'} or spec['version']!=1:
        raise ValidationError('Unsupported reconciliation manifest.')
    users=get_user_model().objects
    source=users.get(pk=spec['source_owner']);target=users.get(pk=spec['target_owner']);actor=users.get(pk=spec['actor'])
    if source.is_active or source.pk==target.pk:
        raise ValidationError('Source must be a different, disabled account.')
    if not target.is_active or not target.is_administrator or not actor.is_active or not actor.is_administrator:
        raise PermissionDenied('An active administrator must explicitly authorise the handover to an active administrator.')
    if not spec['companies']:raise ValidationError('Manifest is empty.')
    ids=[];changes=[]
    for group in spec['companies']:
        if set(group)!={'canonical','aliases'}:raise ValidationError('Each group must specify canonical and aliases IDs.')
        ids.extend([group['canonical'],*group['aliases']])
    if len(set(ids))!=len(ids):raise ValidationError('Repeated or chained company IDs are not allowed.')
    companies={str(c.pk):c for c in models.Company.objects.filter(pk__in=ids)}
    if len(companies)!=len(ids):raise ValidationError('One or more explicit company IDs do not exist.')
    for group in spec['companies']:
        canonical=companies[group['canonical']]
        if canonical.owner_id!=source.pk or getattr(canonical,'canonical_company_id',None) or not canonical.domain:
            raise ValidationError('Canonical company must have its reviewed domain, original owner and no alias link.')
        from .normalization import confirmed_india_company
        if not confirmed_india_company(canonical):raise ValidationError('Canonical India headquarters must already be confirmed.')
        if hasattr(canonical,'identity_aliases') and canonical.identity_aliases.exists():raise ValidationError('Existing identity links require a separate plan.')
        for company in [canonical,*[companies[i] for i in group['aliases']]]:
            if company.contacts.exists() or models.ProviderUsage.objects.filter(company=company).exists():
                raise ValidationError('Contacts or provider history appeared. Stop for a separately reviewed reconciliation plan.')
            leads=list(company.leads.all())
            if len(leads)!=1 or leads[0].contact_id or leads[0].status!='discovered' or leads[0].owner_id!=company.owner_id:
                raise ValidationError('Lead ownership, qualification or relationship changed. Review a new plan.')
        changes.append({'company_id':str(canonical.pk),'name':canonical.name,'domain':canonical.domain,
                        'owner_before':source.pk,'owner_after':target.pk,'lead_id':str(canonical.leads.get().pk),
                        'aliases':group['aliases']})
        for alias_id in group['aliases']:
            alias=companies[alias_id]
            if alias.owner_id!=target.pk or getattr(alias,'canonical_company_id',None) or (hasattr(alias,'identity_aliases') and alias.identity_aliases.exists()) or alias.domain or alias.greenhouse_board or alias.lever_board or alias.is_previous_client:
                raise ValidationError('Alias contains operational identity data; automatic consolidation refused.')
            if alias.name.casefold()!=canonical.name.casefold() or alias.country!=canonical.country:
                raise ValidationError('Company name or headquarters does not match.')
            signals=list(alias.signals.select_related('evidence'))
            if not signals or alias.evidence.count()!=len({s.evidence_id for s in signals}):
                raise ValidationError('Alias has unmatched evidence; review manually.')
            for signal in signals:
                if signal.kind!='funding' or signal.provider!='entrackr' or signal.evidence.company_id!=alias.pk or not canonical.signals.filter(kind=signal.kind,source_key=signal.source_key,evidence__source_url=signal.evidence.source_url,evidence__verification_status='verified').exists():
                    raise ValidationError('Exact reviewed funding-source identity match is required; names alone never merge companies.')
    rows=affected_rows(ids)
    before={'affected':digest(rows),'protected':protected_state(),'audits':table_state(models.AuditEvent.objects.all())}
    body={'spec':spec,'changes':changes,'before':before,
          'counts':{'company_handovers':len(changes),'lead_handovers':len(changes),'retained_aliases':len(ids)-len(changes),'deleted_records':0},
          'preservation':'All evidence, signals, contacts, email revisions, approvals and existing audit records keep their IDs and content.'}
    return {**body,'plan_sha256':digest(body)}


@transaction.atomic
def apply(spec, approved_hash):
    """Operator-only command, not a web endpoint. Requires the exact reviewed plan."""
    global_settings(lock=True)
    # Existing services also lock users; keep the common singleton -> user order.
    list(get_user_model().objects.select_for_update().filter(pk__in=[spec['source_owner'],spec['target_owner'],spec['actor']]).order_by('pk'))
    ids=[i for g in spec['companies'] for i in [g['canonical'],*g['aliases']]]
    list(models.Company.objects.select_for_update().filter(pk__in=ids).order_by('pk'))
    list(models.Lead.objects.select_for_update().filter(company_id__in=ids).order_by('pk'))
    plan=prepare(spec)
    if plan['plan_sha256']!=approved_hash:raise ValidationError('Plan or data changed. No writes made; obtain approval for a fresh dry run.')
    before=affected_rows(ids);audit_ids=list(models.AuditEvent.objects.values_list('pk',flat=True))
    actor=get_user_model().objects.get(pk=spec['actor'])
    for change in plan['changes']:
        models.Company.objects.filter(pk=change['company_id']).update(owner_id=change['owner_after'])
        models.Lead.objects.filter(pk=change['lead_id']).update(owner_id=change['owner_after'])
        company=models.Company.objects.get(pk=change['company_id'])
        audit(actor,'company_ownership_handover',company,{'previous_owner_id':change['owner_before'],'new_owner_id':change['owner_after'],'lead_id':change['lead_id'],'plan_sha256':approved_hash})
        for alias_id in change['aliases']:
            models.Company.objects.filter(pk=alias_id).update(canonical_company=company)
            audit(actor,'company_identity_link',models.Company.objects.get(pk=alias_id),{'canonical_company_id':str(company.pk),'previous_owner_id':spec['target_owner'],'plan_sha256':approved_hash,'retained_children':True})
    if protected_state()!=plan['before']['protected'] or table_state(models.AuditEvent.objects.filter(pk__in=audit_ids))!=plan['before']['audits']:
        raise ValidationError('Preservation check failed; transaction rolled back.')
    after=affected_rows(ids)
    # Only two company fields and lead.owner may differ. Child data is untouched.
    if any(before[name]!=after[name] for name in ['Evidence','BusinessSignal','LeadStatusHistory']):
        raise ValidationError('Historical graph changed; transaction rolled back.')
    event=models.AuditEvent.objects.create(actor=actor,action='company_reconciliation_applied',entity_type='crm.Company',entity_id=str(spec['target_owner']),metadata={
        'plan':plan,'before_rows':before,'after_sha256':digest(after),'original_audit_ids':[str(i) for i in audit_ids]})
    return {'receipt_id':str(event.pk),'plan_sha256':approved_hash,'counts':plan['counts']}


@transaction.atomic
def rollback(receipt_id, actor_id, approved_hash=None):
    """Dry run unless its exact rollback hash is supplied. Refuses intervening edits."""
    global_settings(lock=True);safety()
    actor=get_user_model().objects.get(pk=actor_id)
    if not actor.is_active or not actor.is_administrator:raise PermissionDenied('Active administrator required.')
    event=models.AuditEvent.objects.select_for_update().get(pk=receipt_id,action='company_reconciliation_applied')
    if models.AuditEvent.objects.filter(action='company_reconciliation_rolled_back',metadata__receipt_id=str(event.pk)).exists():
        raise ValidationError('This receipt has already been rolled back.')
    data=event.metadata;before=data['before_rows'];ids=[r['id'] for r in before['Company']]
    list(models.Company.objects.select_for_update().filter(pk__in=ids).order_by('pk'))
    list(models.Lead.objects.select_for_update().filter(company_id__in=ids).order_by('pk'))
    current=affected_rows(ids)
    if digest(current)!=data['after_sha256'] or protected_state()!=data['plan']['before']['protected']:
        raise ValidationError('Records changed after reconciliation. Stop; do not overwrite newer business data.')
    original=models.AuditEvent.objects.filter(pk__in=data['original_audit_ids'])
    if table_state(original)!=data['plan']['before']['audits']:raise ValidationError('Original audit history changed; stop.')
    body={'receipt_id':str(event.pk),'actor_id':actor.pk,'current_sha256':digest(current),'restore_counts':data['plan']['counts']}
    result={**body,'rollback_sha256':digest(body)}
    if approved_hash is None:return result
    if approved_hash!=result['rollback_sha256']:raise ValidationError('Rollback approval hash does not match.')
    for row in before['Company']:
        models.Company.objects.filter(pk=row['id']).update(owner_id=row['owner_id'],canonical_company_id=row['canonical_company_id'])
    for row in before['Lead']:models.Lead.objects.filter(pk=row['id']).update(owner_id=row['owner_id'])
    if affected_rows(ids)!=before:raise ValidationError('Rollback preservation check failed; transaction rolled back.')
    models.AuditEvent.objects.create(actor=actor,action='company_reconciliation_rolled_back',entity_type='crm.Company',entity_id=str(event.pk),metadata={**result,'receipt_id':str(event.pk)})
    return {**result,'restored':True}
