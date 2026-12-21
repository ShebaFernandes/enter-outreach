"""Database-backed outbox. Claims are durable before provider calls; uncertain sends never retry."""
import copy
import hashlib
import json
import uuid
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo
from email.message import EmailMessage
from email.utils import formataddr, format_datetime
from django.conf import settings
from django.core import signing
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError, NotFound, APIException
from .models import (DeliverySettings, EmailAccount, EmailDraft, EmailApproval, OutboundMessage, Suppression,
                     CampaignRecipient, InboxReply, Notification, Contact)
from .email_services import draft_scope, locked_recipient, review_errors, build_context
from .email_content import render_email, plain_text, validate_content
from .mail_providers import gmail_provider, TransientSendError, AmbiguousSendError, PermanentSendError
from .services import audit

PENDING=['awaiting_approval','queued','retry']
TERMINAL=['sent','sending','ambiguous','cancelled']

def global_settings(lock=False):
    obj,_=DeliverySettings.objects.get_or_create(pk=1)
    return DeliverySettings.objects.select_for_update().get(pk=1) if lock else obj

def message_scope(actor):
    qs=OutboundMessage.objects.select_related('draft__recipient__campaign','draft__recipient__contact__company','account','requested_by')
    if not actor.is_administrator:qs=qs.filter(draft__recipient__campaign__owner=actor,draft__recipient__contact__company__owner=actor)
    return qs

def account_scope(actor):
    qs=EmailAccount.objects.all()
    return qs if actor.is_administrator else qs.filter(owner=actor)

def approved_snapshot(draft):
    approval=EmailApproval.objects.filter(draft=draft,revision=draft.revision,decision='approved').first()
    if draft.status!='approved' or not approval:raise ValidationError('The current draft revision must have an approval record.')
    snapshot=approval.content_snapshot
    current={key:getattr(draft,key) for key in ['subject','body_html','cta_label','cta_url']}
    if any(snapshot.get(key)!=value for key,value in current.items()) or snapshot.get('recipient_email')!=draft.recipient.email:
        raise ValidationError('Approved content does not match this draft/recipient. Review a new revision.')
    return copy.deepcopy(snapshot)

def content_hash(content):return hashlib.sha256(json.dumps(content,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def unsubscribe_token(message):return signing.dumps({'message':str(message.pk)},salt='outreach.unsubscribe',compress=True)
def unsubscribe_url(message):return settings.OUTREACH_PUBLIC_BASE_URL.rstrip('/')+'/api/v1/unsubscribe/'+unsubscribe_token(message)+'/'

def delivery_html(message,content):
    from html import escape
    html=render_email(content['subject'],content['body_html'],content['cta_label'],content['cta_url'])
    footer=f'ENTER Recruitment · {"SIMULATED — no email delivered · " if message.simulated else ""}<a href="{escape(unsubscribe_url(message),quote=True)}">Unsubscribe</a>'
    return html.replace('ENTER Recruitment · Local email preview · Sending disabled',footer)

def guard_recipient(draft,actor,account):
    errors=review_errors(draft,actor,require_pending=False)
    if errors:raise ValidationError(errors)
    recipient=draft.recipient;contact=recipient.contact
    if not actor.is_active or not account.owner.is_active or not account.connected:raise ValidationError('Sender/user account is inactive or disconnected.')
    if Suppression.objects.filter(email__iexact=recipient.email).exists():raise ValidationError('Recipient is centrally suppressed.')
    if not draft.in_reply_to_id and recipient.reply_status!='no_reply':raise ValidationError('Recipient has replied; automatic outreach is stopped.')
    if draft.in_reply_to_id:
        incoming=draft.in_reply_to
        if incoming.event_kind!='reply' or incoming.message.draft.recipient_id!=recipient.pk or incoming.account_id!=account.pk:raise ValidationError('Reply must use the original conversation and sender account.')
        import re
        if not re.fullmatch(r'<[^<>\r\n\s]+>',incoming.rfc_message_id) or not incoming.provider_thread_id:raise ValidationError('Sync this conversation before replying; threading headers are unavailable.')
    if account.provider=='mock':
        if not recipient.email.lower().endswith('.example') or not account.email.lower().endswith('.example'):raise ValidationError('Simulation is restricted to fictional .example addresses.')
        if contact.email_verification_status not in ['mock_verified','verified']:raise ValidationError('Run mock email verification before queueing this fictional recipient.')
    else:
        if not settings.GMAIL_LIVE_CONNECTION_APPROVED or not settings.REAL_EMAIL_SENDING_APPROVED or not settings.EMAIL_SEND_ENABLED:raise ValidationError('Live Gmail sending is disabled.')
        if not settings.OUTREACH_SENDER_EMAIL or account.email.lower()!=settings.OUTREACH_SENDER_EMAIL:raise ValidationError('Sender mailbox is not the configured approved ENTER account.')
        if account.email.split('@')[-1].lower() not in settings.ENTER_ALLOWED_EMAIL_DOMAINS:raise ValidationError('Sender domain is not authorized.')
        from .normalization import outreach_company_allowed
        if not outreach_company_allowed(contact.company):raise ValidationError('India headquarters or a verified US → India expansion exception is required.')
        if not settings.OUTREACH_PUBLIC_BASE_URL.startswith('https://'):raise ValidationError('Real outreach needs an approved public HTTPS unsubscribe endpoint.')
        if contact.email_verification_status!='verified' or contact.email_verification_provider in ['', 'mock'] or not contact.email_verified_at or contact.email_verified_at<timezone.now()-timedelta(days=30):
            raise ValidationError('Recent real email verification is required; mock/manual labels cannot establish deliverability.')

def invalidate_delivery(draft):
    OutboundMessage.objects.filter(draft=draft,state__in=['queued','retry']).update(state='awaiting_approval',approved_revision=None,last_error='Draft changed; approval and explicit queueing required again.',updated_at=timezone.now())

def ensure_editable(draft):
    if OutboundMessage.objects.filter(draft=draft,state__in=TERMINAL).exists():raise ValidationError('This delivery is already dispatched, uncertain or cancelled. It cannot be edited or resent.')

@transaction.atomic
def queue_draft(actor,draft_id,account_id,expected_revision,mock_outcome='success'):
    config=global_settings(lock=True)
    original=draft_scope(actor).filter(pk=draft_id).first()
    if not original:raise NotFound('Draft not found.')
    locked_recipient(actor,original.recipient_id)
    draft=EmailDraft.objects.select_for_update(of=('self',)).select_related('recipient__campaign','recipient__contact__company').get(pk=draft_id)
    account=account_scope(actor).select_for_update().filter(pk=account_id).first()
    if not account:raise NotFound('Account not found.')
    if draft.revision!=expected_revision:raise ValidationError('Draft revision changed. Refresh before queueing.')
    existing=OutboundMessage.objects.select_for_update().filter(draft=draft).first()
    if existing and existing.state in TERMINAL+['queued','retry']:return existing,False
    if existing and existing.state=='failed':raise ValidationError('This delivery failed permanently; inspect its history. It cannot be blindly retried.')
    if existing and existing.account_id!=account.pk:raise ValidationError('Follow-up delivery must use its original account.')
    guard_recipient(draft,actor,account)
    content=approved_snapshot(draft)
    if account.provider!='mock' and mock_outcome!='success':raise ValidationError('Simulation outcomes cannot be applied to real accounts.')
    if existing:message=existing
    else:
        message_id=uuid.uuid4()
        message=OutboundMessage(id=message_id,draft=draft,account=account,requested_by=actor,
            rfc_message_id=f'<{message_id}@{account.email.split("@")[-1]}>',simulated=account.provider=='mock')
    if message.state=='awaiting_approval' and message.due_at<timezone.now():message.due_at=timezone.now()
    message.approved_revision=draft.revision;message.approved_content=content;message.content_hash=content_hash(content)
    message.rendered_html=delivery_html(message,content);message.state='queued';message.mock_outcome=mock_outcome;message.last_error='';message.requested_by=actor
    message.save();audit(actor,'email_queue',message,{'revision':draft.revision,'simulated':message.simulated})
    return message,True

def mime_bytes(message):
    email=EmailMessage()
    email['From']=formataddr((message.account.display_name,message.account.email));email['To']=message.draft.recipient.email
    email['Subject']=message.approved_content['subject'];email['Message-ID']=message.rfc_message_id
    email['Date']=format_datetime(timezone.now());email['List-Unsubscribe']='<'+unsubscribe_url(message)+'>'
    email['List-Unsubscribe-Post']='List-Unsubscribe=One-Click'
    if message.draft.in_reply_to_id:
        incoming=message.draft.in_reply_to
        email['In-Reply-To']=incoming.rfc_message_id
        email['References']=' '.join(dict.fromkeys([incoming.message.rfc_message_id,incoming.rfc_message_id]))
    elif message.draft.step:
        original=OutboundMessage.objects.filter(draft__recipient=message.draft.recipient,draft__step=0,draft__in_reply_to__isnull=True,state='sent').first()
        if original:email['In-Reply-To']=original.rfc_message_id;email['References']=original.rfc_message_id
    email.set_content(plain_text(message.approved_content['body_html'])+'\n\nUnsubscribe: '+unsubscribe_url(message))
    email.add_alternative(message.rendered_html,subtype='html')
    return email.as_bytes()

def day_bounds(now):
    local=now.astimezone(ZoneInfo(settings.OUTREACH_DAY_TIME_ZONE))
    start=datetime.combine(local.date(),time.min,tzinfo=local.tzinfo)
    return start,start+timedelta(days=1)

def reserved_today(now):
    start,_=day_bounds(now)
    return OutboundMessage.objects.filter(Q(state='sent',sent_at__gte=start)|Q(state__in=['sending','ambiguous']))

@transaction.atomic
def claim(message_id):
    config=global_settings(lock=True)
    original=OutboundMessage.objects.select_related('draft').filter(pk=message_id).first()
    if not original:return None
    actor=original.requested_by
    try:locked_recipient(actor,original.draft.recipient_id)
    except APIException:
        OutboundMessage.objects.filter(pk=message_id,state__in=['queued','retry']).update(state='cancelled',last_error='Ownership or user access changed.',updated_at=timezone.now());return None
    message=message_scope(actor).select_for_update(of=('self',)).get(pk=message_id)
    now=timezone.now()
    if message.state not in ['queued','retry'] or message.due_at>now:return None
    if config.paused:return None
    if message.draft.recipient.campaign.status!='active':
        message.last_error='Campaign is not active; held in queue.';message.save(update_fields=['last_error','updated_at']);return None
    try:
        guard_recipient(message.draft,actor,message.account)
        content=approved_snapshot(message.draft)
        if message.approved_revision!=message.draft.revision or message.content_hash!=content_hash(content):raise ValidationError('Queued approval/content is stale; reapprove and queue again.')
    except ValidationError as exc:
        message.state='awaiting_approval' if message.draft.status!='approved' else 'failed'
        message.last_error=str(exc.detail)[:500];message.save(update_fields=['state','last_error','updated_at']);return None
    if message.attempts>=3:
        message.state='failed';message.last_error='Maximum safe attempts reached.';message.save();return None
    email=message.draft.recipient.email
    uncertain=OutboundMessage.objects.filter(draft__recipient__email__iexact=email,state__in=['sending','ambiguous']).exclude(pk=message.pk).exists()
    if uncertain:
        message.last_error='Another delivery for this recipient is uncertain/in flight; reconcile it first.';message.save(update_fields=['last_error','updated_at']);return None
    cooldown=OutboundMessage.objects.filter(draft__recipient__email__iexact=email,state='sent',sent_at__gt=now-timedelta(days=config.cooldown_days)).exclude(draft__recipient_id=message.draft.recipient_id).order_by('-sent_at').first()
    if cooldown:
        message.due_at=cooldown.sent_at+timedelta(days=config.cooldown_days);message.last_error='Cross-campaign recipient cooldown.';message.save();return None
    if message.draft.step and not message.draft.in_reply_to_id:
        previous=OutboundMessage.objects.filter(draft__recipient=message.draft.recipient,state='sent').order_by('-sent_at').first()
        if not previous:
            message.state='cancelled';message.last_error='No successful initial delivery.';message.save();return None
        if previous.sent_at>now-timedelta(days=1):
            message.due_at=previous.sent_at+timedelta(days=1);message.last_error='Follow-ups are spaced at least 24 hours apart.';message.save();return None
    reservations=reserved_today(now)
    if reservations.count()>=config.daily_limit or reservations.filter(account=message.account).count()>=message.account.daily_limit:
        _,next_day=day_bounds(now);message.due_at=next_day;message.last_error='Daily sending limit reached; deferred until the next business day.';message.save();return None
    message.state='sending';message.claimed_at=now;message.attempts+=1;message.last_error=''
    message.attempt_log=message.attempt_log+[{'at':now.isoformat(),'attempt':message.attempts,'outcome':'claimed'}]
    message.save();return message

def followup_content(context,subject,step):
    from html import escape
    first=context['variables']['first_name'] or 'there';sender=context['variables']['sender_name']
    return {'subject':('Re: '+subject.removeprefix('Re: '))[:250],
        'body_html':f'<p>Hi {escape(first)},</p><p>I’m following up on my earlier note from ENTER Recruitment. Would a conversation about your hiring priorities be useful?</p><p>Regards,<br>{escape(sender)}<br>ENTER Recruitment</p>',
        'cta_label':'','cta_url':''}

def plan_followups(message):
    recipient=message.draft.recipient
    if message.draft.in_reply_to_id or not message.account.connected or not message.requested_by.is_active or message.draft.step or recipient.reply_status!='no_reply' or Suppression.objects.filter(email__iexact=recipient.email).exists():return
    actor=message.requested_by
    for index,days in enumerate(recipient.campaign.follow_up_days,start=1):
        if type(days) is not int or days<1 or days>90:continue
        context=build_context(recipient,actor,{'sender_name':message.account.display_name})
        context['reason']=f'Follow-up {index}, planned {days} days after the successful initial message.'
        content=followup_content(context,message.approved_content['subject'],index)
        draft,_=EmailDraft.objects.get_or_create(recipient=recipient,step=index,defaults={**content,'status':'pending','context_snapshot':context,'generation_inputs':{'sender_name':message.account.display_name},'provider':'mock-followup','usage':{'cost':'0.00','currency':'USD'}})
        message_id=uuid.uuid4()
        OutboundMessage.objects.get_or_create(draft=draft,defaults={'id':message_id,'account':message.account,'requested_by':actor,'state':'awaiting_approval',
            'due_at':message.sent_at+timedelta(days=days),'rfc_message_id':f'<{message_id}@{message.account.email.split("@")[-1]}>','simulated':message.simulated})

@transaction.atomic
def finalize(message_id,result=None,error=None,reconciled=False):
    global_settings(lock=True)
    message=OutboundMessage.objects.select_for_update().select_related('draft__recipient__campaign','draft__recipient__contact__company','account','requested_by').get(pk=message_id)
    if message.state not in (['ambiguous'] if reconciled else ['sending']):return message
    now=timezone.now()
    if result:
        message.state='sent';message.sent_at=now;message.provider_message_id=result['id'];message.provider_thread_id=result['threadId'];message.last_error=''
        outcome='reconciled_sent' if reconciled else 'sent'
    elif isinstance(error,TransientSendError):
        message.state='retry' if message.attempts<3 else 'failed';message.due_at=now+timedelta(minutes=2**message.attempts);message.last_error=str(error)[:500];outcome='known_rejection'
    elif isinstance(error,PermanentSendError):
        message.state='failed';message.last_error=str(error)[:500];outcome='permanent_rejection'
    else:
        message.state='ambiguous';message.last_error=str(error or 'Worker result unknown; reconcile before any resend.')[:500];outcome='ambiguous'
    message.attempt_log=message.attempt_log+[{'at':now.isoformat(),'attempt':message.attempts,'outcome':outcome}]
    message.save()
    if message.state=='sent':plan_followups(message)
    if isinstance(error,PermanentSendError):cancel_email_pending(message.draft.recipient.email,'Permanent provider rejection; pending outreach held.',followups_only=True)
    audit(message.requested_by,'delivery_'+message.state,message,{'attempt':message.attempts,'simulated':message.simulated})
    return message

@transaction.atomic
def dispatch_ready(message_id):
    config=global_settings(lock=True)
    message=OutboundMessage.objects.select_related('draft__recipient__campaign','draft__recipient__contact__company','account','requested_by').get(pk=message_id)
    if message.state!='sending':return False
    if config.paused or message.draft.recipient.campaign.status!='active':
        message.state='queued';message.last_error='Paused before provider submission; no request made.'
        message.attempts=max(0,message.attempts-1);message.claimed_at=None;message.save();return False
    try:
        locked_recipient(message.requested_by,message.draft.recipient_id)
        guard_recipient(message.draft,message.requested_by,message.account)
    except APIException:
        message.state='cancelled';message.last_error='Eligibility changed before provider submission; no request made.';message.save();return False
    return True

def sync_account(account,recipient_id=None):
    if not account.connected:raise ValidationError('Account is disconnected.')
    try:
        events=gmail_provider(account).replies(account,recipient_id=recipient_id)
        received=0
        for event in sorted(events,key=lambda row:row.get('received_at',timezone.now())):
            message=OutboundMessage.objects.filter(pk=event['message_id'],account=account,state='sent').first()
            if not message:continue
            _,created=ingest_reply(**event);received+=int(created)
        updates={'sync_error':''}
        if recipient_id is None:updates['last_sync_at']=timezone.now()
        EmailAccount.objects.filter(pk=account.pk).update(**updates)
        return received
    except Exception:
        EmailAccount.objects.filter(pk=account.pk).update(sync_error='Reply sync failed or pilot limit exceeded; live sending held. No resend attempted.')
        raise ValidationError('Reply sync failed or exceeded pilot limits; sending remains held.')

def process_message(message_id):
    original=OutboundMessage.objects.select_related('account','draft').filter(pk=message_id).first()
    if original and original.account.provider=='gmail':
        try:sync_account(original.account,original.draft.recipient_id if original.draft.step else None)
        except ValidationError:return None
    message=claim(message_id)
    if not message:return None
    if not dispatch_ready(message.pk):return None
    try:
        result=gmail_provider(message.account).send(message,mime_bytes(message))
        if not isinstance(result,dict) or not result.get('id') or not result.get('threadId'):raise AmbiguousSendError('Provider returned no usable receipt.')
        return finalize(message.pk,result=result)
    except (TransientSendError,PermanentSendError,AmbiguousSendError) as exc:return finalize(message.pk,error=exc)
    except Exception:return finalize(message.pk,error=AmbiguousSendError('Unexpected provider/worker error. Delivery is uncertain; manual reconciliation required.'))

def reconcile_message(actor,message_id):
    message=message_scope(actor).filter(pk=message_id).first()
    if not message:raise NotFound()
    if message.state!='ambiguous':raise ValidationError('Only uncertain deliveries require reconciliation.')
    try:receipt=gmail_provider(message.account).reconcile(message)
    except Exception:raise ValidationError('Reconciliation failed; no resend attempted.')
    if receipt:return finalize(message.pk,result=receipt,reconciled=True)
    return message

@transaction.atomic
def cancel_message(actor,message_id,reason='Manually cancelled'):
    global_settings(lock=True)
    message=message_scope(actor).select_for_update(of=('self',)).filter(pk=message_id).first()
    if not message:raise NotFound()
    if message.state not in PENDING:raise ValidationError('Only pending messages/follow-ups can be cancelled. In-flight or uncertain sends cannot be recalled.')
    message.state='cancelled';message.last_error=reason;message.save()
    if message.draft.step:EmailDraft.objects.filter(pk=message.draft_id).update(status='cancelled',updated_at=timezone.now())
    audit(actor,'delivery_cancel',message,{'reason':reason});return message

def cancel_email_pending(email,reason,followups_only=False):
    qs=OutboundMessage.objects.filter(draft__recipient__email__iexact=email,state__in=PENDING)
    if followups_only:qs=qs.filter(draft__step__gt=0)
    draft_ids=list(qs.filter(draft__step__gt=0).values_list('draft_id',flat=True))
    qs.update(state='cancelled',last_error=reason,updated_at=timezone.now())
    EmailDraft.objects.filter(pk__in=draft_ids).update(status='cancelled',updated_at=timezone.now())

@transaction.atomic
def suppress(email,reason,actor=None):
    global_settings(lock=True)
    email=email.strip().lower()
    record,created=Suppression.objects.get_or_create(email=email,defaults={'reason':reason,'created_by':actor})
    if not created and reason in ['unsubscribe','permanent_bounce']:
        record.reason=reason;record.save(update_fields=['reason','updated_at'])
    cancel_email_pending(email,'Suppressed: '+reason)
    if actor:audit(actor,'suppression_'+reason,record)
    return record

@transaction.atomic
def ingest_reply(message_id,provider_message_id,body,event_kind='reply',sender=None,received_at=None,provider_thread_id=None,automated=False,rfc_message_id=''):
    from .reply_ai import baseline, mock_classify
    global_settings(lock=True)
    message=OutboundMessage.objects.select_related('draft__recipient__contact__company','account').get(pk=message_id)
    if message.state!='sent':raise ValidationError('A reply/bounce must refer to a sent message.')
    if provider_thread_id is not None and provider_thread_id!=message.provider_thread_id:
        raise ValidationError('Reply thread does not match this conversation.')
    sender=(sender or message.draft.recipient.email).strip().lower()
    if event_kind=='reply' and sender!=message.draft.recipient.email.lower():raise ValidationError('Reply sender does not match this conversation.')
    existing=InboxReply.objects.filter(account=message.account,provider_message_id=provider_message_id).first()
    if existing:
        if existing.message.draft.recipient_id!=message.draft.recipient_id:raise ValidationError('This provider event is already linked to another conversation.')
        if not existing.rfc_message_id and rfc_message_id:
            existing.rfc_message_id=rfc_message_id;existing.save(update_fields=['rfc_message_id','updated_at'])
        return existing,False
    classification=baseline(body,automated=automated) if event_kind=='reply' else {'category':'needs_review','source':'dsn','reason':event_kind.replace('_',' '),'details':{}}
    if message.simulated and settings.REPLY_AI_PROVIDER=='mock' and event_kind=='reply':classification=mock_classify(body)
    reply=InboxReply.objects.create(message=message,account=message.account,provider_message_id=provider_message_id,provider_thread_id=message.provider_thread_id,
        rfc_message_id=rfc_message_id or (f'<{provider_message_id}@inbound.example>' if message.simulated else ''),sender=sender,body=body,received_at=received_at or timezone.now(),event_kind=event_kind,simulated=message.simulated,
        category=classification['category'],classification_source=classification['source'],classification_reason=classification['reason'],classification_details=classification.get('details',{}))
    recipient=message.draft.recipient
    if event_kind=='reply':
        CampaignRecipient.objects.filter(email__iexact=recipient.email).update(reply_status=reply.category,updated_at=timezone.now())
        cancel_email_pending(recipient.email,'Recipient replied; outreach stopped.')
        if reply.category=='meeting_requested':CampaignRecipient.objects.filter(pk=recipient.pk,meeting_status='none').update(meeting_status='requested')
        if reply.category=='unsubscribe':suppress(recipient.email,'unsubscribe')
    elif event_kind=='permanent_bounce':
        Contact.objects.filter(email__iexact=recipient.email).update(email_verification_status='invalid',email_verified_at=None,email_verification_provider='bounce')
        suppress(recipient.email,'permanent_bounce')
    elif event_kind=='temporary_bounce':
        # Conservative hold: do not continue follow-ups after a temporary delivery warning.
        cancel_email_pending(recipient.email,'Temporary bounce; manual review required.',followups_only=True)
    Notification.objects.create(owner=recipient.contact.company.owner,reply=reply,title=(reply.get_category_display() if event_kind=='reply' else event_kind.replace('_',' ').title())+' · '+recipient.contact.company.name[:150])
    return reply,True

@transaction.atomic
def correct_classification(actor,reply_id,category,reason):
    global_settings(lock=True)
    ids=message_scope(actor).values_list('id',flat=True)
    reply=InboxReply.objects.select_for_update().filter(pk=reply_id,message_id__in=ids,event_kind='reply').first()
    if not reply:raise NotFound()
    history={'at':timezone.now().isoformat(),'actor':actor.username,'from':reply.category,'to':category,'reason':reason}
    reply.classification_history=reply.classification_history+[history];reply.category=category;reply.classification_source='manual';reply.classification_reason=reason;reply.classification_details={**reply.classification_details,'summary':reason,'confidence':None,'next_action':'respect_unsubscribe' if category=='unsubscribe' else 'review_reply','state':'manual'};reply.save()
    recipient=reply.message.draft.recipient
    latest=InboxReply.objects.filter(message__draft__recipient=recipient,event_kind='reply').order_by('-received_at','-created_at').first()
    if latest and latest.pk==reply.pk:CampaignRecipient.objects.filter(pk=recipient.pk).update(reply_status=category)
    if category=='unsubscribe':suppress(recipient.email,'unsubscribe',actor)
    # A manual correction never removes suppression or automatically resumes cancelled follow-ups.
    Notification.objects.filter(reply=reply).update(title=reply.get_category_display()+' · '+recipient.contact.company.name[:150])
    audit(actor,'reply_correct',reply,history);return reply

def scheduler_tick(limit=50,actor=None,mock_only=False):
    if global_settings().paused:return 0
    # A stale backlog requires an explicit human review/requeue, never a burst on resume.
    stale=(message_scope(actor) if actor else OutboundMessage.objects.all()).filter(state__in=['queued','retry'],due_at__lt=timezone.now()-timedelta(days=1))
    if mock_only:stale=stale.filter(account__provider='mock',simulated=True)
    stale.update(state='awaiting_approval',last_error='Overdue queue held for manual review and requeue; no automatic catch-up sending.',updated_at=timezone.now())
    accounts=account_scope(actor) if actor else EmailAccount.objects.all()
    accounts=accounts.filter(connected=True).filter(Q(last_sync_at__isnull=True)|Q(last_sync_at__lt=timezone.now()-timedelta(minutes=5)))
    if mock_only or actor or not settings.GMAIL_LIVE_CONNECTION_APPROVED:accounts=accounts.filter(provider='mock')
    for account in accounts[:25]:
        try:sync_account(account)
        except ValidationError:pass
    # A crashed worker's durable claim is quarantined, never blindly retried.
    with transaction.atomic():
        global_settings(lock=True)
        OutboundMessage.objects.filter(state='sending',claimed_at__lt=timezone.now()-timedelta(minutes=5)).update(state='ambiguous',last_error='Worker interrupted; reconcile before resending.',updated_at=timezone.now())
    qs=message_scope(actor).filter(account__provider='mock') if actor else OutboundMessage.objects.all()
    if mock_only:qs=qs.filter(account__provider='mock',simulated=True)
    ids=list(qs.filter(state__in=['queued','retry'],due_at__lte=timezone.now()).order_by('due_at','id').values_list('pk',flat=True)[:limit])
    return sum(process_message(pk) is not None for pk in ids)
