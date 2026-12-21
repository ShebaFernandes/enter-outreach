"""Revision-aware drafting and review. No send action is defined."""
from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from django.conf import settings
from django.db.models import Q
from rest_framework.exceptions import ValidationError, PermissionDenied, NotFound
from .models import (Campaign, CampaignRecipient, Company, Contact, BusinessSignal, Evidence,
                     EmailTemplate, EmailDraft, EmailApproval)
from .services import audit
from .campaigns import eligible_contacts, enroll
from .email_content import merge, validate_content, render_email, plain_text
from . import email_ai


def draft_scope(actor):
    qs=EmailDraft.objects.select_related('recipient__campaign','recipient__contact__company','template','delivery')
    if not actor.is_administrator:
        qs=qs.filter(recipient__campaign__owner=actor,recipient__contact__company__owner=actor)
    return qs

def recipient_scope(actor):
    qs=CampaignRecipient.objects.select_related('campaign','contact__company')
    if not actor.is_administrator:
        qs=qs.filter(campaign__owner=actor,contact__company__owner=actor)
    return qs

def template_for(actor, template_id):
    if not template_id:return None
    qs=EmailTemplate.objects.filter(is_archived=False)
    if not actor.is_administrator:qs=qs.filter(owner=actor)
    try:return qs.get(pk=template_id)
    except EmailTemplate.DoesNotExist:raise NotFound('Template not found.')

def locked_recipient(actor,recipient_id):
    recipient=recipient_scope(actor).filter(pk=recipient_id).first()
    if not recipient:raise NotFound('Recipient not found.')
    # Compatible lock order with campaign enrollment and lead reassignment.
    campaign=Campaign.objects.select_for_update().get(pk=recipient.campaign_id)
    company=Company.objects.select_for_update().get(pk=recipient.contact.company_id)
    recipient=CampaignRecipient.objects.select_for_update(of=('self',)).select_related('campaign','contact__company').get(pk=recipient_id)
    if not actor.is_administrator and (campaign.owner_id!=actor.pk or company.owner_id!=actor.pk):raise NotFound('Recipient not found.')
    return recipient

def eligibility_error(recipient,actor):
    if recipient.campaign.kind=='talent' or BusinessSignal.objects.filter(company=recipient.contact.company,kind='talent').exists():
        return 'Candidate-based outreach is disabled.'
    if recipient.contact.email_verification_status=='invalid':return 'Recipient email is invalid.'
    if recipient.email.strip().lower()!=recipient.contact.email.strip().lower():return 'Contact email changed after enrollment; recipient requires manual reconciliation.'
    if not eligible_contacts(actor,recipient.campaign).filter(pk=recipient.contact_id).exists():return 'Recipient is no longer eligible for this campaign.'
    return None

def build_context(recipient,actor,inputs):
    company=recipient.contact.company
    now=timezone.now()
    signals=BusinessSignal.objects.filter(company=company,is_active=True,evidence__verification_status='verified',
        evidence__verified_at__isnull=False,evidence__verified_by__isnull=False,
        detected_at__lte=now,evidence__detected_at__lte=now).filter(Q(evidence__published_at__isnull=True)|Q(evidence__published_at__lte=now)).filter(Q(evidence__published_at__gte=timezone.now()-timedelta(days=90))|Q(evidence__published_at__isnull=True,detected_at__gte=timezone.now()-timedelta(days=90))).exclude(kind='talent').exclude(Q(provider__in=['greenhouse','lever'])&(Q(last_seen_at__lt=now-timedelta(days=2))|Q(last_seen_at__isnull=True))).select_related('evidence').order_by('-detected_at','id')[:10]
    facts=[{'id':str(s.pk),'evidence_id':str(s.evidence_id),'kind':s.kind,'label':s.get_kind_display(),
        'excerpt':s.evidence.excerpt[:2000],'source_url':s.evidence.source_url,'source':s.evidence.source,
        'verified_at':s.evidence.verified_at.isoformat(),'detected_at':s.detected_at.isoformat(),
        'published_at':s.evidence.published_at.isoformat() if s.evidence.published_at else None,
        'last_observed_at':s.last_seen_at.isoformat() if s.last_seen_at else None,
        'timing':'dated' if s.evidence.published_at else 'currently_observed' if s.kind in ['niche_hiring','long_open','reactivation'] and s.last_seen_at and s.last_seen_at>=now-timedelta(days=2) else 'date_unconfirmed'} for s in signals]
    names=recipient.contact.name.strip().split(maxsplit=1)
    hiring=inputs.get('hiring_requirement','')
    hiring_source='User-provided context' if hiring else ''
    if not hiring:
        hiring_signal=next((s for s in facts if s['kind'] in ['niche_hiring','long_open']),None)
        if hiring_signal:hiring=hiring_signal['excerpt'];hiring_source='Verified evidence '+hiring_signal['evidence_id']
    previous=inputs.get('previous_interaction','')
    previous_source='User-provided context' if previous else ''
    if not previous:
        from .delivery import message_scope
        history=message_scope(actor).filter(draft__recipient__contact__company=company,draft__recipient__contact=recipient.contact,draft__recipient__email__iexact=recipient.email,state='sent',sent_at__isnull=False)
        if not (company.domain or '').endswith('.example'):history=history.filter(simulated=False)
        last=history.order_by('-sent_at').first()
        if last:
            previous=f'Following up on our email of {last.sent_at.date().isoformat()} about “{last.approved_content.get("subject",last.draft.subject)}”.'
            previous_source='Stored email history'
    values={'first_name':names[0] if names else '', 'last_name':names[1] if len(names)>1 else '',
        'company_name':company.name,'designation':recipient.contact.title,'hiring_requirement':hiring,
        'business_trigger':'; '.join(dict.fromkeys(s['label'] for s in facts)),
        'previous_interaction':previous,
        'sender_name':inputs.get('sender_name') or actor.get_full_name() or actor.username}
    from .campaigns import SIGNAL_FOR_CAMPAIGN
    research={'target_trigger':SIGNAL_FOR_CAMPAIGN.get(recipient.campaign.kind),'researched_at':now.isoformat(),'basis':'Saved reviewed evidence; no new provider calls',
        'profile':{'industry':company.sector,'location':company.country,'verification':'Recorded company profile; not independently source-verified'},
        'claims':[{'signal_id':f['id'],'claim':f['excerpt'],'source_url':f['source_url'],'published_at':f['published_at'],
                   'verified_at':f['verified_at'],'timing':f['timing']} for f in facts],
        'previous_client':company.is_previous_client,'relationship_source':'ENTER company record',
        'interaction_source':previous_source,'decision_maker':{'name':recipient.contact.name,'designation':recipient.contact.title},
        'unconfirmed_information_excluded':True}
    return {'research':research,'variables':values,'company':{'id':str(company.pk),'name':company.name,'domain':company.domain,'country':company.country,'sector':company.sector},
        'contact':{'id':str(recipient.contact_id),'name':recipient.contact.name,'title':recipient.contact.title,'email':recipient.email},
        'verified_signals':facts,'reason':values['business_trigger'] or 'General introduction; no verified business signal available.',
        'hiring_requirement_source':hiring_source,'previous_interaction_source':previous_source,
        'captured_at':timezone.now().isoformat()}

@transaction.atomic
def _generate_draft(actor,recipient_id,template_id=None,inputs=None,revise=False,expected_revision=None,step=0,trace=None):
    from .delivery import global_settings, ensure_editable, invalidate_delivery
    global_settings(lock=True)
    recipient=locked_recipient(actor,recipient_id)
    error=eligibility_error(recipient,actor)
    if error:raise ValidationError(error)
    existing=EmailDraft.objects.select_for_update().filter(recipient=recipient,step=step,in_reply_to__isnull=True).first()
    if existing and not revise:return existing,False
    if existing and expected_revision!=existing.revision:raise ValidationError('Draft changed. Refresh before requesting an intentional revision.')
    if revise and not existing:raise ValidationError('No existing draft to revise.')
    if existing:ensure_editable(existing)
    template=template_for(actor,template_id)
    values=inputs or {}
    context=build_context(recipient,actor,values)
    revision=existing.revision+1 if existing else 1
    if template:
        content=merge(template.subject,template.body_html,context['variables'],template.cta_label,template.cta_url)
        usage={'input_tokens':0,'output_tokens':0,'cost':'0.00','currency':'USD','model':'mail-merge'}
        provider='template'
    elif step:
        from .delivery import followup_content
        from .models import OutboundMessage
        initial=OutboundMessage.objects.filter(draft__recipient=recipient,draft__step=0,draft__in_reply_to__isnull=True,state='sent').first()
        if not initial:raise ValidationError('No initial sent message exists for this follow-up.')
        content=followup_content(context,initial.approved_content['subject'],step)
        usage={'cost':'0.00','currency':'USD'};provider='mock-followup'
    else:
        content,usage=email_ai.generate(context,revision,trace=trace)
        provider=settings.AI_PROVIDER
    content['body_html']=validate_content(content['subject'],content['body_html'],content['cta_label'],content['cta_url'])
    data={**content,'template':template,'revision':revision,'status':'draft','context_snapshot':context,'generation_inputs':values,'provider':provider,'usage':usage}
    if existing:
        for name,value in data.items():setattr(existing,name,value)
        existing.save();draft=existing
    else:draft=EmailDraft.objects.create(recipient=recipient,step=step,**data)
    invalidate_delivery(draft)
    audit(actor,'draft_regenerate' if existing else 'draft_generate',draft,{'revision':revision,'provider':provider})
    return draft,True

def generate_draft(actor,recipient_id,template_id=None,inputs=None,revise=False,expected_revision=None,step=0,confirm_ai_usage=False):
    live=settings.AI_PROVIDER=='gemini' and not template_id and not step
    if not live:
        return _generate_draft(actor,recipient_id,template_id,inputs,revise,expected_revision,step)
    if not settings.GEMINI_USAGE_APPROVED:
        raise ValidationError('Live Gemini drafting is not approved. No API call made.')
    if not confirm_ai_usage:
        raise ValidationError('Open Email Studio and explicitly confirm one paid draft request.')
    # Commit the reservation before the draft transaction; failed/invalid responses still cost money.
    from .ai_usage import reserve,settle
    with transaction.atomic():
        from .delivery import global_settings,ensure_editable
        global_settings(lock=True)
        recipient=locked_recipient(actor,recipient_id)
        error=eligibility_error(recipient,actor)
        if error:raise ValidationError(error)
        existing=EmailDraft.objects.filter(recipient=recipient,step=step,in_reply_to__isnull=True).first()
        if existing and not revise:return existing,False
        if existing:
            ensure_editable(existing)
            if existing.revision!=expected_revision:raise ValidationError('Draft changed. Refresh before regenerating.')
        event=reserve(actor,recipient)
    trace={'event_id':str(event.pk)};succeeded=False
    try:
        result=_generate_draft(actor,recipient_id,template_id,inputs,revise,expected_revision,step,trace)
        succeeded=True
        return result
    finally:
        settle(event,trace,succeeded)

@transaction.atomic
def create_manual_draft(actor,recipient_id,content):
    """Save user-written content without AI, approval or delivery side effects."""
    from .delivery import global_settings
    global_settings(lock=True)
    recipient=locked_recipient(actor,recipient_id)
    error=eligibility_error(recipient,actor)
    if error:raise ValidationError(error)
    existing=EmailDraft.objects.select_for_update().filter(recipient=recipient,step=0,in_reply_to__isnull=True).first()
    if existing:return existing,False
    values={key:content.get(key,'') for key in ['subject','body_html','cta_label','cta_url']}
    values['body_html']=validate_content(values['subject'],values['body_html'],values['cta_label'],values['cta_url'])
    draft=EmailDraft.objects.create(recipient=recipient,revision=1,status='draft',provider='manual',
        context_snapshot=build_context(recipient,actor,{}),generation_inputs={},usage={},**values)
    audit(actor,'draft_manual_create',draft,{'revision':1,'provider':'manual'})
    return draft,True

@transaction.atomic
def edit_draft(actor,draft_id,expected_revision,content):
    from .delivery import global_settings, ensure_editable, invalidate_delivery
    global_settings(lock=True)
    original=draft_scope(actor).filter(pk=draft_id).first()
    if not original:raise NotFound()
    recipient=locked_recipient(actor,original.recipient_id)
    draft=EmailDraft.objects.select_for_update().get(pk=draft_id)
    if draft.revision!=expected_revision:raise ValidationError('Draft changed. Refresh before editing.')
    ensure_editable(draft)
    error=eligibility_error(recipient,actor)
    if error:raise ValidationError(error)
    merged={key:content.get(key,getattr(draft,key)) for key in ['subject','body_html','cta_label','cta_url']}
    merged['body_html']=validate_content(merged['subject'],merged['body_html'],merged['cta_label'],merged['cta_url'])
    if any(getattr(draft,key)!=value for key,value in merged.items()):
        for key,value in merged.items():setattr(draft,key,value)
        draft.revision+=1;draft.status='draft';draft.save()
        invalidate_delivery(draft)
        audit(actor,'draft_edit',draft,{'revision':draft.revision,'approval_invalidated':True})
    return draft

def review_errors(draft,actor,require_pending=True):
    errors=[]
    error=eligibility_error(draft.recipient,actor)
    if error:errors.append(error)
    if require_pending and draft.status!='pending':errors.append('Only a pending draft can be reviewed.')
    if draft.context_snapshot.get('contact',{}).get('email')!=draft.recipient.email:errors.append('Draft recipient context is stale.')
    company=draft.recipient.contact.company
    current_company={'id':str(company.pk),'name':company.name,'domain':company.domain,'country':company.country,'sector':company.sector}
    contact=draft.recipient.contact
    current_contact={'id':str(contact.pk),'name':contact.name,'title':contact.title,'email':draft.recipient.email}
    if draft.context_snapshot.get('company')!=current_company or draft.context_snapshot.get('contact')!=current_contact:
        errors.append('Company or decision-maker information changed. Regenerate this draft.')
    # Evidence can be revoked after generation. Approval must revalidate its snapshot.
    for fact in draft.context_snapshot.get('verified_signals',[]):
        current=BusinessSignal.objects.select_related('evidence').filter(pk=fact['id'],company=draft.recipient.contact.company).first()
        if not current or not current.is_active or str(current.evidence_id)!=fact['evidence_id'] or current.kind!=fact['kind'] or current.evidence.verification_status!='verified' or current.evidence.excerpt[:2000]!=fact['excerpt'] or current.evidence.source_url!=fact['source_url'] or current.evidence.verified_at is None or (current.evidence.published_at or current.detected_at)<timezone.now()-timedelta(days=90) or current.evidence.verified_at.isoformat()!=fact['verified_at'] or ('published_at' in fact and fact['published_at']!=(current.evidence.published_at.isoformat() if current.evidence.published_at else None)):
            errors.append('Source evidence changed or lost verification. Regenerate this draft.');break
    try:validate_content(draft.subject,draft.body_html,draft.cta_label,draft.cta_url)
    except ValidationError:errors.append('Subject, HTML or merge fields are invalid.')
    return errors

@transaction.atomic
def decide(actor,draft_id,expected_revision,decision,reason=''):
    from .delivery import global_settings
    global_settings(lock=True)
    original=draft_scope(actor).filter(pk=draft_id).first()
    if not original:raise NotFound()
    locked_recipient(actor,original.recipient_id)
    draft=EmailDraft.objects.select_for_update().select_related('recipient__campaign','recipient__contact__company').get(pk=draft_id)
    if draft.revision!=expected_revision:raise ValidationError('Draft changed. Refresh and review the current revision.')
    if draft.status!='pending':raise ValidationError('This revision already has a decision. Edit or regenerate to request a new review.')
    if decision=='approved':
        errors=review_errors(draft,actor)
        if errors:raise ValidationError(errors)
    snapshot={key:getattr(draft,key) for key in ['subject','body_html','cta_label','cta_url']}
    snapshot['context']=draft.context_snapshot;snapshot['recipient_email']=draft.recipient.email
    EmailApproval.objects.create(draft=draft,actor=actor,revision=draft.revision,decision=decision,reason=reason,content_snapshot=snapshot)
    draft.status=decision;draft.save(update_fields=['status','updated_at'])
    audit(actor,'draft_'+decision,draft,{'revision':draft.revision,'reason':reason})
    return draft

@transaction.atomic
def submit_draft(actor,draft_id,expected_revision):
    from .delivery import global_settings,ensure_editable
    global_settings(lock=True)
    original=draft_scope(actor).filter(pk=draft_id).first()
    if not original:raise NotFound()
    locked_recipient(actor,original.recipient_id)
    draft=draft_scope(actor).select_for_update(of=('self',)).get(pk=draft_id)
    ensure_editable(draft)
    if draft.revision!=expected_revision:raise ValidationError('Draft changed. Refresh before submitting.')
    if draft.status!='draft':raise ValidationError('Only a draft can be submitted.')
    errors=review_errors(draft,actor,require_pending=False)
    if errors:raise ValidationError(errors)
    draft.status='pending';draft.save(update_fields=['status','updated_at'])
    audit(actor,'draft_submit',draft,{'revision':draft.revision})
    return draft

@transaction.atomic
def response_draft(actor,reply_id,body_html,expected_revision=None):
    from .models import InboxReply
    from .delivery import global_settings,message_scope
    global_settings(lock=True)
    incoming=InboxReply.objects.select_related('message__draft__recipient').filter(pk=reply_id,event_kind='reply',message_id__in=message_scope(actor).values('pk')).first()
    if not incoming:raise NotFound('Reply not found.')
    recipient=locked_recipient(actor,incoming.message.draft.recipient_id)
    existing=EmailDraft.objects.filter(in_reply_to=incoming).first()
    if existing:
        if expected_revision is None:raise ValidationError('Refresh this reply draft before editing.')
        return edit_draft(actor,existing.pk,expected_revision,{'body_html':body_html})
    if expected_revision is not None:raise ValidationError('Reply draft no longer exists.')
    subject=('Re: '+incoming.message.approved_content['subject'].removeprefix('Re: '))[:250]
    body_html=validate_content(subject,body_html,'','')
    draft=EmailDraft.objects.create(recipient=recipient,in_reply_to=incoming,subject=subject,body_html=body_html,
        context_snapshot=build_context(recipient,actor,{}),provider='manual-reply',status='draft')
    audit(actor,'reply_draft_create',draft,{'reply_id':str(incoming.pk)})
    return draft
